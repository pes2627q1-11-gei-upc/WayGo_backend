from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.stations.models import (
    BikeStation,
    Charger,
    ChargerType,
    ChargingPoint,
    IngestionLog,
)


class Command(BaseCommand):
    help = "Deletes all BikeStation, ChargingPoint, Charger, and ChargerType records (development only)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Skip confirmation prompt.",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Refusing to run clear_stations when DEBUG=False.")

        if not options["force"]:
            confirm = input(
                "This will permanently delete ALL BikeStations and ChargingPoints. Continue? [y/N]: "
            )
            if confirm.lower() != "y":
                self.stdout.write(self.style.WARNING("Operation cancelled."))
                return

        with transaction.atomic():
            # Delete child records first (or rely on CASCADE if configured)
            chargers_deleted, _ = Charger.objects.all().delete()
            charging_points_deleted, _ = ChargingPoint.objects.all().delete()
            charger_types_deleted, _ = ChargerType.objects.all().delete()
            bike_stations_deleted, _ = BikeStation.objects.all().delete()
            IngestionLog.objects.all().delete()

        self.stdout.write(
            self.style.SUCCESS(
                f"Deleted {bike_stations_deleted} BikeStations, "
                f"{charging_points_deleted} ChargingPoints, "
                f"{chargers_deleted} Chargers, and "
                f"{charger_types_deleted} ChargerTypes."
            )
        )
