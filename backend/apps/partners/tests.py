import pytest
from django.urls import reverse
from rest_framework.test import APIClient

URL = reverse("nearby-mobility")


def test_sin_api_key_devuelve_403():
    client = APIClient()

    response = client.get(URL)

    assert response.status_code == 403


def test_api_key_incorrecta_devuelve_403(settings):
    settings.CALIU_API_KEY = "clave-correcta"
    client = APIClient()

    response = client.get(URL, HTTP_X_API_KEY="clave-mala")

    assert response.status_code == 403


@pytest.mark.django_db
def test_api_key_correcta_devuelve_200(settings):
    settings.CALIU_API_KEY = "clave-correcta"
    client = APIClient()

    response = client.get(
        URL, {"lat": 41.38, "lon": 2.17}, HTTP_X_API_KEY="clave-correcta"
    )

    assert response.status_code == 200


def test_sin_lat_devuelve_400(settings):
    settings.CALIU_API_KEY = "clave-correcta"
    client = APIClient()
    response = client.get(URL, {"lon": 2.17}, HTTP_X_API_KEY="clave-correcta")
    assert response.status_code == 400


def test_radio_fuera_de_rango_devuelve_400(settings):
    settings.CALIU_API_KEY = "clave-correcta"
    client = APIClient()

    response = client.get(
        URL,
        {"lat": 41.38, "lon": 2.17, "radius": 6000},
        HTTP_X_API_KEY="clave-correcta",
    )
    assert response.status_code == 400
