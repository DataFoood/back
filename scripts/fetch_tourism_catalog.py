"""Captura manual e limitada do diretório oficial de turismo de Marília.

Uma requisição por segundo, páginas públicas, sem avaliações ou preços inferidos.
Uso: python scripts/fetch_tourism_catalog.py --output catalog/marilia-tourism.json
"""
import argparse
import datetime
import json
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlparse
from urllib.request import Request, urlopen

ORIGIN = 'https://turismo.marilia.sp.gov.br'
CATEGORIES = {16: 'Churrascaria', 17: 'Restaurantes gourmet', 18: 'Hamburgueria', 19: 'Cafeterias',
              20: 'Restaurantes mexicanos', 21: 'Restaurantes orientais', 22: 'Gastronomia e entretenimento',
              23: 'Restaurantes rurais', 24: 'Pizzarias', 25: 'Pastelarias', 27: 'Gelateria e açaí'}


def detail_fields(detail, name):
    """Preserva o conteúdo publicado, inclusive unidades e contatos adicionais."""
    lines = detail.lines
    text = ' '.join(lines)
    links = list(dict.fromkeys(detail.links + re.findall(r'https?://[^\s<>]+|www\.[^\s<>]+', text)))
    links = [link.rstrip('.,;') for link in links if len(link) <= 200]
    links = [link if not link.startswith('www.') else 'https://' + link for link in links]
    phones = list(dict.fromkeys(re.sub(r'\D', '', value).lstrip('0') for value in re.findall(r'\(?0?14\)?[ .-]*9?\d{4}[ .-]\d{4}', text)))
    opening = []
    start = next((i + 1 for i, line in enumerate(lines) if 'rio de funcionamento' in line.lower()), None)
    if start is not None:
        for line in lines[start:]:
            if re.search(r'https?://|www\.|Opções de servi', line, re.I):
                break
            opening.append(line)
    service = []
    for i, line in enumerate(lines):
        if 'de servi' in line.lower():
            service.append(line)
            if line.rstrip().endswith(':') and i + 1 < len(lines):
                service.append(lines[i + 1])
    branches = []
    for i, line in enumerate(lines):
        header = re.match(r'^(UNIDADE\s*\d+)\s*[-–:]?\s*(.*)', line, re.I)
        if header:
            address = address_line([header.group(2), *lines[i + 1:i + 4]])
            if address:
                branches.append((header.group(1) + ': ' + address)[:400])
    description = next((line[:350] for line in lines if line != name and len(line) > 45
        and not re.search(r'^(?:Rua|R\.|Av\.|Avenida|Endere|UNIDADE|Hor.rio|Op..es)|https?://|www\.|\d{2}:\d{2}|\d{4}[ -]\d{4}', line, re.I)), '')
    website = next((link for link in links if link.startswith(('https://', 'http://'))
        and not re.search(r'(?:instagram|facebook|wa.me|whatsapp|google|maps|youtu)', link, re.I)), '')
    if not website:
        website = next((link for link in links if urlparse(link).hostname in ('www.instagram.com', 'instagram.com', 'www.facebook.com', 'facebook.com') and urlparse(link).path.strip('/')), '')
    menu = next((link for link in links if re.search(r'(?:wabiz\.delivery|instadelivery\.com\.br|cardapioweb\.com|anota\.ai|menudino\.com|pedidosite\.com\.br|neemo\.com\.br|deliveryoriental\.com\.br|byfood\.com\.br|fenepizzaria\.com\.br|/cardapio)', link)), '')
    whatsapp = next((link for link in links if re.search(r'https://(?:wa.me/|api.whatsapp.com/send)', link)), '')
    email = next(iter(re.findall(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}', text)), '')
    return {'address_raw': address_line(lines), 'phone': phones[0] if phones else '',
            'opening_hours': ' '.join(opening)[:1200], 'service_notes': ' '.join(service)[:500],
            'description': description, 'website': website, 'menu_url': menu, 'email': email,
            'whatsapp_url': whatsapp, 'phones': phones[:5], 'branch_addresses': branches[:5],
            'links': [link for link in links if link.startswith(('https://', 'http://'))][:12]}


def address_line(lines):
    for i, line in enumerate(lines):
        if re.match(r'^(?:R(?:ua)?[.: ]|Av(?:enida)?[.: ]|Rodovia[.: ]|Estrada[.: ]|Alameda[.: ]|Endere[çc]o)', line, re.I):
            if re.fullmatch(r'Endere[çc]o\s*:?\s*', line, re.I) and i + 1 < len(lines):
                return lines[i + 1][:400]
            return line[:400]
    return ''


def fetch(path, data=None):
    time.sleep(1)
    request = Request(urljoin(ORIGIN, path), data=urlencode(data).encode() if data else None,
                      headers={'User-Agent': 'DataFoodCatalog/1.0 (Marilia local pilot; public tourism directory)'})
    with urlopen(request, timeout=20) as response:
        return response.read(2 * 1024 * 1024).decode('utf-8', errors='replace')


class Listing(HTMLParser):
    def __init__(self):
        super().__init__()
        self.records, self.current = [], None
        self.title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'a' and re.fullmatch(r'/turismo/[^/]+/\d+', attrs.get('href', '')):
            self.current = {'source_url': urljoin(ORIGIN, attrs['href']), 'source_id': attrs['href'].rsplit('/', 1)[-1], 'name': '', 'image_url': ''}
        if self.current and tag == 'img':
            self.current['image_url'] = urljoin(ORIGIN, attrs.get('src', ''))
        if self.current and 'titulo_turismo' in attrs.get('class', ''):
            self.title = True

    def handle_data(self, data):
        if self.current and self.title:
            self.current['name'] += data.strip()

    def handle_endtag(self, tag):
        if tag == 'div':
            self.title = False
        if tag == 'a' and self.current:
            if self.current['name']:
                self.records.append(self.current)
            self.current = None


class Detail(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth, self.lines, self.links = 0, [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'div' and 'area_descricao_turismo' in attrs.get('class', ''):
            self.depth = 1
        elif self.depth and tag == 'div':
            self.depth += 1
        if self.depth and tag == 'a' and attrs.get('href'):
            self.links.append(attrs['href'])

    def handle_endtag(self, tag):
        if tag == 'div' and self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if self.depth and data.strip():
            self.lines.append(' '.join(data.split()))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--refresh-details', type=Path, help='Reconsulta somente os registros do snapshot informado.')
    parser.add_argument('--cache-dir', type=Path, help='Cache local das páginas, para retomar uma consulta manual.')
    args = parser.parse_args()
    records = {}
    if args.refresh_details:
        previous = json.loads(args.refresh_details.read_text())
        records = {str(row['source_id']): row for row in previous['records']}
    for category, label in (() if args.refresh_details else CATEGORIES.items()):
        listing = Listing()
        listing.feed(fetch(f'/turismo_carregar.php?id={category}', {'pagina': 1, 'quantidade_por_pagina': 100}))
        for record in listing.records:
            records.setdefault(record['source_id'], {**record, 'categories': []})['categories'].append(label)
        print(f'{label}: {len(listing.records)} registros', flush=True)
    for index, record in enumerate(records.values()):
        try:
            detail = Detail()
            cached = args.cache_dir / (record['source_id'] + '.html') if args.cache_dir else None
            if cached and cached.exists():
                body = cached.read_text()
            else:
                body = fetch(record['source_url'])
                if cached:
                    cached.parent.mkdir(parents=True, exist_ok=True)
                    cached.write_text(body)
            detail.feed(body)
            record.update(detail_fields(detail, record['name']))
            record.pop('detail_unavailable', None)
        except (OSError, ValueError):
            record['detail_unavailable'] = True
        if (index + 1) % 10 == 0:
            print(f'Detalhes: {index + 1}/{len(records)}', flush=True)
    payload = {'provider': 'marilia_tourism', 'source_url': ORIGIN + '/-onde-comer-e-beber/',
               'fetched_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
               'attribution': 'Diretório de Turismo da Prefeitura de Marília',
               'license': '', 'records': list(records.values())}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n')
    print(f'{len(records)} cadastros públicos salvos em {args.output}', flush=True)


if __name__ == '__main__':
    main()
