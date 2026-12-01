"""Preenchimento de fotos ausentes, sem alterar informações do restaurante."""
import hashlib
from urllib.parse import urljoin, urlparse

import httpx
from django.db import transaction
from django.utils import timezone

from restaurants.models import Restaurant, RestaurantImage, RestaurantSource
from .photos import without_photos
from .revisions import manually_reviewed
from .websites import fetch_metadata, image_url, public_url


SOCIAL_HOSTS = {'instagram.com', 'facebook.com', 'fb.com', 'tiktok.com', 'youtube.com', 'youtu.be', 'wa.me', 'whatsapp.com'}


def pending_photos():
    return without_photos(Restaurant.objects.filter(is_demo=False)).order_by('pk')


def protected(restaurant):
    return restaurant.owner_id is not None or restaurant.is_demo or manually_reviewed(restaurant)


def export_row(restaurant):
    return {
        'slug': restaurant.slug, 'expected_name': restaurant.name,
        'protected': protected(restaurant), 'website': restaurant.website, 'menu_url': restaurant.menu_url,
        'addresses': list(restaurant.addresses.values('street', 'number', 'city')),
        'sources': list(restaurant.sources.values_list('url', flat=True)),
        'image_url': '', 'source_url': '', 'attribution': '', 'license': '', 'evidence': '',
    }


def validate_rows(payload):
    if not isinstance(payload, dict) or payload.get('version') != 1:
        raise ValueError('O arquivo deve ter version=1 e uma lista photos.')
    rows = payload.get('photos')
    if not isinstance(rows, list) or len(rows) > 500:
        raise ValueError('photos deve ser uma lista com até 500 registros.')
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('Registro de foto inválido.')
        for field, maximum in (('slug', 220), ('expected_name', 200)):
            value = row.get(field)
            if not isinstance(value, str) or not value.strip() or len(value) > maximum:
                raise ValueError(f'{field} inválido.')
        if row['slug'] in seen:
            raise ValueError('Slug duplicado no arquivo.')
        seen.add(row['slug'])
        # A exportação pode conter pendências ainda sem foto encontrada.
        if row.get('image_url', '') == '':
            continue
        for field, maximum in (('image_url', 200), ('source_url', 200), ('attribution', 255), ('evidence', 1000)):
            value = row.get(field)
            if not isinstance(value, str) or not value.strip() or len(value) > maximum:
                raise ValueError(f'{row["slug"]}: {field} inválido.')
        for field in ('image_url', 'source_url'):
            value = row[field]
            if image_url(value, value) != value or urlparse(value).port not in (None, 443):
                raise ValueError(f'{row["slug"]}: {field} precisa ser uma URL HTTPS pública.')
        if not isinstance(row.get('license', ''), str) or len(row.get('license', '')) > 80:
            raise ValueError('Licença inválida.')
    return rows


def website_photo(restaurant, allowed_hosts=None):
    """Só consulta links já associados ao cadastro; não procura por nome."""
    last_error = None
    for value in dict.fromkeys([restaurant.website, restaurant.menu_url]):
        if not value:
            continue
        url = 'https://' + value.split('://', 1)[-1]
        host = urlparse(url).hostname or ''
        if any(host == social or host.endswith('.' + social) for social in SOCIAL_HOSTS):
            continue
        base = host.removeprefix('www.')
        hosts = set(allowed_hosts) if allowed_hosts else {base, 'www.' + base}
        if host not in hosts:
            continue
        try:
            if host in {'whatsmenu.com.br', 'www.whatsmenu.com.br'}:
                from .menu_photos import whatsmenu_photo
                candidate = whatsmenu_photo(restaurant, url)
                if candidate:
                    return candidate
            page, meta = fetch_metadata(url, hosts)
        except (httpx.HTTPError, OSError, ValueError) as error:
            last_error = error
            continue
        image = image_url(meta.get('og:image', ''), page) if meta.get('og:image') else ''
        # Não usar logos ou placeholders como se fossem fotos do local.
        if not image or any(word in urlparse(image).path.lower() for word in ('logo', 'placeholder', 'no-image', 'no_image', 'sem-imagem', 'sem_imagem')):
            continue
        return {'slug': restaurant.slug, 'expected_name': restaurant.name,
                'image_url': image, 'source_url': page,
                'attribution': f'Site do estabelecimento: {urlparse(page).hostname}',
                'license': '', 'evidence': f'og:image do link já cadastrado: {value}'}
    if last_error:
        raise last_error
    return None


def check_image(url):
    """Valida cada destino e lê somente o início da imagem, sem baixar o arquivo."""
    with httpx.Client(timeout=8, follow_redirects=False, trust_env=False,
                      headers={'User-Agent': 'DataFoodCatalog/1.0 (restaurant photo check)'}) as client:
        for _ in range(4):
            public_url(url, {urlparse(url).hostname})
            with client.stream('GET', url) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers.get('location', ''))
                    continue
                response.raise_for_status()
                mime = response.headers.get('content-type', '').split(';')[0].lower()
                if mime not in {'image/jpeg', 'image/png', 'image/webp', 'image/gif', 'image/avif'}:
                    raise ValueError('A URL não retornou uma imagem suportada.')
                prefix = next(response.iter_bytes(chunk_size=512), b'')
                valid = (prefix.startswith((b'\xff\xd8\xff', b'\x89PNG\r\n\x1a\n', b'GIF87a', b'GIF89a'))
                         or (prefix.startswith(b'RIFF') and prefix[8:12] == b'WEBP')
                         or (prefix[4:8] == b'ftyp' and b'avif' in prefix[8:40]))
                if not valid:
                    raise ValueError('O conteúdo retornado não corresponde a uma imagem.')
                return
    raise ValueError('Redirecionamentos demais na imagem.')


@transaction.atomic
def apply_photo(row, *, dry_run=False):
    restaurant = Restaurant.all_objects.select_for_update().filter(slug=row['slug']).first()
    if restaurant is None:
        return 'missing'
    if restaurant.deleted_at:
        return 'removed'
    if restaurant.name != row['expected_name']:
        return 'renamed'
    if protected(restaurant):
        return 'protected'
    if not without_photos(Restaurant.objects.filter(pk=restaurant.pk)).exists():
        return 'existing'
    if dry_run:
        return 'would_add'
    image = RestaurantImage.objects.create(restaurant=restaurant, url=row['image_url'],
        source_url=row['source_url'], attribution=row['attribution'], license=row.get('license', ''))
    restaurant.cover_image = image.url
    restaurant.save(update_fields=['cover_image', 'updated_at'])
    key = hashlib.sha256((restaurant.slug + ':' + image.url).encode()).hexdigest()
    RestaurantSource.objects.update_or_create(provider='photo_fill', external_id=key,
        defaults={'restaurant': restaurant, 'url': row['source_url'], 'attribution': row['attribution'],
                  'license': row.get('license', ''), 'fetched_at': timezone.now(), 'needs_review': False,
                  'data': {key: row[key] for key in ('slug', 'expected_name', 'image_url', 'source_url', 'attribution', 'evidence')}})
    return 'added'
