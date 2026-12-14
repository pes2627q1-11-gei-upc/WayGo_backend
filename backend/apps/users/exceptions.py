from django.utils.translation import get_language
from rest_framework import status
from rest_framework.exceptions import APIException


def get_blocked_account_message() -> str:
    lang = (get_language() or "es")[:2]
    messages = {
        "es": "Tu cuenta ha sido bloqueada.",
        "ca": "El teu compte ha estat bloquejat.",
        "en": "Your account has been blocked.",
    }
    return messages.get(lang, messages["es"])


class AccountBlockedException(APIException):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "ACCOUNT_BLOCKED"

    def __init__(self, detail: str | None = None):
        super().__init__(
            detail={
                "code": "ACCOUNT_BLOCKED",
                "detail": detail or get_blocked_account_message(),
            },
            code="ACCOUNT_BLOCKED",
        )
