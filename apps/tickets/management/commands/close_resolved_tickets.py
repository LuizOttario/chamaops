from django.core.management.base import BaseCommand

from apps.tickets import services


class Command(BaseCommand):
    help = "Fecha os chamados resolvidos cujo prazo para reabrir acabou. Para o cron."

    def handle(self, *args, **options) -> None:
        self.stdout.write(f"{services.close_resolved_tickets()} chamado(s).")
