import pytest
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from .models import User

URL = reverse("logout")


@pytest.fixture
def usuario():
    return User.objects.create_user(
        email="ana@waygo.com",
        password="MiClaveSegura2026",
        username="ana",
        name="Ana",
        is_active=True,
    )


@pytest.fixture
def refresh(usuario):
    return RefreshToken.for_user(usuario)


@pytest.fixture
def client(refresh):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}")
    return client


@pytest.mark.django_db
def test_logout_correcto_devuelve_204(client, refresh):
    response = client.post(URL, {"refresh": str(refresh)}, format="json")

    assert response.status_code == 204


@pytest.mark.django_db
def test_logout_mete_token_en_blacklist(client, refresh):
    response = client.post(URL, {"refresh": str(refresh)}, format="json")

    assert response.status_code == 204
    assert BlacklistedToken.objects.filter(token__jti=refresh["jti"]).exists()


@pytest.mark.django_db
def test_logout_sin_autenticar_devuelve_401(refresh):
    client = APIClient()

    response = client.post(URL, {"refresh": str(refresh)}, format="json")

    assert response.status_code == 401
    assert not BlacklistedToken.objects.filter(token__jti=refresh["jti"]).exists()


@pytest.mark.django_db
def test_logout_token_repetido_devuelve_400(client, refresh):
    primera = client.post(URL, {"refresh": str(refresh)}, format="json")
    segunda = client.post(URL, {"refresh": str(refresh)}, format="json")

    assert primera.status_code == 204
    assert segunda.status_code == 400
    assert "refresh" in segunda.data


@pytest.mark.django_db
def test_logout_token_invalido_devuelve_400(client):
    response = client.post(URL, {"refresh": "esto-no-es-un-token"}, format="json")

    assert response.status_code == 400
    assert "refresh" in response.data


@pytest.mark.django_db
def test_logout_sin_refresh_devuelve_400(client):
    response = client.post(URL, {}, format="json")

    assert response.status_code == 400
    assert "refresh" in response.data


@pytest.mark.django_db
def test_logout_token_de_otro_usuario_devuelve_400(client):
    otro = User.objects.create_user(
        email="otro@waygo.com",
        password="MiClaveSegura2026",
        username="otro",
        name="Otro",
        is_active=True,
    )
    refresh_del_otro = RefreshToken.for_user(otro)

    response = client.post(URL, {"refresh": str(refresh_del_otro)}, format="json")

    assert response.status_code == 400
    assert not BlacklistedToken.objects.filter(
        token__jti=refresh_del_otro["jti"]
    ).exists()
