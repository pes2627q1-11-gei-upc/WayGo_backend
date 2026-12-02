# config/exceptions.py
from rest_framework.views import exception_handler


def custom_exception_handler(exc, context):
    response = exception_handler(exc, context)

    if response is None:
        return None

    if isinstance(response.data, dict) and "detail" not in response.data:
        response.data = {
            "detail": "Parámetros de consulta o datos inválidos.",
            "errors": response.data,
        }

    return response
