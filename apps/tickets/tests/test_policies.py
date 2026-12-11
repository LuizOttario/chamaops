import pytest

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.tickets.models import Status
from apps.tickets.policies import available_actions, visible_tickets
from apps.tickets.transitions import Action

from .factories import TicketFactory, supervisor_of, technician_of

pytestmark = pytest.mark.django_db

A = Action
TEAM = {A.CLASSIFY, A.COMMENT, A.ADD_NOTE, A.LINK_EQUIPMENT}
LEAD = TEAM | {A.ASSIGN, A.OVERRIDE_PRIORITY}
WORK = {A.WAIT_USER, A.WAIT_THIRD_PARTY, A.RESOLVE, A.CANCEL}


@pytest.fixture
def ticket():
    """Chamado com um técnico atribuído de outra unidade."""
    return TicketFactory(technician=UserFactory(role=User.Role.TECHNICIAN))


@pytest.fixture
def people(ticket):
    return {
        "requester": ticket.requester,
        "colleague": UserFactory(unit=ticket.unit),
        "assigned": ticket.technician,
        "unit_technician": technician_of(ticket),
        "other_technician": UserFactory(role=User.Role.TECHNICIAN),
        "supervisor": supervisor_of(ticket),
        "other_supervisor": UserFactory(role=User.Role.SUPERVISOR),
        "admin": UserFactory(role=User.Role.ADMIN),
        "no_unit_technician": UserFactory(role=User.Role.TECHNICIAN, unit=None),
    }


VISIBLE = {"requester", "assigned", "unit_technician", "supervisor", "admin"}
PEOPLE = sorted(
    VISIBLE | {"colleague", "other_technician", "other_supervisor", "no_unit_technician"}
)


@pytest.mark.parametrize("who", PEOPLE)
def test_visibility(ticket, people, who):
    assert visible_tickets(people[who]).filter(pk=ticket.pk).exists() is (who in VISIBLE)


@pytest.mark.parametrize(
    ("who", "expected"),
    [
        ("requester", {A.COMMENT}),
        ("assigned", TEAM | WORK),
        ("unit_technician", TEAM),
        ("supervisor", LEAD | WORK),
        ("admin", LEAD | WORK),
        ("colleague", set()),
        ("other_technician", set()),
        ("other_supervisor", set()),
        ("no_unit_technician", set()),
    ],
)
def test_actions_in_progress(ticket, people, who, expected):
    ticket.status = Status.IN_PROGRESS
    assert set(available_actions(people[who], ticket)) == expected


@pytest.mark.parametrize(
    ("who", "expected"),
    [
        ("requester", {A.COMMENT, A.CANCEL}),
        ("unit_technician", TEAM | {A.ASSUME, A.CANCEL}),
        ("supervisor", LEAD | {A.ASSUME, A.CANCEL}),
        ("other_technician", set()),
    ],
)
def test_actions_on_new_unassigned_ticket(ticket, people, who, expected):
    ticket.technician = None
    assert set(available_actions(people[who], ticket)) == expected


@pytest.mark.parametrize(
    ("who", "expected"),
    [
        ("requester", {A.COMMENT, A.REOPEN, A.CLOSE}),
        ("assigned", {A.COMMENT, A.ADD_NOTE}),
        ("supervisor", {A.COMMENT, A.ADD_NOTE, A.CLOSE}),
    ],
)
def test_actions_on_resolved_ticket(people, who, expected, ticket):
    resolved = TicketFactory.build(
        status=Status.RESOLVED,
        requester=ticket.requester,
        technician=ticket.technician,
        unit=ticket.unit,
        category=ticket.category,
    )
    assert set(available_actions(people[who], resolved)) == expected


@pytest.mark.parametrize("status", [Status.CLOSED, Status.CANCELLED])
def test_finished_ticket_has_no_actions(ticket, people, status):
    ticket.status = status
    assert available_actions(people["admin"], ticket) == []
