from unittest.mock import patch

import pytest
from django.db import DatabaseError
from django.urls import reverse


@pytest.mark.django_db
def test_health_is_public_and_ok(client):
    response = client.get(reverse("health"))
    assert response.status_code == 200
    assert response.json() == {"database": "ok"}


def test_health_fails_when_database_is_down(client):
    with patch("apps.core.views.connection.cursor", side_effect=DatabaseError):
        response = client.get(reverse("health"))
    assert response.status_code == 503
    assert response.json() == {"database": "error"}
