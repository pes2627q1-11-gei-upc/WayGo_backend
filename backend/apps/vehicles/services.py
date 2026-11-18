import re
import unicodedata

import requests
from django.conf import settings
from django.core.cache import cache
from rest_framework.exceptions import APIException


LOGOS_DATA_URL = (
    "https://raw.githubusercontent.com/filippofilip95/car-logos-dataset/"
    "master/logos/data.json"
)


class VehicleCatalogUnavailable(APIException):
    status_code = 503
    default_detail = "El catàleg de vehicles no està disponible."
    default_code = "vehicle_catalog_unavailable"


def get_makes_catalog():
    base_url = settings.OPEN_EV_DATA_API_URL
    try:
        response = requests.get(f"{base_url.rstrip('/')}/api/v1/makes/list", timeout=5)
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError) as exc:
        raise VehicleCatalogUnavailable() from exc


def get_brand_logo_url(brand):
    """Return the optimized GitHub-hosted logo matching a brand name."""
    try:
        logos = cache.get("vehicle_brand_logos")
        if logos is None:
            response = requests.get(LOGOS_DATA_URL, timeout=5)
            response.raise_for_status()
            logos = response.json()
            if not isinstance(logos, list):
                return None
            cache.set("vehicle_brand_logos", logos, 60 * 60 * 24)
    except (requests.RequestException, ValueError):
        return None

    def normalize(value):
        value = unicodedata.normalize("NFKD", str(value).strip().casefold())
        value = "".join(char for char in value if not unicodedata.combining(char))
        return re.sub(r"[^a-z0-9]", "", value)

    normalized_brand = normalize(brand)
    for logo in logos:
        if not isinstance(logo, dict):
            continue
        name = normalize(logo.get("name", ""))
        slug = normalize(logo.get("slug", ""))
        if normalized_brand in (name, slug):
            return (logo.get("image") or {}).get("optimized") or None
    return None
