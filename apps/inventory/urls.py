from django.urls import path

from . import views

urlpatterns = [
    path("inventario/", views.equipment_list, name="equipment-list"),
    path("inventario/novo/", views.equipment_create, name="equipment-create"),
    path("inventario/exportar/", views.equipment_export, name="equipment-export"),
    path("inventario/<int:pk>/", views.equipment_detail, name="equipment-detail"),
    path("inventario/<int:pk>/editar/", views.equipment_edit, name="equipment-edit"),
]
