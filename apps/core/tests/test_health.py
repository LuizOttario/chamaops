from unittest.mock import patch

import pytest
from django.db import DatabaseError
from django.urls import reverse
from redis import RedisError


@pytest.mark.django_db
def test_health_is_public_and_ok(client):
    response = client.get(reverse("health"))
    assert response.status_code == 200
    assert response.json() == {"database": "ok", "redis": "ok"}


def test_health_fails_when_database_is_down(client):
    with patch("apps.core.views.connection.cursor", side_effect=DatabaseError):
        response = client.get(reverse("health"))
    assert response.status_code == 503
    assert response.json() == {"database": "error", "redis": "ok"}


@pytest.mark.django_db
def test_health_fails_when_redis_is_down(client):
    with patch("apps.core.views.cache.set", side_effect=RedisError):
        response = client.get(reverse("health"))
    assert response.status_code == 503
    assert response.json() == {"database": "ok", "redis": "error"}
