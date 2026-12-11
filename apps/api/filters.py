from django.utils.translation import gettext_lazy as _
from django_filters import rest_framework as filters

from apps.inventory.models import Equipment, Movement
from apps.sla.calculator import Situation
from apps.tickets.models import Status, Ticket


class TicketFilter(filters.FilterSet):
    status = filters.MultipleChoiceFilter(choices=Status)
    sla = filters.ChoiceFilter(
        choices=[
            (Situation.ON_TRACK.value, _("No prazo")),
            (Situation.AT_RISK.value, _("Em risco")),
            (Situation.BREACHED.value, _("Violado")),
        ]
    )
    opened_after = filters.DateFilter(field_name="opened_at", lookup_expr="date__gte")
    opened_before = filters.DateFilter(field_name="opened_at", lookup_expr="date__lte")

    class Meta:
        model = Ticket
        fields = ["priority", "category", "unit"]


class EquipmentFilter(filters.FilterSet):
    warranty_before = filters.DateFilter(field_name="warranty_until", lookup_expr="lte")

    class Meta:
        model = Equipment
        fields = ["type", "status", "unit", "sector"]


class MovementFilter(filters.FilterSet):
    equipment = filters.CharFilter(field_name="equipment__asset_tag", lookup_expr="iexact")
    created_after = filters.DateFilter(field_name="created_at", lookup_expr="date__gte")
    created_before = filters.DateFilter(field_name="created_at", lookup_expr="date__lte")

    class Meta:
        model = Movement
        fields = []
