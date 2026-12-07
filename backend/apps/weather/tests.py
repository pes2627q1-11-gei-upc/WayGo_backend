from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.users.models import User

from .services import XemaServiceError

URL = reverse("bike-suitability")

RESPUESTA_XEMA = {
    "suitability": 2,
    "suitabilityDescription": "Buenas condiciones para ir en bici.",
    "reasons": [],
}


@pytest.fixture(autouse=True)
def limpiar_cache():
    cache.clear()
    yield
    cache.clear()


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
        language="es",
    )


@pytest.fixture
def cliente_autenticado(client, usuario):
    client.force_authenticate(user=usuario)
    return client


@pytest.mark.django_db
def test_sin_autenticacion_devuelve_401(client):
    response = client.get(URL, {"lat": 41.38, "lon": 2.17})
    assert response.status_code == 401


@pytest.mark.django_db
def test_lat_fuera_de_rango_devuelve_400(cliente_autenticado):
    response = cliente_autenticado.get(URL, {"lat": 50.0, "lon": 2.17})
    assert response.status_code == 400


@pytest.mark.django_db
def test_lon_fuera_de_rango_devuelve_400(cliente_autenticado):
    response = cliente_autenticado.get(URL, {"lat": 41.38, "lon": 10.0})
    assert response.status_code == 400


@pytest.mark.django_db
def test_fecha_pasada_devuelve_400(cliente_autenticado):
    fecha_pasada = (timezone.now() - timedelta(days=1)).isoformat()
    response = cliente_autenticado.get(
        URL, {"lat": 41.38, "lon": 2.17, "date": fecha_pasada}
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_fecha_demasiado_lejana_devuelve_400(cliente_autenticado):
    fecha_lejana = (timezone.now() + timedelta(days=4)).isoformat()
    response = cliente_autenticado.get(
        URL, {"lat": 41.38, "lon": 2.17, "date": fecha_lejana}
    )
    assert response.status_code == 400


@pytest.mark.django_db
@patch("apps.weather.views.get_bike_suitability")
def test_respuesta_correcta_del_servicio(mock_xema, cliente_autenticado):
    mock_xema.return_value = RESPUESTA_XEMA

    response = cliente_autenticado.get(URL, {"lat": 41.38, "lon": 2.17})

    assert response.status_code == 200
    assert response.data == RESPUESTA_XEMA
    assert mock_xema.call_args.kwargs["language"] == "es"


@pytest.mark.django_db
@patch("apps.weather.views.get_bike_suitability")
def test_segunda_llamada_usa_la_cache(mock_xema, cliente_autenticado):
    mock_xema.return_value = RESPUESTA_XEMA

    cliente_autenticado.get(URL, {"lat": 41.38, "lon": 2.17})
    cliente_autenticado.get(URL, {"lat": 41.38, "lon": 2.17})

    assert mock_xema.call_count == 1


@pytest.mark.django_db
@patch("apps.weather.views.get_bike_suitability")
def test_fallo_del_servicio_xema_devuelve_503(mock_xema, cliente_autenticado):
    mock_xema.side_effect = XemaServiceError("no disponible")

    response = cliente_autenticado.get(URL, {"lat": 41.38, "lon": 2.17})

    assert response.status_code == 503
