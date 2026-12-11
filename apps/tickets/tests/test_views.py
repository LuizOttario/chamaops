import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from pytest_django.asserts import (
    assertContains,
    assertNotContains,
    assertRedirects,
    assertTemplateUsed,
)

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.tickets import services
from apps.tickets.models import Comment, Level, Priority, Status, Ticket

from .factories import (
    CategoryFactory,
    CommentFactory,
    TicketFactory,
    supervisor_of,
    technician_of,
)

pytestmark = pytest.mark.django_db
HTMX = {"HX-Request": "true"}


@pytest.fixture
def ticket():
    return TicketFactory()


def act(client, ticket, action, data=None, **kwargs):
    url = reverse("ticket-action", args=[ticket.code, action])
    return client.post(url, data or {}, **kwargs)


def comment(client, ticket, **data):
    return client.post(reverse("ticket-comment", args=[ticket.code]), data, headers=HTMX)


def form_data(**kwargs):
    return {
        "title": "Sem internet",
        "description": "Parou hoje cedo.",
        "category": CategoryFactory().pk,
        "impact": Level.HIGH,
        "urgency": Level.HIGH,
    } | kwargs


# Listas


@pytest.mark.parametrize(
    ("role", "page"), [(User.Role.REQUESTER, "my-tickets"), (User.Role.TECHNICIAN, "queue")]
)
def test_home_depends_on_role(client, role, page):
    client.force_login(UserFactory(role=role))
    assertRedirects(client.get(reverse("home")), reverse(page))


def test_my_tickets_shows_only_own(client, ticket):
    other = TicketFactory(requester__unit=ticket.unit)
    client.force_login(ticket.requester)
    response = client.get(reverse("my-tickets"))
    assertContains(response, ticket.code)
    assertNotContains(response, other.code)


def test_requester_cannot_open_queue(client, ticket):
    client.force_login(ticket.requester)
    assert client.get(reverse("queue")).status_code == 403


def test_queue_shows_unit_tickets_most_urgent_first(client, ticket):
    urgent = TicketFactory(requester=ticket.requester, priority=Priority.P1)
    elsewhere = TicketFactory()
    client.force_login(technician_of(ticket))
    response = client.get(reverse("queue"))
    assert list(response.context["page"]) == [urgent, ticket]
    assertNotContains(response, elsewhere.code)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("", {"new", "mine"}),
        ("status=all", {"new", "mine", "closed"}),
        ("status=closed", {"closed"}),
        ("priority=P1", {"mine"}),
        ("technician=me", {"mine"}),
        ("technician=none", {"new"}),
        ("q=impressora", {"mine"}),
        ("q=nada", set()),
        ("status=invalido", {"new", "mine"}),
    ],
)
def test_queue_filters(client, ticket, query, expected):
    technician = technician_of(ticket)
    tickets = {
        "new": ticket,
        "mine": TicketFactory(
            requester=ticket.requester,
            technician=technician,
            status=Status.IN_PROGRESS,
            priority=Priority.P1,
            title="Impressora parada",
        ),
        "closed": TicketFactory(requester=ticket.requester, status=Status.CLOSED),
    }
    client.force_login(technician)
    page = client.get(f"{reverse('queue')}?{query}").context["page"]
    assert set(page) == {tickets[name] for name in expected}


def test_queue_filter_by_htmx_returns_only_the_table(client, ticket):
    client.force_login(technician_of(ticket))
    partial = client.get(reverse("queue"), headers=HTMX)
    assertNotContains(partial, "<html")
    assertContains(partial, ticket.code)
    back = client.get(reverse("queue"), headers=HTMX | {"HX-History-Restore-Request": "true"})
    assertContains(back, "<html")


def count_queries(client, url):
    with CaptureQueriesContext(connection) as queries:
        assert client.get(url).status_code == 200
    return len(queries)


@pytest.mark.parametrize("page", ["queue", "my-tickets"])
def test_lists_do_not_run_one_query_per_ticket(client, ticket, page):
    user = technician_of(ticket)

    def create(amount):
        for _ in range(amount):
            TicketFactory(
                requester=user,
                technician=technician_of(ticket),
                category=CategoryFactory(parent=CategoryFactory()),
            )

    client.force_login(user)
    create(2)
    before = count_queries(client, reverse(page))
    create(10)
    assert count_queries(client, reverse(page)) == before


def test_detail_does_not_run_one_query_per_comment(client, ticket):
    technician = technician_of(ticket)
    client.force_login(technician)
    CommentFactory.create_batch(2, ticket=ticket, author=technician)
    before = count_queries(client, ticket.get_absolute_url())
    for _ in range(10):
        CommentFactory(ticket=ticket, author=technician_of(ticket))
    assert count_queries(client, ticket.get_absolute_url()) == before


def test_list_is_paginated(client):
    user = UserFactory()
    TicketFactory.create_batch(21, requester=user)
    client.force_login(user)
    assertContains(client.get(reverse("my-tickets")), "Página 1 de 2")
    assert len(client.get(f"{reverse('my-tickets')}?page=2").context["page"]) == 1


# Abertura


def test_open_ticket(client):
    user = UserFactory()
    client.force_login(user)
    file = SimpleUploadedFile("erro.txt", b"mensagem")
    response = client.post(reverse("ticket-open"), form_data(files=[file]))
    ticket = Ticket.objects.get()
    assertRedirects(response, ticket.get_absolute_url())
    assert ticket.priority == Priority.P1
    assert ticket.attachments.get().original_name == "erro.txt"


def test_open_ticket_rejects_bad_attachment(client):
    client.force_login(UserFactory())
    file = SimpleUploadedFile("virus.exe", b"MZ")
    response = client.post(reverse("ticket-open"), form_data(files=[file]))
    assertContains(response, "Envie imagem PNG")
    assert not Ticket.objects.exists()


def test_open_ticket_without_unit_explains_why(client):
    client.force_login(UserFactory(unit=None))
    assertContains(client.post(reverse("ticket-open"), form_data()), "não tem unidade")


def test_open_form_lists_subcategory_after_its_parent(client):
    parent = CategoryFactory(name="ZZ Rede")
    CategoryFactory(name="Cabo", parent=parent)
    client.force_login(UserFactory())
    html = client.get(reverse("ticket-open")).content.decode()
    assert html.index(">ZZ Rede<") < html.index(">ZZ Rede › Cabo<")


# Detalhe e ações


@pytest.mark.parametrize("role", [User.Role.REQUESTER, User.Role.TECHNICIAN])
def test_ticket_from_others_does_not_exist(client, ticket, role):
    client.force_login(UserFactory(role=role))
    assert client.get(ticket.get_absolute_url()).status_code == 404
    assert act(client, ticket, "assume").status_code == 404
    assert comment(client, ticket, body="Oi").status_code == 404


def test_assume_by_htmx_returns_updated_ticket(client, ticket):
    technician = technician_of(ticket)
    client.force_login(technician)
    response = act(client, ticket, "assume", headers=HTMX)
    assertTemplateUsed(response, "tickets/_ticket.html")
    assertNotContains(response, "<html")
    assertContains(response, "Em atendimento")
    ticket.refresh_from_db()
    assert ticket.technician == technician


def test_action_without_javascript_redirects(client, ticket):
    client.force_login(technician_of(ticket))
    assertRedirects(act(client, ticket, "assume"), ticket.get_absolute_url())


def test_invalid_action_shows_error(client, ticket):
    client.force_login(supervisor_of(ticket))
    assertContains(act(client, ticket, "resolve", headers=HTMX), "Não é possível resolver")
    response = act(client, ticket, "resolve", follow=True)
    assertContains(response, "Não é possível resolver")


def test_forbidden_action_returns_403(client, ticket):
    client.force_login(ticket.requester)
    assert act(client, ticket, "assume").status_code == 403


@pytest.mark.parametrize("action", ["inexistente", "comment"])
def test_unknown_action_returns_404(client, ticket, action):
    client.force_login(ticket.requester)
    assert act(client, ticket, action).status_code == 404


def test_action_does_not_accept_get(client, ticket):
    client.force_login(technician_of(ticket))
    url = reverse("ticket-action", args=[ticket.code, "assume"])
    assert client.get(url).status_code == 405


def test_cancel_without_reason_shows_error(client, ticket):
    client.force_login(ticket.requester)
    assertContains(act(client, ticket, "cancel", headers=HTMX), "Motivo: ")
    assertContains(act(client, ticket, "cancel", {"note": "Desisti"}, headers=HTMX), "Cancelado")


def test_supervisor_actions(client, ticket):
    technician = technician_of(ticket)
    client.force_login(supervisor_of(ticket))
    act(client, ticket, "assign", {"technician": technician.pk})
    act(client, ticket, "classify", {"impact": "low", "urgency": "low"})
    act(client, ticket, "override-priority", {"priority": "P1", "reason": "Urgente"})
    ticket.refresh_from_db()
    assert ticket.technician == technician
    assert ticket.impact == Level.LOW
    assert ticket.priority == Priority.P1


def test_buttons_follow_permissions(client, ticket):
    client.force_login(ticket.requester)
    response = client.get(ticket.get_absolute_url())
    assertContains(response, "Cancelar chamado")
    assertNotContains(response, "Assumir")
    assertNotContains(response, "nota interna")


# Comentários e anexos


def test_comment(client, ticket):
    client.force_login(ticket.requester)
    assertContains(comment(client, ticket, body="Alguma novidade?"), "Alguma novidade?")


def test_empty_comment_shows_error(client, ticket):
    client.force_login(ticket.requester)
    assertContains(comment(client, ticket, body=""), 'role="alert"')
    assert not Comment.objects.exists()


def test_comment_is_escaped(client, ticket):
    client.force_login(ticket.requester)
    assertNotContains(comment(client, ticket, body="<script>x</script>"), "<script>x")


def test_comment_on_closed_ticket_shows_error(client):
    ticket = TicketFactory(status=Status.CLOSED)
    client.force_login(ticket.requester)
    assertContains(comment(client, ticket, body="Oi"), "Não é possível comentar")


def test_internal_note_and_its_attachment_are_hidden_from_requester(client, ticket):
    technician = technician_of(ticket)
    client.force_login(technician)
    file = SimpleUploadedFile("senha.txt", b"segredo")
    comment(client, ticket, body="Suspeito do switch", is_internal="on", files=[file])
    attachment = ticket.attachments.get()
    url = reverse("ticket-attachment", args=[attachment.pk])
    assertContains(client.get(ticket.get_absolute_url()), "Suspeito do switch")
    assert client.get(url).status_code == 200

    client.force_login(ticket.requester)
    response = client.get(ticket.get_absolute_url())
    assertNotContains(response, "Suspeito do switch")
    assertNotContains(response, "senha.txt")
    assert client.get(url).status_code == 404


def test_attachment_download(client, ticket):
    services.add_comment(
        ticket=ticket,
        author=ticket.requester,
        body="Segue",
        files=[SimpleUploadedFile("erro.txt", b"mensagem")],
    )
    url = reverse("ticket-attachment", args=[ticket.attachments.get().pk])
    client.force_login(ticket.requester)
    response = client.get(url)
    assert b"".join(response.streaming_content) == b"mensagem"
    assert response["Content-Disposition"] == 'attachment; filename="erro.txt"'

    client.force_login(UserFactory())
    assert client.get(url).status_code == 404


# Admin


def test_admin_shows_tickets_read_only(client, ticket):
    client.force_login(UserFactory(is_staff=True, is_superuser=True))
    url = reverse("admin:tickets_ticket_change", args=[ticket.pk])
    assertContains(client.get(url), ticket.code)
    assert client.post(url, {"title": "Outro"}).status_code == 403
    assertContains(client.get(reverse("admin:tickets_ticket_changelist")), ticket.code)
