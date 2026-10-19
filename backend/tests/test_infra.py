import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient


# 1. Comprobar que el entorno de pytest ejecuta correctamente
def test_pytest_basico():
    assert 1 + 1 == 2


# 2. Comprobar la conexión a la base de datos (PostgreSQL/PostGIS)
# El decorador @pytest.mark.django_db es crucial: obliga a pytest a usar la BD efímera
@pytest.mark.django_db
def test_conexion_base_datos():
    # Si la base de datos no levanta o no tiene PostGIS, esto fallará
    User.objects.create_user(username="testuser", password="testpassword")
    assert User.objects.filter(username="testuser").exists()


# 3. Comprobar que Django REST Framework se inicializa bien
@pytest.mark.django_db
def test_cliente_api_drf():
    client = APIClient()
    # Petición a la raíz o a un endpoint conocido (ej. /admin/login/)
    response = client.get("/")
    # Solo queremos verificar que Django procesa la petición sin dar error 500
    assert response.status_code in [200, 301, 302, 404]


# 4. Comprobar que la configuración de Celery se está cargando
def test_configuracion_celery():
    from config.celery import app  # Ajusta el import según donde esté tu app Celery

    # Verifica que Celery ha leído la URL de Redis desde las variables de entorno
    assert app.conf.broker_url is not None
