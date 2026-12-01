import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.utils import timezone
from django.db.models.functions import Greatest
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .models import User
from .serializers import UserDetailSerializer


class PremiumCouponSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=80, write_only=True)


DEMO_PREFIX = 'PRO-'
DEMO_SALT = 'datafood.premium.demo-checkout.v1'
DEMO_TTL = 24 * 60 * 60


class DemoCheckoutRequestSerializer(serializers.Serializer):
    method = serializers.ChoiceField(choices=['pix', 'card'])


class DemoCheckoutResponseSerializer(serializers.Serializer):
    code = serializers.CharField()
    expires_at = serializers.DateTimeField()
    simulated = serializers.BooleanField()


class DemoCheckoutStatusSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()


class PremiumDemoCheckoutView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'premium_coupon'

    @extend_schema(responses=DemoCheckoutStatusSerializer)
    def get(self, request):
        return Response({'enabled': settings.PREMIUM_DEMO_CHECKOUT_ENABLED})

    @extend_schema(request=DemoCheckoutRequestSerializer, responses=DemoCheckoutResponseSerializer)
    def post(self, request):
        if not settings.PREMIUM_DEMO_CHECKOUT_ENABLED:
            return Response({'detail': 'O pagamento de demonstração está indisponível.'}, status=503)
        serializer = DemoCheckoutRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if request.user.level >= 2:
            return Response({'detail': 'Seu plano PRO já está ativo.'}, status=409)
        code = DEMO_PREFIX + signing.TimestampSigner(salt=DEMO_SALT).sign(str(request.user.pk))
        response = Response({'code': code, 'expires_at': timezone.now() + timedelta(seconds=DEMO_TTL), 'simulated': True})
        response['Cache-Control'] = 'no-store'
        return response


class PremiumCouponView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "premium_coupon"

    @extend_schema(request=PremiumCouponSerializer, responses=UserDetailSerializer)
    def post(self, request):
        serializer = PremiumCouponSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        expected = settings.PREMIUM_TEST_COUPON_SHA256
        code = serializer.validated_data['code']
        valid_demo = False
        if settings.PREMIUM_DEMO_CHECKOUT_ENABLED and code.startswith(DEMO_PREFIX):
            try:
                owner = signing.TimestampSigner(salt=DEMO_SALT).unsign(code[len(DEMO_PREFIX):], max_age=DEMO_TTL)
                valid_demo = secrets.compare_digest(owner, str(request.user.pk))
            except signing.BadSignature:
                pass
        if not expected and not settings.PREMIUM_DEMO_CHECKOUT_ENABLED:
            return Response({"detail": "O resgate de cupom está indisponível."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        digest = hashlib.sha256(code.encode()).hexdigest()
        if not valid_demo and not (expected and secrets.compare_digest(digest, expected)):
            return Response({"code": "Cupom inválido."}, status=status.HTTP_400_BAD_REQUEST)
        # Sem cota de resgates; repetir não altera consentimento nem permissões.
        User.objects.filter(pk=request.user.pk).update(level=Greatest("level", 2))
        request.user.refresh_from_db()
        return Response(UserDetailSerializer(request.user).data)
