from django.db.models import QuerySet
from django.http import Http404
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView

from apps.dashboard.forms import DashboardFilterForm
from apps.dashboard.metrics import METRICS, Scope
from apps.inventory.models import Equipment, Movement
from apps.inventory.policies import visible_equipment
from apps.organization.models import Unit
from apps.tickets import policies, services
from apps.tickets.models import Category, Comment, Ticket
from apps.tickets.sla import with_sla
from apps.tickets.transitions import Action

from . import serializers
from .filters import EquipmentFilter, MovementFilter, TicketFilter
from .permissions import CanSeeDashboard, IsSupport


class LoginView(TokenObtainPairView):
    """Troca e-mail e senha por um token de acesso e um de renovação."""

    # Dificulta adivinhar senhas.
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"


class VisibleMixin:
    """Só devolve o que a pessoa pode ver; o resto responde 404."""

    def visible(self) -> QuerySet:
        raise NotImplementedError

    def get_queryset(self) -> QuerySet:
        if getattr(self, "swagger_fake_view", False):  # gerando a documentação, sem usuário
            return self.queryset
        return self.visible()


def ticket_action(summary: str, body: type | None = None):
    """Um POST em /tickets/<código>/<nome da função>/ que devolve o chamado atualizado."""

    def decorate(function):
        path = function.__name__.replace("_", "-")
        view = action(detail=True, methods=["post"], url_path=path)(function)
        return extend_schema(
            summary=summary, request=body, responses=serializers.TicketDetailSerializer
        )(view)

    return decorate


class TicketViewSet(
    VisibleMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Chamados que a pessoa pode ver."""

    queryset = Ticket.objects.all()
    lookup_field = "code"
    filterset_class = TicketFilter
    search_fields = ["code", "title", "requester__first_name", "requester__last_name"]
    ordering_fields = ["opened_at", "priority", "resolution_due_at"]

    def visible(self) -> QuerySet[Ticket]:
        return with_sla(policies.visible_tickets(self.request.user)).select_related(
            "category", "unit", "requester", "technician", "equipment"
        )

    def get_serializer_class(self):
        if self.action == "list":
            return serializers.TicketSerializer
        return serializers.TicketDetailSerializer

    @extend_schema(
        summary="Abrir chamado",
        request=serializers.NewTicketSerializer,
        responses={201: serializers.TicketDetailSerializer},
    )
    def create(self, request: Request) -> Response:
        data = self._read(serializers.NewTicketSerializer)
        ticket = services.open_ticket(requester=request.user, **data)
        return self._answer(ticket, status.HTTP_201_CREATED)

    @ticket_action("Assumir o chamado")
    def start(self, request: Request, code: str) -> Response:
        return self._answer(services.assume(ticket=self.get_object(), user=request.user))

    @ticket_action("Atribuir a um técnico", serializers.AssignSerializer)
    def assign(self, request: Request, code: str) -> Response:
        return self._run(services.assign, serializers.AssignSerializer)

    @ticket_action("Corrigir impacto e urgência", serializers.ClassifySerializer)
    def classify(self, request: Request, code: str) -> Response:
        return self._run(services.classify, serializers.ClassifySerializer)

    @ticket_action("Definir a prioridade", serializers.OverridePrioritySerializer)
    def override_priority(self, request: Request, code: str) -> Response:
        return self._run(services.override_priority, serializers.OverridePrioritySerializer)

    @ticket_action("Vincular um equipamento", serializers.LinkEquipmentSerializer)
    def link_equipment(self, request: Request, code: str) -> Response:
        return self._run(services.link_equipment, serializers.LinkEquipmentSerializer)

    @ticket_action("Aguardar o usuário")
    def wait_user(self, request: Request, code: str) -> Response:
        return self._change_status(Action.WAIT_USER)

    @ticket_action("Aguardar um terceiro")
    def wait_third_party(self, request: Request, code: str) -> Response:
        return self._change_status(Action.WAIT_THIRD_PARTY)

    @ticket_action("Retomar o atendimento")
    def resume(self, request: Request, code: str) -> Response:
        return self._change_status(Action.RESUME)

    @ticket_action("Resolver")
    def resolve(self, request: Request, code: str) -> Response:
        return self._change_status(Action.RESOLVE)

    @ticket_action("Reabrir")
    def reopen(self, request: Request, code: str) -> Response:
        return self._change_status(Action.REOPEN)

    @ticket_action("Confirmar a solução")
    def close(self, request: Request, code: str) -> Response:
        return self._change_status(Action.CLOSE)

    @ticket_action("Avaliar o atendimento (CSAT)", serializers.RateSerializer)
    def rate(self, request: Request, code: str) -> Response:
        return self._run(services.rate, serializers.RateSerializer)

    @ticket_action("Cancelar", serializers.CancelSerializer)
    def cancel(self, request: Request, code: str) -> Response:
        return self._change_status(Action.CANCEL, serializers.CancelSerializer)

    def _read(self, serializer_class: type) -> dict:
        serializer = serializer_class(data=self.request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    def _run(self, service, serializer_class: type) -> Response:
        ticket = self.get_object()
        data = self._read(serializer_class)
        return self._answer(service(ticket=ticket, user=self.request.user, **data))

    def _change_status(self, name: Action, serializer_class: type | None = None) -> Response:
        ticket = self.get_object()
        data = self._read(serializer_class) if serializer_class else {}
        return self._answer(
            services.change_status(ticket=ticket, user=self.request.user, action=name, **data)
        )

    def _answer(self, ticket: Ticket, code: int = status.HTTP_200_OK) -> Response:
        # Relê para trazer a situação do prazo, que o banco calcula.
        return Response(self.get_serializer(self.get_queryset().get(pk=ticket.pk)).data, code)


@extend_schema(parameters=[OpenApiParameter("ticket_code", str, OpenApiParameter.PATH)])
class CommentViewSet(VisibleMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """Comentários de um chamado. Notas internas só aparecem para a equipe técnica."""

    queryset = Comment.objects.all()
    serializer_class = serializers.CommentSerializer
    search_fields = ["body"]
    ordering_fields = ["created_at"]

    def _ticket(self) -> Ticket:
        tickets = policies.visible_tickets(self.request.user)
        return get_object_or_404(tickets, code=self.kwargs["ticket_code"])

    def visible(self) -> QuerySet[Comment]:
        return policies.visible_comments(self.request.user, self._ticket()).select_related("author")

    @extend_schema(summary="Comentar")
    def create(self, request: Request, ticket_code: str) -> Response:
        ticket = self._ticket()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        comment = services.add_comment(
            ticket=ticket, author=request.user, **serializer.validated_data
        )
        return Response(self.get_serializer(comment).data, status.HTTP_201_CREATED)


class EquipmentViewSet(
    VisibleMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Equipamentos da unidade. Não se apagam: saem de uso como descartados."""

    queryset = Equipment.objects.all()
    serializer_class = serializers.EquipmentSerializer
    permission_classes = [IsAuthenticated, IsSupport]
    filterset_class = EquipmentFilter
    search_fields = ["asset_tag", "hostname", "ip_address", "serial_number", "brand", "model"]
    ordering_fields = ["asset_tag", "warranty_until"]

    def visible(self) -> QuerySet[Equipment]:
        return visible_equipment(self.request.user).select_related("unit", "responsible")


class MovementViewSet(VisibleMixin, viewsets.ReadOnlyModelViewSet):
    """Histórico de movimentações dos equipamentos da unidade."""

    queryset = Movement.objects.all()
    serializer_class = serializers.MovementSerializer
    permission_classes = [IsAuthenticated, IsSupport]
    filterset_class = MovementFilter
    search_fields = ["equipment__asset_tag"]
    ordering_fields = ["created_at"]

    def visible(self) -> QuerySet[Movement]:
        equipment = visible_equipment(self.request.user)
        return Movement.objects.filter(equipment__in=equipment).select_related(
            "equipment",
            "actor",
            "from_unit",
            "to_unit",
            "from_sector",
            "to_sector",
            "from_responsible",
            "to_responsible",
        )


class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Category.objects.order_by("name", "pk")
    serializer_class = serializers.CategorySerializer
    filterset_fields = ["parent"]
    search_fields = ["name"]
    ordering_fields = ["name"]


class UnitViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Unit.objects.order_by("name")
    serializer_class = serializers.UnitSerializer
    search_fields = ["name"]
    ordering_fields = ["name"]


class MetricView(APIView):
    """Indicadores do painel, para supervisores e administradores."""

    permission_classes = [IsAuthenticated, CanSeeDashboard]

    @extend_schema(
        parameters=[
            OpenApiParameter("name", str, OpenApiParameter.PATH, enum=list(METRICS)),
            OpenApiParameter("start", OpenApiTypes.DATE, description="Sem datas: seis meses."),
            OpenApiParameter("end", OpenApiTypes.DATE),
            OpenApiParameter("unit", int, description="Só para administradores."),
        ],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request: Request, name: str) -> Response:
        if name not in METRICS:
            raise Http404
        form = DashboardFilterForm(request.query_params, user=request.user)
        if not form.is_valid():
            raise ValidationError(form.errors)
        return Response(METRICS[name](Scope.build(request.user, **form.cleaned_data)))
