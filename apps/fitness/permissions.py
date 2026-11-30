from rest_framework.permissions import BasePermission


class FitnessProgramPermission(BasePermission):
    def has_permission(self, request, view):
        if view.action in ("list", "retrieve"):
            return True
        return bool(request.user and request.user.is_authenticated)
