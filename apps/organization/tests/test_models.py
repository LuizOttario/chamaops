import pytest
from django.db.models import ProtectedError

from apps.accounts.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def test_unit_with_users_cannot_be_deleted():
    user = UserFactory()
    with pytest.raises(ProtectedError):
        user.unit.delete()


def test_names_are_readable():
    user = UserFactory(unit__name="Matriz BH", sector__name="Financeiro")
    assert str(user.unit) == "Matriz BH"
    assert str(user.sector) == "Financeiro"
