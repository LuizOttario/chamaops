import pytest
from django.urls import reverse
from pytest_django.asserts import assertContains, assertRedirects

from apps.accounts.models import User
from apps.organization.tests.factories import SectorFactory, UnitFactory

from .factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client(client):
    client.force_login(UserFactory(is_staff=True, is_superuser=True))
    return client


def new_user_data(email):
    return {
        "email": email,
        "usable_password": "true",
        "password1": "senha-forte-9876",
        "password2": "senha-forte-9876",
        "role": User.Role.TECHNICIAN,
        "unit": UnitFactory().pk,
        "sector": SectorFactory().pk,
    }


def test_admin_creates_user(admin_client):
    response = admin_client.post(
        reverse("admin:accounts_user_add"), new_user_data("novo@example.com")
    )
    user = User.objects.get(email="novo@example.com")
    assertRedirects(response, reverse("admin:accounts_user_change", args=[user.pk]))
    assert user.role == User.Role.TECHNICIAN
    assert user.check_password("senha-forte-9876")


def test_admin_rejects_email_differing_only_by_case(admin_client):
    UserFactory(email="ana@example.com")
    response = admin_client.post(
        reverse("admin:accounts_user_add"), new_user_data("ANA@example.com")
    )
    assertContains(response, "Já existe um usuário com este e-mail.")


def test_admin_lists_users(admin_client):
    assertContains(admin_client.get(reverse("admin:accounts_user_changelist")), "@example.com")
