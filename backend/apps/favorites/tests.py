import pytest
from django.contrib.gis.geos import Point
from django.urls import reverse
from rest_framework.test import APIClient

from apps.stations.models import BikeStation, ChargingPoint
from apps.users.models import User

from .models import Favorite

URL = reverse("favorite-list-create")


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
def otro_usuario(db):
    return User.objects.create_user(
        email="otro@waygo.com",
        username="otro",
        name="Otro",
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


@pytest.fixture
def punto_carga(db):
    return ChargingPoint.objects.create(
        point_id="test-charger",
        name="Cargador test",
        address="y",
        location=Point(2.18, 41.39, srid=4326),
        number_of_chargers=2,
        status="OPEN",
        speed_category="Fast",
        current_type="AC",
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


# --- Listar favoritos (HU-46) ---


@pytest.mark.django_db
def test_listar_favoritos_devuelve_bici_y_cargador_enriquecidos(
    cliente_autenticado, usuario, punto, punto_carga
):
    Favorite.objects.create(user=usuario, point=punto)
    Favorite.objects.create(user=usuario, point=punto_carga)

    response = cliente_autenticado.get(URL)

    assert response.status_code == 200
    resultados = response.data
    assert len(resultados) == 2

    tipos = {r["point"]["type"] for r in resultados}
    assert tipos == {"bike_station", "charging_point"}

    bici = next(r for r in resultados if r["point"]["type"] == "bike_station")
    assert bici["point"]["point_id"] == "test-fav"
    assert bici["point"]["available_electric_bikes"] == 1

    cargador = next(r for r in resultados if r["point"]["type"] == "charging_point")
    assert cargador["point"]["point_id"] == "test-charger"
    assert cargador["point"]["number_of_chargers"] == 2


@pytest.mark.django_db
def test_listar_favoritos_solo_devuelve_los_del_usuario_autenticado(
    cliente_autenticado, usuario, otro_usuario, punto, punto_carga
):
    Favorite.objects.create(user=usuario, point=punto)
    Favorite.objects.create(user=otro_usuario, point=punto_carga)

    response = cliente_autenticado.get(URL)

    assert response.status_code == 200
    assert len(response.data) == 1
    assert response.data[0]["point"]["point_id"] == "test-fav"


@pytest.mark.django_db
def test_listar_favoritos_vacio_devuelve_lista_vacia(cliente_autenticado):
    response = cliente_autenticado.get(URL)
    assert response.status_code == 200
    assert response.data == []


@pytest.mark.django_db
def test_listar_favoritos_sin_autenticar_devuelve_401(punto):
    response = APIClient().get(URL)
    assert response.status_code == 401


# --- Quitar favorito (HU-47) ---


@pytest.mark.django_db
def test_quitar_favorito_devuelve_204_y_lo_borra(cliente_autenticado, usuario, punto):
    favorito = Favorite.objects.create(user=usuario, point=punto)

    response = cliente_autenticado.delete(
        reverse("favorite-delete", args=[favorito.id])
    )

    assert response.status_code == 204
    assert Favorite.objects.count() == 0


@pytest.mark.django_db
def test_quitar_favorito_de_otro_usuario_devuelve_404(
    cliente_autenticado, otro_usuario, punto
):
    favorito_ajeno = Favorite.objects.create(user=otro_usuario, point=punto)

    response = cliente_autenticado.delete(
        reverse("favorite-delete", args=[favorito_ajeno.id])
    )

    assert response.status_code == 404
    assert Favorite.objects.count() == 1


@pytest.mark.django_db
def test_quitar_favorito_inexistente_devuelve_404(cliente_autenticado):
    response = cliente_autenticado.delete(reverse("favorite-delete", args=[999999]))
    assert response.status_code == 404


@pytest.mark.django_db
def test_quitar_favorito_sin_autenticar_devuelve_401(usuario, punto):
    favorito = Favorite.objects.create(user=usuario, point=punto)

    response = APIClient().delete(reverse("favorite-delete", args=[favorito.id]))

    assert response.status_code == 401
    assert Favorite.objects.count() == 1
