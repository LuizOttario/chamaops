from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import path

from .csv_files import COLUMNS, REQUIRED, import_equipment
from .forms import ImportForm
from .models import Equipment, Movement
from .services import save_equipment


class MovementInline(admin.TabularInline):
    model = Movement
    fk_name = "equipment"

    def has_add_permission(self, request, obj=None) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False


@admin.register(Equipment)
class EquipmentAdmin(admin.ModelAdmin):
    list_display = ["asset_tag", "type", "brand", "model", "status", "unit", "responsible"]
    list_filter = ["type", "status", "unit"]
    list_select_related = ["unit", "responsible"]
    search_fields = ["asset_tag", "hostname", "ip_address", "serial_number"]
    autocomplete_fields = ["responsible"]
    inlines = [MovementInline]

    def has_delete_permission(self, request, obj=None) -> bool:
        return False  # equipamento sai de uso como "Descartado", sem perder o histórico

    def save_model(self, request, obj, form, change) -> None:
        save_equipment(obj, request.user)

    def get_urls(self):
        view = self.admin_site.admin_view(self.import_view)
        return [path("importar/", view, name="inventory_equipment_import"), *super().get_urls()]

    def import_view(self, request: HttpRequest) -> HttpResponse:
        if not self.has_add_permission(request):
            raise PermissionDenied
        form = ImportForm(request.POST or None, request.FILES or None)
        errors = []
        if request.method == "POST" and form.is_valid():
            result = import_equipment(form.cleaned_data["file"].read(), request.user)
            if not result.errors:
                messages.success(request, f"{result.created} equipamento(s) importado(s).")
                return redirect("admin:inventory_equipment_changelist")
            errors = result.errors
        context = {
            **self.admin_site.each_context(request),
            "title": "Importar equipamentos",
            "opts": self.model._meta,
            "form": form,
            "errors": errors,
            "columns": COLUMNS,
            "required": sorted(REQUIRED),
        }
        return render(request, "admin/inventory/equipment/import.html", context)
