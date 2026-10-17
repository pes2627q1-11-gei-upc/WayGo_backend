import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from .models import User

URL = reverse("register")


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def datos():
    return {
        "email": "Ana@Gmail.com",
        "username": "AnaLopez",
        "name": "Ana López",
        "password": "MiClaveSegura2026",
    }


@pytest.mark.django_db
def test_registro_correcto_devuelve_201_sin_password(client, datos):
    response = client.post(URL, datos, format="json")

    assert response.status_code == 201
    assert response.data["username"] == "AnaLopez"
    assert "password" not in response.data


@pytest.mark.django_db
def test_registro_guarda_usuario_con_password_cifrada(client, datos):
    client.post(URL, datos, format="json")
    user = User.objects.get(email="ana@gmail.com")
    assert user.password != datos["password"]
    assert user.check_password(datos["password"])


@pytest.mark.django_db
def test_registro_guarda_email_en_minusculas(client, datos):
    response = client.post(URL, datos, format="json")
    assert response.status_code == 201
    assert response.data["email"] == "ana@gmail.com"


@pytest.mark.django_db
def test_password_debil_devuelve_400(client, datos):
    response = client.post(URL, {**datos, "password": "123"}, format="json")
    assert response.status_code == 400
    assert "password" in response.data


@pytest.mark.django_db
def test_campos_obligatorios_devuelve_400(client, datos):
    response = client.post(URL, {}, format="json")
    assert response.status_code == 400
    assert "username" in response.data
    assert "email" in response.data
    assert "name" in response.data
    assert "password" in response.data


@pytest.mark.django_db
def test_email_repetido_devuelve_400(client, datos):
    client.post(URL, datos, format="json")
    response = client.post(URL, {**datos, "username": "OtroUsuario"}, format="json")
    assert response.status_code == 400
    assert "email" in response.data


@pytest.mark.django_db
def test_username_repetido_devuelve_400(client, datos):
    client.post(URL, datos, format="json")
    response = client.post(URL, {**datos, "email": "otra@gmail.com"}, format="json")
    assert response.status_code == 400
    assert "username" in response.data
