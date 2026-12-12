"""O que pode acontecer em cada situação do chamado, sem olhar quem está pedindo."""

from datetime import datetime

from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.sla.calculator import Calendar
from apps.sla.calendars import load_calendar

from .models import Rating, Status, Ticket

REOPEN_BUSINESS_DAYS = 5

TRANSITIONS: dict[str, set[str]] = {
    Status.NEW: {Status.IN_PROGRESS, Status.CANCELLED},
    Status.IN_PROGRESS: {
        Status.WAITING_USER,
        Status.WAITING_THIRD_PARTY,
        Status.RESOLVED,
        Status.CANCELLED,
    },
    Status.WAITING_USER: {Status.IN_PROGRESS},
    Status.WAITING_THIRD_PARTY: {Status.IN_PROGRESS},
    Status.RESOLVED: {Status.CLOSED, Status.REOPENED},
    Status.REOPENED: {Status.IN_PROGRESS},
    Status.CLOSED: set(),
    Status.CANCELLED: set(),
}

FINISHED = {Status.CLOSED, Status.CANCELLED}
INACTIVE = FINISHED | {Status.RESOLVED}
# Situações em que o relógio do SLA para.
PAUSED = {Status.WAITING_USER, Status.WAITING_THIRD_PARTY, Status.RESOLVED}


class Action(models.TextChoices):
    # Na ordem em que os botões aparecem; o primeiro disponível ganha destaque.
    ASSUME = "assume", _("Assumir")
    ASSIGN = "assign", _("Atribuir")
    RESUME = "resume", _("Retomar atendimento")
    RESOLVE = "resolve", _("Resolver")
    WAIT_USER = "wait-user", _("Aguardar usuário")
    WAIT_THIRD_PARTY = "wait-third-party", _("Aguardar terceiro")
    CLOSE = "close", _("Confirmar solução")
    REOPEN = "reopen", _("Reabrir")
    RATE = "rate", _("Avaliar atendimento")
    CANCEL = "cancel", _("Cancelar chamado")
    LINK_EQUIPMENT = "link-equipment", _("Vincular equipamento")
    CLASSIFY = "classify", _("Corrigir classificação")
    OVERRIDE_PRIORITY = "override-priority", _("Definir prioridade")
    COMMENT = "comment", _("Comentar")
    ADD_NOTE = "add-note", _("Escrever nota interna")


# Ações que só mudam a situação, e para qual.
TARGET_STATUS = {
    Action.RESUME: Status.IN_PROGRESS,
    Action.WAIT_USER: Status.WAITING_USER,
    Action.WAIT_THIRD_PARTY: Status.WAITING_THIRD_PARTY,
    Action.RESOLVE: Status.RESOLVED,
    Action.REOPEN: Status.REOPENED,
    Action.CLOSE: Status.CLOSED,
    Action.CANCEL: Status.CANCELLED,
}


def can_reopen_at(resolved_at: datetime, now: datetime, calendar: Calendar | None) -> bool:
    if calendar is None:
        return True
    last_day = calendar.add_business_days(timezone.localdate(resolved_at), REOPEN_BUSINESS_DAYS)
    return timezone.localdate(now) <= last_day


def state_allows(action: str, ticket: Ticket) -> bool:
    match action:
        case Action.ASSUME:
            return ticket.status in {Status.NEW, Status.REOPENED}
        case Action.RESUME:
            return ticket.status in {Status.WAITING_USER, Status.WAITING_THIRD_PARTY}
        case Action.ASSIGN | Action.CLASSIFY | Action.OVERRIDE_PRIORITY | Action.LINK_EQUIPMENT:
            return ticket.status not in INACTIVE
        case Action.COMMENT | Action.ADD_NOTE:
            return ticket.status not in FINISHED
        case Action.RATE:
            return (
                ticket.status == Status.CLOSED and not Rating.objects.filter(ticket=ticket).exists()
            )
        case Action.REOPEN:
            return ticket.status == Status.RESOLVED and can_reopen_at(
                ticket.resolved_at, timezone.now(), load_calendar(ticket.unit_id)
            )
    return TARGET_STATUS[action] in TRANSITIONS[ticket.status]
