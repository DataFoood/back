import json
import sys
from collections import Counter
from pathlib import Path
from time import sleep

import httpx
from django.core.management.base import BaseCommand, CommandError

from restaurants.catalog.photo_fill import (
    apply_photo, check_image, pending_photos, protected, validate_rows, website_photo,
)


class Command(BaseCommand):
    help = 'Preenche somente fotos ausentes a partir dos sites cadastrados ou de associações em JSON.'

    def add_arguments(self, parser):
        source = parser.add_mutually_exclusive_group(required=True)
        source.add_argument('--from-websites', action='store_true', help='Consulta website/menu_url já vinculados ao restaurante.')
        source.add_argument('--file', type=Path, help='JSON gerado por export_missing_photos; - lê da entrada padrão.')
        parser.add_argument('--allow-host', action='append', help='Restringe os sites a estes hosts exatos; repita para redirects.')
        parser.add_argument('--limit', type=int, default=100)
        parser.add_argument('--slug', action='append', help='Processa somente estes slugs; pode repetir.')
        parser.add_argument('--dry-run', action='store_true', help='Consulta e valida as imagens, sem gravar no banco.')
        parser.add_argument('--report', type=Path, help='Salva resumo e resultado por restaurante em JSON.')

    def handle(self, *args, **options):
        if not 1 <= options['limit'] <= 500:
            raise CommandError('--limit deve estar entre 1 e 500.')
        if options['allow_host'] and not options['from_websites']:
            raise CommandError('--allow-host é usado somente com --from-websites.')
        rows = None
        if options['file']:
            try:
                content = sys.stdin.read() if options['file'] == Path('-') else options['file'].read_text(encoding='utf-8')
                rows = validate_rows(json.loads(content))
            except (OSError, ValueError, TypeError) as error:
                raise CommandError(f'Arquivo de fotos inválido: {error}') from error
        if options['report']:
            if options['file'] and options['file'].resolve() == options['report'].resolve():
                raise CommandError('--report deve ser diferente de --file.')
            try:
                report = options['report'].open('w', encoding='utf-8')
            except OSError as error:
                raise CommandError('Não foi possível abrir o relatório.') from error
        else:
            report = None
        results = []
        try:
            candidates = pending_photos()
            if options['slug']:
                candidates = candidates.filter(slug__in=options['slug'])
            work = rows if rows is not None else candidates[:options['limit']]
            if rows is not None:
                work = [row for row in rows if not options['slug'] or row['slug'] in options['slug']][:options['limit']]
            for item in work:
                slug = item['slug'] if isinstance(item, dict) else item.slug
                result = {'slug': slug}
                try:
                    if rows is None:
                        if protected(item):
                            result['status'] = 'protected'
                            results.append(result)
                            self.stdout.write(f'{slug}: protected')
                            continue
                        row = website_photo(item, options['allow_host'])
                        sleep(1)
                    else:
                        row = item if item.get('image_url') else None
                    if row:
                        validate_rows({'version': 1, 'photos': [row]})
                        status = apply_photo(row, dry_run=True)
                        if status == 'would_add':
                            check_image(row['image_url'])
                            status = apply_photo(row, dry_run=options['dry_run'])
                        result.update(status=status, photo=row)
                    else:
                        result['status'] = 'no_image'
                except (httpx.HTTPError, OSError, ValueError) as error:
                    result.update(status='failed', reason=str(error)[:300])
                results.append(result)
                detail = f' ({result["reason"]})' if result.get('reason') else ''
                self.stdout.write(f'{slug}: {result["status"]}{detail}')
            summary = {'dry_run': options['dry_run'], 'counts': dict(Counter(r['status'] for r in results)),
                       'remaining_without_photo': pending_photos().count(), 'results': results}
            if report:
                json.dump(summary, report, ensure_ascii=False, indent=2)
                report.write('\n')
            self.stdout.write(json.dumps({key: value for key, value in summary.items() if key != 'results'}, ensure_ascii=False))
        finally:
            if report:
                report.close()
