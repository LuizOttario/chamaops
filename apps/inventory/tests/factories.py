import factory

from apps.inventory.models import Equipment
from apps.organization.tests.factories import UnitFactory


class EquipmentFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Equipment

    asset_tag = factory.Sequence(lambda n: f"PAT-{n:04d}")
    type = Equipment.Type.NOTEBOOK
    brand = "Dell"
    model = "Latitude"
    unit = factory.SubFactory(UnitFactory)
