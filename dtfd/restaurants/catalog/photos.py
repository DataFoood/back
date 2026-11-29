"""Fotos com associação revisada; nunca resolve homônimos automaticamente."""
import re

from django.db import transaction
from django.db.models import Exists, OuterRef

from restaurants.models import Restaurant, RestaurantImage, RestaurantSource
from .tourism import identity, validate_record, address_parts
from .revisions import manually_reviewed


def without_photos(queryset):
    gallery = RestaurantImage.objects.filter(restaurant_id=OuterRef('pk')).exclude(url='')
    return queryset.filter(cover_image='').annotate(_has_gallery=Exists(gallery)).filter(_has_gallery=False)


def validate_links(links, records):
    if not isinstance(links, list) or len(links) > 500:
        raise ValueError('Lista de fotos revisadas inválida.')
    seen = set()
    for link in links:
        if not isinstance(link, dict):
            raise ValueError('Associação de foto inválida.')
        external = link.get('osm_external_id')
        if not isinstance(external, str) or not re.fullmatch(r'(?:node|way|relation)/[1-9]\d{0,18}', external) or external in seen:
            raise ValueError('Identidade OSM duplicada ou inválida.')
        seen.add(external)
        for field, maximum in (('expected_name', 200), ('evidence', 1000)):
            if not isinstance(link.get(field), str) or not link[field].strip() or len(link[field]) > maximum:
                raise ValueError('Revisão sem nome ou evidência válida.')
        reference = link.get('tourism_source_id') or link.get('website_source_id')
        record = records.get(reference)
        if not record:
            raise ValueError('Foto sem registro turístico de origem.')
        if link.get('tourism_source_id'):
            validate_record(record)
        else:
            from .websites import image_url
            if record.get('source_url') != 'https://deliveryapp.neemo.com.br/contato/8830' or record.get('menu_url') != 'https://toridelivery.com.br/torisushimarilia':
                raise ValueError('Fonte de estabelecimento ainda não revisada.')
            if not image_url(record.get('image_url', ''), record['source_url']):
                raise ValueError('Imagem de estabelecimento inválida.')
        image = record.get('image_url', '')
        if not image or any(word in image.lower() for word in ('sem_imagem', 'sem-imagem', 'no_image')):
            raise ValueError('A revisão precisa de uma imagem real da fonte.')


@transaction.atomic
def apply_link(link, record, reviewed_at, *, dry_run=False):
    source = RestaurantSource.objects.filter(provider='osm', external_id=link['osm_external_id']).first()
    if source is None:
        return 'missing'
    restaurant = Restaurant.all_objects.select_for_update().get(pk=source.restaurant_id)
    if restaurant.deleted_at:
        return 'removed'
    if restaurant.owner_id is not None or restaurant.is_demo or manually_reviewed(restaurant):
        return 'protected'
    if identity(restaurant.name) != identity(link['expected_name']):
        return 'renamed'
    has_photo = bool(restaurant.cover_image or restaurant.images.exclude(url='').exists())
    if not dry_run:
        attribution = record.get('attribution') or 'Diretório de Turismo da Prefeitura de Marília'
        image = record['image_url']
        if not has_photo:
            RestaurantImage.objects.create(restaurant=restaurant, url=image,
                source_url=record['source_url'], attribution=attribution)
            restaurant.cover_image = image
        from .osm import safe_website
        for field in ('website', 'menu_url'):
            if not getattr(restaurant, field):
                setattr(restaurant, field, safe_website(record.get(field, '')))
        restaurant.phone = restaurant.phone or record.get('phone', '')
        if not restaurant.email and record.get('email'):
            from django.core.validators import validate_email
            validate_email(record['email'])
            restaurant.email = record['email']
        cnpj = record.get('cnpj')
        if cnpj and not restaurant.cnpj and not Restaurant.all_objects.exclude(pk=restaurant.pk).filter(cnpj=cnpj).exists():
            from restaurants.serializers import RestaurantWriteSerializer
            validator = RestaurantWriteSerializer(data={'cnpj': cnpj}, partial=True)
            validator.is_valid(raise_exception=True)
            restaurant.cnpj = cnpj
        if record.get('description') and (not restaurant.description or restaurant.description == link.get('expected_description')):
            restaurant.description = record['description']
        restaurant.save(update_fields=['cover_image', 'website', 'menu_url', 'phone', 'email', 'cnpj', 'description', 'updated_at'])
        if record.get('items') and not restaurant.items.exists():
            from restaurants.models import RestaurantItem
            for i, item in enumerate(record['items'][:6]):
                RestaurantItem.objects.create(restaurant=restaurant, position=i, **item)
        if record.get('address_raw'):
            address = restaurant.addresses.first()
            if address:
                parts = address_parts(record['address_raw'])
                for field, value in parts.items():
                    if not getattr(address, field):
                        setattr(address, field, value)
                address.save()
        RestaurantSource.objects.update_or_create(provider='reviewed_photo', external_id=link['osm_external_id'],
            defaults={'restaurant': restaurant, 'url': record['source_url'], 'attribution': attribution,
                      'license': '', 'fetched_at': reviewed_at, 'data': {**record, 'association_review': link}, 'needs_review': False})
    return 'existing' if has_photo else 'added'
