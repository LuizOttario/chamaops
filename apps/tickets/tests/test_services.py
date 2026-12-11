from datetime import UTC, datetime, timedelta
from threading import Thread
from unittest.mock import patch

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.tickets import services
from apps.tickets.exceptions import InvalidTransitionError, TicketError
from apps.tickets.models import Level, Priority, Status, Ticket, TicketCounter, TicketEvent
from apps.tickets.transitions import Action

from .factories import CategoryFactory, TicketFactory, supervisor_of, technician_of

pytestmark = pytest.mark.django_db


def open_ticket(requester, category=None, **kwargs):
    data = {
        "title": "Sem internet",
        "description": "Parou hoje cedo.",
        "impact": Level.HIGH,
        "urgency": Level.HIGH,
    }
    return services.open_ticket(
        requester=requester, category=category or CategoryFactory(), **(data | kwargs)
    )


# Abertura e código


def test_open_ticket_sets_priority_unit_and_history():
    user = UserFactory()
    ticket = open_ticket(user)
    assert ticket.priority == Priority.P1
    assert ticket.status == Status.NEW
    assert ticket.unit == user.unit
    event = ticket.events.get()
    assert (event.field, event.old_value, event.new_value) == ("status", "", "new")


def test_user_without_unit_cannot_open_ticket():
    with pytest.raises(TicketError, match="não tem unidade"):
        open_ticket(UserFactory(unit=None))


def test_code_restarts_each_year_in_local_time():
    user = UserFactory()
    # 31/12 às 23h em São Paulo já é 1º/01 em UTC, mas o ano que vale é o local.
    moments = [
        datetime(2026, 12, 31, 12, tzinfo=UTC),
        datetime(2027, 1, 1, 2, tzinfo=UTC),
        datetime(2027, 1, 1, 4, tzinfo=UTC),
    ]
    codes = []
    for moment in moments:
        with patch("apps.tickets.services.timezone.now", return_value=moment):
            codes.append(open_ticket(user).code)
    assert codes == ["CH-2026-00001", "CH-2026-00002", "CH-2027-00001"]


def test_failed_opening_does_not_skip_a_number():
    user = UserFactory()
    with pytest.raises(ValidationError):
        open_ticket(user, files=[ContentFile(b"MZ", "virus.exe")])
    assert not Ticket.objects.exists()
    assert open_ticket(user).code.endswith("-00001")


@pytest.mark.django_db(transaction=True)
def test_simultaneous_openings_get_different_codes():
    user, category = UserFactory(), CategoryFactory()

    def work():
        try:
            open_ticket(user, category)
        finally:
            connection.close()

    threads = [Thread(target=work) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    numbers = sorted(int(code[-5:]) for code in Ticket.objects.values_list("code", flat=True))
    assert numbers == list(range(1, 9))
    assert TicketCounter.objects.get().last_number == 8


# Fluxo


def test_full_flow_from_opening_to_closing():
    requester = UserFactory()
    ticket = open_ticket(requester)
    technician = technician_of(ticket)

    services.assume(ticket=ticket, user=technician)
    services.change_status(ticket=ticket, user=technician, action=Action.WAIT_USER)
    services.change_status(ticket=ticket, user=technician, action=Action.RESUME)
    services.change_status(ticket=ticket, user=technician, action=Action.RESOLVE)
    services.change_status(ticket=ticket, user=requester, action=Action.CLOSE)

    ticket.refresh_from_db()
    assert ticket.status == Status.CLOSED
    assert ticket.technician == technician
    assert ticket.resolved_at <= ticket.closed_at
    statuses = ticket.events.filter(field="status").values_list("new_value", flat=True)
    assert list(statuses) == [
        "new",
        "in_progress",
        "waiting_user",
        "in_progress",
        "resolved",
        "closed",
    ]


def test_reopen_clears_resolution_and_keeps_technician():
    ticket = open_ticket(UserFactory())
    technician = technician_of(ticket)
    services.assume(ticket=ticket, user=technician)
    services.change_status(ticket=ticket, user=technician, action=Action.RESOLVE)
    services.change_status(ticket=ticket, user=ticket.requester, action=Action.REOPEN)
    ticket.refresh_from_db()
    assert ticket.status == Status.REOPENED
    assert ticket.resolved_at is None
    assert services.assume(ticket=ticket, user=technician).status == Status.IN_PROGRESS


def test_cannot_reopen_after_deadline():
    ticket = TicketFactory(status=Status.RESOLVED, resolved_at=timezone.now() - timedelta(days=15))
    with pytest.raises(InvalidTransitionError, match="5 dias úteis"):
        services.change_status(ticket=ticket, user=ticket.requester, action=Action.REOPEN)


def test_second_technician_cannot_assume_the_same_ticket():
    ticket = TicketFactory()
    first, second = technician_of(ticket), technician_of(ticket)
    services.assume(ticket=ticket, user=first)
    # `ticket` ainda está com os dados velhos, como numa tela aberta há algum tempo.
    with pytest.raises(PermissionDenied):
        services.assume(ticket=ticket, user=second)
    ticket.refresh_from_db()
    assert ticket.technician == first


def test_pauses_follow_the_status():
    ticket = TicketFactory()
    technician = technician_of(ticket)
    services.assume(ticket=ticket, user=technician)
    for action in [Action.WAIT_USER, Action.RESUME, Action.WAIT_THIRD_PARTY, Action.RESUME]:
        services.change_status(ticket=ticket, user=technician, action=action)
    assert ticket.pauses.count() == 2
    assert not ticket.pauses.filter(ended_at=None).exists()

    services.change_status(ticket=ticket, user=technician, action=Action.RESOLVE)
    assert ticket.pauses.filter(ended_at=None).count() == 1
    services.change_status(ticket=ticket, user=ticket.requester, action=Action.REOPEN)
    assert not ticket.pauses.filter(ended_at=None).exists()


@pytest.mark.parametrize("note", ["", "   "])
def test_cancel_requires_reason(note):
    ticket = TicketFactory()
    with pytest.raises(TicketError, match="motivo"):
        services.change_status(
            ticket=ticket, user=ticket.requester, action=Action.CANCEL, note=note
        )


def test_cancel_records_reason():
    ticket = TicketFactory()
    services.change_status(
        ticket=ticket, user=ticket.requester, action=Action.CANCEL, note="Voltou sozinho"
    )
    event = ticket.events.get()
    assert (event.new_value, event.note) == ("cancelled", "Voltou sozinho")


# Atribuição


def test_supervisor_assigns_technician_from_another_unit():
    ticket = TicketFactory()
    technician = UserFactory(role=User.Role.TECHNICIAN)
    services.assign(ticket=ticket, user=supervisor_of(ticket), technician=technician)
    ticket.refresh_from_db()
    assert ticket.technician == technician
    assert ticket.status == Status.NEW
    assert ticket.events.get().new_value == str(technician)


def test_assigning_the_same_technician_logs_nothing():
    ticket = TicketFactory()
    technician = technician_of(ticket)
    for _ in range(2):
        services.assign(ticket=ticket, user=supervisor_of(ticket), technician=technician)
    assert ticket.events.count() == 1


@pytest.mark.parametrize(
    "kwargs", [{"role": User.Role.REQUESTER}, {"role": User.Role.TECHNICIAN, "is_active": False}]
)
def test_only_active_team_can_be_assigned(kwargs):
    ticket = TicketFactory()
    with pytest.raises(TicketError, match="equipe técnica"):
        services.assign(ticket=ticket, user=supervisor_of(ticket), technician=UserFactory(**kwargs))


def test_technician_cannot_assign():
    ticket = TicketFactory()
    technician = technician_of(ticket)
    with pytest.raises(PermissionDenied):
        services.assign(ticket=ticket, user=technician, technician=technician)


# Prioridade


def test_classify_recalculates_priority_and_logs_each_change():
    ticket = TicketFactory()
    services.classify(
        ticket=ticket, user=technician_of(ticket), impact=Level.HIGH, urgency=Level.HIGH
    )
    ticket.refresh_from_db()
    assert ticket.priority == Priority.P1
    fields = ticket.events.values_list("field", flat=True)
    assert list(fields) == ["impact", "urgency", "priority"]


def test_override_survives_later_classification():
    ticket = TicketFactory()
    supervisor = supervisor_of(ticket)
    services.override_priority(
        ticket=ticket, user=supervisor, priority=Priority.P1, reason="Diretoria parada"
    )
    services.classify(ticket=ticket, user=supervisor, impact=Level.LOW, urgency=Level.LOW)
    ticket.refresh_from_db()
    assert ticket.priority == Priority.P1
    assert ticket.events.get(field="priority").note == "Diretoria parada"


def test_override_requires_reason():
    ticket = TicketFactory()
    with pytest.raises(TicketError, match="Justifique"):
        services.override_priority(
            ticket=ticket, user=supervisor_of(ticket), priority=Priority.P1, reason=" "
        )


# Comentários


def test_first_response_is_first_public_comment_from_team():
    ticket = TicketFactory()
    technician = technician_of(ticket)

    def respond(author, **kwargs):
        services.add_comment(ticket=ticket, author=author, body="Oi", **kwargs)
        ticket.refresh_from_db()
        return ticket.first_response_at

    assert respond(ticket.requester) is None
    assert respond(technician, is_internal=True) is None
    first = respond(technician)
    assert first is not None
    assert respond(technician) == first


def test_technician_answering_own_ticket_is_not_a_response():
    technician = UserFactory(role=User.Role.TECHNICIAN)
    ticket = TicketFactory(requester=technician)
    services.add_comment(ticket=ticket, author=technician, body="Detalhe a mais")
    ticket.refresh_from_db()
    assert ticket.first_response_at is None


def test_requester_cannot_write_internal_note():
    ticket = TicketFactory()
    with pytest.raises(PermissionDenied):
        services.add_comment(ticket=ticket, author=ticket.requester, body="Oi", is_internal=True)


def test_finished_ticket_takes_no_comments():
    ticket = TicketFactory(status=Status.CLOSED)
    with pytest.raises(InvalidTransitionError):
        services.add_comment(ticket=ticket, author=ticket.requester, body="Oi")


def test_attachment_name_on_disk_is_not_the_original():
    ticket = open_ticket(UserFactory(), files=[SimpleUploadedFile("../nota fiscal.pdf", b"%PDF-1")])
    attachment = ticket.attachments.get()
    assert attachment.original_name == "nota fiscal.pdf"
    assert "nota" not in attachment.file.name
    assert attachment.file.name.endswith(".pdf")


# Histórico


def test_event_shows_readable_values():
    event = TicketEvent(field="status", old_value="new", new_value="in_progress")
    assert str(event) == "Situação: Novo → Em atendimento"
    assert str(TicketEvent(field="technician", new_value="Ana")) == "Técnico:  → Ana"
