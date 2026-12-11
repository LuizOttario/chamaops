from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_safe

from apps.core.http import is_htmx

from .forms import DashboardFilterForm
from .metrics import METRICS, Scope, summary

# (indicador, título, tipo do gráfico, unidade do valor)
CHARTS = [
    ("timeline", "Chamados abertos e resolvidos", "line", ""),
    ("sla", "SLA cumprido por mês", "line", "%"),
    ("categories", "Chamados por categoria", "bar", ""),
    ("technicians", "Tempo médio de resolução por técnico", "bar", " h"),
    ("equipment-status", "Equipamentos por situação", "bar", ""),
    ("equipment-units", "Equipamentos ativos por unidade", "bar", ""),
    ("top-equipment", "Equipamentos com mais chamados", "bar", ""),
]


def _filter(request: HttpRequest) -> DashboardFilterForm:
    if not request.user.can_see_dashboard:
        raise PermissionDenied
    return DashboardFilterForm(request.GET, user=request.user)


@require_safe
def dashboard(request: HttpRequest) -> HttpResponse:
    form = _filter(request)
    context = {"form": form}
    if form.is_valid():
        context["summary"] = summary(Scope.build(request.user, **form.cleaned_data))
        context["charts"] = CHARTS
    template = "dashboard/_content.html" if is_htmx(request) else "dashboard/dashboard.html"
    response = render(request, template, context)
    patch_vary_headers(response, ["HX-Request"])
    return response


@require_safe
def metrics(request: HttpRequest, name: str) -> JsonResponse:
    form = _filter(request)
    if name not in METRICS:
        raise Http404
    if not form.is_valid():
        return JsonResponse({"errors": form.errors}, status=400)
    return JsonResponse(METRICS[name](Scope.build(request.user, **form.cleaned_data)))
