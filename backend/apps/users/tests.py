import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from .models import User

URL = reverse("register")
LOGIN_URL = reverse("login")
PROFILE_URL = reverse("profile")
GUEST_SESSION_URL = reverse("guest-session")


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


@pytest.fixture
def usuario_registrado(db):
    return User.objects.create_user(
        email="ana@example.com",
        username="AnaLopez",
        name="Ana Lopez",
        password="ClaveSegura2026!",
    )


@pytest.fixture
def cliente_autenticado(client, usuario_registrado):
    response = client.post(
        LOGIN_URL,
        {
            "identifier": usuario_registrado.email,
            "password": "ClaveSegura2026!",
        },
        format="json",
    )
    assert response.status_code == 200
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
    return client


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


@pytest.mark.parametrize("identifier", ["ana@example.com", "AnaLopez"])
def test_login_con_email_o_username_devuelve_tokens(
    client, usuario_registrado, identifier
):
    response = client.post(
        LOGIN_URL,
        {"identifier": identifier, "password": "ClaveSegura2026!"},
        format="json",
    )

    assert response.status_code == 200
    assert response.data["access"]
    assert response.data["user"] == {
        "id": usuario_registrado.pk,
        "is_guest": False,
        "login_method": "password",
        "is_blocked": False,
    }


def test_login_con_contrasena_incorrecta_devuelve_401(client, usuario_registrado):
    response = client.post(
        LOGIN_URL,
        {"identifier": usuario_registrado.email, "password": "incorrecta"},
        format="json",
    )

    assert response.status_code == 401


def test_consultar_perfil_devuelve_el_perfil_del_usuario_autenticado(
    cliente_autenticado, usuario_registrado
):
    response = cliente_autenticado.get(PROFILE_URL)

    assert response.status_code == 200
    assert response.data["email"] == usuario_registrado.email
    assert response.data["username"] == usuario_registrado.username
    assert response.data["name"] == usuario_registrado.name
    assert response.data["language"] == "ca"


def test_consultar_perfil_sin_token_devuelve_401(client):
    response = client.get(PROFILE_URL)

    assert response.status_code == 401


def test_patch_perfil_actualiza_solo_los_campos_enviados(
    cliente_autenticado, usuario_registrado
):
    response = cliente_autenticado.patch(
        PROFILE_URL,
        {"username": "AnaNueva", "language": "en"},
        format="json",
    )

    assert response.status_code == 200
    assert response.data["username"] == "AnaNueva"
    assert response.data["language"] == "en"
    assert response.data["name"] == usuario_registrado.name
    usuario_registrado.refresh_from_db()
    assert usuario_registrado.username == "AnaNueva"
    assert usuario_registrado.language == "en"


def test_put_perfil_reemplaza_los_datos_editables(
    cliente_autenticado, usuario_registrado
):
    response = cliente_autenticado.put(
        PROFILE_URL,
        {
            "email": "ana.actualizada@example.com",
            "username": "AnaActualizada",
            "name": "Ana Actualizada",
            "language": "es",
        },
        format="json",
    )

    assert response.status_code == 200
    usuario_registrado.refresh_from_db()
    assert usuario_registrado.email == "ana.actualizada@example.com"
    assert usuario_registrado.username == "AnaActualizada"
    assert usuario_registrado.name == "Ana Actualizada"
    assert usuario_registrado.language == "es"


def test_patch_perfil_rechaza_username_de_otro_usuario(
    cliente_autenticado, usuario_registrado
):
    User.objects.create_user(
        email="other@example.com",
        username="OtroUsuario",
        name="Otro usuario",
        password="ClaveSegura2026!",
    )

    response = cliente_autenticado.patch(
        PROFILE_URL,
        {"username": "OtroUsuario"},
        format="json",
    )

    assert response.status_code == 400
    usuario_registrado.refresh_from_db()
    assert usuario_registrado.username == "AnaLopez"


@pytest.mark.django_db
def test_guest_session_devuelve_token_temporal_sin_crear_usuario(client):
    response = client.post(GUEST_SESSION_URL, {}, format="json")

    assert response.status_code == 201
    assert response.data["access"]
    assert response.data["user"]["is_guest"] is True
    assert response.data["user"]["login_method"] == "guest"
    assert User.objects.count() == 0


def test_guest_no_puede_consultar_ni_editar_perfil(client):
    response = client.post(GUEST_SESSION_URL, {}, format="json")
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")

    profile_response = client.get(PROFILE_URL)
    patch_response = client.patch(
        PROFILE_URL,
        {"username": "GuestName"},
        format="json",
    )

    assert profile_response.status_code == 403
    assert patch_response.status_code == 403
