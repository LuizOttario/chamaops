from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)
from rest_framework.routers import SimpleRouter
from rest_framework_simplejwt.views import TokenRefreshView

from . import views

router = SimpleRouter()
router.register("tickets", views.TicketViewSet, basename="api-ticket")
router.register(
    r"tickets/(?P<ticket_code>[^/.]+)/comments", views.CommentViewSet, basename="api-comment"
)
router.register("equipment", views.EquipmentViewSet, basename="api-equipment")
router.register("movements", views.MovementViewSet, basename="api-movement")
router.register("categories", views.CategoryViewSet, basename="api-category")
router.register("units", views.UnitViewSet, basename="api-unit")

v1 = [
    path("auth/token/", views.LoginView.as_view(), name="api-token"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="api-token-refresh"),
    path("metrics/<slug:name>/", views.MetricView.as_view(), name="metrics"),
    *router.urls,
]

urlpatterns = [
    path("v1/", include(v1)),
    path("schema/", SpectacularAPIView.as_view(), name="api-schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="api-schema"), name="api-docs"),
    path("redoc/", SpectacularRedocView.as_view(url_name="api-schema"), name="api-redoc"),
]
