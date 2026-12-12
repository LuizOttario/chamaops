"""Indicadores do painel. As contas são do banco; aqui só se arruma o resultado."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.db.models import Avg, Count, F, Q, QuerySet
from django.db.models.functions import Coalesce, TruncMonth, TruncWeek
from django.utils import timezone

from apps.accounts.models import User
from apps.inventory.models import Equipment
from apps.inventory.policies import visible_equipment
from apps.organization.models import Unit
from apps.sla.calculator import Situation
from apps.tickets.models import Status, Ticket
from apps.tickets.policies import visible_tickets
from apps.tickets.sla import with_sla
from apps.tickets.transitions import INACTIVE

# Até três meses o gráfico é por semana; acima disso, por mês.
WEEKLY_UP_TO_DAYS = 92


@dataclass(frozen=True)
class Scope:
    """Os dados de um usuário, dentro do filtro escolhido."""

    tickets: QuerySet[Ticket]
    equipment: QuerySet[Equipment]
    start: date
    end: date

    @classmethod
    def build(cls, user: User, start: date, end: date, unit: Unit | None = None) -> "Scope":
        tickets = visible_tickets(user).exclude(status=Status.CANCELLED)
        equipment = visible_equipment(user)
        # O supervisor enxerga o que ele mesmo abriu, mas o painel é só da unidade dele.
        if user.role != User.Role.ADMIN:
            tickets = tickets.filter(unit=user.unit_id)
        elif unit:
            tickets, equipment = tickets.filter(unit=unit), equipment.filter(unit=unit)
        return cls(tickets, equipment, start, end)

    def within(self, field: str) -> Q:
        """O campo de data e hora cai no período, com o dia final inteiro."""
        first = datetime.combine(self.start, time.min)
        last = datetime.combine(self.end + timedelta(days=1), time.min)
        return Q(
            **{
                f"{field}__gte": timezone.make_aware(first),
                f"{field}__lt": timezone.make_aware(last),
            }
        )

    @property
    def opened(self) -> QuerySet[Ticket]:
        return self.tickets.filter(self.within("opened_at"))

    @property
    def resolved(self) -> QuerySet[Ticket]:
        return self.tickets.filter(self.within("resolved_at"))


def summary(scope: Scope) -> dict:
    # Como está agora, seja qual for o período.
    now = with_sla(scope.tickets.exclude(status__in=INACTIVE)).aggregate(
        open=Count("pk"),
        at_risk=Count("pk", filter=Q(sla=Situation.AT_RISK)),
        breached=Count("pk", filter=Q(sla=Situation.BREACHED)),
    )
    response = scope.tickets.filter(scope.within("first_response_at")).aggregate(
        value=Avg(F("first_response_at") - F("opened_at"))
    )
    resolved = scope.resolved.aggregate(
        resolution=Avg(F("resolved_at") - F("opened_at")), **_sla_counts()
    )
    csat = scope.tickets.filter(scope.within("rating__created_at")).aggregate(
        value=Avg("rating__score"), count=Count("rating")
    )
    return {
        **now,
        "csat": csat["value"] and round(csat["value"], 1),
        "csat_count": csat["count"],
        "response_hours": _hours(response["value"]),
        "resolution_hours": _hours(resolved["resolution"]),
        "sla_percent": _percent(resolved["on_time"], resolved["with_deadline"]),
    }


def timeline(scope: Scope) -> dict:
    weekly = (scope.end - scope.start).days <= WEEKLY_UP_TO_DAYS
    trunc = TruncWeek if weekly else TruncMonth

    def count(tickets: QuerySet[Ticket], field: str) -> dict[date, int]:
        rows = tickets.order_by().values(bucket=trunc(field)).annotate(total=Count("pk"))
        return {row["bucket"].date(): row["total"] for row in rows}

    opened = count(scope.opened, "opened_at")
    resolved = count(scope.resolved, "resolved_at")
    buckets = _weeks(scope) if weekly else _months(scope)
    return {
        "labels": [f"{day:%d/%m}" if weekly else f"{day:%m/%Y}" for day in buckets],
        "series": [
            {"label": "Abertos", "data": [opened.get(day, 0) for day in buckets]},
            {"label": "Resolvidos", "data": [resolved.get(day, 0) for day in buckets]},
        ],
    }


def sla_by_month(scope: Scope) -> dict:
    rows = (
        scope.resolved.order_by().values(month=TruncMonth("resolved_at")).annotate(**_sla_counts())
    )
    percents = {row["month"].date(): _percent(row["on_time"], row["with_deadline"]) for row in rows}
    months = _months(scope)
    # Mês sem chamado resolvido fica vazio: 0% ou 100% seriam mentira.
    data = [percents.get(month) for month in months]
    return _chart([f"{month:%m/%Y}" for month in months], "SLA cumprido (%)", data)


def categories(scope: Scope) -> dict:
    rows = (
        scope.opened.order_by()
        .values(main=Coalesce("category__parent__name", "category__name"))
        .annotate(total=Count("pk"))
        .order_by("-total", "main")
    )
    return _chart([row["main"] for row in rows], "Chamados abertos", [row["total"] for row in rows])


def technicians(scope: Scope) -> dict:
    resolved = Q(assigned_tickets__in=scope.resolved.order_by().values("pk"))
    people = (
        User.objects.filter(resolved)
        .annotate(
            total=Count("assigned_tickets"),
            average=Avg(F("assigned_tickets__resolved_at") - F("assigned_tickets__opened_at")),
        )
        .order_by("-total", "email")
    )
    return _chart(
        [f"{person} ({person.total})" for person in people],
        "Tempo médio de resolução (horas)",
        [_hours(person.average) for person in people],
    )


def equipment_by_status(scope: Scope) -> dict:
    rows = (
        scope.equipment.order_by()
        .values("status")
        .annotate(total=Count("pk"))
        .order_by("-total", "status")
    )
    return _chart(
        [str(Equipment.Status(row["status"]).label) for row in rows],
        "Equipamentos",
        [row["total"] for row in rows],
    )


def equipment_by_unit(scope: Scope) -> dict:
    rows = (
        scope.equipment.exclude(status=Equipment.Status.DISCARDED)
        .order_by()
        .values("unit__name")
        .annotate(total=Count("pk"))
        .order_by("-total", "unit__name")
    )
    return _chart(
        [row["unit__name"] for row in rows], "Equipamentos", [row["total"] for row in rows]
    )


def top_equipment(scope: Scope) -> dict:
    items = (
        scope.equipment.filter(tickets__in=scope.opened.order_by().values("pk"))
        .annotate(total=Count("tickets"))
        .order_by("-total", "asset_tag")[:10]
    )
    return _chart([str(item) for item in items], "Chamados abertos", [item.total for item in items])


# Nome usado na URL -> indicador.
METRICS: dict[str, Callable[[Scope], dict]] = {
    "summary": summary,
    "timeline": timeline,
    "sla": sla_by_month,
    "categories": categories,
    "technicians": technicians,
    "equipment-status": equipment_by_status,
    "equipment-units": equipment_by_unit,
    "top-equipment": top_equipment,
}


def _sla_counts() -> dict[str, Count]:
    deadline = Q(resolution_due_at__isnull=False)
    return {
        "with_deadline": Count("pk", filter=deadline),
        "on_time": Count("pk", filter=deadline & Q(resolved_at__lte=F("resolution_due_at"))),
    }


def _chart(labels: list[str], label: str, data: list) -> dict:
    return {"labels": labels, "series": [{"label": label, "data": data}]}


def _hours(value: timedelta | None) -> float | None:
    return None if value is None else round(value.total_seconds() / 3600, 1)


def _percent(part: int, whole: int) -> float | None:
    return round(part / whole * 100, 1) if whole else None


def _weeks(scope: Scope) -> list[date]:
    monday = scope.start - timedelta(days=scope.start.weekday())
    weeks = (scope.end - monday).days // 7 + 1
    return [monday + timedelta(weeks=n) for n in range(weeks)]


def _months(scope: Scope) -> list[date]:
    first = scope.start.year * 12 + scope.start.month - 1
    last = scope.end.year * 12 + scope.end.month - 1
    return [date(n // 12, n % 12 + 1, 1) for n in range(first, last + 1)]
