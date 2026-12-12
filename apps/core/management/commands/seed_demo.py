"""Popula um banco vazio com uma empresa fictícia e seis meses de chamados.

O histórico é gerado pelos mesmos serviços das telas, com o relógio voltado no tempo
(freezegun). Assim prazos, eventos e indicadores saem como sairiam no uso real.
"""

import random
from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from freezegun import freeze_time

from apps.accounts.models import User
from apps.inventory.models import Equipment
from apps.inventory.services import save_equipment
from apps.organization.models import Sector, Unit
from apps.sla.models import Holiday
from apps.tickets import services, tasks
from apps.tickets.models import Category, Level, Ticket
from apps.tickets.transitions import Action

DAYS = 180
RECENT_DAYS = 7
TICKETS_PER_UNIT = 55
UNITS = {"Matriz São Paulo": "sp", "Filial Campinas": "cps", "Filial Curitiba": "cwb"}
SECTORS = ["Financeiro", "Comercial", "Recursos Humanos", "Operações", "Jurídico"]
FIRST_NAMES = [
    "Ana", "Bruno", "Carla", "Diego", "Elisa", "Fábio", "Gabriela", "Hugo", "Isabela", "João",
    "Karina", "Lucas", "Marina", "Nelson", "Olívia", "Paulo", "Renata", "Sérgio", "Tatiana",
    "Vítor", "Yara", "Caio", "Débora", "Rafael", "Sílvia", "Otávio", "Luana", "Mateus",
]  # fmt: skip
LAST_NAMES = ["Silva", "Souza", "Lima", "Costa", "Pereira", "Almeida", "Rocha", "Martins"]
NATIONAL_HOLIDAYS = [
    (1, 1),
    (4, 21),
    (5, 1),
    (9, 7),
    (10, 12),
    (11, 2),
    (11, 15),
    (11, 20),
    (12, 25),
]
# Título e descrição por subcategoria.
PROBLEMS = {
    "Internet": ("Sem internet no setor", "Ninguém do setor consegue acessar sites desde cedo."),
    "Wi-Fi": ("Wi-Fi caindo na sala de reunião", "A conexão cai a cada poucos minutos."),
    "VPN": ("VPN não conecta em casa", "Aparece erro de autenticação ao conectar."),
    "Não imprime": ("Impressora não imprime", "Os documentos ficam parados na fila."),
    "Suprimentos": ("Toner acabando", "A impressora avisa que o toner está no fim."),
    "Redefinir senha": ("Senha do sistema expirou", "Não consigo entrar no ERP."),
    "Novo acesso": ("Acesso à pasta do financeiro", "Preciso ler os relatórios mensais."),
    "Computador": ("Computador muito lento", "Demora vários minutos para abrir o sistema."),
    "Periféricos": ("Mouse sem fio parou", "Troquei a pilha e continua sem funcionar."),
    "Erro": ("Planilha fecha sozinha", "O programa fecha ao abrir arquivos grandes."),
    "Instalação": ("Instalar leitor de PDF", "Preciso assinar documentos digitalmente."),
}
REPLIES = [
    "Estou verificando, já te retorno.",
    "Pode reiniciar o equipamento e testar de novo?",
    "Encontrei a causa, aplicando a correção.",
]
NOTES = ["Mesmo problema da semana passada, ver chamado anterior.", "Pedi peça ao fornecedor."]
THANKS = ["Funcionou, obrigado!", "Resolvido, valeu.", "Tudo certo agora."]


class Command(BaseCommand):
    help = "Cria dados fictícios de demonstração num banco sem chamados."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--password", default="chamaops-demo", help="Senha de todos.")
        parser.add_argument("--seed", type=int, default=7, help="Mesma semente, mesmos dados.")

    def handle(self, *args, password: str, seed: int, **options) -> None:
        if Ticket.objects.exists():
            raise CommandError("O banco já tem chamados. O seed_demo só roda num banco vazio.")
        self.random = random.Random(seed)  # noqa: S311  dados fictícios, não segredo
        self.now = timezone.now()
        self.password = password
        # Sem isto, cada chamado fechado mandaria uma pesquisa de satisfação de verdade.
        with patch.object(tasks.send_survey, "delay"), transaction.atomic():
            with freeze_time(self.now - timedelta(days=DAYS + 10)) as clock:
                self.clock = clock
                self._holidays()
                self._people()
                self._equipment()
                self._tickets()
            services.close_resolved_tickets()
        self.stdout.write(
            f"{Ticket.objects.count()} chamados, {Equipment.objects.count()} equipamentos e "
            f"{User.objects.count()} usuários."
        )

    # Pessoas, lugares e equipamentos

    def _holidays(self) -> None:
        for year in {self.now.year - 1, self.now.year}:
            for month, day in NATIONAL_HOLIDAYS:
                Holiday.objects.get_or_create(
                    date=date(year, month, day), unit=None, defaults={"name": "Feriado nacional"}
                )

    def _people(self) -> None:
        sectors = [Sector.objects.create(name=name) for name in SECTORS]
        names = iter(self.random.sample(FIRST_NAMES, len(FIRST_NAMES)))
        self._user(
            "admin@example.com",
            next(names),
            User.Role.ADMIN,
            None,
            is_staff=True,
            is_superuser=True,
        )
        self.units = {}
        for name, slug in UNITS.items():
            unit = Unit.objects.create(name=name)

            def user(prefix, role, unit=unit, slug=slug, **extra):
                return self._user(f"{prefix}.{slug}@example.com", next(names), role, unit, **extra)

            self.units[unit] = {
                "supervisor": user("supervisor", User.Role.SUPERVISOR),
                "technicians": [user(f"tecnico{n}", User.Role.TECHNICIAN) for n in (1, 2)],
                "requesters": [
                    user(f"usuario{n}", User.Role.REQUESTER, sector=self.random.choice(sectors))
                    for n in range(1, 6)
                ],
            }
        curitiba = Unit.objects.get(name="Filial Curitiba")
        Holiday.objects.create(date=date(self.now.year, 9, 8), unit=curitiba, name="Padroeira")

    def _user(self, email, first_name, role, unit, **extra) -> User:
        return User.objects.create_user(
            email=email,
            password=self.password,
            first_name=first_name,
            last_name=self.random.choice(LAST_NAMES),
            role=role,
            unit=unit,
            **extra,
        )

    def _equipment(self) -> None:
        today = self.now.date()
        number = 0
        for unit, people in self.units.items():
            owners = people["requesters"] + people["technicians"]
            items = [(Equipment.Type.NOTEBOOK, "Dell", "Latitude 5440", owner) for owner in owners]
            items += [
                (Equipment.Type.PRINTER, "HP", "LaserJet M428", None),
                (Equipment.Type.SWITCH, "Cisco", "CBS250-24", None),
                (Equipment.Type.ACCESS_POINT, "Ubiquiti", "U6 Lite", None),
                (Equipment.Type.UPS, "SMS", "Station II", None),
            ]
            for type_, brand, model, owner in items:
                number += 1
                bought = today - timedelta(days=self.random.randint(200, 1500))
                equipment = Equipment(
                    asset_tag=f"PAT-{number:04d}",
                    type=type_,
                    brand=brand,
                    model=model,
                    serial_number=f"SN{self.random.randint(10**7, 10**8)}",
                    hostname=f"{UNITS[unit.name]}-{type_[:3]}-{number:03d}",
                    unit=unit,
                    sector=owner.sector if owner else None,
                    responsible=owner,
                    purchased_on=bought,
                    warranty_until=bought + timedelta(days=self.random.choice([365, 730, 1095])),
                )
                equipment.full_clean()
                save_equipment(equipment, None)
        # Algumas idas para a manutenção no meio do período, para o histórico do inventário.
        self.clock.move_to(self.now - timedelta(days=DAYS // 2))
        for equipment in self.random.sample(list(Equipment.objects.order_by("pk")), 6):
            equipment.status = Equipment.Status.MAINTENANCE
            save_equipment(equipment, None)

    # Chamados

    def _tickets(self) -> None:
        categories = list(Category.objects.exclude(parent=None).order_by("pk"))
        steps = []
        for people in self.units.values():
            for _ in range(TICKETS_PER_UNIT):
                steps.extend(self._story(people, self.random.choice(categories)))
        # Cada passo roda no seu instante; o que ainda não chegou fica de fora.
        steps.sort(key=lambda step: step[0])
        for moment, step in steps:
            if moment <= self.now:
                self.clock.move_to(moment)
                step()

    def _story(self, people, category) -> list:
        """O roteiro de um chamado: uma lista de (instante, passo)."""
        rnd = self.random
        requester = rnd.choice(people["requesters"])
        technician = rnd.choice(people["technicians"])
        # Alguns a mais na última semana, para a fila ter o que mostrar.
        age = rnd.uniform(0, RECENT_DAYS) if rnd.random() < 0.1 else rnd.uniform(0, DAYS)
        moment = self._business_moment(self.now - timedelta(days=age))
        title, description = PROBLEMS[category.name]
        impact, urgency = rnd.choices(list(Level), weights=[2, 5, 3], k=2)
        created = {}
        steps = []

        def then(minutes, step):
            nonlocal moment
            moment += timedelta(minutes=minutes)
            steps.append((moment, step))

        def current():
            return Ticket.objects.get(pk=created["ticket"].pk)

        def open_():
            equipment = None
            if category.parent.name == "Hardware":
                equipment = Equipment.objects.filter(responsible=requester).first()
            created["ticket"] = services.open_ticket(
                requester=requester,
                title=title,
                description=description,
                category=category,
                impact=impact,
                urgency=urgency,
                equipment=equipment,
            )

        def change(user, action, note=""):
            return lambda: services.change_status(
                ticket=current(), user=user, action=action, note=note
            )

        def say(user, body, internal=False):
            return lambda: services.add_comment(
                ticket=current(), author=user, body=body, is_internal=internal
            )

        def assign():
            services.assign(ticket=current(), user=people["supervisor"], technician=technician)

        def rate():
            score = rnd.choices([5, 4, 3, 2, 1], weights=[50, 30, 10, 6, 4])[0]
            services.rate(ticket=current(), user=requester, score=score)

        late = rnd.random() < 0.2  # parte dos chamados estoura o prazo, como na vida real
        steps.append((moment, open_))
        if rnd.random() < 0.06:
            then(rnd.randint(10, 120), change(requester, Action.CANCEL, "Resolvi sozinho."))
            return steps
        if rnd.random() < 0.3:
            then(rnd.randint(5, 30), assign)
        then(
            rnd.randint(5, 300 if late else 25),
            lambda: services.assume(ticket=current(), user=technician),
        )
        then(rnd.randint(1, 10), say(technician, rnd.choice(REPLIES)))
        if rnd.random() < 0.15:
            then(rnd.randint(5, 60), say(technician, rnd.choice(NOTES), internal=True))
        if rnd.random() < 0.25:
            then(rnd.randint(10, 60), change(technician, Action.WAIT_USER))
            then(rnd.randint(60, 1200), say(requester, "Testei e continua igual."))
            then(rnd.randint(5, 60), change(technician, Action.RESUME))
        then(
            rnd.randint(1500, 6000) if late else rnd.randint(20, 300),
            change(technician, Action.RESOLVE),
        )
        if rnd.random() < 0.8:
            then(rnd.randint(30, 2880), say(requester, rnd.choice(THANKS)))
            then(rnd.randint(1, 10), change(requester, Action.CLOSE))
            if rnd.random() < 0.75:
                then(rnd.randint(1, 60), rate)
        if age < RECENT_DAYS:  # o recente para no meio do caminho
            return steps[: rnd.randint(1, len(steps))]
        return steps

    def _business_moment(self, moment: datetime) -> datetime:
        """Um instante em dia útil, entre 8h e 17h, no fuso do projeto."""
        day = timezone.localtime(moment).date()
        while day.weekday() >= 5:
            day -= timedelta(days=1)
        clock = time(self.random.randint(8, 16), self.random.randint(0, 59))
        return datetime.combine(day, clock, tzinfo=timezone.get_default_timezone())
