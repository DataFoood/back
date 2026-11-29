import json
from collections import Counter
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.utils.dateparse import parse_datetime

from restaurants.catalog.photos import apply_link, validate_links, without_photos
from restaurants.models import Restaurant


class Command(BaseCommand):
    help = 'Completa fotos e dados ausentes com associações revisadas, sem rede ou novos restaurantes.'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true')

    def handle(self, *args, **options):
        root = Path(__file__).resolve().parents[4] / 'catalog'
        try:
            payload = json.loads((root / 'marilia-photo-links.json').read_text())
            tourism = json.loads((root / 'marilia-tourism.json').read_text())
            records = {str(record['source_id']): record for record in tourism['records']}
            websites = json.loads((root / 'marilia-websites.json').read_text())
            records.update({record['source_id']: record for record in websites['records']})
            links = payload['links']
            reviewed_at = parse_datetime(payload['reviewed_at'])
            if reviewed_at is None or reviewed_at.tzinfo is None:
                raise ValueError('Data da revisão inválida.')
            validate_links(links, records)
        except (OSError, KeyError, ValueError, TypeError, AttributeError) as error:
            raise CommandError('Associações de fotos inválidas. Consulte catalog/README.md.') from error
        counts = Counter(apply_link(link, records[link.get('tourism_source_id') or link['website_source_id']], reviewed_at,
                                   dry_run=options['dry_run']) for link in links)
        self.stdout.write(json.dumps({'dry_run': options['dry_run'], 'photos': dict(counts),
                                      'remaining_without_photo': without_photos(Restaurant.objects.all()).count()}, ensure_ascii=False))
