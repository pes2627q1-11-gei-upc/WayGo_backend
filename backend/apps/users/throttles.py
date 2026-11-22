import hashlib

from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from rest_framework.throttling import SimpleRateThrottle

from .models import User


class _PasswordResetIPThrottle(SimpleRateThrottle):
    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": self.get_ident(request),
        }


class _PasswordResetEmailThrottle(SimpleRateThrottle):
    def get_email(self, request):
        raise NotImplementedError

    def get_cache_key(self, request, view):
        email = self.get_email(request)
        if not email:
            return None
        email_hash = hashlib.sha256(email.strip().lower().encode()).hexdigest()
        return self.cache_format % {"scope": self.scope, "ident": email_hash}


class PasswordResetRequestIPThrottle(_PasswordResetIPThrottle):
    scope = "password_reset_request_ip"


class PasswordResetRequestEmailThrottle(_PasswordResetEmailThrottle):
    scope = "password_reset_request_email"

    def get_email(self, request):
        email = request.data.get("email")
        return email if isinstance(email, str) else None


class PasswordResetConfirmIPThrottle(_PasswordResetIPThrottle):
    scope = "password_reset_confirm_ip"


class PasswordResetConfirmEmailThrottle(_PasswordResetEmailThrottle):
    scope = "password_reset_confirm_email"

    def get_email(self, request):
        uid = request.data.get("uid")
        if not isinstance(uid, str):
            return None
        try:
            user_id = force_str(urlsafe_base64_decode(uid))
            return (
                User.objects.filter(pk=user_id)
                .values_list("email", flat=True)
                .first()
            )
        except (TypeError, ValueError, OverflowError):
            return None
