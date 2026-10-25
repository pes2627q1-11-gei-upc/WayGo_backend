import pytest
from django.core import mail
from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APIClient

from .models import User
from .services import create_verification_code

EMAIL = "pendiente@waygo.com"


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def usuario_pendiente():
    return User.objects.create_user(
        email=EMAIL,
        password="MiClaveSegura2026",
        username="pendiente",
        name="Pendiente",
        is_active=False,
    )


@pytest.mark.django_db
def test_verify_con_codigo_correcto_activa_usuario(client, usuario_pendiente):
    code = create_verification_code(EMAIL)

    response = client.post(
        reverse("verify-email"), {"email": EMAIL, "code": code}, format="json"
    )

    assert response.status_code == 200
    usuario_pendiente.refresh_from_db()
    assert usuario_pendiente.is_active


@pytest.mark.django_db
def test_registro_crea_usuario_inactivo(client):
    datos = {
        "email": "nuevo@waygo.com",
        "username": "nuevo",
        "name": "Usuario Nuevo",
        "password": "MiClaveSegura2026",
    }

    response = client.post(reverse("register"), datos, format="json")

    assert response.status_code == 201
    user = User.objects.get(email="nuevo@waygo.com")
    assert not user.is_active


@pytest.mark.django_db
def test_registro_envia_email_con_codigo(client):
    datos = {
        "email": "nuevo@waygo.com",
        "username": "nuevo",
        "name": "Usuario Nuevo",
        "password": "MiClaveSegura2026",
    }

    response = client.post(reverse("register"), datos, format="json")
    assert response.status_code == 201
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == [datos["email"]]
    code = cache.get(f"email_verification:code:{datos['email']}")
    assert code is not None and code in mail.outbox[0].body


@pytest.mark.django_db
def test_verify_con_codigo_incorrecto_devuelve_400(client, usuario_pendiente):
    create_verification_code(EMAIL)

    response = client.post(
        reverse("verify-email"), {"email": EMAIL, "code": "abcdef"}, format="json"
    )

    assert response.status_code == 400
    assert "code" in response.data
    usuario_pendiente.refresh_from_db()
    assert usuario_pendiente.is_active is False


@pytest.mark.django_db
def test_verify_codigo_solo_sirve_una_vez(client, usuario_pendiente):
    code = create_verification_code(EMAIL)

    response = client.post(
        reverse("verify-email"), {"email": EMAIL, "code": code}, format="json"
    )
    response2 = client.post(
        reverse("verify-email"), {"email": EMAIL, "code": code}, format="json"
    )

    assert response.status_code == 200
    assert response2.status_code == 400


@pytest.mark.django_db
def test_verify_acepta_email_en_mayusculas(client, usuario_pendiente):
    code = create_verification_code(EMAIL)

    response = client.post(
        reverse("verify-email"), {"email": EMAIL.upper(), "code": code}, format="json"
    )

    assert response.status_code == 200
    usuario_pendiente.refresh_from_db()
    assert usuario_pendiente.is_active


# Podemos cambiar el 5 por 4 para comprobar si el test realmente comprueba 5 intentos
@pytest.mark.django_db
def test_verify_bloquea_tras_5_intentos(client, usuario_pendiente):
    code = create_verification_code(EMAIL)

    for _ in range(5):
        client.post(
            reverse("verify-email"), {"email": EMAIL, "code": "abcdef"}, format="json"
        )
    response = client.post(
        reverse("verify-email"), {"email": EMAIL, "code": code}, format="json"
    )
    assert response.status_code == 400
    usuario_pendiente.refresh_from_db()
    assert usuario_pendiente.is_active is False


@pytest.mark.django_db
def test_resend_envia_nuevo_codigo(client, usuario_pendiente):
    response = client.post(reverse("resend-code"), {"email": EMAIL}, format="json")
    assert response.status_code == 200
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_resend_respeta_60_segundos(client, usuario_pendiente):
    response = client.post(reverse("resend-code"), {"email": EMAIL}, format="json")
    response2 = client.post(reverse("resend-code"), {"email": EMAIL}, format="json")
    assert response.status_code == 200
    assert response2.status_code == 200
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_resend_email_inexistente_no_envia(client):
    response = client.post(
        reverse("resend-code"), {"email": "nadie@waygo.com"}, format="json"
    )
    assert response.status_code == 200
    assert len(mail.outbox) == 0


@pytest.mark.django_db
def test_resend_usuario_ya_activo_no_envia(client, usuario_pendiente):
    usuario_pendiente.is_active = True
    usuario_pendiente.save()

    response = client.post(reverse("resend-code"), {"email": EMAIL}, format="json")
    assert response.status_code == 200
    assert len(mail.outbox) == 0
