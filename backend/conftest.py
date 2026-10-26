import pytest
from django.core.cache import cache

from config.celery import app as celery_app


@pytest.fixture(autouse=True)
def cache_en_memoria(settings):
    settings.CACHES = {
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
    }
    cache.clear()


@pytest.fixture(autouse=True)
def celery_sin_cola():
    celery_app.conf.task_always_eager = True
    yield
    celery_app.conf.task_always_eager = False
