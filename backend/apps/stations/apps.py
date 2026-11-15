from django.apps import AppConfig
import sys

class StationsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = "apps.stations"
    def ready(self):
            # Prevent running tasks during management commands like makemigrations or collectstatic
            if 'runserver' in sys.argv or 'gunicorn' in ''.join(sys.argv):
                # Import locally to prevent circular imports during Django setup
                from .tasks import trigger_all_static_builds
                # Delay sends it to Celery rather than blocking the server startup
                trigger_all_static_builds.delay()