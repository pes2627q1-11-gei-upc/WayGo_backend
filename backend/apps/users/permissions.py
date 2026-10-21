from rest_framework.permissions import BasePermission


class IsRegisteredUser(BasePermission):
    """Allow authenticated, non-guest users to perform restricted actions."""

    message = "A registered account is required for this action."

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and not getattr(request.user, "is_guest", False)
        )
