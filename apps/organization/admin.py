from django.contrib import admin

from .models import Sector, Unit


@admin.register(Unit, Sector)
class NameAdmin(admin.ModelAdmin):
    search_fields = ["name"]
