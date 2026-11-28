"""
URL configuration for dtfd project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.db import connection
from django.http import JsonResponse
from django.urls import path, include
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
)

from promotions.urls import restaurant_urlpatterns as promotion_restaurant_urls
from restaurants.views import SearchView
from insights.urls import restaurant_urlpatterns as insights_restaurant_urls

def health(request):
    """GET /api/health/ — liveness + banco (usado pelo healthcheck do compose)."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        return JsonResponse({"status": "error", "db": False}, status=503)
    return JsonResponse({"status": "ok", "db": True})


urlpatterns = [
    path("api/health/", health, name="health"),
    path("admin/", admin.site.urls),
    # OpenAPI schema + Swagger UI (handoff frontend)
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    path("api/search/", SearchView.as_view(), name="search"),
    path("api/users/", include("users.urls")),
    path("api/management/", include("users.management_urls")),
    path("api/restaurants/", include("restaurants.urls")),
    path("api/restaurants/", include(promotion_restaurant_urls)),
    path("api/promotions/", include("promotions.urls")),
    path("api/insights/", include("insights.urls")),
    path("api/restaurants/", include(insights_restaurant_urls)),
    path("api/chats/", include("chats.urls")),
    path("api/addresses/", include("address.urls")),
    path("api/preferences/", include("preferences.urls")),
    path("api/embeddings/", include("embeddings.urls")),
]
