import os

from .base import *

DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "backend", "10.0.2.2"]

# Emails are printed in the container logs instead of being sent.
EMAIL_BACKEND = env(
    "EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend"
)

# Solo en desarrollo: permite usar la web de DRF con la sesión del /admin
REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"] = (
    *REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"],
    "rest_framework.authentication.SessionAuthentication",
)

# Only apply these manual library paths if the operating system is Windows ('nt')
if os.name == "nt":
    GDAL_LIBRARY_PATH = r"C:\Program Files\PostgreSQL\18\bin\libgdal-35.dll"
    GEOS_LIBRARY_PATH = r"C:\Program Files\PostgreSQL\18\bin\libgeos_c.dll"
