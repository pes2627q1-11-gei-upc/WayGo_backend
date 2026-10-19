import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

User = get_user_model()


# 1. Comprobar que el entorno de pytest ejecuta correctamente
def test_pytest_basico():
    assert 1 + 1 == 2


# 2. Comprobar la conexión a la base de datos (PostgreSQL/PostGIS)
@pytest.mark.django_db
def test_conexion_base_datos():
    User.objects.create_user(
        username="testuser",
        email="test@waygo.com",
        password="testpassword"
    )
    assert User.objects.filter(username="testuser").exists()


# 3. Comprobar que Django REST Framework se inicializa bien
@pytest.mark.django_db
def test_cliente_api_drf():
    client = APIClient()
    response = client.get("/")
    assert response.status_code in [200, 301, 302, 404]


# 4. Comprobar que la configuración de Celery se está cargando
def test_configuracion_celery():
    from config.celery import app

    assert app.conf.broker_url is not None
