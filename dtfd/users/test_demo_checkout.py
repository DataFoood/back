import time
from unittest.mock import patch

from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from .models import User
from .premium import DEMO_TTL


@override_settings(PREMIUM_DEMO_CHECKOUT_ENABLED=True, PREMIUM_TEST_COUPON_SHA256='',
                   CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class DemoCheckoutTest(APITestCase):
    url = '/api/users/premium/demo-checkout/'
    redeem_url = '/api/users/premium/redeem/'

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(email='checkout@example.org', name='Ana', password='testing123')
        self.other = User.objects.create_user(email='checkout-other@example.org', name='Outra', password='testing123')
        self.client.force_authenticate(self.user)

    def issue(self, method='pix'):
        response = self.client.post(self.url, {'method': method}, format='json')
        self.assertEqual(200, response.status_code, response.data)
        self.assertTrue(response.data['simulated'])
        self.assertLessEqual(len(response.data['code']), 80)
        self.assertEqual('no-store', response['Cache-Control'])
        return response.data['code']

    def test_authentication_and_explicit_demo_flag_are_required(self):
        self.client.force_authenticate(None)
        self.assertEqual(401, self.client.get(self.url).status_code)
        self.assertEqual(401, self.client.post(self.url, {'method': 'pix'}).status_code)
        self.client.force_authenticate(self.user)
        with override_settings(PREMIUM_DEMO_CHECKOUT_ENABLED=False):
            self.assertEqual({'enabled': False}, self.client.get(self.url).data)
            self.assertEqual(503, self.client.post(self.url, {'method': 'pix'}).status_code)

    def test_issue_does_not_grant_plan_and_redeem_changes_only_own_level(self):
        code = self.issue()
        self.user.refresh_from_db()
        self.assertEqual(1, self.user.level)
        response = self.client.post(self.redeem_url, {'code': code, 'user_id': self.other.pk, 'level': 99})
        self.assertEqual(200, response.status_code, response.data)
        self.user.refresh_from_db(); self.other.refresh_from_db()
        self.assertEqual(2, self.user.level)
        self.assertEqual(1, self.other.level)
        self.assertFalse(self.user.allow_info)
        self.assertFalse(self.user.is_staff)
        self.assertFalse(self.user.is_superuser)
        self.assertEqual('customer', self.user.role)
        self.assertEqual(200, self.client.post(self.redeem_url, {'code': code}).status_code)

    def test_other_accounts_tampered_expired_and_disabled_coupons_are_rejected(self):
        code = self.issue('card')
        self.client.force_authenticate(self.other)
        self.assertEqual(400, self.client.post(self.redeem_url, {'code': code}).status_code)
        self.client.force_authenticate(self.user)
        self.assertEqual(400, self.client.post(self.redeem_url, {'code': code[:-1] + ('a' if code[-1] != 'a' else 'b')}).status_code)
        with patch('django.core.signing.time.time', return_value=time.time() + DEMO_TTL + 2):
            self.assertEqual(400, self.client.post(self.redeem_url, {'code': code}).status_code)
        with override_settings(PREMIUM_DEMO_CHECKOUT_ENABLED=False):
            self.assertEqual(503, self.client.post(self.redeem_url, {'code': code}).status_code)
        self.user.refresh_from_db()
        self.assertEqual(1, self.user.level)

    def test_payment_methods_and_duplicate_issuance_for_active_pro(self):
        for body in ({}, {'method': 'bank-transfer'}, {'method': {'pix': True}}):
            self.assertEqual(400, self.client.post(self.url, body, format='json').status_code)
        self.issue('card')
        self.user.level = 3
        self.user.save(update_fields=['level'])
        self.assertEqual(409, self.client.post(self.url, {'method': 'pix'}).status_code)

    def test_issuance_is_throttled(self):
        for _ in range(10):
            self.issue()
        self.assertEqual(429, self.client.post(self.url, {'method': 'pix'}).status_code)
