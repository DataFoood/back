import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from users.models import User
from address.models import Address
from django.contrib.contenttypes.models import ContentType
from .catalog.menu_photos import whatsmenu_photo
from .catalog.photo_fill import apply_photo, check_image, validate_rows, website_photo
from .models import Restaurant, RestaurantImage, RestaurantSource


def photo(slug='pizza-centro', **changes):
    return {'slug': slug, 'expected_name': 'Pizza Centro',
            'image_url': 'https://images.example.org/pizza.jpg',
            'source_url': 'https://pizza.example.org/unidade-centro',
            'attribution': 'Foto publicada pelo restaurante', 'license': '',
            'evidence': 'A página identifica a unidade da Rua Um, 25, Marília.', **changes}


class PhotoFillTest(TestCase):
    def setUp(self):
        self.restaurant = Restaurant.objects.create(name='Pizza Centro', slug='pizza-centro',
            website='https://pizza.example.org', description='Descrição preservada')

    def file_command(self, rows, **options):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'photos.json'
            path.write_text(json.dumps({'version': 1, 'photos': rows}))
            output = StringIO()
            call_command('fill_restaurant_photos', file=path, stdout=output, **options)
            return output.getvalue()

    def test_dry_run_does_not_write_images_sources_or_cover(self):
        self.assertEqual('would_add', apply_photo(photo(), dry_run=True))
        self.restaurant.refresh_from_db()
        self.assertEqual('', self.restaurant.cover_image)
        self.assertFalse(RestaurantImage.objects.exists())
        self.assertFalse(RestaurantSource.objects.exists())

    def test_fill_is_idempotent_and_keeps_credits_and_other_fields(self):
        self.assertEqual('added', apply_photo(photo()))
        self.assertEqual('existing', apply_photo(photo()))
        self.restaurant.refresh_from_db()
        self.assertEqual(photo()['image_url'], self.restaurant.cover_image)
        self.assertEqual('Descrição preservada', self.restaurant.description)
        image = self.restaurant.images.get()
        self.assertEqual(photo()['source_url'], image.source_url)
        self.assertEqual(photo()['attribution'], image.attribution)
        self.assertEqual('', image.license)
        self.assertEqual(photo()['evidence'], self.restaurant.sources.get().data['evidence'])

    def test_gallery_without_cover_is_preserved(self):
        RestaurantImage.objects.create(restaurant=self.restaurant, url='https://example.org/existing.jpg')
        self.assertEqual('existing', apply_photo(photo()))
        self.assertEqual(1, self.restaurant.images.count())

    def test_deleted_gallery_does_not_prevent_fill(self):
        RestaurantImage.objects.create(restaurant=self.restaurant, url='https://example.org/removed.jpg', deleted_at=timezone.now())
        self.assertEqual('added', apply_photo(photo()))

    def test_owner_and_admin_revisions_are_protected(self):
        self.restaurant.owner = User.objects.create_user(email='photo-owner@example.org', name='Dono', password='test-12345')
        self.restaurant.save()
        self.assertEqual('protected', apply_photo(photo()))
        self.restaurant.owner = None
        self.restaurant.save()
        RestaurantSource.objects.create(restaurant=self.restaurant, provider='osm', external_id='node/25',
            url='https://www.openstreetmap.org/node/25', fetched_at=timezone.now(), data={'_datafood_manual': True})
        self.assertEqual('protected', apply_photo(photo()))
        self.assertFalse(RestaurantImage.objects.exists())

    def test_removed_demo_missing_and_renamed_are_skipped(self):
        self.assertEqual('missing', apply_photo(photo(slug='not-found')))
        self.assertEqual('renamed', apply_photo(photo(expected_name='Outra filial')))
        self.restaurant.is_demo = True
        self.restaurant.save()
        self.assertEqual('protected', apply_photo(photo()))
        self.restaurant.deleted_at = timezone.now()
        self.restaurant.save()
        self.assertEqual('removed', apply_photo(photo()))

    def test_export_only_missing_and_round_trips_as_unfilled_rows(self):
        Restaurant.objects.create(name='Já tem capa', slug='with-cover', cover_image='https://example.org/cover.jpg')
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'photos.json'
            call_command('export_missing_photos', output=path, stdout=StringIO())
            rows = validate_rows(json.loads(path.read_text()))
            self.assertEqual(['pizza-centro'], [row['slug'] for row in rows])
            self.assertEqual('', rows[0]['image_url'])
            self.assertIn('website', rows[0])
            with patch('restaurants.catalog.photo_fill.httpx.Client') as client:
                call_command('fill_restaurant_photos', file=path, stdout=StringIO())
            client.assert_not_called()
            self.assertFalse(RestaurantImage.objects.exists())

    def test_export_stdout_and_import_stdin_work_without_container_copy(self):
        output = StringIO()
        call_command('export_missing_photos', output=Path('-'), stdout=output)
        payload = json.loads(output.getvalue())
        self.assertEqual('pizza-centro', payload['photos'][0]['slug'])
        with patch('sys.stdin', StringIO(output.getvalue())):
            call_command('fill_restaurant_photos', file=Path('-'), stdout=StringIO())
        self.assertFalse(RestaurantImage.objects.exists())

    @patch('restaurants.management.commands.fill_restaurant_photos.check_image')
    def test_file_command_checks_images_and_reports_dry_run(self, check):
        with TemporaryDirectory() as directory:
            report = Path(directory) / 'report.json'
            self.file_command([photo()], dry_run=True, report=report)
            self.assertEqual({'would_add': 1}, json.loads(report.read_text())['counts'])
        check.assert_called_once_with(photo()['image_url'])
        self.assertFalse(RestaurantImage.objects.exists())

    @patch('restaurants.management.commands.fill_restaurant_photos.check_image')
    def test_image_failure_keeps_database_unchanged(self, check):
        check.side_effect = ValueError('Página HTML no lugar da imagem')
        output = self.file_command([photo()])
        self.assertIn('failed', output)
        self.assertFalse(RestaurantImage.objects.exists())
        self.restaurant.refresh_from_db()
        self.assertEqual('', self.restaurant.cover_image)

    @patch('restaurants.management.commands.fill_restaurant_photos.check_image')
    def test_malformed_file_is_rejected_before_any_write(self, check):
        with self.assertRaises(CommandError):
            self.file_command([photo(), photo(slug='other', image_url='http://localhost/private')])
        check.assert_not_called()
        self.assertFalse(RestaurantImage.objects.exists())

    @patch('restaurants.management.commands.fill_restaurant_photos.check_image')
    def test_change_during_network_check_does_not_overwrite_new_photo(self, check):
        check.side_effect = lambda url: Restaurant.objects.filter(pk=self.restaurant.pk).update(cover_image='https://example.org/new.jpg')
        self.assertIn('existing', self.file_command([photo()]))
        self.restaurant.refresh_from_db()
        self.assertEqual('https://example.org/new.jpg', self.restaurant.cover_image)
        self.assertFalse(RestaurantImage.objects.exists())

    @patch('restaurants.management.commands.fill_restaurant_photos.check_image')
    def test_stale_file_does_not_fetch_protected_or_existing_images(self, check):
        self.restaurant.cover_image = 'https://example.org/existing.jpg'
        self.restaurant.save()
        self.assertIn('existing', self.file_command([photo()]))
        check.assert_not_called()

    @patch('restaurants.management.commands.fill_restaurant_photos.sleep')
    @patch('restaurants.management.commands.fill_restaurant_photos.check_image')
    @patch('restaurants.catalog.photo_fill.fetch_metadata')
    def test_website_mode_uses_current_link_and_does_not_replace_description(self, fetch, check, pause):
        fetch.return_value = ('https://pizza.example.org', {'og:image': photo()['image_url'], 'description': 'Outro texto'})
        call_command('fill_restaurant_photos', from_websites=True, stdout=StringIO())
        self.restaurant.refresh_from_db()
        self.assertEqual(photo()['image_url'], self.restaurant.cover_image)
        self.assertEqual('Descrição preservada', self.restaurant.description)
        self.assertEqual({'pizza.example.org', 'www.pizza.example.org'}, fetch.call_args.args[1])

    def menu_profile(self, **changes):
        return {'slug': 'pizza-centro', 'name': 'Pizza Centro',
                'address': {'street': 'Rua Um', 'number': '25', 'city': 'Marília-SP'},
                'categories': [{'products': [{'status': 1, 'name': 'Pizza do cardápio',
                    'image': 'https://whatsmenu.s3.amazonaws.com/production/pizza-centro/products/123/pizza'}]}], **changes}

    def read_menu(self, profile):
        client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=profile)))
        with patch('restaurants.catalog.menu_photos.httpx.Client', return_value=client), \
             patch('restaurants.catalog.menu_photos.public_url'):
            return whatsmenu_photo(self.restaurant, 'https://whatsmenu.com.br/pizza-centro')

    def test_dynamic_menu_requires_matching_name_street_number_and_city(self):
        Address.objects.create(content_type=ContentType.objects.get_for_model(Restaurant), object_id=self.restaurant.pk,
                               street='Rua Um', number='25', city='Marília', state='SP')
        candidate = self.read_menu(self.menu_profile())
        self.assertIn('foto de produto', candidate['attribution'])
        self.assertIn('Rua Um, 25', candidate['evidence'])
        for changes in ({'name': 'Outra pizzaria'}, {'slug': 'outra-filial'},
                        {'address': {'street': 'Rua Um', 'number': '99', 'city': 'Marília-SP'}},
                        {'address': {'street': 'Rua Dois', 'number': '25', 'city': 'Marília-SP'}},
                        {'address': {'street': 'Rua Um', 'number': '25', 'city': 'Outra Cidade-SP'}}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.read_menu(self.menu_profile(**changes))

    def test_dynamic_menu_without_known_address_or_with_generic_image_is_not_used(self):
        with self.assertRaises(ValueError):
            self.read_menu(self.menu_profile())
        Address.objects.create(content_type=ContentType.objects.get_for_model(Restaurant), object_id=self.restaurant.pk,
                               street='Rua Um', number='25', city='Marília', state='SP')
        profile = self.menu_profile()
        profile['categories'][0]['products'][0]['image'] = 'https://example.org/platform-logo.png'
        self.assertIsNone(self.read_menu(profile))


class PhotoFillValidationTest(SimpleTestCase):
    def test_duplicate_slug_and_missing_identity_or_evidence_are_rejected(self):
        for rows in ([photo(), photo()], [photo(expected_name='')], [photo(evidence='')], [photo(attribution='')]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                validate_rows({'version': 1, 'photos': rows})

    def test_private_insecure_and_oversized_urls_are_rejected(self):
        for url in ('http://example.org/a.jpg', 'https://127.0.0.1/a.jpg', 'https://localhost/a.jpg',
                    'https://example.org:8000/a.jpg', 'https://user:pass@example.org/a.jpg', 'https://example.org/' + 'a' * 200):
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_rows({'version': 1, 'photos': [photo(image_url=url)]})

    @patch('restaurants.catalog.photo_fill.fetch_metadata')
    def test_social_links_and_unapproved_hosts_are_not_requested(self, fetch):
        restaurant = Restaurant(website='https://www.instagram.com/pizza', menu_url='https://menu.example.org/pizza')
        self.assertIsNone(website_photo(restaurant, ['other.example.org']))
        fetch.assert_not_called()

    @patch('restaurants.catalog.photo_fill.fetch_metadata')
    def test_logo_is_skipped_and_menu_is_tried_after_website_failure(self, fetch):
        restaurant = Restaurant(name='Pizza Centro', slug='pizza-centro', website='https://pizza.example.org', menu_url='https://menu.example.org/pizza')
        fetch.side_effect = [('https://pizza.example.org', {'og:image': '/logo.png'}),
                             ('https://menu.example.org/pizza', {'og:image': photo()['image_url']})]
        self.assertEqual(photo()['image_url'], website_photo(restaurant)['image_url'])
        fetch.side_effect = [httpx.ConnectError('offline'), ('https://menu.example.org/pizza', {'og:image': photo()['image_url']})]
        self.assertEqual(photo()['image_url'], website_photo(restaurant)['image_url'])

    def check_with_transport(self, handler):
        client = httpx.Client(transport=httpx.MockTransport(handler))
        with patch('restaurants.catalog.photo_fill.httpx.Client', return_value=client), \
             patch('restaurants.catalog.websites.socket.getaddrinfo', return_value=[(2, 1, 6, '', ('93.184.216.34', 443))]):
            check_image(photo()['image_url'])

    def test_real_image_signature_is_accepted(self):
        self.check_with_transport(lambda request: httpx.Response(200, headers={'Content-Type': 'image/jpeg'}, content=b'\xff\xd8\xff' + b'x' * 600))

    def test_html_and_404_are_rejected_even_with_misleading_content_type(self):
        for status, mime in ((200, 'text/html'), (200, 'image/jpeg'), (404, 'image/jpeg')):
            with self.subTest(status=status, mime=mime), self.assertRaises((ValueError, httpx.HTTPError)):
                self.check_with_transport(lambda request: httpx.Response(status, headers={'Content-Type': mime}, content=b'<html>not an image</html>'))

    def test_image_redirect_to_internal_network_is_rejected(self):
        client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(302, headers={'location': 'https://127.0.0.1/private'})))
        with patch('restaurants.catalog.photo_fill.httpx.Client', return_value=client), \
             patch('restaurants.catalog.websites.socket.getaddrinfo', side_effect=[[(2, 1, 6, '', ('93.184.216.34', 443))], [(2, 1, 6, '', ('127.0.0.1', 443))]]), \
             self.assertRaises(ValueError):
            check_image(photo()['image_url'])
