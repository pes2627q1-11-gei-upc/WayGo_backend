from .base import *

DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "backend"]

# Emails are printed in the container logs instead of being sent.
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# Solo en desarrollo: permite usar la web de DRF con la sesión del /admin
REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"] = (
    *REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"],
    "rest_framework.authentication.SessionAuthentication",
)
