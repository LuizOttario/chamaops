import factory
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.tickets.models import Category, Comment, Level, Priority, Status, Ticket


class CategoryFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Category

    name = factory.Sequence(lambda n: f"Categoria {n}")


class TicketFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Ticket

    code = factory.Sequence(lambda n: f"CH-2000-{n:05d}")
    title = "Computador não liga"
    description = "Apertei o botão e nada aconteceu."
    category = factory.SubFactory(CategoryFactory)
    impact = Level.MEDIUM
    urgency = Level.MEDIUM
    priority = Priority.P3
    requester = factory.SubFactory(UserFactory)
    unit = factory.SelfAttribute("requester.unit")
    resolved_at = factory.LazyAttribute(
        lambda o: timezone.now() if o.status in {Status.RESOLVED, Status.CLOSED} else None
    )
    status = Status.NEW


class CommentFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Comment

    ticket = factory.SubFactory(TicketFactory)
    author = factory.SelfAttribute("ticket.requester")
    body = "Alguma novidade?"


def technician_of(ticket: Ticket, **kwargs) -> User:
    return UserFactory(role=User.Role.TECHNICIAN, unit=ticket.unit, **kwargs)


def supervisor_of(ticket: Ticket, **kwargs) -> User:
    return UserFactory(role=User.Role.SUPERVISOR, unit=ticket.unit, **kwargs)
