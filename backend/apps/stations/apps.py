from django.apps import AppConfig
import sys
import os

class StationsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = "apps.stations"
    def ready(self):
            is_runserver = "runserver" in sys.argv and os.environ.get("RUN_MAIN") == "true"
            is_gunicorn = "gunicorn" in "".join(sys.argv)

            if is_runserver or is_gunicorn:
                from .tasks import trigger_all_static_builds
                try:
                    trigger_all_static_builds.delay()
                except Exception:
                    # Prevents backend startup crash if Redis isn't ready yet
                    pass