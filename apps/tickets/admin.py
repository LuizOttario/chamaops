from django.contrib import admin

from .models import Category, Comment, Rating, SLANotification, Ticket, TicketEvent


class ReadOnly:
    """Os chamados só mudam pelos services; editar no admin pularia as regras."""

    def has_add_permission(self, request, obj=None) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False


class EventInline(ReadOnly, admin.TabularInline):
    model = TicketEvent


class CommentInline(ReadOnly, admin.TabularInline):
    model = Comment


@admin.register(Ticket)
class TicketAdmin(ReadOnly, admin.ModelAdmin):
    list_display = ["code", "title", "status", "priority", "unit", "requester", "technician"]
    list_filter = ["status", "priority", "unit", "category"]
    list_select_related = ["unit", "requester", "technician"]
    search_fields = ["code", "title", "requester__email"]
    inlines = [EventInline, CommentInline]


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "parent"]
    list_filter = ["parent"]
    list_select_related = ["parent"]
    search_fields = ["name"]


@admin.register(Rating)
class RatingAdmin(ReadOnly, admin.ModelAdmin):
    list_display = ["ticket", "score", "created_at"]
    list_filter = ["score", "ticket__unit"]
    list_select_related = ["ticket"]
    search_fields = ["ticket__code", "comment"]


@admin.register(SLANotification)
class SLANotificationAdmin(ReadOnly, admin.ModelAdmin):
    list_display = ["ticket", "kind", "situation", "sent_at"]
    list_filter = ["kind", "situation"]
    list_select_related = ["ticket"]
    search_fields = ["ticket__code"]
