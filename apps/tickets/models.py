from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.sla.models import Priority


class Level(models.TextChoices):
    HIGH = "high", _("Alto")
    MEDIUM = "medium", _("Médio")
    LOW = "low", _("Baixo")


class Status(models.TextChoices):
    NEW = "new", _("Novo")
    IN_PROGRESS = "in_progress", _("Em atendimento")
    WAITING_USER = "waiting_user", _("Aguardando usuário")
    WAITING_THIRD_PARTY = "waiting_third_party", _("Aguardando terceiro")
    RESOLVED = "resolved", _("Resolvido")
    REOPENED = "reopened", _("Reaberto")
    CLOSED = "closed", _("Fechado")
    CANCELLED = "cancelled", _("Cancelado")


class Category(models.Model):
    name = models.CharField(_("nome"), max_length=60)
    parent = models.ForeignKey(
        "self",
        verbose_name=_("categoria principal"),
        on_delete=models.PROTECT,
        related_name="children",
        null=True,
        blank=True,
        limit_choices_to={"parent": None},
    )

    class Meta:
        verbose_name = _("categoria")
        verbose_name_plural = _("categorias")
        constraints = [
            models.UniqueConstraint(
                fields=["parent", "name"], name="category_unique_name", nulls_distinct=False
            ),
        ]

    def __str__(self) -> str:
        return f"{self.parent.name} › {self.name}" if self.parent else self.name


class TicketCounter(models.Model):
    year = models.PositiveSmallIntegerField(primary_key=True)
    last_number = models.PositiveIntegerField(default=0)

    def __str__(self) -> str:
        return f"{self.year}: {self.last_number}"


class Ticket(models.Model):
    code = models.CharField(_("código"), max_length=20, unique=True, editable=False)
    title = models.CharField(_("título"), max_length=120)
    description = models.TextField(_("descrição"))
    category = models.ForeignKey(Category, verbose_name=_("categoria"), on_delete=models.PROTECT)
    impact = models.CharField(_("impacto"), max_length=10, choices=Level)
    urgency = models.CharField(_("urgência"), max_length=10, choices=Level)
    priority = models.CharField(_("prioridade"), max_length=2, choices=Priority)
    priority_overridden = models.BooleanField(_("prioridade definida à mão"), default=False)
    status = models.CharField(_("situação"), max_length=20, choices=Status, default=Status.NEW)
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("solicitante"),
        on_delete=models.PROTECT,
        related_name="requested_tickets",
    )
    technician = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("técnico"),
        on_delete=models.PROTECT,
        related_name="assigned_tickets",
        null=True,
    )
    # Copiada do solicitante na abertura: mudar de filial não leva os chamados antigos junto.
    unit = models.ForeignKey(
        "organization.Unit", verbose_name=_("unidade"), on_delete=models.PROTECT
    )
    equipment = models.ForeignKey(
        "inventory.Equipment",
        verbose_name=_("equipamento"),
        on_delete=models.PROTECT,
        related_name="tickets",
        null=True,
        blank=True,
    )
    opened_at = models.DateTimeField(_("aberto em"), default=timezone.now)
    # Prazos copiados da política: editá-la só afeta chamados novos. Nulos se não há SLA.
    response_target_minutes = models.PositiveIntegerField(null=True, editable=False)
    resolution_target_minutes = models.PositiveIntegerField(null=True, editable=False)
    # Calculados a partir deles e gravados, para a fila e o painel filtrarem no banco.
    response_risk_at = models.DateTimeField(null=True, editable=False)
    response_due_at = models.DateTimeField(_("responder até"), null=True, editable=False)
    resolution_risk_at = models.DateTimeField(null=True, editable=False)
    resolution_due_at = models.DateTimeField(_("resolver até"), null=True, editable=False)
    first_response_at = models.DateTimeField(_("primeira resposta em"), null=True)
    resolved_at = models.DateTimeField(_("resolvido em"), null=True)
    closed_at = models.DateTimeField(_("fechado em"), null=True)

    class Meta:
        verbose_name = _("chamado")
        verbose_name_plural = _("chamados")
        ordering = ["-opened_at", "-pk"]
        indexes = [models.Index(fields=["unit", "status"])]

    def __str__(self) -> str:
        return f"{self.code} {self.title}"

    def get_absolute_url(self) -> str:
        return reverse("ticket-detail", args=[self.code])


class Comment(models.Model):
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    body = models.TextField(_("mensagem"))
    is_internal = models.BooleanField(_("nota interna"), default=False)
    created_at = models.DateTimeField(_("criado em"), default=timezone.now)

    class Meta:
        verbose_name = _("comentário")
        verbose_name_plural = _("comentários")
        ordering = ["created_at", "pk"]

    def __str__(self) -> str:
        return f"{self.ticket_id}: {self.body[:40]}"


def attachment_path(instance: "Attachment", filename: str) -> str:
    # O nome original é guardado à parte, para não confiar nele no disco.
    return f"tickets/{instance.ticket.code}/{uuid4().hex}{Path(filename).suffix.lower()}"


class Attachment(models.Model):
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="attachments")
    # Nulo quando veio na abertura. Anexo de nota interna é tão restrito quanto ela.
    comment = models.ForeignKey(
        Comment, on_delete=models.CASCADE, related_name="attachments", null=True
    )
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    file = models.FileField(_("arquivo"), upload_to=attachment_path)
    original_name = models.CharField(_("nome original"), max_length=255)

    class Meta:
        verbose_name = _("anexo")
        verbose_name_plural = _("anexos")
        ordering = ["pk"]

    def __str__(self) -> str:
        return self.original_name


class TicketEvent(models.Model):
    class Field(models.TextChoices):
        STATUS = "status", _("Situação")
        TECHNICIAN = "technician", _("Técnico")
        PRIORITY = "priority", _("Prioridade")
        IMPACT = "impact", _("Impacto")
        URGENCY = "urgency", _("Urgência")
        EQUIPMENT = "equipment", _("Equipamento")

    CHOICES = {
        Field.STATUS: Status,
        Field.PRIORITY: Priority,
        Field.IMPACT: Level,
        Field.URGENCY: Level,
    }

    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="events")
    # Nulo quando a mudança é automática.
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    field = models.CharField(_("campo"), max_length=20, choices=Field)
    old_value = models.CharField(_("valor antigo"), max_length=160, blank=True)
    new_value = models.CharField(_("valor novo"), max_length=160, blank=True)
    note = models.TextField(_("motivo"), blank=True)
    created_at = models.DateTimeField(_("em"), default=timezone.now)

    class Meta:
        verbose_name = _("evento")
        verbose_name_plural = _("histórico")
        ordering = ["created_at", "pk"]

    def __str__(self) -> str:
        return f"{self.get_field_display()}: {self.old_label} → {self.new_label}"

    def _label(self, value: str) -> str:
        choices = self.CHOICES.get(self.field)
        return str(choices(value).label) if choices and value else value

    @property
    def old_label(self) -> str:
        return self._label(self.old_value)

    @property
    def new_label(self) -> str:
        return self._label(self.new_value)


class TicketPause(models.Model):
    """Período em que o relógio do SLA não corre."""

    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="pauses")
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["started_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["ticket"],
                condition=models.Q(ended_at=None),
                name="one_open_pause_per_ticket",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.ticket_id}: {self.started_at} - {self.ended_at or ''}"


class SLANotification(models.Model):
    """Alerta de prazo já enviado. A restrição única impede o segundo aviso igual."""

    class Kind(models.TextChoices):
        RESPONSE = "response", _("Primeira resposta")
        RESOLUTION = "resolution", _("Resolução")

    class Situation(models.TextChoices):
        AT_RISK = "at_risk", _("Em risco")
        BREACHED = "breached", _("Violado")

    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="sla_notifications")
    kind = models.CharField(_("prazo"), max_length=10, choices=Kind)
    situation = models.CharField(_("situação"), max_length=10, choices=Situation)
    sent_at = models.DateTimeField(_("enviado em"), default=timezone.now)

    class Meta:
        verbose_name = _("alerta de SLA")
        verbose_name_plural = _("alertas de SLA")
        constraints = [
            models.UniqueConstraint(
                fields=["ticket", "kind", "situation"], name="one_sla_notification_each"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.ticket_id}: {self.kind} {self.situation}"


class Rating(models.Model):
    """Pesquisa de satisfação (CSAT): uma por chamado, respondida pelo solicitante."""

    ticket = models.OneToOneField(Ticket, on_delete=models.CASCADE, related_name="rating")
    score = models.PositiveSmallIntegerField(
        _("nota"), validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(_("comentário"), blank=True)
    created_at = models.DateTimeField(_("respondida em"), default=timezone.now)

    class Meta:
        verbose_name = _("avaliação")
        verbose_name_plural = _("avaliações")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(score__gte=1, score__lte=5), name="rating_score_1_to_5"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.ticket_id}: {self.score}"
