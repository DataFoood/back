import csv
import json
from collections import Counter
from pathlib import Path

from django.core.management.base import BaseCommand

from restaurants.models import Restaurant


class Command(BaseCommand):
    help = 'Audita dados públicos faltantes de cada restaurante; não modifica o catálogo.'

    def add_arguments(self, parser):
        parser.add_argument('--output', type=Path, help='Salva CSV com uma linha por restaurante.')

    def handle(self, *args, **options):
        rows, available = [], Counter()
        for restaurant in Restaurant.objects.filter(is_demo=False).prefetch_related('images', 'addresses', 'sources', 'business_hours', 'cuisines', 'ambients').order_by('name', 'pk'):
            sources = list(restaurant.sources.all())
            raw_hours = any(isinstance(s.data, dict) and (s.data.get('opening_hours') or (s.data.get('tags') or {}).get('opening_hours')) for s in sources)
            fields = {'foto': bool(restaurant.cover_image or any(i.url for i in restaurant.images.all())),
                      'descricao': bool(restaurant.description), 'telefone': bool(restaurant.phone),
                      'site_ou_rede': bool(restaurant.website), 'cardapio': bool(restaurant.menu_url),
                      'email': bool(restaurant.email), 'whatsapp_explicito': bool(restaurant.whatsapp_number),
                      'endereco': any(a.street and a.number for a in restaurant.addresses.all()),
                      'horarios': bool(restaurant.business_hours.all()) or raw_hours,
                      'cozinha': bool(restaurant.cuisines.all()), 'ambiente': bool(restaurant.ambients.all())}
            available.update({key: int(value) for key, value in fields.items()})
            rows.append({'nome': restaurant.name, 'slug': restaurant.slug, 'campos_pendentes': ', '.join(key for key, value in fields.items() if not value),
                         'fontes': ' | '.join(dict.fromkeys(s.url for s in sources))})
        if options['output']:
            with options['output'].open('w', newline='', encoding='utf-8') as target:
                writer = csv.DictWriter(target, fieldnames=['nome', 'slug', 'campos_pendentes', 'fontes'], lineterminator='\n')
                writer.writeheader()
                writer.writerows(rows)
        self.stdout.write(json.dumps({'restaurantes': len(rows), 'campos_preenchidos': dict(available)}, ensure_ascii=False))
