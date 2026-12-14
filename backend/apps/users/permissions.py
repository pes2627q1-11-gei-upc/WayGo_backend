from rest_framework.permissions import BasePermission
from .exceptions import AccountBlockedException

class IsRegisteredUser(BasePermission):
    """Allow authenticated, non-guest, non-blocked users to perform restricted actions."""

    message = "A registered account is required for this action."

    def has_permission(self, request, view):
        user = request.user
        if (
            not user
            or not user.is_authenticated
            or getattr(user, "is_guest", False)
        ):
            return False

        if getattr(user, "is_blocked", False):
            raise AccountBlockedException()

        return True

class AllowBlockedRegisteredUser(BasePermission):
    """Allow authenticated registered users even if blocked (e.g., profile read/logout)."""

    message = "A registered account is required for this action."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and not getattr(user, "is_guest", False)
        )
