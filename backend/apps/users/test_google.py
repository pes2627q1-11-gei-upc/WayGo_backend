from unittest.mock import patch

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from .models import User

URL = reverse("google-login")
GOOGLE = "integrations.google_auth.id_token.verify_oauth2_token"

DATOS_GOOGLE = {
    "email": "Ana@Gmail.com",
    "email_verified": True,
    "name": "Ana Google",
    "sub": "google-123",
}


@pytest.fixture(autouse=True)
def client_id_de_prueba(settings):
    settings.GOOGLE_CLIENT_IDS = ["client-id-de-prueba"]


@pytest.fixture
def client():
    return APIClient()


@pytest.mark.django_db
def test_google_usuario_nuevo_devuelve_201(client):
    with patch(GOOGLE, return_value=DATOS_GOOGLE):
        response = client.post(URL, {"id_token": "token-falso"}, format="json")

    assert response.status_code == 201
    assert "access" in response.data
    assert response.data["user"]["login_method"] == "google"
    user = User.objects.get(email="ana@gmail.com")
    assert user.is_active
    assert not user.has_usable_password()


@pytest.mark.django_db
def test_google_usuario_existente_devuelve_200(client):
    existente = User.objects.create_user(
        email="ana@gmail.com",
        password="MiClaveSegura2026",
        username="ana",
        name="Ana",
        is_active=True,
    )

    with patch(GOOGLE, return_value=DATOS_GOOGLE):
        response = client.post(URL, {"id_token": "token-falso"}, format="json")

    assert response.status_code == 200
    assert User.objects.filter(email__iexact="ana@gmail.com").count() == 1
    assert response.data["user"]["id"] == existente.pk
    existente.refresh_from_db()
    assert existente.check_password("MiClaveSegura2026")


@pytest.mark.django_db
def test_google_activa_cuenta_pendiente_y_anula_password(client):
    existente = User.objects.create_user(
        email="ana@gmail.com",
        password="MiClaveSegura2026",
        username="ana",
        name="Ana",
        is_active=False,
    )
    with patch(GOOGLE, return_value=DATOS_GOOGLE):
        response = client.post(URL, {"id_token": "token-falso"}, format="json")

    assert response.status_code == 200
    existente.refresh_from_db()
    assert existente.is_active
    assert not existente.has_usable_password()


@pytest.mark.django_db
def test_google_token_invalido_devuelve_401(client):
    with patch(GOOGLE, side_effect=ValueError("token inválido")):
        response = client.post(URL, {"id_token": "token-falso"}, format="json")

    assert response.status_code == 401
    assert not User.objects.exists()


@pytest.mark.django_db
def test_google_email_no_verificado_devuelve_401(client):
    with patch(GOOGLE, return_value={**DATOS_GOOGLE, "email_verified": False}):
        response = client.post(URL, {"id_token": "token-falso"}, format="json")

    assert response.status_code == 401
    assert not User.objects.exists()


@pytest.mark.django_db
def test_google_sin_id_token_devuelve_400(client):
    response = client.post(URL, {}, format="json")

    assert response.status_code == 400
    assert "id_token" in response.data


@pytest.mark.django_db
def test_google_sin_client_id_configurado_devuelve_401(client, settings):
    settings.GOOGLE_CLIENT_IDS = []

    with patch(GOOGLE, return_value=DATOS_GOOGLE):
        response = client.post(URL, {"id_token": "token-falso"}, format="json")

    assert response.status_code == 401
    assert not User.objects.exists()
