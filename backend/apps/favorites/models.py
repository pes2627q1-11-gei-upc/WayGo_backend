from django.conf import settings
from django.db import models

from apps.stations.models import MobilityPoint


class Favorite(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    point = models.ForeignKey(MobilityPoint, on_delete=models.CASCADE)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # Restrict duplicate favorites
        constraints = [
            models.UniqueConstraint(
                fields=["user", "point"], name="unique_favorite_per_user_point"
            )
        ]
