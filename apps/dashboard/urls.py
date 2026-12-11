from django.urls import path

from . import views

urlpatterns = [
    path("painel/", views.dashboard, name="dashboard"),
    path("api/v1/metrics/<slug:name>/", views.metrics, name="metrics"),
]
