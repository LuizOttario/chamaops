from django.urls import path

from . import views

urlpatterns = [
    path("chamados/", views.my_tickets, name="my-tickets"),
    path("chamados/novo/", views.open_ticket, name="ticket-open"),
    path("chamados/<str:code>/", views.detail, name="ticket-detail"),
    path("chamados/<str:code>/comentarios/", views.comment, name="ticket-comment"),
    path("chamados/<str:code>/acoes/<str:action>/", views.perform, name="ticket-action"),
    path("anexos/<int:pk>/", views.attachment, name="ticket-attachment"),
    path("fila/", views.queue, name="queue"),
]
