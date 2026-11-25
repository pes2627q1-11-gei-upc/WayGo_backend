import pytest
from django.contrib.gis.geos import Point
from django.urls import reverse
from rest_framework.test import APIClient

from apps.stations.models import BikeStation, Charger, ChargerType, ChargingPoint


@pytest.fixture
def punto_cercano_y_lejano():
    ChargingPoint.objects.create(
        point_id="test-cerca",
        name="Cargador cerca",
        address="x",
        location=Point(2.1701, 41.3871, srid=4326),
        number_of_chargers=1,
        status="OPEN",
        speed_category="Fast",
        current_type="AC",
        last_updated="2026-01-01T00:00:00Z",
    )
    BikeStation.objects.create(
        point_id="test-lejos",
        name="Bici lejos",
        address="x",
        location=Point(2.1744, 41.4036, srid=4326),
        available_electric_bikes=1,
        available_mechanical_bikes=1,
        available_slots=1,
        capacity=3,
        system="Bicing",
        operational=True,
        last_updated="2026-01-01T00:00:00Z",
    )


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


@pytest.mark.django_db
def test_punto_cercano_y_lejano(punto_cercano_y_lejano, settings):
    settings.CALIU_API_KEY = "clave-correcta"
    client = APIClient()
    response = client.get(
        URL,
        {"lat": 41.3871, "lon": 2.1701, "radius": 100},
        HTTP_X_API_KEY="clave-correcta",
    )
    resultados = response.data["results"]
    assert len(resultados) == 1
    assert resultados[0]["point_id"] == "test-cerca"


@pytest.mark.django_db
def test_radio_grande_incluye_los_dos_ordenados(punto_cercano_y_lejano, settings):
    settings.CALIU_API_KEY = "clave-correcta"
    client = APIClient()
    response = client.get(
        URL,
        {"lat": 41.3871, "lon": 2.1701, "radius": 2000},
        HTTP_X_API_KEY="clave-correcta",
    )
    resultados = response.data["results"]
    assert len(resultados) == 2
    assert resultados[0]["point_id"] == "test-cerca"


@pytest.mark.django_db
def test_sin_puntos_cercanos_devuelve_lista_vacia(punto_cercano_y_lejano, settings):
    settings.CALIU_API_KEY = "clave-correcta"
    client = APIClient()
    response = client.get(
        URL, {"lat": 42.5, "lon": 1.0, "radius": 500}, HTTP_X_API_KEY="clave-correcta"
    )
    resultados = response.data["results"]
    assert len(resultados) == 0


@pytest.mark.django_db
def test_radio_por_defecto_es_1500(punto_cercano_y_lejano, settings):
    settings.CALIU_API_KEY = "clave-correcta"
    client = APIClient()
    response = client.get(
        URL, {"lat": 41.3871, "lon": 2.1701}, HTTP_X_API_KEY="clave-correcta"
    )
    resultados = response.data["results"]
    assert len(resultados) == 1
    assert resultados[0]["point_id"] == "test-cerca"


@pytest.mark.django_db
def test_available_chargers_cuenta_solo_los_disponibles(
    punto_cercano_y_lejano, settings
):
    settings.CALIU_API_KEY = "clave-correcta"
    tipo = ChargerType.objects.create(charger_id="tipo-test", name="Tipo de prueba")
    cp = ChargingPoint.objects.get(point_id="test-cerca")
    Charger.objects.create(
        charger_id="charger-disponible",
        charging_point=cp,
        charger_type=tipo,
        power=22.0,
        schedule="24h",
        status=Charger.Status.AVAILABLE,
    )
    Charger.objects.create(
        charger_id="charger-ocupado",
        charging_point=cp,
        charger_type=tipo,
        power=22.0,
        schedule="24h",
        status=Charger.Status.OCCUPIED,
    )

    client = APIClient()
    response = client.get(
        URL,
        {"lat": 41.3871, "lon": 2.1701, "radius": 100},
        HTTP_X_API_KEY="clave-correcta",
    )

    resultados = response.data["results"]
    assert resultados[0]["available_chargers"] == 1
