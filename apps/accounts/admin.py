from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.utils.translation import gettext_lazy as _

from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ["email", "first_name", "last_name", "role", "unit", "sector", "is_active"]
    list_filter = ["role", "unit", "sector", "is_active"]
    list_select_related = ["unit", "sector"]
    search_fields = ["email", "first_name", "last_name"]
    ordering = ["email"]
    fieldsets = [
        (None, {"fields": ["email", "password"]}),
        (_("Dados pessoais"), {"fields": ["first_name", "last_name"]}),
        (_("Lotação e perfil"), {"fields": ["role", "unit", "sector"]}),
        (_("Acesso ao admin"), {"fields": ["is_active", "is_staff", "is_superuser"]}),
        (_("Datas"), {"fields": ["last_login", "date_joined"]}),
    ]
    add_fieldsets = [
        (None, {"fields": ["email", "usable_password", "password1", "password2"]}),
        (_("Lotação e perfil"), {"fields": ["role", "unit", "sector"]}),
    ]
    filter_horizontal = []
