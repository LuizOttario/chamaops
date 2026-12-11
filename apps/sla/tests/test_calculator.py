"""Sem banco: o calculador só recebe e devolve datas.

Dezembro de 2026: sexta é 11, segunda é 14 e o Natal cai numa sexta, 25.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from apps.sla.calculator import Calendar, Situation, deadline, elapsed, situation

TZ = ZoneInfo("America/Sao_Paulo")
CALENDAR = Calendar(
    hours={weekday: (time(8), time(18)) for weekday in range(5)},
    holidays=frozenset({date(2026, 12, 25)}),
    timezone=TZ,
)


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=TZ)


def hours(amount):
    return timedelta(hours=amount)


@pytest.mark.parametrize(
    ("start", "amount", "expected"),
    [
        pytest.param(at(11, 9), hours(4), at(11, 13), id="no mesmo dia"),
        pytest.param(at(10, 16), hours(4), at(11, 10), id="passa para o dia seguinte"),
        pytest.param(at(11, 17, 59), hours(0.5), at(14, 8, 29), id="aberto as 17h59 de sexta"),
        pytest.param(at(11, 18), hours(1), at(14, 9), id="aberto no fim do expediente"),
        pytest.param(at(11, 22), hours(1), at(14, 9), id="aberto a noite"),
        pytest.param(at(11, 5), hours(1), at(11, 9), id="aberto de madrugada"),
        pytest.param(at(12, 10), hours(4), at(14, 12), id="aberto no sabado"),
        pytest.param(at(13, 23, 59), hours(4), at(14, 12), id="aberto no domingo"),
        pytest.param(at(24, 16), hours(4), at(28, 10), id="feriado e fim de semana no meio"),
        pytest.param(at(25, 10), hours(1), at(28, 9), id="aberto no feriado"),
        pytest.param(at(14, 8), hours(10), at(14, 18), id="termina no fim do expediente"),
        pytest.param(at(14, 8), hours(50), at(18, 18), id="cinco dias uteis"),
    ],
)
def test_deadline(start, amount, expected):
    assert deadline(start, amount, CALENDAR) == expected


@pytest.mark.parametrize(
    ("start", "until", "expected"),
    [
        pytest.param(at(11, 9), at(11, 13), hours(4), id="no mesmo dia"),
        pytest.param(at(11, 17), at(14, 9), hours(2), id="atravessa o fim de semana"),
        pytest.param(at(24, 17), at(28, 9), hours(2), id="atravessa o feriado"),
        pytest.param(at(12, 9), at(13, 20), hours(0), id="so no fim de semana"),
        pytest.param(at(11, 19), at(11, 23), hours(0), id="so fora do expediente"),
        pytest.param(at(11, 9), at(11, 9), hours(0), id="mesmo instante"),
        pytest.param(at(14, 0), at(18, 23), hours(50), id="semana inteira"),
    ],
)
def test_elapsed(start, until, expected):
    assert elapsed(start, until, CALENDAR) == expected


# Chamado aberto na segunda, 14, às 9h, com 4 horas de prazo.
@pytest.mark.parametrize(
    ("pauses", "due"),
    [
        pytest.param([], at(14, 13), id="sem pausa"),
        pytest.param([(at(14, 10), at(14, 11))], at(14, 14), id="uma pausa"),
        pytest.param(
            [(at(14, 12), at(14, 12, 30)), (at(14, 10), at(14, 11))],
            at(14, 14, 30),
            id="varias pausas fora de ordem",
        ),
        pytest.param(
            [(at(14, 10), at(14, 12)), (at(14, 11), at(14, 13))],
            at(14, 16),
            id="pausas sobrepostas contam uma vez",
        ),
        pytest.param([(at(14, 10), at(15, 10))], at(15, 13), id="pausa atravessa a noite"),
        pytest.param([(at(14, 19), at(14, 23))], at(14, 13), id="pausa fora do expediente"),
        pytest.param([(at(14, 15), at(14, 17))], at(14, 13), id="pausa depois do vencimento"),
        pytest.param([(at(14, 9), at(14, 18))], at(15, 12), id="pausa no dia inteiro"),
        pytest.param([(at(14, 7), at(14, 10))], at(14, 14), id="pausa comeca antes"),
    ],
)
def test_pauses_push_the_deadline(pauses, due):
    assert deadline(at(14, 9), hours(4), CALENDAR, pauses) == due
    # As duas funções têm de concordar: no vencimento, passaram exatas 4 horas.
    assert elapsed(at(14, 9), due, CALENDAR, pauses) == hours(4)


def test_time_spent_stops_during_pause():
    pauses = [(at(14, 10), at(14, 12))]
    assert elapsed(at(14, 9), at(14, 11), CALENDAR, pauses) == hours(1)
    assert elapsed(at(14, 9), at(14, 13), CALENDAR, pauses) == hours(2)


def test_input_in_utc_gives_the_same_result():
    start = at(11, 17, 59).astimezone(UTC)
    assert deadline(start, hours(0.5), CALENDAR) == at(14, 8, 29)


def test_local_date_decides_the_business_day():
    # Segunda às 23h em São Paulo já é terça em UTC.
    assert deadline(at(14, 23), hours(1), CALENDAR) == at(15, 9)


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        (at(14, 11, 59), Situation.ON_TRACK),
        (at(14, 12), Situation.AT_RISK),
        (at(14, 13), Situation.AT_RISK),
        (at(14, 13, 1), Situation.BREACHED),
    ],
)
def test_situation(moment, expected):
    assert situation(moment, risk_at=at(14, 12), due_at=at(14, 13)) == expected


def test_business_days_skip_weekend_and_holiday():
    assert CALENDAR.add_business_days(date(2026, 12, 24), 1) == date(2026, 12, 28)
    assert CALENDAR.add_business_days(date(2026, 12, 11), 5) == date(2026, 12, 18)
    assert CALENDAR.add_business_days(date(2026, 12, 12), 5) == date(2026, 12, 18)


def test_calendar_without_hours_is_rejected():
    with pytest.raises(ValueError, match="ao menos um dia"):
        Calendar(hours={}, holidays=frozenset(), timezone=TZ)
