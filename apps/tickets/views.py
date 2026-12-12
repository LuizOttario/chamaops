from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import FileResponse, Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.core.http import is_htmx
from apps.inventory.policies import visible_equipment

from . import policies, services, sla
from .exceptions import TicketError
from .forms import (
    AssignForm,
    CancelForm,
    ClassifyForm,
    CommentForm,
    LinkEquipmentForm,
    OpenTicketForm,
    OverridePriorityForm,
    QueueFilterForm,
    RateForm,
)
from .models import Attachment, Ticket
from .transitions import PAUSED, Action

PAGE_SIZE = 20
ACTION_FORMS = {
    Action.ASSIGN: AssignForm,
    Action.CLASSIFY: ClassifyForm,
    Action.LINK_EQUIPMENT: LinkEquipmentForm,
    Action.OVERRIDE_PRIORITY: OverridePriorityForm,
    Action.CANCEL: CancelForm,
    Action.RATE: RateForm,
}


def _page(request: HttpRequest, tickets):
    tickets = tickets.select_related("category__parent", "requester", "technician", "unit")
    return Paginator(tickets, PAGE_SIZE).get_page(request.GET.get("page"))


@require_safe
def my_tickets(request: HttpRequest) -> HttpResponse:
    page = _page(request, sla.with_sla(Ticket.objects.filter(requester=request.user)))
    return render(request, "tickets/my_tickets.html", {"page": page, "paused": PAUSED})


@require_safe
def queue(request: HttpRequest) -> HttpResponse:
    if not request.user.is_support:
        raise PermissionDenied
    form = QueueFilterForm(request.GET)
    tickets = sla.with_sla(policies.visible_tickets(request.user))
    page = _page(request, form.apply(tickets, request.user))
    template = "tickets/_table.html" if is_htmx(request) else "tickets/queue.html"
    context = {"page": page, "form": form, "show_requester": True, "paused": PAUSED}
    response = render(request, template, context)
    patch_vary_headers(response, ["HX-Request"])
    return response


@require_http_methods(["GET", "POST"])
def open_ticket(request: HttpRequest) -> HttpResponse:
    form = OpenTicketForm(request.POST or None, request.FILES or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        try:
            ticket = services.open_ticket(requester=request.user, **form.cleaned_data)
        except TicketError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, f"Chamado {ticket.code} aberto.")
            return redirect(ticket)
    return render(request, "tickets/open.html", {"form": form})


@require_safe
def detail(request: HttpRequest, code: str) -> HttpResponse:
    return render(request, "tickets/detail.html", _context(request, code))


@require_POST
def perform(request: HttpRequest, code: str, action: str) -> HttpResponse:
    if action not in Action or action in {Action.COMMENT, Action.ADD_NOTE}:
        raise Http404
    ticket = _get_ticket(request, code)
    form_class = ACTION_FORMS.get(action)
    data = {}
    if form_class:
        form = form_class(request.POST)
        if not form.is_valid():
            return _respond(request, code, error=_first_error(form))
        data = form.cleaned_data
    try:
        match action:
            case Action.ASSUME:
                services.assume(ticket=ticket, user=request.user)
            case Action.ASSIGN:
                services.assign(ticket=ticket, user=request.user, **data)
            case Action.CLASSIFY:
                services.classify(ticket=ticket, user=request.user, **data)
            case Action.LINK_EQUIPMENT:
                services.link_equipment(ticket=ticket, user=request.user, **data)
            case Action.OVERRIDE_PRIORITY:
                services.override_priority(ticket=ticket, user=request.user, **data)
            case Action.RATE:
                services.rate(ticket=ticket, user=request.user, **data)
            case _:
                services.change_status(ticket=ticket, user=request.user, action=action, **data)
    except TicketError as error:
        return _respond(request, code, error=str(error))
    return _respond(request, code)


@require_POST
def comment(request: HttpRequest, code: str) -> HttpResponse:
    ticket = _get_ticket(request, code)
    form = CommentForm(request.POST, request.FILES)
    if not form.is_valid():
        return _respond(request, code, error=_first_error(form), comment_form=form)
    try:
        services.add_comment(ticket=ticket, author=request.user, **form.cleaned_data)
    except TicketError as error:
        return _respond(request, code, error=str(error), comment_form=form)
    return _respond(request, code)


@require_safe
def attachment(request: HttpRequest, pk: int) -> FileResponse:
    found = get_object_or_404(Attachment.objects.select_related("ticket"), pk=pk)
    ticket = _get_ticket(request, found.ticket.code)
    found = get_object_or_404(policies.visible_attachments(request.user, ticket), pk=pk)
    return FileResponse(found.file.open(), as_attachment=True, filename=found.original_name)


def _get_ticket(request: HttpRequest, code: str) -> Ticket:
    tickets = policies.visible_tickets(request.user).select_related(
        "category__parent", "requester", "technician", "unit", "equipment", "rating"
    )
    return get_object_or_404(tickets, code=code)


def _context(request: HttpRequest, code: str, **extra) -> dict:
    ticket = _get_ticket(request, code)
    comments = policies.visible_comments(request.user, ticket).select_related("author")
    timeline = [
        *ticket.events.select_related("actor"),
        *comments.prefetch_related("attachments"),
    ]
    actions = policies.available_actions(request.user, ticket)
    return {
        "ticket": ticket,
        "timeline": sorted(timeline, key=lambda item: item.created_at),
        "can_see_equipment": visible_equipment(request.user)
        .filter(pk=ticket.equipment_id)
        .exists(),
        "deadlines": sla.summary(ticket),
        "is_paused": ticket.status in PAUSED,
        "attachments": ticket.attachments.filter(comment=None),
        "actions": actions,
        "simple_actions": [
            action
            for action in actions
            if action not in ACTION_FORMS and action not in {Action.COMMENT, Action.ADD_NOTE}
        ],
        "form_actions": [
            (action, form_class(initial=_initial(action, ticket), auto_id=f"{action}_%s"))
            for action, form_class in ACTION_FORMS.items()
            if action in actions
        ],
        "comment_form": CommentForm(),
        **extra,
    }


def _initial(action: str, ticket: Ticket) -> dict:
    if action in {Action.CANCEL, Action.RATE}:
        return {}
    return {
        "technician": ticket.technician_id,
        "impact": ticket.impact,
        "urgency": ticket.urgency,
        "priority": ticket.priority,
        "asset_tag": ticket.equipment.asset_tag if ticket.equipment else "",
    }


def _respond(request: HttpRequest, code: str, error: str = "", **extra) -> HttpResponse:
    if is_htmx(request):
        context = _context(request, code, error=error, **extra)
        return render(request, "tickets/_ticket.html", context)
    if error:
        messages.error(request, error)
    return redirect("ticket-detail", code)


def _first_error(form) -> str:
    field, errors = next(iter(form.errors.items()))
    return f"{form.fields[field].label}: {errors[0]}" if field in form.fields else errors[0]
