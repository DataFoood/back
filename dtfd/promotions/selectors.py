"""A mesma definição de oferta ativa para vitrine e descoberta."""
from django.db.models import Q
from django.utils import timezone

from .models import Promotion


def active_promotions():
    return Promotion.objects.filter(restaurant__deleted_at__isnull=True,
        status__in=[Promotion.Status.SENT, Promotion.Status.PARTIAL]).filter(
            Q(valid_until__isnull=True) | Q(valid_until__gte=timezone.localdate()))


def filter_promotions(restaurants, value):
    ids = active_promotions().values('restaurant_id')
    if value is True:
        return restaurants.filter(pk__in=ids)
    if value is False:
        return restaurants.exclude(pk__in=ids)
    return restaurants
