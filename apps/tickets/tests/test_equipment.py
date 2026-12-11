import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from pytest_django.asserts import assertContains, assertNotContains

from apps.accounts.tests.factories import UserFactory
from apps.inventory.models import Equipment
from apps.inventory.tests.factories import EquipmentFactory
from apps.tickets import services
from apps.tickets.exceptions import TicketError
from apps.tickets.models import Level, Ticket

from .factories import CategoryFactory, TicketFactory, technician_of

pytestmark = pytest.mark.django_db


@pytest.fixture
def ticket():
    return TicketFactory()


@pytest.fixture
def equipment(ticket):
    return EquipmentFactory(unit=ticket.unit)


def form_data(**kwargs):
    return {
        "title": "Não liga",
        "description": "Nada acontece.",
        "category": CategoryFactory().pk,
        "impact": Level.LOW,
        "urgency": Level.LOW,
    } | kwargs


def test_requester_chooses_among_own_equipment(client):
    user = UserFactory()
    own = EquipmentFactory(responsible=user, unit=user.unit)
    discarded = EquipmentFactory(responsible=user, status=Equipment.Status.DISCARDED)
    other = EquipmentFactory(unit=user.unit)
    client.force_login(user)
    response = client.get(reverse("ticket-open"))
    assertContains(response, own.asset_tag)
    assertNotContains(response, discarded.asset_tag)
    assertNotContains(response, other.asset_tag)

    client.post(reverse("ticket-open"), form_data(equipment=other.pk))
    assert not Ticket.objects.exists()
    client.post(reverse("ticket-open"), form_data(equipment=own.pk))
    assert Ticket.objects.get().equipment == own


def test_field_is_hidden_without_equipment(client):
    client.force_login(UserFactory())
    assert "equipment" not in client.get(reverse("ticket-open")).context["form"].fields


def test_service_rejects_equipment_of_someone_else():
    data = form_data(category=CategoryFactory(), equipment=EquipmentFactory())
    with pytest.raises(TicketError, match="sob sua responsabilidade"):
        services.open_ticket(requester=UserFactory(), **data)


def test_team_links_and_unlinks(ticket, equipment):
    technician = technician_of(ticket)
    for tag in [equipment.asset_tag.lower(), equipment.asset_tag, ""]:
        ticket = services.link_equipment(ticket=ticket, user=technician, asset_tag=tag)
        assert ticket.equipment == (equipment if tag else None)
    values = ticket.events.values_list("old_value", "new_value")
    assert list(values) == [("", equipment.asset_tag), (equipment.asset_tag, "")]


def test_cannot_link_equipment_of_another_unit(ticket):
    with pytest.raises(TicketError, match="Nenhum equipamento"):
        services.link_equipment(
            ticket=ticket, user=technician_of(ticket), asset_tag=EquipmentFactory().asset_tag
        )


def test_requester_cannot_link(ticket, equipment):
    with pytest.raises(PermissionDenied):
        services.link_equipment(ticket=ticket, user=ticket.requester, asset_tag=equipment.asset_tag)


def test_detail_links_only_for_who_can_open_the_equipment(client, ticket, equipment):
    technician = technician_of(ticket)
    client.force_login(technician)
    url = reverse("ticket-action", args=[ticket.code, "link-equipment"])
    response = client.post(url, {"asset_tag": equipment.asset_tag}, headers={"HX-Request": "true"})
    assertContains(response, equipment.get_absolute_url())

    client.force_login(ticket.requester)
    response = client.get(ticket.get_absolute_url())
    assertContains(response, str(equipment))
    assertNotContains(response, equipment.get_absolute_url())
