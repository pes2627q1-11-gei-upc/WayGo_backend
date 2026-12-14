from django.contrib import admin
from django.db.models import Case, IntegerField, Value, When
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from .models import Review, ReviewReaction, ReviewReport


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("id", "point", "user", "rating", "is_hidden", "created_at")
    list_filter = ("is_hidden", "rating", "created_at")
    search_fields = ("comment", "user__email", "user__username", "point__name")
    raw_id_fields = ("user", "point")


@admin.register(ReviewReport)
class ReviewReportAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "status",
        "ai_verdict",
        "reason",
        "review_excerpt",
        "review_author_link",
        "reporter",
        "created_at",
        "resolved_by",
    )
    list_filter = ("status", "reason", "ai_verdict", "created_at")
    search_fields = (
        "review__comment",
        "review__user__email",
        "review__user__username",
        "reporter__email",
        "reporter__username",
        "description",
    )
    readonly_fields = (
        "review",
        "review_full_content",
        "review_author_link",
        "reporter",
        "reason",
        "description",
        "ai_verdict",
        "ai_confidence",
        "ai_reasoning",
        "resolved_by",
        "resolved_at",
        "created_at",
    )
    fieldsets = (
        (
            "Denuncia",
            {
                "fields": (
                    "status",
                    "reason",
                    "description",
                    "reporter",
                    "created_at",
                )
            },
        ),
        (
            "Reseña denunciada",
            {
                "fields": (
                    "review",
                    "review_author_link",
                    "review_full_content",
                )
            },
        ),
        (
            "Pre-moderación IA",
            {
                "fields": (
                    "ai_verdict",
                    "ai_confidence",
                    "ai_reasoning",
                )
            },
        ),
        (
            "Resolución del administrador",
            {
                "fields": (
                    "admin_notes",
                    "resolved_by",
                    "resolved_at",
                )
            },
        ),
    )
    actions = [
        "dismiss_reports",
        "resolve_and_hide_review",
        "resolve_hide_and_block_user",
    ]

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related(
            "review", "review__user", "reporter", "resolved_by"
        )
        return qs.annotate(
            status_priority=Case(
                When(status=ReviewReport.Status.PENDING, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            )
        ).order_by("status_priority", "-created_at")

    @admin.display(description="Contenido reseña")
    def review_excerpt(self, obj):
        text = obj.review.comment or "(Sin comentario)"
        return (text[:60] + "...") if len(text) > 60 else text

    @admin.display(description="Texto completo y puntuación")
    def review_full_content(self, obj):
        return f"[{obj.review.rating}/5] {obj.review.comment or '(Sin comentario)'}"

    @admin.display(description="Autor de la reseña")
    def review_author_link(self, obj):
        author = obj.review.user
        url = reverse("admin:users_user_change", args=[author.pk])
        blocked_badge = " [BLOQUEADO]" if author.is_blocked else ""
        return format_html(
            '<a href="{}">{} ({})</a>{}',
            url,
            author.username,
            author.email,
            blocked_badge,
        )

    @admin.action(description="1. Desestimar denuncia (mantener reseña y cuenta)")
    def dismiss_reports(self, request, queryset):
        now = timezone.now()
        queryset.update(
            status=ReviewReport.Status.DISMISSED,
            resolved_by=request.user,
            resolved_at=now,
        )

    @admin.action(description="2. Resolver denuncia y ocultar reseña (sin bloquear)")
    def resolve_and_hide_review(self, request, queryset):
        now = timezone.now()
        reports = list(queryset.select_related("review"))
        review_ids = [r.review_id for r in reports]
        Review.objects.filter(pk__in=review_ids).update(is_hidden=True)
        queryset.update(
            status=ReviewReport.Status.RESOLVED,
            resolved_by=request.user,
            resolved_at=now,
        )

    @admin.action(
        description="3. Resolver denuncia, ocultar reseña y BLOQUEAR cuenta"
    )
    def resolve_hide_and_block_user(self, request, queryset):
        now = timezone.now()
        reports = list(queryset.select_related("review", "review__user"))
        for report in reports:
            review = report.review
            author = review.user
            review.is_hidden = True
            review.save(update_fields=["is_hidden"])

            author.is_blocked = True
            author.blocked_at = now
            author.blocked_reason = (
                f"Bloqueado por administrador tras denuncia #{report.pk} "
                f"({report.get_reason_display()})."
            )
            author.save(
                update_fields=["is_blocked", "blocked_at", "blocked_reason"]
            )

        queryset.update(
            status=ReviewReport.Status.RESOLVED,
            resolved_by=request.user,
            resolved_at=now,
        )


admin.site.register(ReviewReaction)