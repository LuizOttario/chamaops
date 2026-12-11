import pytest
from django.core.management import call_command

from apps.accounts.tests.factories import PASSWORD, UserFactory

pytestmark = pytest.mark.django_db

TOKEN = "/api/v1/auth/token/"
REFRESH = "/api/v1/auth/token/refresh/"
TICKETS = "/api/v1/tickets/"


def token(api, email, password=PASSWORD):
    return api.post(TOKEN, {"email": email, "password": password}, format="json")


def test_login_and_refresh(api):
    user = UserFactory()
    tokens = token(api, user.email).json()
    renewed = api.post(REFRESH, {"refresh": tokens["refresh"]}, format="json").json()
    for access in [tokens["access"], renewed["access"]]:
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        assert api.get(TICKETS).status_code == 200


def test_refresh_token_does_not_give_access(api):
    tokens = token(api, UserFactory().email).json()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['refresh']}")
    assert api.get(TICKETS).status_code == 401


def test_wrong_password_and_inactive_user(api):
    assert token(api, UserFactory().email, "errada").status_code == 401
    assert token(api, UserFactory(is_active=False).email).status_code == 401


@pytest.mark.parametrize("change", ["password", "active"])
def test_token_stops_working(api, change):
    user = UserFactory()
    access = token(api, user.email).json()["access"]
    if change == "password":
        user.set_password("outra-senha-456")
    else:
        user.is_active = False
    user.save()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    assert api.get(TICKETS).status_code == 401


def test_login_attempts_are_limited(api):
    answers = [token(api, "ninguem@example.com", "x").status_code for _ in range(6)]
    assert answers == [401] * 5 + [429]


def test_session_also_works_but_requires_csrf():
    from rest_framework.test import APIClient

    client = APIClient(enforce_csrf_checks=True)
    client.force_login(UserFactory())
    assert client.get(TICKETS).status_code == 200
    assert client.post(TICKETS, {}, format="json").status_code == 403


@pytest.mark.parametrize(
    "path",
    ["tickets/", "tickets/X/comments/", "equipment/", "movements/", "categories/", "units/"],
)
def test_everything_requires_login(api, path):
    assert api.get(f"/api/v1/{path}").status_code == 401


@pytest.mark.parametrize("path", ["schema", "docs", "redoc"])
def test_documentation_is_public(api, path):
    assert api.get(f"/api/{path}/").status_code == 200


def test_schema_has_no_warnings(tmp_path):
    call_command("spectacular", validate=True, fail_on_warn=True, file=str(tmp_path / "s.yml"))
