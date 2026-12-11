from django.core.exceptions import PermissionDenied
from django.db import transaction

from apps.accounts.models import User

from . import policies
from .models import Equipment, Movement


@transaction.atomic
def save_equipment(equipment: Equipment, actor: User | None) -> Equipment:
    """Grava o equipamento já validado e registra a movimentação, se houve.

    `actor` é nulo só quando quem grava é um comando do sistema.
    """
    old = None
    if equipment.pk:
        old = Equipment.objects.select_for_update().get(pk=equipment.pk)
    # Quem transfere precisa mandar na unidade de origem; a de destino pode ser qualquer uma.
    unit_id = old.unit_id if old else equipment.unit_id
    if actor and not policies.can_manage(actor, unit_id):
        raise PermissionDenied
    equipment.save()
    _record_movement(equipment, old, actor)
    return equipment


def _record_movement(equipment: Equipment, old: Equipment | None, actor: User | None) -> None:
    attributes = [Equipment._meta.get_field(name).attname for name in Movement.TRACKED]
    changed = old is None or any(
        getattr(old, attribute) != getattr(equipment, attribute) for attribute in attributes
    )
    if not changed:
        return
    values = {}
    for attribute in attributes:
        values[f"to_{attribute}"] = getattr(equipment, attribute)
        if old:
            values[f"from_{attribute}"] = getattr(old, attribute)
    Movement.objects.create(equipment=equipment, actor=actor, **values)
