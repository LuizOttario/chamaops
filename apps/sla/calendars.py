from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Q

from .calculator import Calendar
from .models import BusinessHours, Holiday


def load_calendar(unit_id: int) -> Calendar | None:
    """Expediente e feriados que valem para a unidade; None se não há expediente cadastrado."""
    hours = {item.weekday: (item.start, item.end) for item in BusinessHours.objects.all()}
    if not hours:
        return None
    holidays = Holiday.objects.filter(Q(unit=None) | Q(unit=unit_id))
    return Calendar(
        hours=hours,
        holidays=frozenset(holidays.values_list("date", flat=True)),
        timezone=ZoneInfo(settings.TIME_ZONE),
    )
