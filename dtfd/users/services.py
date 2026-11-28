"""Encerramento de conta compartilhado pelo perfil e pela moderação."""
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.utils import timezone

from .models import User
from .serializers import revoke_refresh_tokens


@transaction.atomic
def remove_restaurants(queryset):
    from promotions.models import Promotion
    from restaurants.models import Restaurant

    ids = list(queryset.values_list('pk', flat=True))
    now = timezone.now()
    Promotion.objects.filter(restaurant_id__in=ids).update(deleted_at=now, updated_at=now)
    Restaurant.objects.filter(pk__in=ids).update(deleted_at=now, updated_at=now)
    return len(ids)


@transaction.atomic
def close_account(instance, *, remove_owned_restaurants=False):
    from address.models import Address
    from chats.models import ChatConversation
    from preferences.models import SearchHistory, UserCuisineAffinity, UserAmbientAffinity, UserPriceAffinity
    from promotions.models import MessagingPreference
    from restaurants.models import Restaurant, RestaurantReview, RestaurantFavorite, RestaurantView

    if remove_owned_restaurants:
        remove_restaurants(Restaurant.objects.filter(owner=instance))
    affected = list(RestaurantReview.all_objects.filter(author=instance).values_list('restaurant_id', flat=True).distinct())
    RestaurantReview.all_objects.filter(author=instance).delete()
    for model in (RestaurantFavorite, RestaurantView, UserCuisineAffinity, UserAmbientAffinity, UserPriceAffinity):
        model.all_objects.filter(user=instance).delete()
    SearchHistory.objects.filter(user=instance).delete()
    MessagingPreference.objects.filter(user=instance).delete()
    Address.all_objects.filter(content_type=ContentType.objects.get_for_model(User), object_id=instance.pk).delete()
    for restaurant in Restaurant.all_objects.filter(pk__in=affected):
        restaurant.recalc_rating()
    instance.deleted_at = timezone.now()
    instance.is_active = False
    instance.save(update_fields=['deleted_at', 'is_active'])
    revoke_refresh_tokens(instance)
    ChatConversation.objects.filter(user=instance).delete()
