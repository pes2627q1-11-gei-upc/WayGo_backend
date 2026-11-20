import os
import sys
import logging

from django.apps import AppConfig
from django.conf import settings

logger = logging.getLogger(__name__)
class StationsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.stations"
