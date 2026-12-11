from datetime import timedelta

from django import forms
from django.core.validators import FileExtensionValidator
from django.db.models import Q, QuerySet
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import User
from apps.core.forms import StyledFormMixin
from apps.organization.models import Unit

from .models import Equipment

WARRANTY_DAYS = [30, 60, 90]
MAX_CSV_SIZE = 5 * 1024 * 1024


class EquipmentForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Equipment
        fields = [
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
            "sector",
            "responsible",
            "purchased_on",
            "warranty_until",
            "notes",
        ]
        widgets = {
            "purchased_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "warranty_until": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, user: User, **kwargs):
        super().__init__(*args, **kwargs)
        # Cadastro novo só na própria unidade; transferir um existente, para qualquer uma.
        if not self.instance.pk and user.role != User.Role.ADMIN:
            self.fields["unit"].queryset = Unit.objects.filter(pk=user.unit_id)
            self.fields["unit"].initial = user.unit_id


class EquipmentFilterForm(StyledFormMixin, forms.Form):
    EXPIRED = "expired"

    q = forms.CharField(label=_("Buscar"), required=False)
    type = forms.ChoiceField(
        label=_("Tipo"), required=False, choices=[("", _("Todos")), *Equipment.Type.choices]
    )
    status = forms.ChoiceField(
        label=_("Situação"), required=False, choices=[("", _("Todas")), *Equipment.Status.choices]
    )
    unit = forms.ModelChoiceField(
        label=_("Unidade"), required=False, queryset=Unit.objects.all(), empty_label=_("Todas")
    )
    warranty = forms.ChoiceField(
        label=_("Garantia"),
        required=False,
        choices=[
            ("", _("Todas")),
            (EXPIRED, _("Vencida")),
            *[(str(days), f"Vence em {days} dias") for days in WARRANTY_DAYS],
        ],
    )

    def apply(self, equipment: QuerySet[Equipment]) -> QuerySet[Equipment]:
        self.is_valid()  # um filtro inválido na URL é apenas ignorado
        data = self.cleaned_data
        for name in ["type", "status", "unit"]:
            if value := data.get(name):
                equipment = equipment.filter(**{name: value})
        if warranty := data.get("warranty"):
            equipment = equipment.filter(warranty_condition(warranty))
        if q := data.get("q"):
            equipment = equipment.filter(
                Q(asset_tag__icontains=q)
                | Q(hostname__icontains=q)
                | Q(ip_address__icontains=q)
                | Q(serial_number__icontains=q)
                | Q(brand__icontains=q)
                | Q(model__icontains=q)
            )
        return equipment


def warranty_condition(value: str) -> Q:
    today = timezone.localdate()
    active = ~Q(status=Equipment.Status.DISCARDED)
    if value == EquipmentFilterForm.EXPIRED:
        return active & Q(warranty_until__lt=today)
    return active & Q(warranty_until__range=(today, today + timedelta(days=int(value))))


class ImportForm(forms.Form):
    file = forms.FileField(label=_("Arquivo CSV"), validators=[FileExtensionValidator(["csv"])])

    def clean_file(self):
        file = self.cleaned_data["file"]
        if file.size > MAX_CSV_SIZE:
            raise forms.ValidationError(_("O arquivo passa de 5 MB."))
        return file
