from django.conf import settings
from django.core.management.base import BaseCommand

from apps.stations.tasks import trigger_all_static_builds


class Command(BaseCommand):
    help = "Triggers the static ingestion tasks for charging points and bike stations."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Run even if SYNC_STATIC_DATA_ON_STARTUP is False in .env",
        )

    def handle(self, *args, **options):
        if options["force"] or getattr(settings, "SYNC_STATIC_DATA_ON_STARTUP", False):
            trigger_all_static_builds.delay()
            self.stdout.write(self.style.SUCCESS("Static data ingestion tasks queued."))
        else:
            self.stdout.write(
                "Skipping static data sync (SYNC_STATIC_DATA_ON_STARTUP is False)."
            )
