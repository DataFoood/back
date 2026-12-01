"""Foto de produto do cardápio público WhatsMenu, com identidade da unidade."""
import json
import re
from urllib.parse import urlparse

import httpx

from .tourism import identity, street_identity
from .websites import image_url, public_url


def whatsmenu_photo(restaurant, page):
    slug = urlparse(page).path.strip('/')
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}', slug):
        return None
    endpoint = f'https://api3.whatsmenu.com.br/api/v3/business/{slug}/profile'
    public_url(endpoint, {'api3.whatsmenu.com.br'})
    with httpx.Client(timeout=8, follow_redirects=False, trust_env=False,
                      headers={'User-Agent': 'DataFoodCatalog/1.0 (public menu photo)'}) as client:
        with client.stream('GET', endpoint) as response:
            response.raise_for_status()
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > 2 * 1024 * 1024:
                    raise ValueError('O cardápio ultrapassou o limite de 2 MiB.')
    payload = json.loads(body)
    profile = payload.get('data', payload) if isinstance(payload, dict) else None
    if not isinstance(profile, dict) or profile.get('slug') != slug or not isinstance(profile.get('name'), str):
        raise ValueError('Identidade do cardápio inválida.')
    address = profile.get('address')
    if not isinstance(address, dict) or not all(isinstance(address.get(key), str) and address[key].strip() for key in ('street', 'number', 'city')):
        raise ValueError('Cardápio sem endereço para confirmar a unidade.')
    matches = identity(profile['name']) == identity(restaurant.name) and any(
        street_identity(local.street) == street_identity(address['street'])
        and identity(local.number) == identity(address['number'])
        and identity(address['city']) in (identity(local.city), identity(local.city + local.state))
        for local in restaurant.addresses.all() if local.street and local.number and local.city
    )
    if not matches:
        raise ValueError('Nome/endereço do cardápio não confirmam a mesma unidade.')
    categories = profile.get('categories', [])
    if not isinstance(categories, list):
        raise ValueError('Categorias do cardápio inválidas.')
    for category in categories:
        if not isinstance(category, dict) or not isinstance(category.get('products'), list):
            continue
        for product in category['products']:
            if not isinstance(product, dict) or not product.get('status') or not isinstance(product.get('name'), str):
                continue
            value = product.get('image')
            image = image_url(value, page) if isinstance(value, str) and value else ''
            if not image or f'/production/{slug}/products/' not in urlparse(image).path:
                continue
            title = product['name'][:150]
            return {'slug': restaurant.slug, 'expected_name': restaurant.name, 'image_url': image,
                    'source_url': page, 'attribution': f'{profile["name"][:80]} — foto de produto: {title}',
                    'license': '', 'evidence': f'Cardápio {page}; mesmo nome, {address["street"]}, {address["number"]}, {address["city"]}. Produto: {title}.'}
    return None
