import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.inventory.models import Equipment
from apps.inventory.services import save_equipment
from apps.inventory.tests.factories import EquipmentFactory
from apps.organization.tests.factories import SectorFactory, UnitFactory
from apps.tickets.tests.factories import CategoryFactory

pytestmark = pytest.mark.django_db
LIST = "/api/v1/equipment/"
MOVEMENTS = "/api/v1/movements/"


@pytest.fixture
def technician(login):
    return login(role=User.Role.TECHNICIAN)


@pytest.fixture
def equipment(technician):
    return EquipmentFactory(unit=technician.unit)


def url(equipment):
    return f"{LIST}{equipment.pk}/"


@pytest.mark.parametrize("path", [LIST, MOVEMENTS])
def test_requester_has_no_access(api, login, path):
    login()
    assert api.get(path).status_code == 403


def test_other_unit_is_hidden(api, equipment):
    other = save_equipment(EquipmentFactory(), None)
    other.status = Equipment.Status.STOCK
    save_equipment(other, None)
    assert other.movements.exists()
    assert [item["id"] for item in api.get(LIST).json()["results"]] == [equipment.pk]
    assert api.get(MOVEMENTS).json()["count"] == 0
    for method in [api.get, api.patch]:
        assert method(url(other), {}, format="json").status_code == 404


def test_create(api, technician):
    data = {
        "asset_tag": " pat-1 ",
        "type": "notebook",
        "unit": technician.unit_id,
        "mac_address": "aabbccddeeff",
        "responsible": technician.email,
    }
    response = api.post(LIST, data, format="json")
    assert response.status_code == 201, response.json()
    assert response.json()["asset_tag"] == "PAT-1"
    assert response.json()["mac_address"] == "AA:BB:CC:DD:EE:FF"
    item = Equipment.objects.get()
    assert item.responsible == technician
    assert item.movements.get().actor == technician


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"mac_address": "xyz"}, "mac_address"),
        ({"ip_address": "10.0.0"}, "ip_address"),
        ({"type": "geladeira"}, "type"),
        ({"responsible": "ninguem@example.com"}, "responsible"),
        ({"asset_tag": ""}, "asset_tag"),
    ],
)
def test_invalid(api, equipment, change, field):
    response = api.patch(url(equipment), change, format="json")
    assert response.status_code == 400
    assert field in response.json()


def test_asset_tag_is_unique(api, technician, equipment):
    data = {
        "asset_tag": equipment.asset_tag.lower(),
        "type": "switch",
        "unit": technician.unit_id,
    }
    response = api.post(LIST, data, format="json")
    assert response.status_code == 400
    assert "asset_tag" in response.json()


def test_cannot_create_in_another_unit(api, technician):
    data = {"asset_tag": "X", "type": "switch", "unit": UnitFactory().pk}
    assert api.post(LIST, data, format="json").status_code == 403
    assert not Equipment.objects.exists()


def test_transfer_records_movement(api, technician, equipment):
    target = UnitFactory(name="Filial")
    response = api.patch(url(equipment), {"unit": target.pk}, format="json")
    assert response.status_code == 200
    assert response.json()["unit_name"] == "Filial"
    movement = equipment.movements.get()
    assert (movement.actor, movement.to_unit) == (technician, target)
    assert api.get(url(equipment)).status_code == 404


def test_put_replaces(api, technician, equipment):
    data = {"asset_tag": equipment.asset_tag, "type": "switch", "unit": technician.unit_id}
    assert api.put(url(equipment), data, format="json").json()["type"] == "switch"
    assert api.put(url(equipment), {}, format="json").status_code == 400


def test_cannot_delete(api, equipment):
    assert api.delete(url(equipment)).status_code == 405


def test_movements(api, technician, equipment):
    equipment.status = Equipment.Status.MAINTENANCE
    save_equipment(equipment, technician)
    other = EquipmentFactory(unit=technician.unit)
    other.status = Equipment.Status.STOCK
    save_equipment(other, technician)
    response = api.get(f"{MOVEMENTS}?equipment={equipment.asset_tag.lower()}")
    (movement,) = response.json()["results"]
    assert movement["actor"] == str(technician)
    assert movement["changes"] == [{"field": "situação", "old": "Em uso", "new": "Manutenção"}]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("type=switch", ["B"]),
        ("status=stock", ["B"]),
        ("search=bh-sw", ["B"]),
        ("search=10.0.0", ["A"]),
        ("warranty_before=2026-12-31", ["A"]),
        ("ordering=-asset_tag", ["B", "A"]),
    ],
)
def test_filters(api, technician, query, expected):
    unit = technician.unit
    EquipmentFactory(asset_tag="A", unit=unit, ip_address="10.0.0.7", warranty_until="2026-12-31")
    EquipmentFactory(
        asset_tag="B",
        unit=unit,
        type=Equipment.Type.SWITCH,
        status=Equipment.Status.STOCK,
        hostname="BH-SW-01",
        warranty_until="2027-01-01",
    )
    results = api.get(f"{LIST}?{query}").json()["results"]
    assert [item["asset_tag"] for item in results] == expected


@pytest.mark.parametrize("path", [LIST, MOVEMENTS])
def test_lists_do_not_run_one_query_per_item(api, login, path):
    login(role=User.Role.ADMIN)

    def create(amount):
        for _ in range(amount):
            item = EquipmentFactory(responsible=UserFactory(), sector=SectorFactory())
            item.unit, item.responsible = UnitFactory(), UserFactory()
            save_equipment(item, UserFactory(role=User.Role.ADMIN))

    def count():
        with CaptureQueriesContext(connection) as queries:
            assert api.get(path).status_code == 200
        return len(queries)

    create(2)
    before = count()
    create(8)
    assert count() == before


def test_categories_and_units_are_read_only(api, login):
    user = login()
    category = CategoryFactory(parent=CategoryFactory(name="Frota"), name="Pneu")
    (item,) = api.get("/api/v1/categories/?search=pneu").json()["results"]
    assert item == {"id": category.pk, "name": "Pneu", "parent": category.parent_id}
    (unit,) = api.get("/api/v1/units/").json()["results"]
    assert unit == {"id": user.unit_id, "name": user.unit.name}
    for path in ["categories", "units"]:
        assert api.post(f"/api/v1/{path}/", {"name": "x"}, format="json").status_code == 405
