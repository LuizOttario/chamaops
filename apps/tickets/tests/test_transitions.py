import itertools

import pytest

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.tickets import services
from apps.tickets.exceptions import InvalidTransitionError
from apps.tickets.models import Status
from apps.tickets.transitions import Action

from .factories import TicketFactory

pytestmark = pytest.mark.django_db

# (situação, ação) -> nova situação. O que não está aqui tem de ser recusado.
VALID = {
    (Status.NEW, Action.CANCEL): Status.CANCELLED,
    (Status.IN_PROGRESS, Action.WAIT_USER): Status.WAITING_USER,
    (Status.IN_PROGRESS, Action.WAIT_THIRD_PARTY): Status.WAITING_THIRD_PARTY,
    (Status.IN_PROGRESS, Action.RESOLVE): Status.RESOLVED,
    (Status.IN_PROGRESS, Action.CANCEL): Status.CANCELLED,
    (Status.WAITING_USER, Action.RESUME): Status.IN_PROGRESS,
    (Status.WAITING_THIRD_PARTY, Action.RESUME): Status.IN_PROGRESS,
    (Status.RESOLVED, Action.REOPEN): Status.REOPENED,
    (Status.RESOLVED, Action.CLOSE): Status.CLOSED,
}
STATUS_ACTIONS = sorted({action for _, action in VALID})


@pytest.fixture
def user():
    """Administrador que também é o solicitante: só a situação pode impedi-lo."""
    return UserFactory(role=User.Role.ADMIN)


@pytest.mark.parametrize(
    ("status", "action"), list(itertools.product(Status, STATUS_ACTIONS)), ids=lambda v: v.value
)
def test_status_change(user, status, action):
    ticket = TicketFactory(requester=user, status=status)
    if expected := VALID.get((status, action)):
        services.change_status(ticket=ticket, user=user, action=action, note="Motivo")
    else:
        expected = status
        with pytest.raises(InvalidTransitionError):
            services.change_status(ticket=ticket, user=user, action=action, note="Motivo")
    ticket.refresh_from_db()
    assert ticket.status == expected


@pytest.mark.parametrize("status", Status)
def test_assume(user, status):
    ticket = TicketFactory(requester=user, status=status)
    if status in {Status.NEW, Status.REOPENED}:
        assert services.assume(ticket=ticket, user=user).status == Status.IN_PROGRESS
    else:
        with pytest.raises(InvalidTransitionError):
            services.assume(ticket=ticket, user=user)
