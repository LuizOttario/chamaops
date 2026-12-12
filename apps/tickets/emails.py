"""Os e-mails que o sistema manda sozinho. Quem decide quando mandar são os serviços."""

from django.conf import settings
from django.core.mail import send_mail
from django.db.models import Q
from django.template.loader import render_to_string

from apps.accounts.models import User

from .models import SLANotification, Ticket


def sla_alert_recipients(ticket: Ticket) -> list[str]:
    """O técnico do chamado e os supervisores da unidade."""
    users = User.objects.filter(is_active=True).filter(
        Q(pk=ticket.technician_id) | Q(role=User.Role.SUPERVISOR, unit=ticket.unit_id)
    )
    return list(users.values_list("email", flat=True))


def send_sla_alert(ticket: Ticket, kind: str, situation: str) -> None:
    kind_label = SLANotification.Kind(kind).label
    situation_label = SLANotification.Situation(situation).label.lower()
    _send(
        ticket,
        f"[{ticket.code}] {kind_label}: prazo {situation_label}",
        "tickets/emails/sla_alert.txt",
        sla_alert_recipients(ticket),
        kind=kind_label,
        situation=situation_label,
        due_at=getattr(ticket, f"{kind}_due_at"),
    )


def send_survey(ticket: Ticket) -> None:
    _send(
        ticket,
        f"[{ticket.code}] Como foi o atendimento?",
        "tickets/emails/survey.txt",
        [ticket.requester.email],
    )


def _send(ticket: Ticket, subject: str, template: str, to: list[str], **context) -> None:
    if not to:
        return
    url = settings.SITE_URL.rstrip("/") + ticket.get_absolute_url()
    body = render_to_string(template, {"ticket": ticket, "url": url, **context})
    send_mail(subject, body, None, to)
