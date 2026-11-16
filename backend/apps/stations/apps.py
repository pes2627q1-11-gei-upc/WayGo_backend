from django.apps import AppConfig
import sys
import os
from django.conf import settings

class StationsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = "apps.stations"
    def ready(self):
            is_runserver = "runserver" in sys.argv and os.environ.get("RUN_MAIN") == "true"
            is_gunicorn = "gunicorn" in "".join(sys.argv)
            is_server = is_runserver or is_gunicorn
            if is_server and getattr(settings, "SYNC_STATIC_DATA_ON_STARTUP", False):
                from .tasks import trigger_all_static_builds
                try:
                    trigger_all_static_builds.delay()
                except Exception:
                    # Prevents backend startup crash if Redis isn't ready yet
                    pass