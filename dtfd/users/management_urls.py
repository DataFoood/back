from django.urls import path

from .management_views import AdminUsersView, AdminRestaurantsView, AdminDeleteUserView, AdminDeleteRestaurantView

urlpatterns = [
    path('users/', AdminUsersView.as_view(), name='admin-users'),
    path('users/<int:pk>/', AdminDeleteUserView.as_view(), name='admin-delete-user'),
    path('restaurants/', AdminRestaurantsView.as_view(), name='admin-restaurants'),
    path('restaurants/<int:pk>/', AdminDeleteRestaurantView.as_view(), name='admin-delete-restaurant'),
]
