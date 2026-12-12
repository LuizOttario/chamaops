"""Quem vê e quem pode fazer o quê. Web e API consultam só este arquivo."""

from django.db.models import Q, QuerySet

from apps.accounts.models import User

from .models import Attachment, Comment, Status, Ticket
from .transitions import Action, state_allows


def visible_tickets(user: User) -> QuerySet[Ticket]:
    if user.role == User.Role.ADMIN:
        return Ticket.objects.all()
    rule = Q(requester=user)
    if user.role in {User.Role.TECHNICIAN, User.Role.SUPERVISOR}:
        rule |= Q(unit=user.unit_id)
    if user.role == User.Role.TECHNICIAN:
        rule |= Q(technician=user)
    return Ticket.objects.filter(rule)


def leads(user: User, ticket: Ticket) -> bool:
    """Responde pela unidade do chamado."""
    return user.role == User.Role.ADMIN or (
        user.role == User.Role.SUPERVISOR and user.unit_id == ticket.unit_id
    )


def is_team(user: User, ticket: Ticket) -> bool:
    """Faz parte da equipe técnica deste chamado."""
    return leads(user, ticket) or (
        user.role == User.Role.TECHNICIAN
        and (user.unit_id == ticket.unit_id or user.pk == ticket.technician_id)
    )


def handles(user: User, ticket: Ticket) -> bool:
    """Conduz o atendimento: o técnico atribuído ou quem responde pela unidade."""
    return leads(user, ticket) or (
        user.role == User.Role.TECHNICIAN and user.pk == ticket.technician_id
    )


def has_permission(user: User, action: str, ticket: Ticket) -> bool:
    is_requester = user.pk == ticket.requester_id
    match action:
        case Action.ASSUME:
            return is_team(user, ticket) and ticket.technician_id in {None, user.pk}
        case Action.ASSIGN | Action.OVERRIDE_PRIORITY:
            return leads(user, ticket)
        case Action.RESUME | Action.WAIT_USER | Action.WAIT_THIRD_PARTY | Action.RESOLVE:
            return handles(user, ticket)
        case Action.REOPEN | Action.RATE:
            return is_requester
        case Action.CLOSE:
            return is_requester or leads(user, ticket)
        case Action.CANCEL if ticket.status == Status.NEW:
            return is_requester or is_team(user, ticket)
        case Action.CANCEL:
            return handles(user, ticket)
        case Action.CLASSIFY | Action.ADD_NOTE | Action.LINK_EQUIPMENT:
            return is_team(user, ticket)
        case Action.COMMENT:
            return is_requester or is_team(user, ticket)
    return False


def available_actions(user: User, ticket: Ticket) -> list[Action]:
    return [
        action
        for action in Action
        if has_permission(user, action, ticket) and state_allows(action, ticket)
    ]


def visible_comments(user: User, ticket: Ticket) -> QuerySet[Comment]:
    comments = ticket.comments.all()
    return comments if is_team(user, ticket) else comments.filter(is_internal=False)


def visible_attachments(user: User, ticket: Ticket) -> QuerySet[Attachment]:
    attachments = ticket.attachments.all()
    return attachments if is_team(user, ticket) else attachments.exclude(comment__is_internal=True)


def assignable_technicians() -> QuerySet[User]:
    return User.objects.filter(is_active=True).exclude(role=User.Role.REQUESTER)
