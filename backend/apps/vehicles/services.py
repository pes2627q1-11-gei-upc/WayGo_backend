import requests
from django.conf import settings
from rest_framework.exceptions import APIException


class VehicleCatalogUnavailable(APIException):
    status_code = 503
    default_detail = "El catàleg de vehicles no està disponible."
    default_code = "vehicle_catalog_unavailable"


def get_makes_catalog():
    base_url = settings.OPEN_EV_DATA_API_URL
    try:
        response = requests.get(
            f"{base_url.rstrip('/')}/api/v1/makes/list", timeout=5
        )
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError) as exc:
        raise VehicleCatalogUnavailable() from exc

