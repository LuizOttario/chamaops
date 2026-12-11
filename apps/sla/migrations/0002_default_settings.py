from datetime import date, time

from django.db import migrations

# prioridade: (primeira resposta, resolução), em minutos de expediente
POLICIES = {"P1": (30, 240), "P2": (60, 480), "P3": (240, 1200), "P4": (480, 3000)}

FIXED_HOLIDAYS = {
    (1, 1): "Confraternização Universal",
    (4, 21): "Tiradentes",
    (5, 1): "Dia do Trabalho",
    (9, 7): "Independência",
    (10, 12): "Nossa Senhora Aparecida",
    (11, 2): "Finados",
    (11, 15): "Proclamação da República",
    (11, 20): "Consciência Negra",
    (12, 25): "Natal",
}
GOOD_FRIDAYS = [date(2026, 4, 3), date(2027, 3, 26)]


def create(apps, schema_editor):
    SLAPolicy = apps.get_model("sla", "SLAPolicy")
    BusinessHours = apps.get_model("sla", "BusinessHours")
    Holiday = apps.get_model("sla", "Holiday")
    for priority, (response, resolution) in POLICIES.items():
        SLAPolicy.objects.create(
            priority=priority, response_minutes=response, resolution_minutes=resolution
        )
    for weekday in range(5):
        BusinessHours.objects.create(weekday=weekday, start=time(8), end=time(18))
    for day in GOOD_FRIDAYS:
        Holiday.objects.create(date=day, name="Sexta-feira Santa")
        for (month, number), name in FIXED_HOLIDAYS.items():
            Holiday.objects.create(date=date(day.year, month, number), name=name)


class Migration(migrations.Migration):
    dependencies = [("sla", "0001_initial")]
    # Ao desfazer, a 0001 apaga as tabelas inteiras; não há o que reverter aqui.
    operations = [migrations.RunPython(create, migrations.RunPython.noop)]
