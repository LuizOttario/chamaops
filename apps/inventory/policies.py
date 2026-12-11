from django.db.models import QuerySet

from apps.accounts.models import User

from .models import Equipment


def visible_equipment(user: User) -> QuerySet[Equipment]:
    if user.role == User.Role.ADMIN:
        return Equipment.objects.all()
    if not user.is_support:
        return Equipment.objects.none()
    return Equipment.objects.filter(unit=user.unit_id)


def can_manage(user: User, unit_id: int) -> bool:
    """Pode cadastrar e alterar equipamentos da unidade."""
    return user.role == User.Role.ADMIN or (user.is_support and user.unit_id == unit_id)
