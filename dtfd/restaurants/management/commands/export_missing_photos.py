import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from restaurants.catalog.photo_fill import export_row, pending_photos


class Command(BaseCommand):
    help = 'Exporta restaurantes sem capa nem galeria para completar fotos por arquivo.'

    def add_arguments(self, parser):
        parser.add_argument('--output', required=True, type=Path, help='Caminho JSON ou - para saída padrão.')

    def handle(self, *args, **options):
        rows = [export_row(restaurant) for restaurant in pending_photos().prefetch_related('addresses', 'sources')]
        payload = json.dumps({'version': 1, 'photos': rows}, ensure_ascii=False, indent=2)
        if options['output'] == Path('-'):
            self.stdout.write(payload)
            return
        try:
            options['output'].write_text(payload + '\n', encoding='utf-8')
        except OSError as error:
            raise CommandError(f'Não foi possível escrever {options["output"]}.') from error
        self.stdout.write(f'{len(rows)} restaurantes sem foto exportados para {options["output"]}.')
