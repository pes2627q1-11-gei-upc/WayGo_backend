from django.conf import settings
from rest_framework.permissions import BasePermission


class HasCaliuAPIKey(BasePermission):
    """Allow access only to requests carrying Caliu's shared API key."""

    message = "Clave de API no válida."

    def has_permission(self, request, view):
        key = request.headers.get("X-API-Key", "")
        return bool(settings.CALIU_API_KEY) and key == settings.CALIU_API_KEY
