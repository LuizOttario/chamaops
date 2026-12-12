from datetime import date, datetime, timedelta

import pytest
from django.utils import timezone
from freezegun import freeze_time

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.dashboard.metrics import METRICS, Scope
from apps.inventory.models import Equipment
from apps.inventory.tests.factories import EquipmentFactory
from apps.organization.tests.factories import UnitFactory
from apps.tickets.models import Rating, Status
from apps.tickets.tests.factories import CategoryFactory, TicketFactory

pytestmark = pytest.mark.django_db

START, END = date(2026, 1, 1), date(2026, 3, 31)


def at(month, day, hour=12, minute=0):
    return timezone.make_aware(datetime(2026, month, day, hour, minute))


@pytest.fixture
def admin():
    return UserFactory(role=User.Role.ADMIN)


@pytest.fixture
def metric(admin):
    def get(name, user=admin, start=START, end=END, unit=None):
        return METRICS[name](Scope.build(user, start, end, unit))

    return get


def solved(opened, resolved, **kwargs):
    return TicketFactory(opened_at=opened, resolved_at=resolved, status=Status.RESOLVED, **kwargs)


# Quem vê o quê


def test_supervisor_sees_only_own_unit(metric):
    supervisor = UserFactory(role=User.Role.SUPERVISOR)
    TicketFactory(requester__unit=supervisor.unit)
    # Aberto pelo próprio supervisor, quando era de outra unidade.
    TicketFactory(requester=supervisor, unit=UnitFactory())
    TicketFactory()
    EquipmentFactory(unit=supervisor.unit)
    EquipmentFactory()
    assert metric("summary", supervisor)["open"] == 1
    assert metric("equipment-units", supervisor)["labels"] == [supervisor.unit.name]


def test_supervisor_without_unit_sees_nothing(metric):
    TicketFactory()
    supervisor = UserFactory(role=User.Role.SUPERVISOR, unit=None)
    assert metric("summary", supervisor)["open"] == 0


def test_admin_sees_everything_or_one_unit(metric):
    ticket = TicketFactory()
    TicketFactory()
    assert metric("summary")["open"] == 2
    assert metric("summary", unit=ticket.unit)["open"] == 1


# Cards


@freeze_time("2026-02-10 15:00")
def test_summary_counts_active_tickets_by_sla(metric):
    now = timezone.now()
    hour = timedelta(hours=1)
    for risk_at, due_at in [
        (now + hour, now + 2 * hour),  # no prazo
        (now - hour, now + hour),  # em risco
        (now - 2 * hour, now - hour),  # violado
    ]:
        TicketFactory(
            resolution_risk_at=risk_at, resolution_due_at=due_at, opened_at=now - 3 * hour
        )
    for status in [Status.RESOLVED, Status.CLOSED, Status.CANCELLED]:
        TicketFactory(status=status)
    result = metric("summary")
    assert (result["open"], result["at_risk"], result["breached"]) == (3, 1, 1)


def test_summary_averages(metric):
    solved(at(2, 2, 8), at(2, 2, 10), first_response_at=at(2, 2, 8, 30))
    solved(at(2, 2, 8), at(2, 2, 14), first_response_at=at(2, 2, 9, 30))
    solved(at(5, 2, 8), at(5, 9, 8), first_response_at=at(5, 5))  # fora do período
    result = metric("summary")
    assert result["response_hours"] == 1.0
    assert result["resolution_hours"] == 4.0


def test_summary_sla_ignores_tickets_without_deadline(metric):
    solved(at(2, 1), at(2, 2), resolution_due_at=at(2, 3))
    solved(at(2, 1), at(2, 3), resolution_due_at=at(2, 3))  # no último instante
    solved(at(2, 1), at(2, 4), resolution_due_at=at(2, 3))
    solved(at(2, 1), at(2, 4))
    assert metric("summary")["sla_percent"] == 66.7


def test_summary_without_data(metric):
    result = metric("summary")
    assert result["response_hours"] is result["resolution_hours"] is result["sla_percent"] is None


# Gráficos


def test_timeline_by_week_includes_empty_weeks(metric):
    TicketFactory(opened_at=at(1, 5))
    solved(at(1, 5), at(1, 20))
    result = metric("timeline", start=date(2026, 1, 7), end=date(2026, 1, 25))
    assert result["labels"] == ["05/01", "12/01", "19/01"]
    # Os dois foram abertos antes do dia 7, fora do período.
    assert [series["data"] for series in result["series"]] == [[0, 0, 0], [0, 0, 1]]


def test_timeline_by_month(metric):
    TicketFactory(opened_at=at(1, 5))
    solved(at(1, 5), at(4, 20))
    result = metric("timeline", end=date(2026, 5, 31))
    assert result["labels"] == ["01/2026", "02/2026", "03/2026", "04/2026", "05/2026"]
    assert [series["data"] for series in result["series"]] == [[2, 0, 0, 0, 0], [0, 0, 0, 1, 0]]


def test_period_includes_the_whole_last_day_in_local_time(metric):
    TicketFactory(opened_at=at(3, 31, 23, 59))  # em UTC já é abril
    TicketFactory(opened_at=at(4, 1, 0, 0))
    assert metric("categories")["series"][0]["data"] == [1]


def test_cancelled_tickets_do_not_count(metric):
    TicketFactory(opened_at=at(1, 5), status=Status.CANCELLED)
    assert metric("categories")["labels"] == []


def test_sla_by_month_leaves_empty_months_blank(metric):
    solved(at(1, 5), at(1, 6), resolution_due_at=at(1, 7))
    solved(at(1, 5), at(1, 8), resolution_due_at=at(1, 7))
    solved(at(3, 5), at(3, 6), resolution_due_at=at(3, 7))
    result = metric("sla")
    assert result["labels"] == ["01/2026", "02/2026", "03/2026"]
    assert result["series"][0]["data"] == [50.0, None, 100.0]


def test_categories_are_grouped_by_the_main_one(metric):
    vehicles = CategoryFactory(name="Frota")
    for category in [vehicles, CategoryFactory(parent=vehicles), CategoryFactory(name="Portaria")]:
        TicketFactory(opened_at=at(1, 5), category=category)
    result = metric("categories")
    assert result["labels"] == ["Frota", "Portaria"]
    assert result["series"][0]["data"] == [2, 1]


def test_technicians(metric):
    bia = UserFactory(role=User.Role.TECHNICIAN, first_name="Bia", last_name="Reis")
    solved(at(1, 5, 8), at(1, 5, 10), technician=bia)
    solved(at(1, 5, 8), at(1, 5, 11), technician=bia)
    solved(at(5, 5, 8), at(5, 9, 8), technician=bia)  # fora do período
    solved(at(1, 5, 8), at(1, 5, 12))  # sem técnico
    UserFactory(role=User.Role.TECHNICIAN)
    result = metric("technicians")
    assert result["labels"] == ["Bia Reis (2)"]
    assert result["series"][0]["data"] == [2.5]


def test_equipment(metric):
    unit = UnitFactory(name="Matriz")
    EquipmentFactory.create_batch(2, unit=unit)
    EquipmentFactory(unit=unit, status=Equipment.Status.DISCARDED)
    status = metric("equipment-status")
    assert status["labels"] == ["Em uso", "Descartado"]
    assert status["series"][0]["data"] == [2, 1]
    units = metric("equipment-units")
    assert (units["labels"], units["series"][0]["data"]) == (["Matriz"], [2])


def test_top_equipment_counts_only_the_period(metric):
    worst, other, unused = EquipmentFactory.create_batch(3)
    for _ in range(2):
        TicketFactory(equipment=worst, opened_at=at(1, 5))
    TicketFactory(equipment=other, opened_at=at(1, 5))
    TicketFactory.create_batch(3, equipment=other, opened_at=at(6, 5))
    result = metric("top-equipment")
    assert result["labels"] == [str(worst), str(other)]
    assert result["series"][0]["data"] == [2, 1]


def test_top_equipment_stops_at_ten(metric):
    for _ in range(12):
        TicketFactory(equipment=EquipmentFactory(), opened_at=at(1, 5))
    assert len(metric("top-equipment")["labels"]) == 10


# Desempenho


@pytest.mark.parametrize(
    ("name", "queries"),
    [(name, {"summary": 4, "timeline": 2}.get(name, 1)) for name in METRICS],
)
def test_queries_do_not_grow_with_the_data(metric, django_assert_num_queries, name, queries):
    for _ in range(8):
        solved(
            at(1, 5),
            at(1, 6),
            resolution_due_at=at(1, 7),
            technician=UserFactory(role=User.Role.TECHNICIAN),
            equipment=EquipmentFactory(),
        )
    with django_assert_num_queries(queries):
        metric(name)


def test_summary_csat_averages_ratings_answered_in_period(metric):
    for score, answered in [(5, at(2, 3)), (4, at(2, 4)), (1, at(5, 1))]:
        Rating.objects.create(ticket=solved(at(2, 1), at(2, 2)), score=score, created_at=answered)
    result = metric("summary")
    assert (result["csat"], result["csat_count"]) == (4.5, 2)
    assert metric("summary", start=date(2026, 6, 1), end=date(2026, 6, 30))["csat"] is None
