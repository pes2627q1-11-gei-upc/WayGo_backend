from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.stations.models import MobilityPoint


class Review(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="reviews",
        on_delete=models.CASCADE,
    )
    point = models.ForeignKey(
        MobilityPoint,
        related_name="reviews",
        on_delete=models.CASCADE,
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(blank=True, default="")
    is_hidden = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rating__gte=1) & models.Q(rating__lte=5),
                name="review_rating_between_1_and_5",
            )
        ]

    def __str__(self):
        return f"Review by {self.user_id} for {self.point_id}: {self.rating}/5"


class ReviewReaction(models.Model):
    class Kind(models.TextChoices):
        LIKE = "like", "Like"
        DISLIKE = "dislike", "Dislike"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="review_reactions",
        on_delete=models.CASCADE,
    )
    review = models.ForeignKey(
        Review,
        related_name="reactions",
        on_delete=models.CASCADE,
    )
    kind = models.CharField(max_length=7, choices=Kind.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "review"],
                name="unique_reaction_per_user_review",
            )
        ]

    def __str__(self):
        return f"{self.kind} by {self.user_id} on review {self.review_id}"


class ReviewReport(models.Model):
    class Reason(models.TextChoices):
        INAPPROPRIATE_CONTENT = "INAPPROPRIATE_CONTENT", "Contenido inadecuado"
        SPAM = "SPAM", "Spam o publicidad"
        HARASSMENT = "HARASSMENT", "Acoso o discurso de odio"
        FALSE_INFORMATION = "FALSE_INFORMATION", "Información falsa"
        OTHER = "OTHER", "Otro"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pendiente de revisión"
        RESOLVED = "RESOLVED", "Resuelta"
        DISMISSED = "DISMISSED", "Desestimada"

    class AIVerdict(models.TextChoices):
        NOT_RUN = "NOT_RUN", "Sin analizar"
        SAFE = "SAFE", "Sin infracción clara (IA)"
        NEEDS_REVIEW = "NEEDS_REVIEW", "Requiere revisión humana (IA)"
        AUTO_BLOCK = "AUTO_BLOCK", "Bloqueada automáticamente (IA)"

    review = models.ForeignKey(
        Review,
        related_name="reports",
        on_delete=models.CASCADE,
    )
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="submitted_review_reports",
        on_delete=models.CASCADE,
    )
    reason = models.CharField(max_length=32, choices=Reason.choices)
    description = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    ai_verdict = models.CharField(
        max_length=16,
        choices=AIVerdict.choices,
        default=AIVerdict.NOT_RUN,
        db_index=True,
    )
    ai_confidence = models.FloatField(null=True, blank=True)
    ai_reasoning = models.TextField(blank=True, default="")
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="resolved_review_reports",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    admin_notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["reporter", "review"],
                name="unique_report_per_user_review",
            )
        ]

    def __str__(self):
        return f"Report #{self.pk} on Review #{self.review_id} [{self.status}]"
