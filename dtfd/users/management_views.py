import logging

from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from restaurants.models import Restaurant
from .models import User
from .services import close_account, remove_restaurants

logger = logging.getLogger(__name__)


def can_remove_user(actor, target):
    return actor.pk != target.pk and (not (target.is_staff or target.is_superuser) or actor.is_superuser)


class AdminUserSerializer(serializers.ModelSerializer):
    restaurants_count = serializers.IntegerField(read_only=True)
    can_delete = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'name', 'email', 'role', 'level', 'is_staff', 'is_active', 'created_at', 'restaurants_count', 'can_delete']
        read_only_fields = fields

    def get_can_delete(self, obj) -> bool:
        return can_remove_user(self.context['request'].user, obj)


class OwnerSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'name', 'email']
        read_only_fields = fields


class AdminRestaurantSerializer(serializers.ModelSerializer):
    owner = OwnerSerializer(read_only=True, allow_null=True)
    cover_image = serializers.SerializerMethodField()

    def get_cover_image(self, obj) -> str:
        return obj.cover_image or next((image.url for image in obj.images.all() if image.url), '')

    class Meta:
        model = Restaurant
        fields = ['id', 'name', 'slug', 'owner', 'is_demo', 'created_at', 'cover_image']
        read_only_fields = fields


class UserFilters(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True, max_length=120)
    role = serializers.ChoiceField(choices=User.Role.choices, required=False)


class RestaurantFilters(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True, max_length=120)
    owner = serializers.IntegerField(min_value=1, required=False)
    without_photo = serializers.BooleanField(required=False)


class AdminUsersView(ListAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = AdminUserSerializer

    @extend_schema(parameters=[UserFilters])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        filters = UserFilters(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        values = filters.validated_data
        qs = User.objects.annotate(restaurants_count=Count('restaurants', filter=Q(restaurants__deleted_at__isnull=True)))
        if values.get('q'):
            qs = qs.filter(Q(name__icontains=values['q']) | Q(email__icontains=values['q']))
        if values.get('role') == 'admin':
            qs = qs.filter(is_staff=True)
        elif values.get('role'):
            qs = qs.filter(role=values['role'], is_staff=False)
        return qs.order_by('-created_at', '-pk')


class AdminRestaurantsView(ListAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = AdminRestaurantSerializer

    @extend_schema(parameters=[RestaurantFilters])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        filters = RestaurantFilters(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        values = filters.validated_data
        qs = Restaurant.objects.select_related('owner').prefetch_related('images')
        if values.get('q'):
            qs = qs.filter(Q(name__icontains=values['q']) | Q(owner__name__icontains=values['q']) | Q(owner__email__icontains=values['q']))
        if values.get('owner'):
            qs = qs.filter(owner_id=values['owner'])
        if values.get('without_photo'):
            from restaurants.catalog.photos import without_photos
            qs = without_photos(qs)
        return qs.order_by('-created_at', '-pk')


class AdminDeleteUserView(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(request=None, responses={204: None})
    @transaction.atomic
    def delete(self, request, pk):
        target = get_object_or_404(User.objects.select_for_update(), pk=pk)
        if not can_remove_user(request.user, target):
            raise PermissionDenied('Você não pode excluir a própria conta ou este administrador por esta página.')
        close_account(target, remove_owned_restaurants=True)
        logger.info('Conta removida pela administração actor=%s target=%s', request.user.pk, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AdminDeleteRestaurantView(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(request=None, responses={204: None})
    @transaction.atomic
    def delete(self, request, pk):
        target = get_object_or_404(Restaurant.objects.select_for_update(), pk=pk)
        remove_restaurants(Restaurant.objects.filter(pk=target.pk))
        logger.info('Restaurante removido pela administração actor=%s target=%s', request.user.pk, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)
