from django.apps import apps
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from apps.accounts.views import ProfileView
from apps.core.views import health, home

urlpatterns = [
    path("", home, name="home"),
    path("entrar/", auth_views.LoginView.as_view(redirect_authenticated_user=True), name="login"),
    path("sair/", auth_views.LogoutView.as_view(), name="logout"),
    path("perfil/", ProfileView.as_view(), name="profile"),
    path("health/", health, name="health"),
    path("", include("apps.tickets.urls")),
    path("", include("apps.inventory.urls")),
    path("", include("apps.dashboard.urls")),
    path("api/", include("apps.api.urls")),
    path("admin/", admin.site.urls),
]

if apps.is_installed("debug_toolbar"):
    from debug_toolbar.toolbar import debug_toolbar_urls

    urlpatterns += debug_toolbar_urls()
