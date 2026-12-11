import pytest
from django.urls import reverse
from pytest_django.asserts import assertContains, assertRedirects

from apps.accounts.models import User

from .factories import PASSWORD, UserFactory

pytestmark = pytest.mark.django_db


def login(client, email, password=PASSWORD):
    return client.post(reverse("login"), {"username": email, "password": password})


@pytest.mark.parametrize("email", ["ana@example.com", "ANA@Example.com"])
def test_login_by_email_ignores_case(client, email):
    UserFactory(email="ana@example.com")
    assertRedirects(login(client, email), reverse("home"), target_status_code=302)


def test_wrong_password_shows_error(client):
    UserFactory(email="ana@example.com")
    response = login(client, "ana@example.com", "errada")
    assertContains(response, 'role="alert"')
    assert "_auth_user_id" not in client.session


def test_empty_form_shows_error(client):
    assertContains(login(client, "", ""), "Informe o e-mail e a senha.")


def test_inactive_user_cannot_login(client):
    UserFactory(email="ana@example.com", is_active=False)
    login(client, "ana@example.com")
    assert "_auth_user_id" not in client.session


def test_logout_ends_session(client):
    client.force_login(UserFactory())
    assertRedirects(client.post(reverse("logout")), reverse("login"))
    assert "_auth_user_id" not in client.session


@pytest.mark.parametrize("name", ["home", "profile"])
def test_pages_require_login(client, name):
    url = reverse(name)
    assertRedirects(client.get(url), f"{reverse('login')}?next={url}")


def test_login_returns_to_requested_page(client):
    UserFactory(email="ana@example.com")
    url = reverse("profile")
    response = client.post(
        reverse("login"), {"username": "ana@example.com", "password": PASSWORD, "next": url}
    )
    assertRedirects(response, url)


def test_profile_shows_user_data(client):
    user = UserFactory(role=User.Role.TECHNICIAN)
    client.force_login(user)
    response = client.get(reverse("profile"))
    for text in [user.email, "Técnico", user.unit.name, user.sector.name]:
        assertContains(response, text)


@pytest.mark.parametrize(("is_staff", "expected"), [(True, True), (False, False)])
def test_admin_link_only_for_staff(client, is_staff, expected):
    client.force_login(UserFactory(is_staff=is_staff))
    html = client.get(reverse("profile")).content.decode()
    assert (reverse("admin:index") in html) is expected
