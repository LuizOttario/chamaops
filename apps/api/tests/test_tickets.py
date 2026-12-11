from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.inventory.models import Equipment
from apps.inventory.tests.factories import EquipmentFactory
from apps.tickets.models import Comment, Level, Priority, Status, Ticket
from apps.tickets.tests.factories import (
    CategoryFactory,
    CommentFactory,
    TicketFactory,
    supervisor_of,
    technician_of,
)

pytestmark = pytest.mark.django_db
LIST = "/api/v1/tickets/"


def url(ticket, path=""):
    return f"{LIST}{ticket.code}/{path}"


def codes(response):
    return {item["code"] for item in response.json()["results"]}


@pytest.fixture
def ticket():
    return TicketFactory()


@pytest.fixture
def new_ticket():
    return {
        "title": "Não liga",
        "description": "Nada acontece.",
        "category": CategoryFactory().pk,
        "impact": "high",
        "urgency": "high",
    }


# Quem vê


@pytest.mark.parametrize(
    ("who", "sees"),
    [
        ("requester", True),
        ("other_requester", False),
        ("technician", True),
        ("supervisor", True),
        ("other_supervisor", False),
        ("admin", True),
    ],
)
def test_visibility(api, login, ticket, who, sees):
    login(
        {
            "requester": lambda: ticket.requester,
            "other_requester": lambda: UserFactory(unit=ticket.unit),
            "technician": lambda: technician_of(ticket),
            "supervisor": lambda: supervisor_of(ticket),
            "other_supervisor": lambda: UserFactory(role=User.Role.SUPERVISOR),
            "admin": lambda: UserFactory(role=User.Role.ADMIN),
        }[who]()
    )
    assert (ticket.code in codes(api.get(LIST))) is sees
    expected = 200 if sees else 404
    assert api.get(url(ticket)).status_code == expected
    assert api.get(url(ticket, "comments/")).status_code == expected
    if not sees:
        for path in ["start/", "cancel/", "comments/"]:
            assert api.post(url(ticket, path), {}, format="json").status_code == 404


def test_detail(api, login, ticket):
    login(technician_of(ticket))
    data = api.get(url(ticket)).json()
    assert data["title"] == ticket.title
    assert data["requester"] == str(ticket.requester)
    assert data["available_actions"] == ["start", "cancel", "link-equipment", "classify"]


# Abertura


def test_open(api, login, new_ticket):
    user = login()
    response = api.post(LIST, new_ticket, format="json")
    assert response.status_code == 201
    ticket = Ticket.objects.get(code=response.json()["code"])
    assert (ticket.requester, ticket.unit) == (user, user.unit)
    assert response.json()["priority"] == ticket.priority == Priority.P1


def test_open_ignores_fields_the_user_does_not_control(api, login, new_ticket):
    user = login()
    extra = {"priority": "P4", "status": "closed", "requester": UserFactory().pk, "code": "X"}
    api.post(LIST, new_ticket | extra, format="json")
    ticket = Ticket.objects.get()
    assert (ticket.requester, ticket.status) == (user, Status.NEW)
    assert ticket.priority == Priority.P1
    assert ticket.code != "X"


def test_open_invalid(api, login):
    login()
    response = api.post(LIST, {"impact": "enorme"}, format="json")
    assert response.status_code == 400
    assert set(response.json()) == {"title", "description", "category", "impact", "urgency"}


def test_open_without_unit(api, login, new_ticket):
    login(unit=None)
    response = api.post(LIST, new_ticket, format="json")
    assert response.status_code == 400
    assert "não tem unidade" in response.json()["detail"]


def test_open_with_equipment(api, login, new_ticket):
    user = login()
    own = EquipmentFactory(responsible=user)
    discarded = EquipmentFactory(responsible=user, status=Equipment.Status.DISCARDED)
    for item in [EquipmentFactory(), discarded]:
        data = new_ticket | {"equipment": item.asset_tag}
        response = api.post(LIST, data, format="json")
        assert response.status_code == 400
        assert "equipment" in response.json()
    data = new_ticket | {"equipment": own.asset_tag.lower()}
    assert api.post(LIST, data, format="json").json()["equipment"] == own.asset_tag


def test_cannot_edit_or_delete(api, login, ticket):
    login(UserFactory(role=User.Role.ADMIN))
    for method in [api.put, api.patch, api.delete]:
        assert method(url(ticket), {}, format="json").status_code == 405


# Ações


def test_lifecycle(api, login, ticket):
    technician = technician_of(ticket)
    steps = [
        (technician, "start", Status.IN_PROGRESS),
        (technician, "wait-user", Status.WAITING_USER),
        (technician, "resume", Status.IN_PROGRESS),
        (technician, "wait-third-party", Status.WAITING_THIRD_PARTY),
        (technician, "resume", Status.IN_PROGRESS),
        (technician, "resolve", Status.RESOLVED),
        (ticket.requester, "reopen", Status.REOPENED),
        (technician, "start", Status.IN_PROGRESS),
        (technician, "resolve", Status.RESOLVED),
        (ticket.requester, "close", Status.CLOSED),
    ]
    for user, action, status in steps:
        login(user)
        response = api.post(url(ticket, f"{action}/"))
        assert response.status_code == 200, response.json()
        assert response.json()["status"] == status


def test_action_out_of_place_is_a_conflict(api, login, ticket):
    ticket.technician = login(technician_of(ticket))
    ticket.save()
    response = api.post(url(ticket, "resolve/"))
    assert response.status_code == 409
    assert "Não é possível resolver" in response.json()["detail"]


def test_action_without_permission(api, login, ticket):
    login(ticket.requester)
    assert api.post(url(ticket, "start/")).status_code == 403
    ticket.refresh_from_db()
    assert ticket.status == Status.NEW


def test_cancel_requires_reason(api, login, ticket):
    login(ticket.requester)
    assert "note" in api.post(url(ticket, "cancel/"), {}, format="json").json()
    response = api.post(url(ticket, "cancel/"), {"note": "Voltou sozinho"}, format="json")
    assert response.json()["status"] == Status.CANCELLED


def test_assign(api, login, ticket):
    login(supervisor_of(ticket))
    technician = technician_of(ticket)
    response = api.post(url(ticket, "assign/"), {"technician": technician.email}, format="json")
    assert response.json()["technician"] == str(technician)
    response = api.post(
        url(ticket, "assign/"), {"technician": ticket.requester.email}, format="json"
    )
    assert response.status_code == 400


def test_classify_and_override_priority(api, login, ticket):
    login(supervisor_of(ticket))
    data = {"impact": Level.HIGH, "urgency": Level.HIGH}
    assert api.post(url(ticket, "classify/"), data, format="json").json()["priority"] == "P1"
    data = {"priority": "P4", "reason": "Evento adiado"}
    response = api.post(url(ticket, "override-priority/"), data, format="json")
    assert response.json()["priority"] == "P4"


def test_link_equipment(api, login, ticket):
    login(technician_of(ticket))
    item = EquipmentFactory(unit=ticket.unit)
    for tag, expected in [(item.asset_tag, item.asset_tag), ("", None)]:
        response = api.post(url(ticket, "link-equipment/"), {"asset_tag": tag}, format="json")
        assert response.json()["equipment"] == expected
    response = api.post(url(ticket, "link-equipment/"), {"asset_tag": "NADA"}, format="json")
    assert response.status_code == 400


# Comentários


def test_comment(api, login, ticket):
    technician = login(technician_of(ticket))
    response = api.post(url(ticket, "comments/"), {"body": "Reinicie."}, format="json")
    assert response.status_code == 201
    assert response.json()["author"] == str(technician)
    ticket.refresh_from_db()
    assert ticket.first_response_at


def test_internal_notes_are_hidden_from_the_requester(api, login, ticket):
    CommentFactory(ticket=ticket, body="público")
    CommentFactory(ticket=ticket, body="segredo", is_internal=True)
    login(ticket.requester)
    results = api.get(url(ticket, "comments/")).json()["results"]
    assert [item["body"] for item in results] == ["público"]
    response = api.post(url(ticket, "comments/"), {"body": "x", "is_internal": True}, format="json")
    assert response.status_code == 403
    assert Comment.objects.count() == 2
    login(technician_of(ticket))
    assert api.get(url(ticket, "comments/")).json()["count"] == 2


def test_cannot_comment_on_finished_ticket(api, login):
    ticket = TicketFactory(status=Status.CLOSED)
    login(ticket.requester)
    response = api.post(url(ticket, "comments/"), {"body": "x"}, format="json")
    assert response.status_code == 409


# Listagem


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("status=new", {"A"}),
        ("status=new&status=closed", {"A", "B"}),
        ("priority=P1", {"B"}),
        ("sla=breached", {"A"}),
        ("search=impressora", {"B"}),
        ("opened_after=2026-02-01", {"B"}),
        ("opened_before=2026-01-31", {"A"}),
    ],
)
def test_filters(api, login, query, expected):
    user = login()
    day = timezone.make_aware(timezone.datetime(2026, 1, 31, 23, 30))
    due = {"resolution_risk_at": day, "resolution_due_at": day}
    TicketFactory(code="A", requester=user, opened_at=day, **due)
    TicketFactory(
        code="B",
        requester=user,
        opened_at=day + timedelta(hours=1),
        title="Impressora",
        priority=Priority.P1,
        status=Status.CLOSED,
    )
    assert codes(api.get(f"{LIST}?{query}")) == expected


def test_invalid_filter(api, login):
    login()
    assert api.get(f"{LIST}?status=nada").status_code == 400


def test_ordering_and_pages(api, login):
    user = login()
    for priority in [Priority.P2, Priority.P1, Priority.P3]:
        TicketFactory(requester=user, priority=priority)
    data = api.get(f"{LIST}?ordering=priority&page_size=2").json()
    assert data["count"] == 3
    assert [item["priority"] for item in data["results"]] == ["P1", "P2"]
    assert codes(api.get(data["next"])) == set(
        Ticket.objects.filter(priority=Priority.P3).values_list("code", flat=True)
    )


def test_list_does_not_run_one_query_per_ticket(api, login):
    user = login(role=User.Role.ADMIN)

    def count():
        with CaptureQueriesContext(connection) as queries:
            assert api.get(LIST).status_code == 200
        return len(queries)

    def create(amount):
        for _ in range(amount):
            TicketFactory(technician=user, equipment=EquipmentFactory())

    create(2)
    before = count()
    create(8)
    assert count() == before
