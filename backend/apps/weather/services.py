import requests
import urllib3
from django.conf import settings

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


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
        # El servidor de XEMA usa un certificado autofirmado; no hay CA pública
        # que lo valide, así que desactivamos la verificación para este host.
        response = requests.get(
            settings.XEMA_API_URL,
            headers=headers,
            params=params,
            timeout=15,
            verify=False,
        )
        response.raise_for_status()
    except requests.exceptions.RequestException as exc:
        raise XemaServiceError(
            "No se ha podido obtener la idoneidad climática de XEMA."
        ) from exc

    return response.json()
