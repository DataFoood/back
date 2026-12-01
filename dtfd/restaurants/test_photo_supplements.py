from io import StringIO
import importlib.util
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from users.models import User
from .catalog import tourism
from .catalog.photos import apply_link, validate_links
from .catalog.osm import normalize, upsert
from .models import Restaurant, RestaurantImage, RestaurantSource


class ReviewedPhotoTest(TestCase):
    def setUp(self):
        self.restaurant = Restaurant.objects.create(name='Daruma Temak & Rolls', slug='daruma')
        self.source = RestaurantSource.objects.create(restaurant=self.restaurant, provider='osm', external_id='way/1324876417',
            url='https://www.openstreetmap.org/way/1324876417', attribution='OSM', license='ODbL-1.0', fetched_at=timezone.now())

    def test_command_preview_apply_and_repeat_preserve_identity(self):
        call_command('load_catalog_photos', dry_run=True, stdout=StringIO())
        self.assertFalse(RestaurantImage.objects.exists())
        call_command('load_catalog_photos', stdout=StringIO())
        call_command('load_catalog_photos', stdout=StringIO())
        self.restaurant.refresh_from_db()
        self.assertEqual(1, Restaurant.objects.count())
        self.assertEqual(1, RestaurantImage.objects.count())
        self.assertEqual('daruma', self.restaurant.slug)
        image = self.restaurant.images.get()
        self.assertIn('/558', image.source_url)
        self.assertEqual('', image.license)
        self.assertEqual(image.url, self.restaurant.cover_image)

    def test_existing_gallery_owner_and_removed_are_preserved(self):
        image = RestaurantImage.objects.create(restaurant=self.restaurant, url='https://example.org/gallery.jpg')
        call_command('load_catalog_photos', stdout=StringIO())
        self.assertEqual([image.pk], list(self.restaurant.images.values_list('pk', flat=True)))
        image.delete()
        self.restaurant.owner = User.objects.create_user(email='photo-owner@test.example', name='Dono')
        self.restaurant.save()
        call_command('load_catalog_photos', stdout=StringIO())
        self.assertFalse(self.restaurant.images.exists())
        self.restaurant.owner = None
        self.restaurant.deleted_at = timezone.now()
        self.restaurant.save()
        call_command('load_catalog_photos', stdout=StringIO())
        self.assertFalse(Restaurant.objects.exists())

    def test_review_does_not_apply_to_a_renamed_business(self):
        self.restaurant.name = 'Outra empresa no endereço'
        self.restaurant.save()
        call_command('load_catalog_photos', stdout=StringIO())
        self.assertFalse(RestaurantImage.objects.exists())

    def test_reviewed_official_menu_is_repeatable_and_preserves_price_provenance(self):
        restaurant = Restaurant.objects.create(name='Tori Sushi', slug='tori')
        RestaurantSource.objects.create(restaurant=restaurant, provider='osm', external_id='way/1085865974',
            url='https://www.openstreetmap.org/way/1085865974', attribution='OSM', license='ODbL-1.0', fetched_at=timezone.now())
        call_command('load_catalog_photos', stdout=StringIO())
        call_command('load_catalog_photos', stdout=StringIO())
        restaurant.refresh_from_db()
        self.assertEqual(3, restaurant.items.count())
        self.assertEqual(1, restaurant.images.count())
        self.assertEqual('marilia@toridelivery.com.br', restaurant.email)
        source = restaurant.sources.get(provider='reviewed_photo')
        self.assertEqual('https://toridelivery.com.br/torisushimarilia', source.data['menu_url'])
        self.assertEqual('', source.license)

    def test_review_rejects_unknown_source_or_missing_evidence(self):
        with self.assertRaises(ValueError):
            validate_links([{'osm_external_id': 'way/1', 'expected_name': 'X', 'evidence': ''}], {})

    def test_reviewed_details_fill_gaps_without_replacing_manual_photo_or_text(self):
        self.restaurant.description = 'Descrição revisada pelo administrador'
        self.restaurant.cover_image = 'https://example.org/manual.jpg'
        self.restaurant.save()
        link = {'osm_external_id': self.source.external_id, 'expected_name': self.restaurant.name,
                'tourism_source_id': '558', 'evidence': 'Mesmo endereço e estabelecimento.'}
        record = {'source_id': '558', 'source_url': 'https://turismo.marilia.sp.gov.br/turismo/daruma/558',
                  'name': 'Daruma', 'image_url': 'https://turismo.marilia.sp.gov.br/fotos/daruma.jpg',
                  'phone': '1433334444', 'website': 'https://example.org', 'opening_hours': 'Todos os dias das 18:00 às 23:00',
                  'description': 'Descrição da fonte'}
        validate_links([link], {'558': record})
        apply_link(link, record, timezone.now())
        self.restaurant.refresh_from_db()
        self.assertEqual('1433334444', self.restaurant.phone)
        self.assertEqual('https://example.org', self.restaurant.website)
        self.assertEqual('https://example.org/manual.jpg', self.restaurant.cover_image)
        self.assertEqual('Descrição revisada pelo administrador', self.restaurant.description)
        self.assertFalse(self.restaurant.images.exists())

    def test_management_filter_uses_gallery_as_well_as_explicit_cover(self):
        admin = User.objects.create_superuser(email='photo-admin@test.example', name='Admin', password='Testpass1234')
        with_cover = Restaurant.objects.create(name='Com capa', slug='with-cover', cover_image='https://example.org/cover.jpg')
        with_gallery = Restaurant.objects.create(name='Com galeria', slug='with-gallery')
        RestaurantImage.objects.create(restaurant=with_gallery, url='https://example.org/gallery.jpg')
        client = APIClient()
        client.force_authenticate(admin)
        data = client.get('/api/management/restaurants/?without_photo=true').json()
        self.assertEqual([self.restaurant.pk], [row['id'] for row in data['results']])
        self.assertEqual('', data['results'][0]['cover_image'])
        data = client.get('/api/management/restaurants/', {'q': 'Com galeria'}).json()
        self.assertEqual('https://example.org/gallery.jpg', data['results'][0]['cover_image'])
        self.assertTrue(Restaurant.objects.filter(pk=with_cover.pk).exists())

    def test_deleting_the_cover_photo_clears_it_and_keeps_other_photos(self):
        admin = User.objects.create_superuser(email='photo-admin@test.example', name='Admin', password='Testpass1234')
        self.restaurant.cover_image = 'https://example.org/old.jpg'
        self.restaurant.save()
        old = RestaurantImage.objects.create(restaurant=self.restaurant, url=self.restaurant.cover_image)
        other = RestaurantImage.objects.create(restaurant=self.restaurant, url='https://example.org/other.jpg')
        client = APIClient()
        client.force_authenticate(admin)
        self.assertEqual(204, client.delete(f'/api/restaurants/{self.restaurant.pk}/images/{old.pk}/').status_code)
        self.restaurant.refresh_from_db()
        self.assertEqual('', self.restaurant.cover_image)
        self.assertEqual(other.url, client.get(f'/api/restaurants/{self.restaurant.pk}/').json()['cover_image'])


class TourismDetailTest(TestCase):
    def test_published_description_replaces_old_generated_text_after_sources_match(self):
        restaurant = Restaurant.objects.create(name='Teste', slug='legacy-summary', origin='osm', phone='1433334444',
                                               description='Restaurante em Marília, no bairro Centro. Cozinha: Japonesa.')
        record = {'source_id': '123', 'source_url': 'https://turismo.marilia.sp.gov.br/turismo/teste/123',
                  'name': 'Teste', 'image_url': '', 'phone': '1433334444', 'description': 'Cardápio japonês publicado pelo estabelecimento.'}
        tourism.upsert(record, timezone.now())
        restaurant.refresh_from_db()
        self.assertEqual(record['description'], restaurant.description)

    def test_admin_revision_survives_future_osm_imports(self):
        record = normalize({'type': 'node', 'id': 923, 'lat': -22.21, 'lon': -49.95,
                            'tags': {'name': 'Nome OSM', 'amenity': 'restaurant', 'phone': '1433334444'}})
        upsert(record)
        restaurant = Restaurant.objects.get()
        admin = User.objects.create_superuser(email='revision-admin@test.example', name='Admin', password='Testpass1234')
        client = APIClient()
        client.force_authenticate(admin)
        response = client.patch(f'/api/restaurants/{restaurant.pk}/', {'name': 'Nome revisado', 'description': 'Texto revisado', 'phone': '14999999999'}, format='json')
        self.assertEqual(200, response.status_code, response.data)
        record['tags']['name'] = 'Outro nome recebido da fonte'
        upsert(record)
        upsert(record)
        restaurant.refresh_from_db()
        self.assertEqual('Nome revisado', restaurant.name)
        self.assertEqual('Texto revisado', restaurant.description)
        self.assertEqual('14999999999', restaurant.phone)
        self.assertEqual('Outro nome recebido da fonte', RestaurantSource.objects.get(provider='osm').data['tags']['name'])

    def test_rich_published_details_fill_missing_fields_and_respect_owner(self):
        record = {'source_id': '123', 'source_url': 'https://turismo.marilia.sp.gov.br/turismo/teste/123', 'name': 'Teste',
                  'image_url': '', 'address_raw': 'Av. Teste, 1.487 - Centro, Marília - SP', 'phone': '1433334444',
                  'description': 'Restaurante com cardápio publicado pelo estabelecimento.', 'website': 'https://example.org',
                  'menu_url': 'https://example.org/menu', 'email': 'contato@example.org', 'whatsapp_url': 'https://wa.me/5514999999999'}
        tourism.upsert(record, timezone.now())
        restaurant = Restaurant.objects.get()
        self.assertEqual('1487', restaurant.addresses.get().number)
        self.assertEqual(record['description'], restaurant.description)
        self.assertEqual(record['website'], restaurant.website)
        self.assertEqual(record['menu_url'], restaurant.menu_url)
        self.assertEqual(record['email'], restaurant.email)
        self.assertEqual('5514999999999', restaurant.whatsapp_number)
        restaurant.owner = User.objects.create_user(email='owner-details@test.example', name='Dono')
        restaurant.description = 'Edição do dono'
        restaurant.save()
        tourism.upsert({**record, 'description': 'Outra descrição'}, timezone.now())
        restaurant.refresh_from_db()
        self.assertEqual('Edição do dono', restaurant.description)

    def test_collector_retains_split_service_notes_full_hours_and_explicit_links(self):
        script = Path(__file__).resolve().parents[2] / 'scripts' / 'fetch_tourism_catalog.py'
        spec = importlib.util.spec_from_file_location('tourism_collector', script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        detail = module.Detail()
        detail.lines = ['Nome', 'Um restaurante que prepara pratos caseiros para toda a família.', 'Opções de serviço:',
                        'Refeição no local · Retirada na porta.', 'Rua Teste, 4 - Centro', '(14) 3333-4444',
                        'Horário de Funcionamento:', 'Segunda a quinta das 10:00 às 18:00', 'Sexta das 10:00 às 20:00',
                        'Sábado das 10:00 às 14:00', 'www.example.org']
        detail.links = ['http://example.org', 'https://loja.wabiz.delivery/']
        fields = module.detail_fields(detail, 'Nome')
        self.assertIn('Retirada', fields['service_notes'])
        self.assertIn('Sábado', fields['opening_hours'])
        self.assertEqual('https://loja.wabiz.delivery/', fields['menu_url'])
        self.assertEqual('1433334444', fields['phone'])
        self.assertEqual('', fields['whatsapp_url'])
