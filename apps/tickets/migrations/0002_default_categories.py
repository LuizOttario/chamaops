from django.db import migrations

CATEGORIES = {
    "Rede": ["Internet", "Wi-Fi", "VPN"],
    "Impressora": ["Não imprime", "Suprimentos"],
    "Acesso e senha": ["Redefinir senha", "Novo acesso"],
    "Hardware": ["Computador", "Periféricos"],
    "Software": ["Erro", "Instalação"],
    "E-mail": [],
}


def create(apps, schema_editor):
    Category = apps.get_model("tickets", "Category")
    for name, children in CATEGORIES.items():
        parent = Category.objects.create(name=name)
        for child in children:
            Category.objects.create(name=child, parent=parent)


class Migration(migrations.Migration):
    dependencies = [("tickets", "0001_initial")]
    # Ao desfazer, a 0001 apaga a tabela inteira; não há o que reverter aqui.
    operations = [migrations.RunPython(create, migrations.RunPython.noop)]
