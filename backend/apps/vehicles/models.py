from django.conf import settings
from django.db import models
from django.db.models import Q


class Vehicle(models.Model):
    license_plate = models.CharField(max_length=15, unique=True)
    brand = models.CharField(max_length=100)
    model = models.CharField(max_length=100)
    image_url = models.URLField(max_length=1000, blank=True, null=True)
    users = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        through="VehicleUser",
        related_name="vehicles",
    )

    class Meta:
        ordering = ["license_plate"]

    def __str__(self):
        return f"{self.license_plate} ({self.brand} {self.model})"


class VehicleUser(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="vehicle_links",
    )
    vehicle = models.ForeignKey(
        Vehicle,
        on_delete=models.CASCADE,
        related_name="user_links",
    )
    active = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "vehicle"],
                name="unique_user_vehicle_link",
            ),
            models.UniqueConstraint(
                fields=["user"],
                condition=Q(active=True),
                name="unique_active_vehicle_per_user",
            ),
        ]

    def __str__(self):
        return f"{self.user_id} - {self.vehicle.license_plate}"
