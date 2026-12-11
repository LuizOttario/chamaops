import re

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class Equipment(models.Model):
    class Type(models.TextChoices):
        DESKTOP = "desktop", _("Desktop")
        NOTEBOOK = "notebook", _("Notebook")
        PRINTER = "printer", _("Impressora")
        SWITCH = "switch", _("Switch")
        ROUTER = "router", _("Roteador")
        ACCESS_POINT = "access_point", _("Access point")
        MONITOR = "monitor", _("Monitor")
        UPS = "ups", _("Nobreak")
        PHONE = "phone", _("Celular")
        OTHER = "other", _("Outro")

    class Status(models.TextChoices):
        IN_USE = "in_use", _("Em uso")
        STOCK = "stock", _("Estoque")
        MAINTENANCE = "maintenance", _("Manutenção")
        LOANED = "loaned", _("Emprestado")
        DISCARDED = "discarded", _("Descartado")

    asset_tag = models.CharField(_("patrimônio"), max_length=30, unique=True)
    type = models.CharField(_("tipo"), max_length=20, choices=Type)
    brand = models.CharField(_("marca"), max_length=60, blank=True)
    model = models.CharField(_("modelo"), max_length=80, blank=True)
    serial_number = models.CharField(_("número de série"), max_length=80, blank=True)
    hostname = models.CharField(_("hostname"), max_length=63, blank=True)
    ip_address = models.GenericIPAddressField(_("IP"), null=True, blank=True)
    mac_address = models.CharField(
        _("MAC"),
        max_length=17,
        blank=True,
        validators=[
            RegexValidator(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$", _("Use o formato AA:BB:CC:DD:EE:FF."))
        ],
    )
    operating_system = models.CharField(_("sistema operacional"), max_length=60, blank=True)
    status = models.CharField(_("situação"), max_length=20, choices=Status, default=Status.IN_USE)
    unit = models.ForeignKey(
        "organization.Unit", verbose_name=_("unidade"), on_delete=models.PROTECT
    )
    sector = models.ForeignKey(
        "organization.Sector",
        verbose_name=_("setor"),
        on_delete=models.PROTECT,
        null=True,
        blank=True,
    )
    responsible = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("responsável"),
        on_delete=models.PROTECT,
        related_name="equipment",
        null=True,
        blank=True,
    )
    purchased_on = models.DateField(_("data de compra"), null=True, blank=True)
    warranty_until = models.DateField(_("garantia até"), null=True, blank=True)
    notes = models.TextField(_("observações"), blank=True)

    class Meta:
        verbose_name = _("equipamento")
        verbose_name_plural = _("equipamentos")
        ordering = ["asset_tag"]

    def __str__(self) -> str:
        name = " ".join(filter(None, [self.get_type_display(), self.brand, self.model]))
        return f"{self.asset_tag} · {name}"

    def get_absolute_url(self) -> str:
        return reverse("equipment-detail", args=[self.pk])

    def clean_fields(self, exclude=None) -> None:
        # Formulário, admin e CSV passam por aqui, então todos gravam no mesmo formato.
        self.asset_tag = self.asset_tag.strip().upper()
        digits = re.sub(r"[:.\-\s]", "", self.mac_address)
        if len(digits) == 12:
            self.mac_address = ":".join(re.findall("..", digits.upper()))
        super().clean_fields(exclude=exclude)


class Movement(models.Model):
    """Mudança de unidade, setor, responsável ou situação."""

    TRACKED = ["unit", "sector", "responsible", "status"]

    equipment = models.ForeignKey(Equipment, on_delete=models.CASCADE, related_name="movements")
    # Nulo quando veio do comando de importação.
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True
    )
    created_at = models.DateTimeField(_("em"), default=timezone.now)
    from_unit = models.ForeignKey(
        "organization.Unit", on_delete=models.PROTECT, related_name="+", null=True
    )
    to_unit = models.ForeignKey(
        "organization.Unit", on_delete=models.PROTECT, related_name="+", null=True
    )
    from_sector = models.ForeignKey(
        "organization.Sector", on_delete=models.PROTECT, related_name="+", null=True
    )
    to_sector = models.ForeignKey(
        "organization.Sector", on_delete=models.PROTECT, related_name="+", null=True
    )
    from_responsible = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True
    )
    to_responsible = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True
    )
    # Vazio na entrada do equipamento no inventário.
    from_status = models.CharField(max_length=20, choices=Equipment.Status, blank=True)
    to_status = models.CharField(max_length=20, choices=Equipment.Status)

    class Meta:
        verbose_name = _("movimentação")
        verbose_name_plural = _("movimentações")
        ordering = ["-created_at", "-pk"]

    def __str__(self) -> str:
        return f"{self.equipment_id}: {self.created_at:%d/%m/%Y}"

    @property
    def is_entry(self) -> bool:
        return not self.from_status

    @property
    def changes(self) -> list[tuple[str, str, str]]:
        """O que mudou: (campo, antes, depois)."""
        result = []
        for name in self.TRACKED:
            old, new = getattr(self, f"from_{name}"), getattr(self, f"to_{name}")
            if old != new:
                if name == "status":
                    old, new = self.get_from_status_display(), self.get_to_status_display()
                label = Equipment._meta.get_field(name).verbose_name
                result.append((label, str(old or ""), str(new or "")))
        return result
