import pytest
from django.db import IntegrityError, transaction

from apps.accounts.models import User

from .factories import UserFactory

pytestmark = pytest.mark.django_db


def test_new_user_is_requester_without_admin_access():
    user = UserFactory()
    assert user.role == User.Role.REQUESTER
    assert not user.is_staff
    assert not user.is_superuser


def test_superuser_gets_admin_role():
    user = User.objects.create_superuser("chefe@example.com", "senha-de-teste-123")
    assert user.role == User.Role.ADMIN
    assert user.is_staff
    assert user.is_superuser


def test_email_is_required():
    with pytest.raises(ValueError, match="obrigatório"):
        User.objects.create_user("")


def test_email_is_unique_ignoring_case():
    User.objects.create_user("ana@example.com")
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.bulk_create([User(email="ANA@example.com")])
    assert User.objects.count() == 1


@pytest.mark.parametrize(("name", "expected"), [("Ana", "Ana"), ("", "ana@example.com")])
def test_display_name_falls_back_to_email(name, expected):
    assert str(User(email="ana@example.com", first_name=name)) == expected
