"""Toda escrita em chamados passa por aqui: web, API e tarefas."""

from collections.abc import Iterable
from functools import partial

from django.core.exceptions import PermissionDenied
from django.core.files.base import File
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import User
from apps.inventory.models import Equipment

from . import emails, policies, sla, tasks
from .exceptions import InvalidTransitionError, TicketError
from .models import (
    Attachment,
    Category,
    Comment,
    Level,
    Priority,
    Rating,
    SLANotification,
    Status,
    Ticket,
    TicketCounter,
    TicketEvent,
    TicketPause,
)
from .priority import calculate_priority
from .transitions import (
    INACTIVE,
    PAUSED,
    REOPEN_BUSINESS_DAYS,
    TARGET_STATUS,
    TRANSITIONS,
    Action,
    state_allows,
)
from .validators import validate_attachment

Field = TicketEvent.Field
AUTO_CLOSE_NOTE = f"Fechado automaticamente: {REOPEN_BUSINESS_DAYS} dias úteis sem reabertura."


@transaction.atomic
def open_ticket(
    *,
    requester: User,
    title: str,
    description: str,
    category: Category,
    impact: str,
    urgency: str,
    equipment: Equipment | None = None,
    files: Iterable[File] = (),
) -> Ticket:
    if requester.unit_id is None:
        raise TicketError("Seu usuário não tem unidade. Peça ao administrador para definir uma.")
    if equipment and equipment.responsible_id != requester.pk:
        raise TicketError("Escolha um equipamento sob sua responsabilidade.")
    now = timezone.now()
    ticket = Ticket.objects.create(
        code=_next_code(timezone.localtime(now).year),
        title=title,
        description=description,
        category=category,
        impact=impact,
        urgency=urgency,
        priority=calculate_priority(impact, urgency),
        requester=requester,
        unit_id=requester.unit_id,
        equipment=equipment,
        opened_at=now,
    )
    sla.retarget(ticket)
    ticket.save()
    _log(ticket, requester, Field.STATUS, "", Status.NEW)
    _attach(ticket, requester, files)
    return ticket


@transaction.atomic
def assume(*, ticket: Ticket, user: User) -> Ticket:
    ticket = _begin(ticket, user, Action.ASSUME)
    _set_technician(ticket, user, user)
    _set_status(ticket, user, Status.IN_PROGRESS)
    return ticket


@transaction.atomic
def assign(*, ticket: Ticket, user: User, technician: User) -> Ticket:
    ticket = _begin(ticket, user, Action.ASSIGN)
    if not policies.assignable_technicians().filter(pk=technician.pk).exists():
        raise TicketError("Escolha alguém ativo da equipe técnica.")
    _set_technician(ticket, user, technician)
    return ticket


@transaction.atomic
def change_status(*, ticket: Ticket, user: User, action: str, note: str = "") -> Ticket:
    ticket = _begin(ticket, user, action)
    if action == Action.CANCEL and not note.strip():
        raise TicketError("Informe o motivo do cancelamento.")
    _set_status(ticket, user, TARGET_STATUS[action], note.strip())
    return ticket


@transaction.atomic
def classify(*, ticket: Ticket, user: User, impact: str, urgency: str) -> Ticket:
    ticket = _begin(ticket, user, Action.CLASSIFY)
    _set_field(ticket, user, Field.IMPACT, Level(impact))
    _set_field(ticket, user, Field.URGENCY, Level(urgency))
    # A prioridade definida pelo supervisor prevalece sobre a matriz.
    if not ticket.priority_overridden:
        _set_field(ticket, user, Field.PRIORITY, calculate_priority(impact, urgency))
    ticket.save()
    return ticket


@transaction.atomic
def link_equipment(*, ticket: Ticket, user: User, asset_tag: str) -> Ticket:
    ticket = _begin(ticket, user, Action.LINK_EQUIPMENT)
    equipment = None
    if asset_tag := asset_tag.strip():
        equipment = Equipment.objects.filter(
            asset_tag__iexact=asset_tag, unit=ticket.unit_id
        ).first()
        if equipment is None:
            raise TicketError(f"Nenhum equipamento {asset_tag} na unidade do chamado.")
    if ticket.equipment != equipment:
        old, new = (item.asset_tag if item else "" for item in (ticket.equipment, equipment))
        ticket.equipment = equipment
        ticket.save()
        _log(ticket, user, Field.EQUIPMENT, old, new)
    return ticket


@transaction.atomic
def override_priority(*, ticket: Ticket, user: User, priority: str, reason: str) -> Ticket:
    ticket = _begin(ticket, user, Action.OVERRIDE_PRIORITY)
    if not reason.strip():
        raise TicketError("Justifique a mudança de prioridade.")
    _set_field(ticket, user, Field.PRIORITY, Priority(priority), reason.strip())
    ticket.priority_overridden = True
    ticket.save()
    return ticket


@transaction.atomic
def add_comment(
    *,
    ticket: Ticket,
    author: User,
    body: str,
    is_internal: bool = False,
    files: Iterable[File] = (),
) -> Comment:
    ticket = _begin(ticket, author, Action.ADD_NOTE if is_internal else Action.COMMENT)
    comment = Comment.objects.create(
        ticket=ticket, author=author, body=body, is_internal=is_internal
    )
    _attach(ticket, author, files, comment)
    is_team_reply = policies.is_team(author, ticket) and author.pk != ticket.requester_id
    if not is_internal and is_team_reply and ticket.first_response_at is None:
        ticket.first_response_at = comment.created_at
        ticket.save()
    return comment


@transaction.atomic
def rate(*, ticket: Ticket, user: User, score: int, comment: str = "") -> Ticket:
    ticket = _begin(ticket, user, Action.RATE)
    Rating.objects.create(ticket=ticket, score=score, comment=comment.strip())
    return ticket


def close_resolved_tickets() -> int:
    """Fecha os resolvidos cujo prazo para reabrir acabou. Devolve quantos fechou."""
    closed = 0
    for pk in Ticket.objects.filter(status=Status.RESOLVED).values_list("pk", flat=True):
        with transaction.atomic():
            ticket = Ticket.objects.select_for_update().get(pk=pk)
            # Relido com o lock: o solicitante pode ter reaberto ou confirmado nesse meio-tempo.
            if ticket.status == Status.RESOLVED and not state_allows(Action.REOPEN, ticket):
                _set_status(ticket, None, Status.CLOSED, AUTO_CLOSE_NOTE)
                closed += 1
    return closed


def send_sla_alerts() -> int:
    """Avisa uma vez cada prazo que entrou em risco ou venceu. Devolve quantos avisos."""
    alert = [SLANotification.Situation.AT_RISK, SLANotification.Situation.BREACHED]
    tickets = sla.with_sla(Ticket.objects.exclude(status__in=INACTIVE)).filter(
        Q(resolution_sla__in=alert) | Q(first_response_at=None, response_sla__in=alert)
    )
    sent = 0
    for ticket in tickets.select_related("technician"):
        for kind in SLANotification.Kind:
            situation = getattr(ticket, f"{kind}_sla")
            if situation not in alert or (
                kind == SLANotification.Kind.RESPONSE and ticket.first_response_at
            ):
                continue
            # Se o e-mail falhar, o registro é desfeito e a próxima rodada tenta de novo.
            with transaction.atomic():
                _, created = SLANotification.objects.get_or_create(
                    ticket=ticket, kind=kind, situation=situation
                )
                if created:
                    emails.send_sla_alert(ticket, kind, situation)
                    sent += 1
    return sent


def _next_code(year: int) -> str:
    TicketCounter.objects.get_or_create(year=year)
    # O lock faz a segunda abertura simultânea esperar a primeira terminar.
    counter = TicketCounter.objects.select_for_update().get(year=year)
    counter.last_number += 1
    counter.save()
    return f"CH-{year}-{counter.last_number:05d}"


def _begin(ticket: Ticket, user: User, action: str) -> Ticket:
    """Trava o chamado, relê do banco e confere permissão e situação."""
    ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
    if not policies.has_permission(user, action, ticket):
        raise PermissionDenied
    if not state_allows(action, ticket):
        if action == Action.RATE and ticket.status == Status.CLOSED:
            raise InvalidTransitionError("Este chamado já foi avaliado.")
        if action == Action.REOPEN and ticket.status == Status.RESOLVED:
            raise InvalidTransitionError(
                f"O prazo de {REOPEN_BUSINESS_DAYS} dias úteis para reabrir terminou."
            )
        raise InvalidTransitionError(
            f"Não é possível {Action(action).label.lower()}: "
            f"o chamado está como {ticket.get_status_display()}."
        )
    return ticket


def _set_status(ticket: Ticket, user: User | None, status: str, note: str = "") -> None:
    if status not in TRANSITIONS[ticket.status]:
        raise InvalidTransitionError(
            f"O chamado não pode ir de {ticket.get_status_display()} para {Status(status).label}."
        )
    now = timezone.now()
    if ticket.status in PAUSED:
        ticket.pauses.filter(ended_at=None).update(ended_at=now)
        sla.refresh_deadlines(ticket)
    if status in PAUSED:
        TicketPause.objects.create(ticket=ticket, started_at=now)
    if status == Status.RESOLVED:
        ticket.resolved_at = now
    elif status == Status.REOPENED:
        ticket.resolved_at = None
    elif status == Status.CLOSED:
        ticket.closed_at = now
        # Só depois de gravado: o worker precisa achar o chamado já fechado.
        transaction.on_commit(partial(tasks.send_survey.delay, ticket.pk))
    _set_field(ticket, user, Field.STATUS, status, note)
    ticket.save()


def _set_technician(ticket: Ticket, user: User, technician: User) -> None:
    if ticket.technician_id == technician.pk:
        return
    old = str(ticket.technician or "")
    ticket.technician = technician
    ticket.save()
    _log(ticket, user, Field.TECHNICIAN, old, str(technician))


def _set_field(ticket: Ticket, user: User | None, field: str, value: str, note: str = "") -> None:
    old = getattr(ticket, field)
    if old == value:
        return
    setattr(ticket, field, value)
    if field == Field.PRIORITY:
        sla.retarget(ticket)
    _log(ticket, user, field, old, value, note)


def _log(ticket: Ticket, user: User | None, field: str, old: str, new: str, note: str = "") -> None:
    TicketEvent.objects.create(
        ticket=ticket, actor=user, field=field, old_value=old, new_value=new, note=note
    )


def _attach(
    ticket: Ticket, user: User, files: Iterable[File], comment: Comment | None = None
) -> None:
    for file in files:
        validate_attachment(file)
        Attachment.objects.create(
            ticket=ticket,
            comment=comment,
            uploaded_by=user,
            file=file,
            original_name=file.name[-255:],
        )
