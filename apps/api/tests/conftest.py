import pytest
from rest_framework.test import APIClient

from apps.accounts.tests.factories import UserFactory


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def login(api):
    """Entra com um usuário novo, ou com o informado."""

    def do(user=None, **kwargs):
        user = user or UserFactory(**kwargs)
        api.force_authenticate(user)
        return user

    return do
