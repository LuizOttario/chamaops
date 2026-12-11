from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from pytest_django.asserts import assertContains, assertNotContains, assertRedirects

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.inventory.models import Equipment
from apps.inventory.services import save_equipment
from apps.organization.tests.factories import SectorFactory, UnitFactory
from apps.tickets.tests.factories import TicketFactory

from .factories import EquipmentFactory

pytestmark = pytest.mark.django_db
LIST = "/inventario/"


@pytest.fixture
def equipment():
    return EquipmentFactory()


@pytest.fixture
def technician(client, equipment):
    user = UserFactory(role=User.Role.TECHNICIAN, unit=equipment.unit)
    client.force_login(user)
    return user


def form_data(equipment, **kwargs):
    return {
        "asset_tag": equipment.asset_tag,
        "type": equipment.type,
        "status": equipment.status,
        "unit": equipment.unit_id,
    } | kwargs


@pytest.mark.parametrize("name", ["equipment-list", "equipment-create", "equipment-export"])
def test_requester_has_no_access(client, name):
    client.force_login(UserFactory())
    assert client.get(reverse(name)).status_code == 403


def test_other_unit_is_hidden(client, technician):
    other = EquipmentFactory()
    assertNotContains(client.get(LIST), other.asset_tag)
    for name in ["equipment-detail", "equipment-edit"]:
        assert client.get(reverse(name, args=[other.pk])).status_code == 404


def test_htmx_returns_only_the_table(client, technician, equipment):
    response = client.get(LIST, headers={"HX-Request": "true"})
    assertNotContains(response, "<html")
    assertContains(response, equipment.asset_tag)


def test_list_does_not_run_one_query_per_item(client, technician):
    def create(amount):
        for _ in range(amount):
            EquipmentFactory(
                unit=technician.unit, sector=SectorFactory(), responsible=UserFactory()
            )

    def count():
        with CaptureQueriesContext(connection) as queries:
            assert client.get(LIST).status_code == 200
        return len(queries)

    create(2)
    before = count()
    create(10)
    assert count() == before


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("", {"base", "printer", "old"}),
        ("type=printer", {"printer"}),
        ("status=discarded", {"old"}),
        ("q=bh-imp", {"printer"}),
        ("q=10.0.0", {"printer"}),
        ("q=base", {"base"}),
        ("unit=999999", {"base", "printer", "old"}),
        ("q=nada", set()),
    ],
)
def test_filters(client, technician, query, expected):
    Equipment.objects.all().delete()
    unit = technician.unit
    EquipmentFactory(asset_tag="BASE", unit=unit)
    EquipmentFactory(
        asset_tag="PRINTER",
        unit=unit,
        type=Equipment.Type.PRINTER,
        hostname="BH-IMP-01",
        ip_address="10.0.0.5",
    )
    EquipmentFactory(asset_tag="OLD", unit=unit, status=Equipment.Status.DISCARDED)
    page = client.get(f"{LIST}?{query}").context["page"]
    assert {item.asset_tag.lower() for item in page} == expected


@pytest.mark.parametrize(
    ("warranty", "expected"),
    [
        ("expired", {-1}),
        ("30", {0, 30}),
        ("60", {0, 30, 31, 60}),
        ("90", {0, 30, 31, 60, 90}),
    ],
)
def test_warranty_filter(client, technician, warranty, expected):
    today = timezone.localdate()
    for days in [-1, 0, 30, 31, 60, 90, 91]:
        EquipmentFactory(unit=technician.unit, warranty_until=today + timedelta(days=days))
    EquipmentFactory(unit=technician.unit, warranty_until=today, status=Equipment.Status.DISCARDED)
    page = client.get(f"{LIST}?warranty={warranty}").context["page"]
    assert sorted((item.warranty_until - today).days for item in page) == sorted(expected)
    assert client.get(LIST).context["warranty"] == [(30, 2), (60, 4), (90, 5)]


def test_export_respects_filter_and_unit(client, technician, equipment):
    printer = EquipmentFactory(unit=technician.unit, type=Equipment.Type.PRINTER)
    other = EquipmentFactory(type=Equipment.Type.PRINTER)
    response = client.get(reverse("equipment-export") + "?type=printer")
    assert "inventario.csv" in response["Content-Disposition"]
    assertContains(response, printer.asset_tag)
    assertNotContains(response, equipment.asset_tag)
    assertNotContains(response, other.asset_tag)


def test_create(client, technician):
    draft = EquipmentFactory.build(unit=technician.unit, asset_tag="novo-1")
    response = client.post(reverse("equipment-create"), form_data(draft))
    item = Equipment.objects.get(asset_tag="NOVO-1")
    assertRedirects(response, item.get_absolute_url())
    assert item.movements.get().actor == technician


def test_cannot_create_in_another_unit(client, technician):
    draft = EquipmentFactory.build(unit=UnitFactory(), asset_tag="novo-1")
    response = client.post(reverse("equipment-create"), form_data(draft))
    assertContains(response, "field-error")
    assert not Equipment.objects.filter(asset_tag="NOVO-1").exists()


def test_transfer_to_another_unit_leaves_the_technician_view(client, technician, equipment):
    target = UnitFactory()
    url = reverse("equipment-edit", args=[equipment.pk])
    assertContains(client.get(url), target.name)
    assertRedirects(client.post(url, form_data(equipment, unit=target.pk)), LIST)
    equipment.refresh_from_db()
    assert equipment.unit == target


def test_detail_shows_movements_and_tickets(client, technician, equipment):
    equipment.status = Equipment.Status.MAINTENANCE
    save_equipment(equipment, technician)
    requester = UserFactory(unit=technician.unit)
    recent = TicketFactory(requester=requester, equipment=equipment)
    TicketFactory(
        requester=requester,
        equipment=equipment,
        opened_at=timezone.now() - timedelta(days=120),
    )
    response = client.get(equipment.get_absolute_url())
    assertContains(response, "1 chamado</strong> nos últimos 3 meses")
    assertContains(response, recent.code)
    assertContains(response, "Em uso → Manutenção")
