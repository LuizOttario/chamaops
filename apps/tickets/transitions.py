"""O que pode acontecer em cada situação do chamado, sem olhar quem está pedindo."""

from datetime import datetime, timedelta

from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .models import Status, Ticket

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
    CANCEL = "cancel", _("Cancelar chamado")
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


def can_reopen_at(resolved_at: datetime, now: datetime) -> bool:
    # shortcut: não considera feriados, usar o calendário do SLA quando ele existir (Fase 3)
    deadline = timezone.localdate(resolved_at)
    remaining = REOPEN_BUSINESS_DAYS
    while remaining:
        deadline += timedelta(days=1)
        if deadline.weekday() < 5:
            remaining -= 1
    return timezone.localdate(now) <= deadline


def state_allows(action: str, ticket: Ticket) -> bool:
    match action:
        case Action.ASSUME:
            return ticket.status in {Status.NEW, Status.REOPENED}
        case Action.RESUME:
            return ticket.status in {Status.WAITING_USER, Status.WAITING_THIRD_PARTY}
        case Action.ASSIGN | Action.CLASSIFY | Action.OVERRIDE_PRIORITY:
            return ticket.status not in INACTIVE
        case Action.COMMENT | Action.ADD_NOTE:
            return ticket.status not in FINISHED
        case Action.REOPEN:
            return ticket.status == Status.RESOLVED and can_reopen_at(
                ticket.resolved_at, timezone.now()
            )
    return TARGET_STATUS[action] in TRANSITIONS[ticket.status]
