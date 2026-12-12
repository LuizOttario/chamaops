"""Alertas de SLA, fechamento automático e pesquisa de satisfação.

Chamado P1 aberto na segunda, 14/12/2026, às 9h: resposta em risco às 9h24 e vencida às 9h30.
"""

from io import StringIO
from unittest.mock import patch

import pytest
from django.core import mail
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.db import IntegrityError
from django.urls import reverse
from freezegun import freeze_time
from rest_framework.test import APIClient

from apps.tickets import services, tasks
from apps.tickets.exceptions import InvalidTransitionError
from apps.tickets.models import Rating, SLANotification, Status, Ticket
from apps.tickets.transitions import Action

from .factories import supervisor_of, technician_of
from .test_sla import act, at, open_ticket, reply

pytestmark = pytest.mark.django_db


def alerts_at(moment) -> int:
    with freeze_time(moment):
        return tasks.send_sla_alerts.delay().get()


# Alertas de SLA


def test_each_situation_is_alerted_only_once():
    ticket = open_ticket()
    supervisor = supervisor_of(ticket)
    assert alerts_at(at(14, 9, 10)) == 0
    assert alerts_at(at(14, 9, 25)) == 1
    assert alerts_at(at(14, 9, 26)) == 0
    assert alerts_at(at(14, 9, 31)) == 1
    situations = SLANotification.objects.values_list("kind", "situation")
    assert set(situations) == {("response", "at_risk"), ("response", "breached")}
    assert [message.to for message in mail.outbox] == [[supervisor.email]] * 2
    assert "CH-" in mail.outbox[1].subject
    assert "violado" in mail.outbox[1].subject
    assert ticket.get_absolute_url() in mail.outbox[1].body


def test_alert_goes_to_technician_and_unit_supervisors():
    ticket = open_ticket()
    technician, supervisor = technician_of(ticket), supervisor_of(ticket)
    supervisor_of(ticket, is_active=False)
    act(at(14, 9, 5), ticket, Action.ASSUME, technician)
    alerts_at(at(14, 9, 25))
    assert sorted(mail.outbox[0].to) == sorted([technician.email, supervisor.email])


def test_answered_ticket_gets_no_response_alert():
    ticket = open_ticket()
    technician = technician_of(ticket)
    act(at(14, 9, 5), ticket, Action.ASSUME, technician)
    reply(at(14, 9, 10), ticket, technician)
    assert alerts_at(at(14, 9, 31)) == 0
    assert alerts_at(at(14, 12, 15)) == 1  # a resolução ainda conta
    assert SLANotification.objects.get().kind == "resolution"


def test_failed_email_is_tried_again_next_run():
    ticket = open_ticket()
    supervisor_of(ticket)
    with (
        patch("apps.tickets.emails.send_mail", side_effect=OSError("SMTP fora")),
        pytest.raises(OSError, match="SMTP"),
    ):
        alerts_at(at(14, 9, 25))
    assert not SLANotification.objects.exists()
    assert alerts_at(at(14, 9, 26)) == 1


def test_command_runs_the_same_service(capsys):
    open_ticket()
    with freeze_time(at(14, 9, 25)):
        call_command("send_sla_alerts")
    assert capsys.readouterr().out == "1 chamado(s).\n"


# Fechamento automático


def resolved_ticket():
    ticket = open_ticket()
    technician = technician_of(ticket)
    act(at(14, 9, 5), ticket, Action.ASSUME, technician)
    act(at(14, 10), ticket, Action.RESOLVE, technician)
    return ticket


def test_resolved_ticket_closes_after_reopen_window(django_capture_on_commit_callbacks):
    ticket = resolved_ticket()
    with freeze_time(at(21, 23)), django_capture_on_commit_callbacks(execute=True):
        assert tasks.close_resolved_tickets.delay().get() == 0  # 5º dia útil: ainda pode reabrir
    with freeze_time(at(22, 1)), django_capture_on_commit_callbacks(execute=True):
        assert tasks.close_resolved_tickets.delay().get() == 1
    ticket.refresh_from_db()
    assert ticket.status == Status.CLOSED
    event = ticket.events.last()
    assert event.actor is None
    assert "automaticamente" in event.note
    assert mail.outbox[-1].to == [ticket.requester.email]
    assert "Como foi o atendimento" in mail.outbox[-1].subject


def test_reopened_ticket_is_not_closed():
    ticket = resolved_ticket()
    act(at(15, 9), ticket, Action.REOPEN, ticket.requester)
    with freeze_time(at(30, 9)):
        call_command("close_resolved_tickets", stdout=StringIO())
    ticket.refresh_from_db()
    assert ticket.status == Status.REOPENED


def test_closing_by_hand_also_sends_the_survey(django_capture_on_commit_callbacks):
    ticket = resolved_ticket()
    with django_capture_on_commit_callbacks(execute=True):
        act(at(14, 11), ticket, Action.CLOSE, ticket.requester)
    assert len(mail.outbox) == 1
    assert ticket.code in mail.outbox[0].subject


# Pesquisa de satisfação


def closed_ticket():
    ticket = resolved_ticket()
    act(at(14, 11), ticket, Action.CLOSE, ticket.requester)
    return ticket


def test_requester_rates_closed_ticket_once():
    ticket = closed_ticket()
    services.rate(ticket=ticket, user=ticket.requester, score=4, comment=" Rápido ")
    assert Rating.objects.get(ticket=ticket).comment == "Rápido"
    with pytest.raises(InvalidTransitionError, match="já foi avaliado"):
        services.rate(ticket=ticket, user=ticket.requester, score=5)


def test_only_requester_rates_and_only_when_closed():
    ticket = closed_ticket()
    with pytest.raises(PermissionDenied):
        services.rate(ticket=ticket, user=supervisor_of(ticket), score=5)
    still_open = open_ticket()
    with pytest.raises(InvalidTransitionError):
        services.rate(ticket=still_open, user=still_open.requester, score=5)


def test_rating_from_the_ticket_page(client):
    ticket = closed_ticket()
    client.force_login(ticket.requester)
    url = reverse("ticket-detail", args=[ticket.code])
    assert "Avaliar atendimento" in client.get(url).content.decode()
    client.post(reverse("ticket-action", args=[ticket.code, "rate"]), {"score": "9"})
    assert not Rating.objects.exists()
    client.post(reverse("ticket-action", args=[ticket.code, "rate"]), {"score": "5"})
    page = client.get(url).content.decode()
    assert "5 de 5" in page
    assert "Avaliar atendimento" not in page


def test_rating_through_the_api():
    ticket = closed_ticket()
    api = APIClient()
    api.force_authenticate(ticket.requester)
    url = f"/api/v1/tickets/{ticket.code}/rate/"
    assert api.post(url, {"score": 0}, format="json").status_code == 400
    response = api.post(url, {"score": 3}, format="json")
    assert response.status_code == 200
    assert "rate" not in response.json()["available_actions"]
    assert api.post(url, {"score": 3}, format="json").status_code == 409


def test_score_out_of_range_is_refused_by_the_database():
    with pytest.raises(IntegrityError):
        Rating.objects.create(ticket=Ticket.objects.get(pk=closed_ticket().pk), score=6)
