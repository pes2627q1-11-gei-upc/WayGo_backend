import requests
from django.conf import settings


class XemaServiceError(Exception):
    """Error al consultar el servicio de idoneidad climática de XEMA."""


def get_bike_suitability(
    lat: float, lon: float, prediction_date: str, language: str
) -> dict:
    headers = {
        "accept": "*/*",
        "Accept-Language": language,
        "Authorization": f"Bearer {settings.XEMA_API_TOKEN}",
    }
    params = {
        "latitude": lat,
        "longitude": lon,
        "predictionDate": prediction_date,
    }

    try:
        response = requests.get(
            settings.XEMA_API_URL, headers=headers, params=params, timeout=15
        )
        response.raise_for_status()
    except requests.exceptions.RequestException as exc:
        raise XemaServiceError(
            "No se ha podido obtener la idoneidad climática de XEMA."
        ) from exc

    return response.json()
