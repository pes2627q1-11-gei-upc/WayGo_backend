import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("stations", "0002_ingestionlog"),
        ("users", "0004_firebaseinstallation"),
    ]

    operations = [
        migrations.CreateModel(
            name="AvailabilityAlert",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("bike", "Bike"), ("charging", "Charging point")], max_length=10)),
                ("active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("notified_at", models.DateTimeField(blank=True, null=True)),
                ("point", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="availability_alerts", to="stations.mobilitypoint")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="availability_alerts", to="users.user")),
            ],
        ),
        migrations.AddConstraint(
            model_name="availabilityalert",
            constraint=models.UniqueConstraint(condition=models.Q(("active", True)), fields=("user", "point", "kind"), name="unique_active_availability_alert"),
        ),
    ]
