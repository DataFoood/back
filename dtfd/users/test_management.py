from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from chats.models import ChatConversation
from promotions.models import Promotion
from restaurants.models import Restaurant, RestaurantReview
from .models import User


class ManagementTest(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email='admin@test.example', password='Testpass1234', name='Admin')
        cls.staff = User.objects.create_user(email='staff@test.example', name='Equipe', is_staff=True)
        cls.owner = User.objects.create_user(email='owner@test.example', name='Dona Ana', role='owner')
        cls.customer = User.objects.create_user(email='customer@test.example', name='Cliente')
        cls.fake_admin = User.objects.create_user(email='fake@test.example', name='Falso admin', role='admin')
        cls.place = Restaurant.objects.create(name='Casa da Ana', slug='casa-da-ana', owner=cls.owner)
        cls.other_place = Restaurant.objects.create(name='Outro lugar', slug='outro', owner=cls.customer)
        cls.promotion = Promotion.objects.create(restaurant=cls.place, created_by=cls.owner, title='Promoção', message='Teste', status='scheduled', scheduled_for=timezone.now())

    def setUp(self):
        cache.clear()
        self.client.force_authenticate(self.admin)

    def test_every_management_endpoint_requires_real_staff(self):
        for actor, code in ((None, 401), (self.customer, 403), (self.owner, 403), (self.fake_admin, 403)):
            self.client.force_authenticate(actor)
            for path, method in (('/api/management/users/', 'get'), ('/api/management/restaurants/', 'get'),
                                 (f'/api/management/users/{self.owner.pk}/', 'delete'),
                                 (f'/api/management/restaurants/{self.place.pk}/', 'delete')):
                with self.subTest(actor=actor, path=path):
                    self.assertEqual(code, getattr(self.client, method)(path).status_code)

    def test_users_search_counts_and_private_field_minimization(self):
        removed = Restaurant.objects.create(name='Removido', slug='removido', owner=self.owner, deleted_at=timezone.now())
        data = self.client.get('/api/management/users/', {'q': 'owner@', 'page_size': 1}).json()
        self.assertEqual(1, data['count'])
        row = data['results'][0]
        self.assertEqual(1, row['restaurants_count'])
        self.assertEqual(self.owner.pk, row['id'])
        self.assertTrue(row['can_delete'])
        for field in ('cpf', 'password', 'phone', 'refresh', 'birthday'):
            self.assertNotIn(field, row)
        self.assertTrue(Restaurant.all_objects.filter(pk=removed.pk).exists())

    def test_owner_filter_search_and_invalid_parameters(self):
        response = self.client.get('/api/management/restaurants/', {'owner': self.owner.pk, 'q': 'Ana'})
        self.assertEqual([self.place.pk], [row['id'] for row in response.json()['results']])
        self.assertEqual(self.owner.email, response.json()['results'][0]['owner']['email'])
        self.assertEqual(400, self.client.get('/api/management/restaurants/?owner=wrong').status_code)
        self.assertEqual(400, self.client.get('/api/management/users/', {'q': 'x' * 121}).status_code)

    def test_pagination_and_self_protection(self):
        response = self.client.get('/api/management/users/', {'page_size': 1})
        self.assertIsNotNone(response.json()['next'])
        data = self.client.get('/api/management/users/', {'q': self.admin.email}).json()
        self.assertFalse(data['results'][0]['can_delete'])
        self.assertEqual(403, self.client.delete(f'/api/management/users/{self.admin.pk}/').status_code)

    def test_staff_cannot_remove_other_staff_but_superuser_can(self):
        self.client.force_authenticate(self.staff)
        self.assertEqual(403, self.client.delete(f'/api/management/users/{self.admin.pk}/').status_code)
        self.client.force_authenticate(self.admin)
        self.assertEqual(204, self.client.delete(f'/api/management/users/{self.staff.pk}/').status_code)

    def test_remove_restaurant_hides_it_and_cancels_campaigns(self):
        self.assertEqual(204, self.client.delete(f'/api/management/restaurants/{self.place.pk}/').status_code)
        self.assertFalse(Restaurant.objects.filter(pk=self.place.pk).exists())
        self.assertFalse(Promotion.objects.filter(pk=self.promotion.pk).exists())
        self.assertIsNotNone(Restaurant.all_objects.get(pk=self.place.pk).deleted_at)
        self.assertEqual(404, self.client.get(f'/api/restaurants/{self.place.pk}/').status_code)
        self.assertTrue(User.objects.filter(pk=self.owner.pk).exists())
        self.assertTrue(Restaurant.objects.filter(pk=self.other_place.pk).exists())

    def test_remove_user_cleans_account_and_owned_catalog(self):
        review = RestaurantReview.objects.create(restaurant=self.other_place, author=self.owner, rating=2, description='Comentário')
        self.other_place.recalc_rating()
        ChatConversation.objects.create(user=self.owner, title='Privada', messages=[])
        access = str(RefreshToken.for_user(self.owner).access_token)
        self.assertEqual(204, self.client.delete(f'/api/management/users/{self.owner.pk}/').status_code)
        self.assertFalse(User.objects.filter(pk=self.owner.pk).exists())
        self.assertFalse(User.all_objects.get(pk=self.owner.pk).is_active)
        self.assertFalse(Restaurant.objects.filter(pk=self.place.pk).exists())
        self.assertFalse(Promotion.objects.filter(pk=self.promotion.pk).exists())
        self.assertFalse(RestaurantReview.all_objects.filter(pk=review.pk).exists())
        self.assertFalse(ChatConversation.objects.filter(user_id=self.owner.pk).exists())
        self.other_place.refresh_from_db()
        self.assertEqual(0, self.other_place.total_reviews)
        self.assertTrue(User.objects.filter(pk=self.customer.pk).exists())
        self.client.force_authenticate(None)
        self.assertEqual(401, self.client.get('/api/users/me/', HTTP_AUTHORIZATION=f'Bearer {access}').status_code)

    def test_staff_capability_is_exposed_but_cannot_be_self_assigned(self):
        self.assertTrue(self.client.get('/api/users/me/').json()['is_staff'])
        self.client.force_authenticate(self.customer)
        self.client.patch('/api/users/me/', {'is_staff': True}, format='json')
        self.customer.refresh_from_db()
        self.assertFalse(self.customer.is_staff)

    def test_unknown_or_removed_target_is_404(self):
        self.assertEqual(404, self.client.delete('/api/management/users/999999/').status_code)
        self.client.delete(f'/api/management/restaurants/{self.place.pk}/')
        self.assertEqual(404, self.client.delete(f'/api/management/restaurants/{self.place.pk}/').status_code)
