import pytest
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from .models import User

URL = reverse("token-refresh")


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


@pytest.mark.django_db
def test_refresh_correcto_devuelve_200_con_access_y_refresh_nuevos(refresh):
    client = APIClient()

    response = client.post(URL, {"refresh": str(refresh)}, format="json")

    assert response.status_code == 200
    assert "access" in response.data
    assert "refresh" in response.data
    assert response.data["refresh"] != str(refresh)


@pytest.mark.django_db
def test_refresh_mete_el_token_viejo_en_blacklist(refresh):
    client = APIClient()

    client.post(URL, {"refresh": str(refresh)}, format="json")

    assert BlacklistedToken.objects.filter(token__jti=refresh["jti"]).exists()


@pytest.mark.django_db
def test_refresh_reusar_token_ya_usado_devuelve_401(refresh):
    client = APIClient()

    primera = client.post(URL, {"refresh": str(refresh)}, format="json")
    segunda = client.post(URL, {"refresh": str(refresh)}, format="json")

    assert primera.status_code == 200
    assert segunda.status_code == 401


@pytest.mark.django_db
def test_refresh_token_invalido_devuelve_401():
    client = APIClient()

    response = client.post(URL, {"refresh": "esto-no-es-un-token"}, format="json")

    assert response.status_code == 401


@pytest.mark.django_db
def test_refresh_sin_token_devuelve_400():
    client = APIClient()

    response = client.post(URL, {}, format="json")

    assert response.status_code == 400
