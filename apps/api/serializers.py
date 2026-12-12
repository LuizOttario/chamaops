from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import OpenApiExample, extend_schema_field, extend_schema_serializer
from rest_framework import serializers

from apps.accounts.models import User
from apps.inventory.models import Equipment, Movement
from apps.inventory.services import save_equipment
from apps.organization.models import Unit
from apps.sla.calculator import Situation
from apps.tickets.models import Category, Comment, Level, Priority, Ticket
from apps.tickets.policies import assignable_technicians, available_actions
from apps.tickets.transitions import Action


class UnitSerializer(serializers.ModelSerializer):
    class Meta:
        model = Unit
        fields = ["id", "name"]


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name", "parent"]


# Chamados


class TicketSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    unit_name = serializers.CharField(source="unit.name", read_only=True)
    requester = serializers.StringRelatedField()
    technician = serializers.StringRelatedField()
    equipment = serializers.SlugRelatedField(slug_field="asset_tag", read_only=True)
    sla = serializers.ChoiceField(
        choices=list(Situation),
        read_only=True,
        allow_blank=True,
        help_text="Situação do prazo. Vazia quando não há prazo ou o chamado foi cancelado.",
    )

    class Meta:
        model = Ticket
        fields = [
            "code",
            "title",
            "status",
            "priority",
            "sla",
            "category",
            "category_name",
            "unit",
            "unit_name",
            "requester",
            "technician",
            "equipment",
            "opened_at",
            "resolution_due_at",
            "resolved_at",
        ]
        read_only_fields = fields


class TicketDetailSerializer(TicketSerializer):
    available_actions = serializers.SerializerMethodField(
        help_text="O que quem consultou pode fazer agora. Cada item é o final do endereço da ação."
    )

    class Meta(TicketSerializer.Meta):
        fields = [
            *TicketSerializer.Meta.fields,
            "description",
            "impact",
            "urgency",
            "first_response_at",
            "response_due_at",
            "closed_at",
            "available_actions",
        ]
        read_only_fields = fields

    def get_available_actions(self, ticket: Ticket) -> list[str]:
        actions = available_actions(self.context["request"].user, ticket)
        return [
            "start" if action == Action.ASSUME else action.value
            for action in actions
            if action not in {Action.COMMENT, Action.ADD_NOTE}
        ]


@extend_schema_serializer(
    examples=[
        OpenApiExample(
            "Impressora parada",
            value={
                "title": "Impressora não puxa papel",
                "description": "Parou hoje cedo, com a bandeja cheia.",
                "category": 1,
                "impact": "medium",
                "urgency": "high",
            },
        )
    ]
)
class NewTicketSerializer(serializers.ModelSerializer):
    equipment = serializers.CharField(
        required=False, help_text="Patrimônio de um equipamento sob sua responsabilidade."
    )

    class Meta:
        model = Ticket
        fields = ["title", "description", "category", "impact", "urgency", "equipment"]

    def validate_equipment(self, asset_tag: str) -> Equipment:
        own = self.context["request"].user.equipment.exclude(status=Equipment.Status.DISCARDED)
        if equipment := own.filter(asset_tag__iexact=asset_tag).first():
            return equipment
        raise serializers.ValidationError(_("Escolha um equipamento sob sua responsabilidade."))


class AssignSerializer(serializers.Serializer):
    technician = serializers.SlugRelatedField(
        slug_field="email", queryset=assignable_technicians(), help_text="E-mail do técnico."
    )


class CancelSerializer(serializers.Serializer):
    note = serializers.CharField(help_text="Motivo.")


class RateSerializer(serializers.Serializer):
    score = serializers.IntegerField(min_value=1, max_value=5, help_text="De 1 a 5.")
    comment = serializers.CharField(required=False, default="", allow_blank=True)


class ClassifySerializer(serializers.Serializer):
    impact = serializers.ChoiceField(choices=Level.choices)
    urgency = serializers.ChoiceField(choices=Level.choices)


class OverridePrioritySerializer(serializers.Serializer):
    priority = serializers.ChoiceField(choices=Priority.choices)
    reason = serializers.CharField(help_text="Justificativa.")


class LinkEquipmentSerializer(serializers.Serializer):
    asset_tag = serializers.CharField(
        allow_blank=True, help_text="Patrimônio. Em branco, desfaz o vínculo."
    )


@extend_schema_serializer(
    examples=[OpenApiExample("Comentário", value={"body": "Troquei o cabo. Pode testar?"})]
)
class CommentSerializer(serializers.ModelSerializer):
    author = serializers.StringRelatedField()

    class Meta:
        model = Comment
        fields = ["id", "author", "body", "is_internal", "created_at"]
        read_only_fields = ["created_at"]


# Inventário


@extend_schema_serializer(
    examples=[
        OpenApiExample(
            "Notebook",
            value={
                "asset_tag": "PAT-0042",
                "type": "notebook",
                "brand": "Dell",
                "model": "Latitude 5440",
                "status": "in_use",
                "unit": 1,
                "responsible": "ana@example.com",
            },
            request_only=True,
        )
    ]
)
class EquipmentSerializer(serializers.ModelSerializer):
    unit_name = serializers.CharField(source="unit.name", read_only=True)
    responsible = serializers.SlugRelatedField(
        slug_field="email",
        queryset=User.objects.all(),
        required=False,
        allow_null=True,
        help_text="E-mail do responsável.",
    )

    class Meta:
        model = Equipment
        fields = [
            "id",
            "asset_tag",
            "type",
            "brand",
            "model",
            "serial_number",
            "hostname",
            "ip_address",
            "mac_address",
            "operating_system",
            "status",
            "unit",
            "unit_name",
            "sector",
            "responsible",
            "purchased_on",
            "warranty_until",
            "notes",
        ]
        # O model padroniza estes dois antes de validar; aqui a conferência viria cedo demais.
        extra_kwargs = {"asset_tag": {"validators": []}, "mac_address": {"validators": []}}

    def validate(self, data: dict) -> dict:
        self.equipment = self.instance or Equipment()
        for name, value in data.items():
            setattr(self.equipment, name, value)
        try:
            self.equipment.full_clean()
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.message_dict) from error
        return data

    def save(self, **kwargs) -> Equipment:
        self.instance = save_equipment(self.equipment, self.context["request"].user)
        return self.instance


class ChangeSerializer(serializers.Serializer):
    field = serializers.CharField()
    old = serializers.CharField()
    new = serializers.CharField()


class MovementSerializer(serializers.ModelSerializer):
    equipment = serializers.SlugRelatedField(slug_field="asset_tag", read_only=True)
    actor = serializers.StringRelatedField()
    changes = serializers.SerializerMethodField()

    class Meta:
        model = Movement
        fields = ["id", "equipment", "actor", "created_at", "is_entry", "changes"]
        read_only_fields = fields

    @extend_schema_field(ChangeSerializer(many=True))
    def get_changes(self, movement: Movement) -> list[dict]:
        changes = [{"field": field, "old": old, "new": new} for field, old, new in movement.changes]
        return ChangeSerializer(changes, many=True).data
