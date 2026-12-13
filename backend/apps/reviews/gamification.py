from django.db.models import Count, Q

from .models import Review, ReviewReaction

POINTS_PER_REVIEW = 10
POINTS_PER_LIKE = 5
POINTS_PER_DISLIKE = 2

LEVEL_THRESHOLDS = (
    ("iron", 0),
    ("bronze", 100),
    ("silver", 400),
    ("gold", 1000),
    ("platinum", 2500),
)


def get_level_and_trophies(points):
    points = max(0, points)
    unlocked = [level for level, threshold in LEVEL_THRESHOLDS if points >= threshold]
    return unlocked[-1], unlocked


def get_user_gamification(user):
    totals = Review.objects.filter(user=user).aggregate(
        review_count=Count("pk", distinct=True),
        likes=Count(
            "reactions__pk",
            filter=Q(reactions__kind=ReviewReaction.Kind.LIKE),
            distinct=True,
        ),
        dislikes=Count(
            "reactions__pk",
            filter=Q(reactions__kind=ReviewReaction.Kind.DISLIKE),
            distinct=True,
        ),
    )
    points = max(
        0,
        totals["review_count"] * POINTS_PER_REVIEW
        + totals["likes"] * POINTS_PER_LIKE
        - totals["dislikes"] * POINTS_PER_DISLIKE,
    )
    level, trophies = get_level_and_trophies(points)
    return {
        "points": points,
        "level": level,
        "trophies": trophies,
    }
