from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_http_methods, require_safe

from apps.core.http import is_htmx
from apps.tickets.policies import visible_tickets

from . import policies
from .csv_files import export_equipment
from .forms import WARRANTY_DAYS, EquipmentFilterForm, EquipmentForm, warranty_condition
from .models import Equipment
from .services import save_equipment

PAGE_SIZE = 25
RECENT_DAYS = 90


def _equipment(request: HttpRequest):
    if not request.user.is_support:
        raise PermissionDenied
    return policies.visible_equipment(request.user).select_related("unit", "sector", "responsible")


@require_safe
def equipment_list(request: HttpRequest) -> HttpResponse:
    equipment = _equipment(request)
    form = EquipmentFilterForm(request.GET)
    page = Paginator(form.apply(equipment), PAGE_SIZE).get_page(request.GET.get("page"))
    context = {"page": page, "form": form}
    template = "inventory/_table.html"
    if not is_htmx(request):
        template = "inventory/list.html"
        counts = equipment.aggregate(
            **{
                f"in_{days}": Count("pk", filter=warranty_condition(str(days)))
                for days in WARRANTY_DAYS
            }
        )
        context["warranty"] = [(days, counts[f"in_{days}"]) for days in WARRANTY_DAYS]
    response = render(request, template, context)
    patch_vary_headers(response, ["HX-Request"])
    return response


@require_safe
def equipment_export(request: HttpRequest) -> HttpResponse:
    equipment = EquipmentFilterForm(request.GET).apply(_equipment(request))
    return HttpResponse(
        export_equipment(equipment),
        content_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="inventario.csv"'},
    )


@require_safe
def equipment_detail(request: HttpRequest, pk: int) -> HttpResponse:
    equipment = get_object_or_404(_equipment(request), pk=pk)
    since = timezone.now() - timedelta(days=RECENT_DAYS)
    movements = equipment.movements.select_related(
        "actor",
        "from_unit",
        "to_unit",
        "from_sector",
        "to_sector",
        "from_responsible",
        "to_responsible",
    )
    context = {
        "equipment": equipment,
        "movements": movements,
        "tickets": visible_tickets(request.user).filter(equipment=equipment)[:10],
        "recent_tickets": equipment.tickets.filter(opened_at__gte=since).count(),
    }
    return render(request, "inventory/detail.html", context)


@require_http_methods(["GET", "POST"])
def equipment_create(request: HttpRequest) -> HttpResponse:
    _equipment(request)
    return _edit(request, Equipment())


@require_http_methods(["GET", "POST"])
def equipment_edit(request: HttpRequest, pk: int) -> HttpResponse:
    return _edit(request, get_object_or_404(_equipment(request), pk=pk))


def _edit(request: HttpRequest, equipment: Equipment) -> HttpResponse:
    form = EquipmentForm(request.POST or None, instance=equipment, user=request.user)
    if request.method == "POST" and form.is_valid():
        saved = save_equipment(form.save(commit=False), request.user)
        messages.success(request, f"Equipamento {saved.asset_tag} salvo.")
        # Depois de transferido para outra unidade, o técnico deixa de enxergá-lo.
        visible = policies.visible_equipment(request.user).filter(pk=saved.pk).exists()
        return redirect(saved if visible else "equipment-list")
    return render(request, "inventory/form.html", {"form": form, "equipment": equipment})
