import pytest
from django.urls import reverse
from freezegun import freeze_time
from pytest_django.asserts import assertContains, assertNotContains

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.dashboard.metrics import METRICS
from apps.organization.tests.factories import UnitFactory
from apps.tickets.tests.factories import TicketFactory

pytestmark = pytest.mark.django_db
PAGE = "/painel/"


def url(name="summary"):
    return reverse("metrics", args=[name])


@pytest.fixture
def login(client):
    def do(role, **kwargs):
        user = UserFactory(role=role, **kwargs)
        client.force_login(user)
        return user

    return do


@pytest.mark.parametrize(
    ("role", "status"),
    [
        (User.Role.REQUESTER, 403),
        (User.Role.TECHNICIAN, 403),
        (User.Role.SUPERVISOR, 200),
        (User.Role.ADMIN, 200),
    ],
)
def test_access(client, login, role, status):
    login(role)
    assert client.get(PAGE).status_code == status
    assert client.get(url()).status_code == status
    menu = client.get(reverse("my-tickets"))
    (assertContains if status == 200 else assertNotContains)(menu, f'href="{PAGE}"')


def test_anonymous_goes_to_login(client):
    assert "/entrar/" in client.get(PAGE)["Location"]
    assert client.get(url()).status_code == 401


@pytest.mark.parametrize("name", METRICS)
def test_every_metric_answers_json(client, login, name):
    login(User.Role.ADMIN)
    assert isinstance(client.get(url(name)).json(), dict)


def test_unknown_metric(client, login):
    login(User.Role.ADMIN)
    assert client.get(url("nada")).status_code == 404


def test_page_is_read_only(client, login):
    login(User.Role.ADMIN)
    assert client.post(PAGE).status_code == 405


@freeze_time("2026-02-10 15:00")
def test_default_period_crosses_the_year(client, login):
    login(User.Role.ADMIN)
    data = client.get(PAGE).context["form"].cleaned_data
    assert (str(data["start"]), str(data["end"])) == ("2025-09-01", "2026-02-10")


def test_charts_receive_the_filter(client, login):
    login(User.Role.ADMIN)
    response = client.get(f"{PAGE}?start=2026-01-01&end=2026-01-31")
    assertContains(response, f"{url('timeline')}?start=2026-01-01&amp;end=2026-01-31")


def test_htmx_returns_only_the_content(client, login):
    login(User.Role.ADMIN)
    response = client.get(PAGE, headers={"HX-Request": "true"})
    assertNotContains(response, "<html")
    assertContains(response, 'id="painel"')


@pytest.mark.parametrize(
    ("query", "message"),
    [
        ("start=2026-02-01&end=2026-01-01", "depois da final"),
        ("start=2026-01-01", "as duas datas"),
        ("start=2000-01-01&end=2026-01-01", "até dois anos"),
        ("start=ontem&end=2026-01-01", "Confira as datas"),
        ("start=2026-01-01&end=2026-01-31&unit=999999", "Confira as datas"),
    ],
)
def test_invalid_filter(client, login, query, message):
    login(User.Role.ADMIN)
    response = client.get(f"{PAGE}?{query}")
    assertContains(response, message)
    assertNotContains(response, "data-metric")
    assert client.get(f"{url()}?{query}").status_code == 400


def test_supervisor_cannot_choose_another_unit(client, login):
    supervisor = login(User.Role.SUPERVISOR)
    other = UnitFactory()
    TicketFactory(requester__unit=other)
    TicketFactory(requester__unit=supervisor.unit)
    assertNotContains(client.get(PAGE), 'name="unit"')
    query = f"?start=2026-01-01&end=2026-01-31&unit={other.pk}"
    assert client.get(url() + query).json()["open"] == 1
