from datetime import date, time

import pytest
from django.db import IntegrityError

from apps.organization.tests.factories import UnitFactory
from apps.sla.calendars import load_calendar
from apps.sla.models import BusinessHours, Holiday, SLAPolicy

pytestmark = pytest.mark.django_db


def test_default_settings_come_with_the_system():
    calendar = load_calendar(UnitFactory().pk)
    assert calendar.hours == {weekday: (time(8), time(18)) for weekday in range(5)}
    assert date(2026, 12, 25) in calendar.holidays
    assert str(SLAPolicy.objects.get(priority="P1")) == "P1 Crítica"
    assert list(SLAPolicy.objects.values_list("response_minutes", "resolution_minutes")) == [
        (30, 240),
        (60, 480),
        (240, 1200),
        (480, 3000),
    ]


def test_local_holiday_counts_only_for_its_unit():
    bh, uberlandia = UnitFactory(), UnitFactory()
    holiday = Holiday.objects.create(date=date(2026, 12, 8), name="Padroeira", unit=bh)
    assert holiday.date in load_calendar(bh.pk).holidays
    assert holiday.date not in load_calendar(uberlandia.pk).holidays
    assert str(holiday) == "Padroeira (08/12/2026)"


def test_without_business_hours_there_is_no_calendar():
    BusinessHours.objects.all().delete()
    assert load_calendar(UnitFactory().pk) is None


def test_end_must_be_after_start():
    with pytest.raises(IntegrityError):
        BusinessHours.objects.create(weekday=5, start=time(12), end=time(8))


def test_weekday_is_readable():
    assert str(BusinessHours.objects.get(weekday=0)) == "Segunda-feira"
