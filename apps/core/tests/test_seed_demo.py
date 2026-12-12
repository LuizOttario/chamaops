import pytest
from django.core import mail
from django.core.management import CommandError, call_command
from django.test import Client
from django.urls import reverse

from apps.accounts.models import User
from apps.core.management.commands import seed_demo
from apps.tickets.models import Rating, Status, Ticket

pytestmark = pytest.mark.django_db


@pytest.fixture
def seeded(monkeypatch):
    monkeypatch.setattr(seed_demo, "TICKETS_PER_UNIT", 12)
    call_command("seed_demo", "--password", "senha-de-teste", stdout=None)


def test_creates_a_company_with_history(seeded):
    assert Ticket.objects.count() == 36
    assert Ticket.objects.filter(status=Status.CLOSED).exists()
    assert Ticket.objects.exclude(status__in=[Status.CLOSED, Status.CANCELLED]).exists()
    assert Rating.objects.exists()
    assert set(User.objects.values_list("role", flat=True)) == set(User.Role)
    assert not mail.outbox  # nenhuma pesquisa de satisfação de verdade


def test_demo_logins_work(seeded):
    client = Client()
    assert client.login(email="supervisor.sp@example.com", password="senha-de-teste")
    assert client.get(reverse("dashboard")).status_code == 200


def test_refuses_a_database_with_tickets(seeded):
    with pytest.raises(CommandError, match="banco vazio"):
        call_command("seed_demo")
