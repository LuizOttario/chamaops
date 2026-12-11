from datetime import date

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.urls import reverse
from pytest_django.asserts import assertContains, assertRedirects

from apps.accounts.tests.factories import UserFactory
from apps.inventory.csv_files import export_equipment, import_equipment
from apps.inventory.models import Equipment, Movement
from apps.organization.tests.factories import SectorFactory, UnitFactory

from .factories import EquipmentFactory

pytestmark = pytest.mark.django_db

HEADER = "patrimonio;tipo;unidade\n"


@pytest.fixture(autouse=True)
def _unit():
    UnitFactory(name="Matriz BH")


def load(text, actor=None):
    return import_equipment(text.encode(), actor)


# Arquivo válido


def test_imports_every_column():
    SectorFactory(name="Financeiro")
    user = UserFactory(email="ana@example.com")
    result = load(
        "patrimonio;tipo;marca;modelo;numero_serie;hostname;ip;mac;sistema;situacao;"
        "unidade;setor;responsavel;compra;garantia;observacoes\n"
        "pat-1;Impressora;HP;M404;S123;BH-IMP-01;10.0.0.9;aabbccddeeff;;Manutenção;"
        "matriz bh;FINANCEIRO;Ana@example.com;15/03/2024;2027-03-15;Perto do caixa\n",
        actor=UserFactory(is_staff=True, role="admin"),
    )
    assert (result.created, result.errors) == (1, [])
    item = Equipment.objects.get()
    assert item.asset_tag == "PAT-1"
    assert item.type == Equipment.Type.PRINTER
    assert item.status == Equipment.Status.MAINTENANCE
    assert item.mac_address == "AA:BB:CC:DD:EE:FF"
    assert item.unit.name == "Matriz BH"
    assert item.sector.name == "Financeiro"
    assert item.responsible == user
    assert item.purchased_on == date(2024, 3, 15)
    assert item.warranty_until == date(2027, 3, 15)
    assert item.movements.get().is_entry


def test_accepts_comma_and_optional_columns_missing():
    assert load("patrimonio,tipo,unidade\nA1,switch,Matriz BH\n").created == 1


def test_accepts_file_saved_by_excel_in_portuguese():
    content = ("patrimonio;tipo;unidade;observacoes\nA1;switch;Matriz BH;Balcão\n").encode("cp1252")
    assert import_equipment(content, None).created == 1
    assert Equipment.objects.get().notes == "Balcão"


def test_unknown_columns_are_ignored():
    assert load("patrimonio;tipo;unidade;cor\nA1;switch;Matriz BH;azul\n").created == 1


# Arquivo inválido


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "Faltam as colunas"),
        ("patrimonio;tipo\nA1;switch\n", "Faltam as colunas: unidade"),
        (HEADER, "nenhum equipamento"),
        (HEADER + ";switch;Matriz BH\n", "patrimonio: "),
        (HEADER + "A1;;Matriz BH\n", "tipo: "),
        (HEADER + "A1;geladeira;Matriz BH\n", "tipo: “geladeira” não é uma opção"),
        (HEADER + "A1;switch;\n", "unidade: Este campo é obrigatório"),
        (HEADER + "A1;switch;Marte\n", "unidade: “Marte” não está cadastrado"),
        (HEADER + "A1;switch;Matriz BH;sobra\n", "mais colunas"),
        ("patrimonio;tipo;unidade;ip\nA1;switch;Matriz BH;10.0.0\n", "ip: "),
        ("patrimonio;tipo;unidade;mac\nA1;switch;Matriz BH;xyz\n", "mac: "),
        ("patrimonio;tipo;unidade;compra\nA1;switch;Matriz BH;31/02/2024\n", "compra: "),
        ("patrimonio;tipo;unidade;responsavel\nA1;switch;Matriz BH;x@x.com\n", "responsavel: "),
    ],
)
def test_error_is_reported(text, message):
    result = load(text)
    assert result.created == 0
    assert len(result.errors) == 1
    assert message in result.errors[0][1]


def test_partially_valid_file_imports_nothing_and_lists_every_error():
    EquipmentFactory(asset_tag="VELHO")
    result = load(
        HEADER
        + "A1;switch;Matriz BH\n"
        + "A2;geladeira;Marte\n"
        + "a1;switch;Matriz BH\n"
        + "velho;switch;Matriz BH\n"
    )
    assert result.created == 0
    assert result.errors == [
        (3, "tipo: “geladeira” não é uma opção válida."),
        (3, "unidade: “Marte” não está cadastrado."),
        (4, "patrimonio: A1 já está cadastrado ou se repete."),
        (5, "patrimonio: VELHO já está cadastrado ou se repete."),
    ]
    assert Equipment.objects.count() == 1


def test_failure_while_saving_undoes_everything(monkeypatch):
    original = Movement.objects.create
    calls = []

    def fail_on_second(**kwargs):
        calls.append(kwargs)
        if len(calls) == 2:
            raise RuntimeError
        return original(**kwargs)

    monkeypatch.setattr(Movement.objects, "create", fail_on_second)
    with pytest.raises(RuntimeError):
        load(HEADER + "A1;switch;Matriz BH\nA2;switch;Matriz BH\n")
    assert not Equipment.objects.exists()


def test_reading_does_not_run_one_query_per_row(django_assert_num_queries):
    rows = "".join(f"A{n};geladeira;Matriz BH\n" for n in range(50))
    with django_assert_num_queries(4):
        load(HEADER + rows)


# Exportação


def test_exported_file_can_be_imported_again():
    EquipmentFactory(
        asset_tag="A1",
        unit__name="Filial",
        warranty_until=date(2027, 1, 2),
        notes="-teste; com\nquebra",
        ip_address="10.0.0.1",
    )
    text = export_equipment(Equipment.objects.all())
    Equipment.objects.all().delete()
    assert load(text).errors == []
    item = Equipment.objects.get()
    assert (item.warranty_until, item.notes) == (date(2027, 1, 2), "-teste; com\nquebra")


def test_export_neutralizes_formulas():
    EquipmentFactory(notes="=HYPERLINK(1)")
    assert ";'=HYPERLINK(1)" in export_equipment(Equipment.objects.all())


# Comando


def test_command_imports(tmp_path, capsys):
    path = tmp_path / "inventario.csv"
    path.write_text(HEADER + "A1;switch;Matriz BH\n")
    call_command("import_equipment", path)
    assert "1 equipamento(s)" in capsys.readouterr().out
    assert Movement.objects.get().actor is None


def test_command_lists_errors(tmp_path):
    path = tmp_path / "inventario.csv"
    path.write_text(HEADER + "A1;switch;Marte\n")
    with pytest.raises(CommandError, match="Linha 2: unidade"):
        call_command("import_equipment", path)


def test_command_with_missing_file(tmp_path):
    with pytest.raises(CommandError, match="Não foi possível ler"):
        call_command("import_equipment", tmp_path / "nada.csv")


# Admin


@pytest.fixture
def admin_client(client):
    client.force_login(UserFactory(is_staff=True, is_superuser=True, role="admin"))
    return client


def upload(client, text, name="inventario.csv"):
    file = SimpleUploadedFile(name, text.encode())
    return client.post(reverse("admin:inventory_equipment_import"), {"file": file})


def test_admin_imports(admin_client):
    changelist = reverse("admin:inventory_equipment_changelist")
    assertContains(admin_client.get(changelist), "Importar CSV")
    assertContains(admin_client.get(reverse("admin:inventory_equipment_import")), "numero_serie")
    assertRedirects(upload(admin_client, HEADER + "A1;switch;Matriz BH\n"), changelist)
    assert Equipment.objects.count() == 1


def test_admin_shows_errors(admin_client):
    response = upload(admin_client, HEADER + "A1;switch;Marte\n")
    assertContains(response, "Nada foi importado")
    assertContains(response, "“Marte” não está cadastrado")


def test_admin_accepts_only_csv(admin_client):
    assertContains(upload(admin_client, "x", name="planilha.xlsx"), "xlsx")


def test_admin_import_requires_permission(client):
    client.force_login(UserFactory(is_staff=True))
    assert client.get(reverse("admin:inventory_equipment_import")).status_code == 403


def test_admin_edit_records_movement(admin_client):
    item = EquipmentFactory()
    url = reverse("admin:inventory_equipment_change", args=[item.pk])
    data = {
        "asset_tag": item.asset_tag,
        "type": item.type,
        "status": Equipment.Status.STOCK,
        "unit": item.unit_id,
        "movements-TOTAL_FORMS": 0,
        "movements-INITIAL_FORMS": 0,
    }
    assert admin_client.post(url, data).status_code == 302
    assert item.movements.get().to_status == Equipment.Status.STOCK
