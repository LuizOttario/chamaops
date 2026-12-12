"""Tarefas do Celery. Só chamam os serviços, que também rodam por comando (cron)."""

from celery import shared_task

from . import emails, services
from .models import Ticket


# OSError cobre falhas de SMTP e de rede: tenta de novo, esperando cada vez mais.
@shared_task(autoretry_for=(OSError,), retry_backoff=True, max_retries=5)
def send_survey(ticket_id: int) -> None:
    emails.send_survey(Ticket.objects.select_related("requester").get(pk=ticket_id))


@shared_task
def send_sla_alerts() -> int:
    return services.send_sla_alerts()


@shared_task
def close_resolved_tickets() -> int:
    return services.close_resolved_tickets()
