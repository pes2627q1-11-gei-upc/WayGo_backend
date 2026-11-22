import pytest
from django.contrib.gis.geos import Point
from django.urls import reverse
from rest_framework.test import APIClient

from apps.stations.models import BikeStation
from apps.users.models import User

from .models import Favorite

URL = reverse("favorite-create")


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def usuario(db):
    return User.objects.create_user(
        email="ana@waygo.com",
        username="ana",
        name="Ana",
        password="MiClaveSegura2026",
        is_active=True,
    )


@pytest.fixture
def cliente_autenticado(client, usuario):
    client.force_authenticate(user=usuario)
    return client


@pytest.fixture
def punto(db):
    return BikeStation.objects.create(
        point_id="test-fav",
        name="Estacion test",
        address="x",
        location=Point(2.17, 41.38, srid=4326),
        available_electric_bikes=1,
        available_mechanical_bikes=1,
        available_slots=1,
        capacity=3,
        system="Bicing",
        operational=True,
        last_updated="2026-01-01T00:00:00Z",
    )


@pytest.mark.django_db
def test_crear_favorito_devuelve_201(cliente_autenticado, punto):
    response = cliente_autenticado.post(URL, {"point": punto.point_id})
    assert response.status_code == 201
    assert Favorite.objects.count() == 1


@pytest.mark.django_db
def test_favorito_duplicado_devuelve_400(cliente_autenticado, punto):
    cliente_autenticado.post(URL, {"point": punto.point_id})
    response = cliente_autenticado.post(URL, {"point": punto.point_id})
    assert response.status_code == 400


@pytest.mark.django_db
def test_punto_inexistente_devuelve_400(cliente_autenticado, punto):
    response = cliente_autenticado.post(URL, {"point": "no-existe"})
    assert response.status_code == 400


@pytest.mark.django_db
def test_guest_no_puede_crear_favorito_devuelve_403(punto):
    client = APIClient()
    guest_response = client.post(reverse("guest-session"), {}, format="json")
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {guest_response.data['access']}")

    response = client.post(URL, {"point": punto.point_id}, format="json")

    assert response.status_code == 403
    assert Favorite.objects.count() == 0


@pytest.mark.django_db
def test_sin_autenticar_devuelve_401(punto):
    response = APIClient().post(URL, {"point": punto.point_id})
    assert response.status_code == 401
    assert Favorite.objects.count() == 0
