from datetime import timedelta
from unittest.mock import patch

from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from address.models import Address
from promotions.models import Promotion
from restaurants.models import Restaurant, Cuisine
from users.models import User
from .recommendations import interpret_turn, select_restaurants


@override_settings(CHAT_CATALOG_MODE=True, CHAT_GENERATION_ENABLED=False, CONVERSATION_MODEL='',
                   CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class PromotionSearchTest(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(email='offers@example.org', name='Ana', password='testing123')
        self.client.force_authenticate(self.user)
        self.places = []
        self.pizza = Cuisine.objects.get(name='Pizza & Massas')
        for i in range(6):
            restaurant = Restaurant.objects.create(name=f'Pizza {i}', slug=f'offers-{i}', has_delivery=True)
            restaurant.cuisines.add(self.pizza)
            Address.objects.create(content_type=ContentType.objects.get_for_model(Restaurant), object_id=restaurant.pk,
                                   street='Rua Teste', number=str(i), city='Marília', state='SP')
            self.places.append(restaurant)
        today = timezone.localdate()
        self.active = Promotion.objects.create(restaurant=self.places[0], title='Pizza em dobro', message='Duas pizzas.',
                                              coupon_code='DOBRO', status='sent', valid_until=today)
        Promotion.objects.create(restaurant=self.places[0], title='Outra oferta', message='Outra.', status='sent')
        Promotion.objects.create(restaurant=self.places[1], title='Oferta parcial', message='Oferta.', status='partial')
        Promotion.objects.create(restaurant=self.places[2], title='Vencida', message='Oferta.', status='sent', valid_until=today - timedelta(days=1))
        Promotion.objects.create(restaurant=self.places[3], title='Rascunho', message='Oferta.', status='draft')
        Promotion.objects.create(restaurant=self.places[4], title='Agendada', message='Oferta.', status='scheduled')
        Promotion.objects.create(restaurant=self.places[5], title='Removida', message='Oferta.', status='sent', deleted_at=timezone.now())

    def turn(self, query, pk=None):
        result = self.client.post('/api/chats/respond/', {'query': query, 'conversation_id': pk}, format='json')
        self.assertEqual(200, result.status_code, result.data)
        data = result.json()
        return data, data['messages'][-1]['content']

    def test_synonyms_only_select_current_published_offers_without_duplicates(self):
        for query in ('promoção', 'promoções', 'ofertas', 'desconto', 'restaurantes em promoção'):
            with self.subTest(query=query):
                _, content = self.turn(query)
                self.assertEqual({r.pk for r in self.places[:2]}, set(content['recommendation_ids']))
                self.assertEqual(2, content['count'])
                self.assertTrue(content['filters']['has_promotion'])
                self.assertNotIn('city', content['filters'])
                self.assertTrue(all(row['restaurant']['active_promotions'] for row in content['results']))

    def test_refinements_and_surprise_preserve_offer_filter_and_removal_only_relaxes_it(self):
        chat, _ = self.turn('Quero pizza em Marília com delivery')
        chat, content = self.turn('Com promoção', chat['id'])
        self.assertEqual(self.pizza.pk, content['filters']['cuisine'])
        self.assertEqual('Marília', content['filters']['city'])
        chat, content = self.turn('Me surpreenda', chat['id'])
        self.assertTrue(content['filters']['has_promotion'])
        _, content = self.turn('Não precisa ter promoção', chat['id'])
        self.assertNotIn('has_promotion', content['filters'])
        self.assertEqual('Marília', content['filters']['city'])
        self.assertEqual(6, content['count'])

    def test_explicit_without_offer_and_honest_empty_result(self):
        _, content = self.turn('Sem promoção')
        self.assertEqual({r.pk for r in self.places[2:]}, set(content['recommendation_ids']))
        Promotion.objects.all().update(valid_until=timezone.localdate() - timedelta(days=1))
        _, content = self.turn('Promoção')
        self.assertEqual(0, content['count'])
        self.assertIn('com promoção ativa', content['answer'])

    def test_saved_selection_rechecks_expiration_at_open_time(self):
        chat, _ = self.turn('Promoção')
        Promotion.objects.filter(restaurant=self.places[0]).update(valid_until=timezone.localdate() - timedelta(days=1))
        response = self.client.get(f'/api/chats/{chat["id"]}/recommendations/1/')
        self.assertEqual([self.places[1].pk], [r['id'] for r in response.json()['results']])

    def test_legacy_interpreter_and_selector_use_the_same_offer_rule(self):
        turn = interpret_turn('Promoção', {}, {})
        self.assertTrue(turn.ready)
        ids, _ = select_restaurants(turn.filters.model_dump(exclude_none=True), {})
        self.assertEqual({r.pk for r in self.places[:2]}, set(ids))
        turn = interpret_turn('Retire promoção', {'city': 'Marília', 'has_promotion': True}, {})
        self.assertIn('has_promotion', turn.remove_filters)

    @override_settings(CHAT_GENERATION_ENABLED=True)
    @patch('chats.dialogue.complete_chat', return_value=None)
    def test_model_receives_actual_offer_facts(self, generate):
        self.turn('Promoção')
        prompt = generate.call_args.args[0][0]['content']
        self.assertIn('promocao_ativa', prompt)
        self.assertIn('Oferta parcial', prompt)
