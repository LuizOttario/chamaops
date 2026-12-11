"""Chamado aberto na segunda, 14/12/2026, às 9h, salvo indicação."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.urls import reverse
from freezegun import freeze_time
from pytest_django.asserts import assertContains, assertNotContains

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.sla.calculator import Situation
from apps.sla.models import BusinessHours, Holiday, SLAPolicy
from apps.tickets import services, sla
from apps.tickets.models import Level, Priority, Status, Ticket
from apps.tickets.transitions import Action

from .factories import CategoryFactory, supervisor_of, technician_of

pytestmark = pytest.mark.django_db

TZ = ZoneInfo("America/Sao_Paulo")


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=TZ)


def open_ticket(moment=None, urgency=Level.HIGH):
    """P1 (30 min e 4 h) por padrão; com urgência baixa, P3 (4 h e 20 h)."""
    with freeze_time(moment or at(14, 9)):
        return services.open_ticket(
            requester=UserFactory(),
            title="Sem internet",
            description="Parou.",
            category=CategoryFactory(),
            impact=Level.HIGH,
            urgency=urgency,
        )


def act(moment, ticket, action, user):
    with freeze_time(moment):
        if action == Action.ASSUME:
            services.assume(ticket=ticket, user=user)
        else:
            services.change_status(ticket=ticket, user=user, action=action, note="Motivo")
    ticket.refresh_from_db()


def reply(moment, ticket, user):
    with freeze_time(moment):
        services.add_comment(ticket=ticket, author=user, body="Estou vendo")
    ticket.refresh_from_db()


def situation_at(moment, ticket):
    with freeze_time(moment):
        return sla.with_sla(Ticket.objects.all()).get(pk=ticket.pk).sla


def test_opening_sets_deadlines_from_policy():
    ticket = open_ticket(at(11, 17, 59))
    ticket.refresh_from_db()
    assert ticket.response_due_at == at(14, 8, 29)
    assert ticket.resolution_due_at == at(14, 11, 59)
    assert ticket.resolution_risk_at == at(14, 11, 11)


def test_editing_policy_affects_only_new_tickets():
    old = open_ticket()
    SLAPolicy.objects.filter(priority=Priority.P1).update(resolution_minutes=60)
    sla.refresh_deadlines(old)
    assert old.resolution_due_at == at(14, 13)
    assert open_ticket().resolution_due_at == at(14, 10)


def test_local_holiday_delays_only_its_unit():
    ticket = open_ticket(at(11, 17))
    Holiday.objects.create(date=at(14, 0).date(), name="Feriado local", unit=ticket.unit)
    sla.refresh_deadlines(ticket)
    assert ticket.resolution_due_at == at(15, 11)
    assert open_ticket(at(11, 17)).resolution_due_at == at(14, 11)


@pytest.mark.parametrize("model", [SLAPolicy, BusinessHours])
def test_without_configuration_ticket_has_no_sla(client, model):
    model.objects.all().delete()
    ticket = open_ticket()
    assert ticket.resolution_due_at is None
    assert situation_at(at(20, 9), ticket) == ""
    client.force_login(ticket.requester)
    assertNotContains(client.get(ticket.get_absolute_url()), "Prazos")


# Situação


def test_response_deadline_matters_until_answered():
    ticket = open_ticket()
    technician = technician_of(ticket)
    assert situation_at(at(14, 9, 23), ticket) == Situation.ON_TRACK
    assert situation_at(at(14, 9, 24), ticket) == Situation.AT_RISK
    assert situation_at(at(14, 9, 30), ticket) == Situation.AT_RISK
    assert situation_at(at(14, 9, 31), ticket) == Situation.BREACHED

    reply(at(14, 9, 40), ticket, technician)
    # Respondido com atraso; a fila passa a olhar a resolução, que ainda tem tempo.
    assert situation_at(at(14, 9, 41), ticket) == Situation.ON_TRACK
    with freeze_time(at(14, 10)):
        response, resolution = sla.summary(ticket)
    assert response["situation"] == Situation.BREACHED
    assert response["percent"] == 133
    assert resolution["situation"] == Situation.ON_TRACK


def test_resolution_situation_over_time():
    ticket = open_ticket()
    reply(at(14, 9, 5), ticket, technician_of(ticket))
    assert situation_at(at(14, 12, 11), ticket) == Situation.ON_TRACK
    assert situation_at(at(14, 12, 12), ticket) == Situation.AT_RISK
    assert situation_at(at(14, 13), ticket) == Situation.AT_RISK
    assert situation_at(at(14, 13, 1), ticket) == Situation.BREACHED


def test_resolved_ticket_keeps_its_situation_forever():
    ticket = open_ticket()
    technician = technician_of(ticket)
    reply(at(14, 9, 5), ticket, technician)
    act(at(14, 9, 10), ticket, Action.ASSUME, technician)
    act(at(14, 10), ticket, Action.RESOLVE, technician)
    act(at(16, 10), ticket, Action.CLOSE, ticket.requester)
    assert situation_at(at(30, 10), ticket) == Situation.ON_TRACK


def test_cancelled_ticket_has_no_sla():
    ticket = open_ticket()
    act(at(14, 10), ticket, Action.CANCEL, ticket.requester)
    assert situation_at(at(20, 9), ticket) == ""
    assert sla.summary(ticket) == []


@pytest.mark.parametrize("minute", range(0, 300, 17))
def test_list_and_detail_agree(minute):
    ticket = open_ticket()
    reply(at(14, 9, 1), ticket, technician_of(ticket))
    moment = at(14, 9, 2) + timedelta(minutes=minute)
    with freeze_time(moment):
        detail = sla.summary(ticket)[1]["situation"]
    assert situation_at(moment, ticket) == detail


# Pausas


@pytest.mark.parametrize("pause", [Action.WAIT_USER, Action.WAIT_THIRD_PARTY])
def test_clock_stops_while_waiting(pause):
    ticket = open_ticket()
    technician = technician_of(ticket)
    reply(at(14, 9, 5), ticket, technician)
    act(at(14, 9, 10), ticket, Action.ASSUME, technician)
    act(at(14, 10), ticket, pause, technician)
    assert situation_at(at(18, 10), ticket) == Situation.ON_TRACK
    with freeze_time(at(18, 10)):
        assert sla.summary(ticket)[1]["spent"] == "1 h"

    act(at(15, 10), ticket, Action.RESUME, technician)
    assert ticket.resolution_due_at == at(15, 13)


def test_pause_does_not_forgive_a_late_response():
    ticket = open_ticket()
    technician = technician_of(ticket)
    act(at(14, 9, 10), ticket, Action.ASSUME, technician)
    reply(at(14, 10), ticket, technician)
    act(at(14, 11), ticket, Action.WAIT_USER, technician)
    act(at(14, 15), ticket, Action.RESUME, technician)
    assert ticket.response_due_at == at(14, 9, 30)
    with freeze_time(at(14, 16)):
        assert sla.summary(ticket)[0]["situation"] == Situation.BREACHED


def test_time_between_resolved_and_reopened_does_not_count():
    ticket = open_ticket()
    technician = technician_of(ticket)
    reply(at(14, 9, 5), ticket, technician)
    act(at(14, 9, 10), ticket, Action.ASSUME, technician)
    act(at(14, 12), ticket, Action.RESOLVE, technician)
    act(at(16, 9), ticket, Action.REOPEN, ticket.requester)
    assert ticket.resolution_due_at == at(16, 10)
    assert situation_at(at(16, 11), ticket) == Situation.BREACHED


# Mudança de prioridade


def test_new_priority_counts_from_opening_and_keeps_pauses():
    ticket = open_ticket(urgency=Level.LOW)
    technician = technician_of(ticket)
    assert ticket.resolution_due_at == at(16, 9)
    act(at(14, 9, 10), ticket, Action.ASSUME, technician)
    act(at(14, 10), ticket, Action.WAIT_USER, technician)
    act(at(14, 12), ticket, Action.RESUME, technician)
    with freeze_time(at(14, 13)):
        services.classify(ticket=ticket, user=technician, impact=Level.HIGH, urgency=Level.HIGH)
    ticket.refresh_from_db()
    assert ticket.priority == Priority.P1
    assert ticket.resolution_due_at == at(14, 15)


def test_raised_priority_can_be_born_breached():
    ticket = open_ticket(urgency=Level.LOW)
    reply(at(14, 9, 5), ticket, technician_of(ticket))
    assert situation_at(at(14, 16), ticket) == Situation.ON_TRACK
    with freeze_time(at(14, 16)):
        services.override_priority(
            ticket=ticket, user=supervisor_of(ticket), priority=Priority.P1, reason="Parou tudo"
        )
    assert situation_at(at(14, 16), ticket) == Situation.BREACHED


def test_answered_response_keeps_its_target():
    ticket = open_ticket(urgency=Level.LOW)
    technician = technician_of(ticket)
    reply(at(14, 11), ticket, technician)
    with freeze_time(at(14, 12)):
        services.classify(ticket=ticket, user=technician, impact=Level.HIGH, urgency=Level.HIGH)
    ticket.refresh_from_db()
    assert ticket.response_target_minutes == 240
    assert ticket.resolution_target_minutes == 240


# Telas


def test_queue_filters_by_sla(client):
    late = open_ticket(at(14, 9))
    technician = UserFactory(role=User.Role.ADMIN)
    recent = open_ticket(at(15, 9))
    client.force_login(technician)
    with freeze_time(at(15, 9, 1)):
        pages = {
            value: list(client.get(f"{reverse('queue')}?sla={value}").context["page"])
            for value in ["", "breached", "on_track", "at_risk"]
        }
    assert pages == {
        "": [late, recent],
        "breached": [late],
        "on_track": [recent],
        "at_risk": [],
    }


def test_detail_shows_deadlines_and_pause(client):
    ticket = open_ticket()
    technician = technician_of(ticket)
    act(at(14, 9, 10), ticket, Action.ASSUME, technician)
    client.force_login(ticket.requester)
    with freeze_time(at(14, 10)):
        response = client.get(ticket.get_absolute_url())
        assertContains(response, "1 h de 4 h (25%)")
        assertContains(response, "Vence em 14/12/2026 13:00")
    act(at(14, 10), ticket, Action.WAIT_USER, technician)
    with freeze_time(at(14, 17)):
        assertContains(client.get(ticket.get_absolute_url()), "Relógio parado")
        assertContains(client.get(reverse("my-tickets")), "relógio parado")


def test_detail_says_when_the_deadline_has_passed(client):
    ticket = open_ticket()
    client.force_login(ticket.requester)
    with freeze_time(at(14, 14)):
        response = client.get(ticket.get_absolute_url())
    assertContains(response, "Venceu em 14/12/2026 13:00")
    assertNotContains(response, "Vence em")


@pytest.mark.parametrize(
    ("minutes", "expected"), [(45, "45 min"), (120, "2 h"), (135, "2 h 15 min"), (0, "0 min")]
)
def test_duration(minutes, expected):
    assert sla._duration(timedelta(minutes=minutes)) == expected


def test_reopened_status_is_active():
    ticket = open_ticket()
    Ticket.objects.filter(pk=ticket.pk).update(status=Status.REOPENED)
    assert situation_at(at(20, 9), ticket) == Situation.BREACHED
