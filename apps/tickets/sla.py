"""Liga o cálculo de SLA aos chamados."""

from datetime import datetime, timedelta

from django.db import models
from django.db.models import Case, DateTimeField, F, OuterRef, Q, QuerySet, Subquery, Value, When
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.sla import calculator
from apps.sla.calculator import Situation
from apps.sla.calendars import load_calendar
from apps.sla.models import SLAPolicy

from .models import Status, Ticket, TicketPause

KINDS = {"response": _("Primeira resposta"), "resolution": _("Resolução")}


def retarget(ticket: Ticket) -> None:
    """Aplica os prazos da prioridade atual. Não grava."""
    policy = SLAPolicy.objects.filter(priority=ticket.priority).first()
    # Resposta já dada não muda de prazo.
    if ticket.first_response_at is None:
        ticket.response_target_minutes = policy and policy.response_minutes
    ticket.resolution_target_minutes = policy and policy.resolution_minutes
    refresh_deadlines(ticket)


def refresh_deadlines(ticket: Ticket) -> None:
    """Recalcula os vencimentos desde a abertura, descontando as pausas. Não grava."""
    calendar = load_calendar(ticket.unit_id)
    pauses = _finished_pauses(ticket)
    for kind in KINDS:
        minutes = getattr(ticket, f"{kind}_target_minutes")
        risk_at = due_at = None
        if calendar and minutes:
            target = timedelta(minutes=minutes)
            due_at = calculator.deadline(ticket.opened_at, target, calendar, pauses)
            risk_at = calculator.deadline(
                ticket.opened_at, target * calculator.RISK_RATIO, calendar, pauses
            )
        setattr(ticket, f"{kind}_risk_at", risk_at)
        setattr(ticket, f"{kind}_due_at", due_at)


def with_sla(tickets: QuerySet[Ticket]) -> QuerySet[Ticket]:
    """Anota `sla`, a situação do prazo que importa agora, calculada pelo banco."""
    # A situação de resposta só é usada enquanto ela não foi dada; por isso o mesmo momento serve.
    open_pause = TicketPause.objects.filter(ticket=OuterRef("pk"), ended_at=None)
    stopped_or_now = Coalesce(
        "resolved_at",
        Subquery(open_pause.values("started_at")[:1]),
        Value(timezone.now(), DateTimeField()),
    )
    awaiting_response = Q(first_response_at=None)
    worst_first = [
        When(
            Q(resolution_sla=situation) | Q(awaiting_response, response_sla=situation),
            then=Value(situation.value),
        )
        for situation in reversed(Situation)
    ]
    return (
        tickets.annotate(sla_moment=stopped_or_now)
        .annotate(response_sla=_situation("response"), resolution_sla=_situation("resolution"))
        .annotate(
            sla=Case(
                When(status=Status.CANCELLED, then=Value("")),
                *worst_first,
                default=Value(""),
                output_field=models.CharField(),
            )
        )
    )


def _situation(kind: str) -> Case:
    # O mesmo que calculator.situation, em SQL.
    return Case(
        When(**{f"{kind}_due_at": None}, then=Value("")),
        When(sla_moment__gt=F(f"{kind}_due_at"), then=Value(Situation.BREACHED.value)),
        When(sla_moment__gte=F(f"{kind}_risk_at"), then=Value(Situation.AT_RISK.value)),
        default=Value(Situation.ON_TRACK.value),
        output_field=models.CharField(),
    )


def summary(ticket: Ticket) -> list[dict]:
    """Os prazos de um chamado, para a tela de detalhe."""
    calendar = load_calendar(ticket.unit_id)
    if ticket.status == Status.CANCELLED or calendar is None:
        return []
    pauses = _finished_pauses(ticket)
    items = []
    for kind, label in KINDS.items():
        due_at = getattr(ticket, f"{kind}_due_at")
        if due_at is None:
            continue
        target = timedelta(minutes=getattr(ticket, f"{kind}_target_minutes"))
        moment = _clock(ticket, kind)
        spent = calculator.elapsed(ticket.opened_at, moment, calendar, pauses)
        items.append(
            {
                "label": label,
                "due_at": due_at,
                "situation": calculator.situation(
                    moment, getattr(ticket, f"{kind}_risk_at"), due_at
                ),
                "spent": _duration(spent),
                "target": _duration(target),
                "percent": round(spent / target * 100),
                "is_done": ticket.resolved_at is not None
                or (kind == "response" and ticket.first_response_at is not None),
            }
        )
    return items


def _clock(ticket: Ticket, kind: str) -> datetime:
    """Até que momento o relógio deste prazo andou."""
    if kind == "response" and ticket.first_response_at:
        return ticket.first_response_at
    if ticket.resolved_at:
        return ticket.resolved_at
    pause = ticket.pauses.filter(ended_at=None).first()
    return pause.started_at if pause else timezone.now()


def _finished_pauses(ticket: Ticket) -> list[calculator.Interval]:
    return list(ticket.pauses.exclude(ended_at=None).values_list("started_at", "ended_at"))


def _duration(value: timedelta) -> str:
    hours, minutes = divmod(int(value.total_seconds()) // 60, 60)
    if not hours:
        return f"{minutes} min"
    return f"{hours} h {minutes} min" if minutes else f"{hours} h"
