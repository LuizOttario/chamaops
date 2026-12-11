from django.db import models
from django.utils.translation import gettext_lazy as _


class Unit(models.Model):
    name = models.CharField(_("nome"), max_length=80, unique=True)

    class Meta:
        verbose_name = _("unidade")
        verbose_name_plural = _("unidades")
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Sector(models.Model):
    name = models.CharField(_("nome"), max_length=80, unique=True)

    class Meta:
        verbose_name = _("setor")
        verbose_name_plural = _("setores")
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name
