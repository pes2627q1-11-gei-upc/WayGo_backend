from rest_framework_simplejwt.authentication import JWTAuthentication


class GuestPrincipal:
    """In-memory authenticated identity for a stateless guest session."""

    is_authenticated = True
    is_anonymous = False
    is_active = True
    is_guest = True
    login_method = "guest"

    def __init__(self, session_id):
        self.pk = session_id
        self.id = session_id

    def __str__(self):
        return f"Guest session {self.pk}"


class WayGoJWTAuthentication(JWTAuthentication):
    """Authenticate regular users from the DB and guests from signed JWT claims."""

    def get_user(self, validated_token):
        if validated_token.get("user_type") == "guest":
            session_id = validated_token.get("session_id")
            if not session_id:
                from rest_framework.exceptions import AuthenticationFailed

                raise AuthenticationFailed("Guest token has no session ID")
            return GuestPrincipal(session_id)

        return super().get_user(validated_token)
