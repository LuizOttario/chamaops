"""Cálculo de prazos em horas de expediente.

Só datas entram e saem: nada aqui conhece banco, chamado ou usuário.
"""

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

RISK_RATIO = 0.8

Interval = tuple[datetime, datetime]


class Situation(StrEnum):
    ON_TRACK = "on_track"
    AT_RISK = "at_risk"
    BREACHED = "breached"


@dataclass(frozen=True)
class Calendar:
    hours: Mapping[int, tuple[time, time]]  # dia da semana (segunda = 0) -> início e fim
    holidays: frozenset[date]
    timezone: ZoneInfo

    def __post_init__(self) -> None:
        if not self.hours:
            raise ValueError("O calendário precisa de ao menos um dia de expediente.")

    def is_business_day(self, day: date) -> bool:
        return day.weekday() in self.hours and day not in self.holidays

    def shift(self, day: date) -> Interval | None:
        """Início e fim do expediente no dia, em UTC."""
        if not self.is_business_day(day):
            return None
        start, end = self.hours[day.weekday()]
        return (
            datetime.combine(day, start, self.timezone).astimezone(UTC),
            datetime.combine(day, end, self.timezone).astimezone(UTC),
        )

    def add_business_days(self, day: date, amount: int) -> date:
        while amount:
            day += timedelta(days=1)
            amount -= self.is_business_day(day)
        return day


def deadline(
    start: datetime, amount: timedelta, calendar: Calendar, pauses: Iterable[Interval] = ()
) -> datetime:
    """Momento em que `amount` de expediente terá passado desde `start`."""
    remaining = amount
    for begin, end in _working_intervals(start, calendar, pauses):
        if end - begin >= remaining:
            return begin + remaining
        remaining -= end - begin
    raise AssertionError("_working_intervals não termina")


def elapsed(
    start: datetime, until: datetime, calendar: Calendar, pauses: Iterable[Interval] = ()
) -> timedelta:
    """Tempo de expediente entre `start` e `until`, sem as pausas."""
    total = timedelta()
    for begin, end in _working_intervals(start, calendar, pauses):
        if begin >= until:
            break
        total += min(end, until) - begin
    return total


def situation(moment: datetime, risk_at: datetime, due_at: datetime) -> Situation:
    if moment > due_at:
        return Situation.BREACHED
    if moment >= risk_at:
        return Situation.AT_RISK
    return Situation.ON_TRACK


def _working_intervals(
    start: datetime, calendar: Calendar, pauses: Iterable[Interval]
) -> Iterator[Interval]:
    """Trechos em que o relógio corre, de `start` em diante. Não termina."""
    pauses = sorted(pauses)
    day = start.astimezone(calendar.timezone).date()
    while True:
        if shift := calendar.shift(day):
            cursor, closing = max(shift[0], start), shift[1]
            for pause_start, pause_end in pauses:
                if pause_start >= closing:
                    break
                if pause_start > cursor:
                    yield cursor, pause_start
                cursor = max(cursor, pause_end)
            if cursor < closing:
                yield cursor, closing
        day += timedelta(days=1)
