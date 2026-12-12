from django.core.management.base import BaseCommand

from apps.tickets import services


class Command(BaseCommand):
    help = "Manda os alertas de SLA pendentes. Para o cron."

    def handle(self, *args, **options) -> None:
        self.stdout.write(f"{services.send_sla_alerts()} chamado(s).")
