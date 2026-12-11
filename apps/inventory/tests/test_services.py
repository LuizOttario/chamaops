import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.inventory.models import Equipment
from apps.inventory.policies import can_manage, visible_equipment
from apps.inventory.services import save_equipment
from apps.organization.tests.factories import SectorFactory, UnitFactory

from .factories import EquipmentFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def equipment():
    return EquipmentFactory()


@pytest.fixture
def technician(equipment):
    return UserFactory(role=User.Role.TECHNICIAN, unit=equipment.unit)


# Movimentações


def test_entry_in_inventory_is_recorded(technician):
    item = save_equipment(EquipmentFactory.build(unit=technician.unit), technician)
    movement = item.movements.get()
    assert movement.is_entry
    assert movement.actor == technician
    assert movement.to_unit == technician.unit


def test_transfer_records_old_and_new_values(equipment, technician):
    old_unit, new_unit = equipment.unit, UnitFactory()
    equipment.unit = new_unit
    equipment.sector = SectorFactory(name="Financeiro")
    equipment.responsible = UserFactory(first_name="Bia", last_name="Reis")
    equipment.status = Equipment.Status.LOANED
    save_equipment(equipment, technician)

    movement = equipment.movements.get()
    assert not movement.is_entry
    assert movement.changes == [
        ("unidade", old_unit.name, new_unit.name),
        ("setor", "", "Financeiro"),
        ("responsável", "", "Bia Reis"),
        ("situação", "Em uso", "Emprestado"),
    ]


def test_change_of_other_fields_is_not_a_movement(equipment, technician):
    equipment.hostname = "BH-NB-01"
    save_equipment(equipment, technician)
    equipment.refresh_from_db()
    assert equipment.hostname == "BH-NB-01"
    assert not equipment.movements.exists()


# Permissões


@pytest.mark.parametrize(
    ("role", "same_unit", "expected"),
    [
        (User.Role.REQUESTER, True, False),
        (User.Role.TECHNICIAN, True, True),
        (User.Role.TECHNICIAN, False, False),
        (User.Role.SUPERVISOR, True, True),
        (User.Role.SUPERVISOR, False, False),
        (User.Role.ADMIN, False, True),
    ],
)
def test_who_sees_and_manages(equipment, role, same_unit, expected):
    user = UserFactory(role=role, **({"unit": equipment.unit} if same_unit else {}))
    assert visible_equipment(user).filter(pk=equipment.pk).exists() is expected
    assert can_manage(user, equipment.unit_id) is expected


def test_cannot_pull_equipment_from_another_unit(equipment):
    outsider = UserFactory(role=User.Role.TECHNICIAN)
    equipment.unit = outsider.unit
    with pytest.raises(PermissionDenied):
        save_equipment(equipment, outsider)
    equipment.refresh_from_db()
    assert equipment.unit != outsider.unit


# Validação


@pytest.mark.parametrize(
    "mac", ["aa:bb:cc:dd:ee:ff", "AA-BB-CC-DD-EE-FF", "aabb.ccdd.eeff", "aabbccddeeff"]
)
def test_mac_is_stored_in_one_format(mac):
    item = EquipmentFactory.build(unit=UnitFactory(), mac_address=mac)
    item.full_clean()
    assert item.mac_address == "AA:BB:CC:DD:EE:FF"


@pytest.mark.parametrize("mac", ["AA:BB:CC", "GG:BB:CC:DD:EE:FF", "qualquer"])
def test_invalid_mac(mac):
    with pytest.raises(ValidationError, match="AA:BB"):
        EquipmentFactory.build(unit=UnitFactory(), mac_address=mac).full_clean()


def test_invalid_ip():
    with pytest.raises(ValidationError):
        EquipmentFactory.build(unit=UnitFactory(), ip_address="10.0.0.999").full_clean()


def test_asset_tag_is_unique_ignoring_case(equipment):
    copy = EquipmentFactory.build(unit=equipment.unit, asset_tag=f" {equipment.asset_tag.lower()} ")
    with pytest.raises(ValidationError, match="Patrimônio"):
        copy.full_clean()


def test_name_skips_blank_parts(equipment):
    equipment.brand = ""
    assert str(equipment) == f"{equipment.asset_tag} · Notebook Latitude"
