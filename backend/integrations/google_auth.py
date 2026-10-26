from django.conf import settings
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token


class InvalidGoogleToken(Exception):
    """El id_token de Google no es válido."""


def verify_google_id_token(token):
    if not settings.GOOGLE_CLIENT_IDS:
        raise InvalidGoogleToken("GOOGLE_CLIENT_IDS is empty")

    # Google comprueba la firma, la caducidad y que el token sea para nuestro Client ID
    try:
        claims = id_token.verify_oauth2_token(
            token,
            google_requests.Request(),
            audience=settings.GOOGLE_CLIENT_IDS,
        )
    except ValueError as e:
        raise InvalidGoogleToken("El token de Google no es válido.") from e

    if not claims.get("email_verified"):
        raise InvalidGoogleToken("El email de Google no está verificado.")

    return {
        "email": claims["email"].lower(),
        "name": claims.get("name", ""),
        "google_id": claims["sub"],
    }
