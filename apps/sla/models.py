from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _


class Priority(models.TextChoices):
    P1 = "P1", _("P1 Crítica")
    P2 = "P2", _("P2 Alta")
    P3 = "P3", _("P3 Média")
    P4 = "P4", _("P4 Baixa")


class SLAPolicy(models.Model):
    """Prazos de cada prioridade, em minutos de expediente."""

    priority = models.CharField(_("prioridade"), max_length=2, choices=Priority, unique=True)
    response_minutes = models.PositiveIntegerField(
        _("primeira resposta (minutos)"), validators=[MinValueValidator(1)]
    )
    resolution_minutes = models.PositiveIntegerField(
        _("resolução (minutos)"), validators=[MinValueValidator(1)]
    )

    class Meta:
        verbose_name = _("política de SLA")
        verbose_name_plural = _("políticas de SLA")
        ordering = ["priority"]

    def __str__(self) -> str:
        return self.get_priority_display()


class BusinessHours(models.Model):
    class Weekday(models.IntegerChoices):
        MONDAY = 0, _("Segunda-feira")
        TUESDAY = 1, _("Terça-feira")
        WEDNESDAY = 2, _("Quarta-feira")
        THURSDAY = 3, _("Quinta-feira")
        FRIDAY = 4, _("Sexta-feira")
        SATURDAY = 5, _("Sábado")
        SUNDAY = 6, _("Domingo")

    weekday = models.PositiveSmallIntegerField(_("dia da semana"), choices=Weekday, unique=True)
    start = models.TimeField(_("início"))
    end = models.TimeField(_("fim"))

    class Meta:
        verbose_name = _("expediente")
        verbose_name_plural = _("expediente")
        ordering = ["weekday"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end__gt=models.F("start")),
                name="business_hours_end_after_start",
                violation_error_message=_("O fim precisa ser depois do início."),
            ),
        ]

    def __str__(self) -> str:
        return self.get_weekday_display()


class Holiday(models.Model):
    date = models.DateField(_("data"))
    name = models.CharField(_("nome"), max_length=80)
    unit = models.ForeignKey(
        "organization.Unit",
        verbose_name=_("unidade"),
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        help_text=_("Deixe em branco se vale para todas."),
    )

    class Meta:
        verbose_name = _("feriado")
        verbose_name_plural = _("feriados")
        ordering = ["date"]
        constraints = [
            models.UniqueConstraint(
                fields=["date", "unit"], name="holiday_unique_per_unit", nulls_distinct=False
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.date:%d/%m/%Y})"
