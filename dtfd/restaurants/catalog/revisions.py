"""Uma revisão administrativa tem precedência sobre futuras cargas externas."""
from restaurants.models import RestaurantSource
from django.db import transaction

MARKER = '_datafood_manual'


def manually_reviewed(restaurant):
    return RestaurantSource.objects.filter(restaurant=restaurant, **{'data__' + MARKER: True}).exists()


def source_data(restaurant, record):
    return {**record, **({MARKER: True} if manually_reviewed(restaurant) else {})}


@transaction.atomic
def mark_reviewed(restaurant):
    for source in RestaurantSource.objects.select_for_update().filter(restaurant=restaurant):
        data = source.data if isinstance(source.data, dict) else {'original': source.data}
        source.data = {**data, MARKER: True}
        source.save(update_fields=['data'])


def mark_admin_revision(user, restaurant):
    if user.is_staff and restaurant.owner_id is None:
        mark_reviewed(restaurant)
