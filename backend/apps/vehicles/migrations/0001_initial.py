import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]

    operations = [
        migrations.CreateModel(
            name="Vehicle",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("license_plate", models.CharField(max_length=15, unique=True)),
                ("brand", models.CharField(max_length=100)),
                ("model", models.CharField(max_length=100)),
                (
                    "image_url",
                    models.URLField(
                        blank=True,
                        db_column="image_source_url",
                        max_length=1000,
                        null=True,
                    ),
                ),
                ("charger_types", models.JSONField(blank=True, default=list)),
                (
                    "max_ac_power_kw",
                    models.DecimalField(
                        blank=True,
                        decimal_places=2,
                        default=0,
                        max_digits=7,
                        null=True,
                    ),
                ),
                (
                    "max_dc_power_kw",
                    models.DecimalField(
                        blank=True,
                        decimal_places=2,
                        default=0,
                        max_digits=7,
                        null=True,
                    ),
                ),
                (
                    "battery_capacity_kwh",
                    models.DecimalField(
                        blank=True,
                        decimal_places=2,
                        default=0,
                        max_digits=7,
                        null=True,
                    ),
                ),
            ],
            options={"ordering": ["license_plate"]},
        ),
        migrations.CreateModel(
            name="VehicleUser",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("active", models.BooleanField(default=False)),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="vehicle_links",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "vehicle",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="user_links",
                        to="vehicles.vehicle",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("user", "vehicle"),
                        name="unique_user_vehicle_link",
                    ),
                    models.UniqueConstraint(
                        condition=models.Q(active=True),
                        fields=("user",),
                        name="unique_active_vehicle_per_user",
                    ),
                ]
            },
        ),
        migrations.AddField(
            model_name="vehicle",
            name="users",
            field=models.ManyToManyField(
                related_name="vehicles",
                through="vehicles.VehicleUser",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
