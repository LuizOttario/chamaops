from datetime import date, timedelta

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import User
from apps.core.forms import StyledFormMixin
from apps.organization.models import Unit

MAX_DAYS = 731


def default_period() -> tuple[date, date]:
    """Os últimos seis meses, contando o atual."""
    today = timezone.localdate()
    months = today.year * 12 + today.month - 1 - 5
    return date(months // 12, months % 12 + 1, 1), today


class DashboardFilterForm(StyledFormMixin, forms.Form):
    start = forms.DateField(
        label=_("De"),
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    end = forms.DateField(
        label=_("Até"),
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    unit = forms.ModelChoiceField(
        label=_("Unidade"), required=False, queryset=Unit.objects.all(), empty_label=_("Todas")
    )

    def __init__(self, data, *args, user: User, **kwargs):
        start, end = default_period()
        # Com os dois em branco vale o período padrão, que já aparece preenchido nos campos.
        if not data.get("start") and not data.get("end"):
            data = data.copy()
            data.update({"start": start.isoformat(), "end": end.isoformat()})
        super().__init__(data, *args, **kwargs)
        if user.role != User.Role.ADMIN:
            del self.fields["unit"]

    def clean(self):
        data = super().clean()
        start, end = data.get("start"), data.get("end")
        if self.errors:
            return data
        if not start or not end:
            raise ValidationError(_("Preencha as duas datas."))
        if start > end:
            raise ValidationError(_("A data inicial é depois da final."))
        if end - start > timedelta(days=MAX_DAYS):
            raise ValidationError(_("Escolha um período de até dois anos."))
        return data
