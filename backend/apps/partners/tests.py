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


def test_api_key_correcta_devuelve_200(settings):
    settings.CALIU_API_KEY = "clave-correcta"
    client = APIClient()

    response = client.get(URL, HTTP_X_API_KEY="clave-correcta")

    assert response.status_code == 200
