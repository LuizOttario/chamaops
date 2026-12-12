from django import forms
from django.db.models import F, Q, QuerySet
from django.db.models.functions import Coalesce
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import User
from apps.core.forms import StyledFormMixin
from apps.inventory.models import Equipment
from apps.sla.calculator import Situation

from .models import Category, Comment, Level, Priority, Status, Ticket
from .policies import assignable_technicians
from .transitions import INACTIVE
from .validators import validate_attachment


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        files = [super(MultipleFileField, self).clean(item, initial) for item in data or []]
        for file in files:
            validate_attachment(file)
        return files


def attachments_field() -> MultipleFileField:
    return MultipleFileField(
        label=_("Anexos"),
        required=False,
        help_text=_("PNG, JPG, PDF, TXT ou LOG, até 5 MB cada."),
    )


class OpenTicketForm(StyledFormMixin, forms.ModelForm):
    # Perguntas que o solicitante entende; viram impacto e urgência.
    impact = forms.ChoiceField(
        label=_("Quem foi afetado?"),
        choices=[
            (Level.LOW, _("Só eu")),
            (Level.MEDIUM, _("Meu setor")),
            (Level.HIGH, _("A filial inteira")),
        ],
    )
    urgency = forms.ChoiceField(
        label=_("Dá para continuar trabalhando?"),
        choices=[
            (Level.LOW, _("Sim, pode esperar")),
            (Level.MEDIUM, _("Sim, mas com dificuldade")),
            (Level.HIGH, _("Não, o trabalho parou")),
        ],
    )
    files = attachments_field()

    class Meta:
        model = Ticket
        fields = ["title", "description", "category", "equipment", "impact", "urgency"]

    def __init__(self, *args, user: User, **kwargs):
        super().__init__(*args, **kwargs)
        own = user.equipment.exclude(status=Equipment.Status.DISCARDED)
        if own.exists():
            self.fields["equipment"].queryset = own
        else:
            del self.fields["equipment"]
        # Cada categoria principal seguida das suas subcategorias.
        self.fields["category"].queryset = Category.objects.select_related("parent").order_by(
            Coalesce("parent__name", "name"), F("parent").asc(nulls_first=True), "name"
        )
        self.fields["category"].empty_label = _("Escolha")


class CommentForm(StyledFormMixin, forms.ModelForm):
    files = attachments_field()

    class Meta:
        model = Comment
        fields = ["body", "is_internal"]
        widgets = {"body": forms.Textarea(attrs={"rows": 3})}
        labels = {"is_internal": _("Nota interna: só a equipe técnica vê")}


class AssignForm(StyledFormMixin, forms.Form):
    technician = forms.ModelChoiceField(label=_("Técnico"), queryset=User.objects.none())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["technician"].queryset = assignable_technicians()


class ClassifyForm(StyledFormMixin, forms.Form):
    impact = forms.ChoiceField(label=_("Impacto"), choices=Level)
    urgency = forms.ChoiceField(label=_("Urgência"), choices=Level)


class OverridePriorityForm(StyledFormMixin, forms.Form):
    priority = forms.ChoiceField(label=_("Prioridade"), choices=Priority)
    reason = forms.CharField(label=_("Justificativa"))


class LinkEquipmentForm(StyledFormMixin, forms.Form):
    asset_tag = forms.CharField(
        label=_("Patrimônio"), required=False, help_text=_("Em branco, desfaz o vínculo.")
    )


class CancelForm(StyledFormMixin, forms.Form):
    note = forms.CharField(label=_("Motivo"))


class RateForm(StyledFormMixin, forms.Form):
    score = forms.TypedChoiceField(
        label=_("Nota"),
        choices=[(n, n) for n in range(5, 0, -1)],
        coerce=int,
        help_text=_("5 é muito satisfeito; 1, nada satisfeito."),
    )
    comment = forms.CharField(
        label=_("Comentário"), widget=forms.Textarea(attrs={"rows": 3}), required=False
    )


class QueueFilterForm(StyledFormMixin, forms.Form):
    ALL = "all"

    q = forms.CharField(label=_("Buscar"), required=False)
    status = forms.ChoiceField(
        label=_("Situação"),
        required=False,
        choices=[("", _("Abertos")), (ALL, _("Todos")), *Status.choices],
    )
    priority = forms.ChoiceField(
        label=_("Prioridade"), required=False, choices=[("", _("Todas")), *Priority.choices]
    )
    technician = forms.ChoiceField(
        label=_("Técnico"),
        required=False,
        choices=[("", _("Todos")), ("me", _("Meus")), ("none", _("Sem técnico"))],
    )

    sla = forms.ChoiceField(
        label=_("Prazo"),
        required=False,
        choices=[
            ("", _("Todos")),
            (Situation.BREACHED, _("Violado")),
            (Situation.AT_RISK, _("Em risco")),
            (Situation.ON_TRACK, _("No prazo")),
        ],
    )

    def apply(self, tickets: QuerySet[Ticket], user: User) -> QuerySet[Ticket]:
        self.is_valid()  # um filtro inválido na URL é apenas ignorado
        data = self.cleaned_data
        status = data.get("status")
        if not status:
            tickets = tickets.exclude(status__in=INACTIVE)
        elif status != self.ALL:
            tickets = tickets.filter(status=status)
        if priority := data.get("priority"):
            tickets = tickets.filter(priority=priority)
        if sla := data.get("sla"):
            tickets = tickets.filter(sla=sla)
        if technician := data.get("technician"):
            tickets = tickets.filter(technician=user if technician == "me" else None)
        if q := data.get("q"):
            tickets = tickets.filter(
                Q(code__icontains=q)
                | Q(title__icontains=q)
                | Q(requester__email__icontains=q)
                | Q(requester__first_name__icontains=q)
                | Q(requester__last_name__icontains=q)
            )
        return tickets.order_by("priority", "opened_at")
