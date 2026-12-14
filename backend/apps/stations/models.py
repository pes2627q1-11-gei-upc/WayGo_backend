from django.contrib.gis.db import models
from django.utils.translation import gettext_lazy as _

# from apps.users.models import VehicleType


class MobilityPoint(models.Model):
    point_id = models.CharField(max_length=100, primary_key=True)
    name = models.CharField(max_length=255)
    address = models.CharField(max_length=255)
    # Using PostGIS PointField instead of separate lat/lon doubles for spatial map queries
    location = models.PointField(srid=4326, help_text="Longitude and Latitude")
    last_updated = models.DateTimeField()

    def __str__(self):
        return self.name


class ChargingPoint(MobilityPoint):
    class Status(models.TextChoices):
        OPEN = "OPEN", _("Open")
        CLOSE = "CLOSE", _("Close")
        UNKNOWN = "UNKNOWN", _("Unknown")

    class SpeedCategory(models.TextChoices):
        FAST = "Fast", _("Fast")
        SEMI_FAST = "Semi-fast", _("Semi-fast")
        SUPER_FAST = "Super-fast", _("Super-fast")

    class CurrentType(models.TextChoices):
        AC = "AC", _("AC")
        DC = "DC", _("DC")
        AC_DC = "AC/DC", _("AC/DC")

    number_of_chargers = models.IntegerField(default=1)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.UNKNOWN
    )
    speed_category = models.CharField(max_length=20, choices=SpeedCategory.choices)
    current_type = models.CharField(max_length=10, choices=CurrentType.choices)


class BikeStation(MobilityPoint):
    class SystemType(models.TextChoices):
        BICING = "Bicing", _("Bicing")
        AMBICI = "AMBici", _("AMBici")

    available_electric_bikes = models.IntegerField()
    available_mechanical_bikes = models.IntegerField()
    available_slots = models.IntegerField()
    capacity = models.IntegerField()
    system = models.CharField(max_length=20, choices=SystemType.choices)
    operational = models.BooleanField(default=True)


class ChargerType(models.Model):
    charger_id = models.CharField(max_length=100, primary_key=True)
    name = models.CharField(max_length=255)
    image = models.URLField(blank=True, null=True)

    def __str__(self):
        return self.name


class Charger(models.Model):
    charger_id = models.CharField(max_length=100, primary_key=True)

    # REVE internal UUIDs (used to join /locations with /connectors/tariffs)
    reve_evse_uuid = models.UUIDField(null=True, blank=True, db_index=True)
    reve_connector_uuid = models.UUIDField(null=True, blank=True, db_index=True)

    charging_point = models.ForeignKey(
        ChargingPoint, related_name="chargers", on_delete=models.CASCADE
    )
    charger_type = models.ForeignKey(
        ChargerType, related_name="chargers", on_delete=models.RESTRICT
    )
    power = models.FloatField()
    price = models.FloatField(default=0.0)
    schedule = models.CharField(max_length=255)

    # User-facing VAT-included pricing (EUR)
    price_per_kwh = models.DecimalField(
        max_digits=6, decimal_places=4, null=True, blank=True
    )
    price_per_minute = models.DecimalField(
        max_digits=6, decimal_places=4, null=True, blank=True
    )
    connection_fee = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True
    )
    parking_fee_per_hour = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True
    )
    parking_grace_minutes = models.PositiveIntegerField(null=True, blank=True)
    currency = models.CharField(max_length=3, default="EUR")
    is_free = models.BooleanField(default=False)
    tariff_raw = models.JSONField(null=True, blank=True)
    tariff_updated_at = models.DateTimeField(null=True, blank=True)

    class Status(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        OCCUPIED = "OCCUPIED", "Occupied"
        RESERVED = "RESERVED", "Reserved"
        OUT_OF_ORDER = "OUT_OF_ORDER", "Out of Order"
        UNKNOWN = "UNKNOWN", "Unknown"

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.UNKNOWN,
    )

    def __str__(self):
        return f"{self.charger_id} - {self.power}kW"


class Compatibility(models.Model):
    """
    Association class between ChargerType and VehicleType.
    """

    charger_type = models.ForeignKey(ChargerType, on_delete=models.CASCADE)
    # uncomment when VehicleType is defined
    # vehicle_type = models.ForeignKey(VehicleType, on_delete=models.CASCADE)

    max_power = models.FloatField()

    class Meta:
        # Prevent duplicate compatibility entries
        # unique_together = ('charger_type', 'vehicle_type')
        pass


class IngestionLog(models.Model):
    class FeedType(models.TextChoices):
        CHARGING_STATIC = "charging_static", "Charging Static"
        CHARGING_DYNAMIC = "charging_dynamic", "Charging Dynamic"
        CHARGING_TARIFFS = "charging_tariffs", "Charging Tariffs"
        BICING_STATIC = "bicing_static", "Bicing Static"
        AMBICI_STATIC = "ambici_static", "AMBici Static"

    feed = models.CharField(max_length=32, choices=FeedType.choices, unique=True)
    last_synced_at = models.DateTimeField()
    records_processed = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"{self.get_feed_display()} ({self.last_synced_at.isoformat()})"


class AvailabilityAlert(models.Model):
    class Kind(models.TextChoices):
        BIKE = "bike", _("Bike")
        CHARGING = "charging", _("Charging point")

    user = models.ForeignKey(
        "users.User", related_name="availability_alerts", on_delete=models.CASCADE
    )
    point = models.ForeignKey(
        MobilityPoint, related_name="availability_alerts", on_delete=models.CASCADE
    )
    kind = models.CharField(max_length=10, choices=Kind.choices)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    notified_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "point", "kind"],
                condition=models.Q(active=True),
                name="unique_active_availability_alert",
            )
        ]

    def __str__(self):
        return f"{self.kind} availability at {self.point_id} for {self.user_id}"
