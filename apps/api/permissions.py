from rest_framework.permissions import BasePermission


class IsSupport(BasePermission):
    def has_permission(self, request, view) -> bool:
        return request.user.is_support


class CanSeeDashboard(BasePermission):
    def has_permission(self, request, view) -> bool:
        return request.user.can_see_dashboard
