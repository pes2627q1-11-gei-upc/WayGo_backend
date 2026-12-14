import json
from unittest.mock import patch

import pytest
from django.contrib.admin.sites import AdminSite
from django.contrib.gis.geos import Point
from django.core.cache import cache
from django.test import RequestFactory, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.reviews.admin import ReviewReportAdmin
from apps.stations.models import BikeStation, ChargingPoint
from apps.users.models import User

from .models import Review, ReviewReaction, ReviewReport

URL = reverse("review-create")
REPORT_URL = reverse("review-report-create")


def review_list_url(point_id):
    return reverse("review-list-by-point", args=[point_id])


def review_update_url(review_id):
    return reverse("review-update", args=[review_id])


def review_delete_url(review_id):
    return reverse("review-delete", args=[review_id])


def review_reaction_url(review_id):
    return reverse("review-reaction", args=[review_id])


@pytest.fixture
def user(db):
    return User.objects.create_user(
        email="reviewer@waygo.com",
        username="reviewer",
        name="Reviewer",
        password="TestPassword123!",
        is_active=True,
    )


@pytest.fixture
def auth_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def reactor(db):
    return User.objects.create_user(
        email="reactor@waygo.com",
        username="reactor",
        name="Reactor",
        password="TestPassword123!",
        is_active=True,
    )


@pytest.fixture
def reactor_client(reactor):
    client = APIClient()
    client.force_authenticate(user=reactor)
    return client


@pytest.fixture
def bike_station(db):
    return BikeStation.objects.create(
        point_id="review-bike",
        name="Bike station",
        address="Test street",
        location=Point(2.17, 41.38, srid=4326),
        available_electric_bikes=1,
        available_mechanical_bikes=2,
        available_slots=3,
        capacity=6,
        system="Bicing",
        operational=True,
        last_updated="2026-01-01T00:00:00Z",
    )


@pytest.fixture
def charging_point(db):
    return ChargingPoint.objects.create(
        point_id="review-charger",
        name="Charging point",
        address="Test avenue",
        location=Point(2.18, 41.39, srid=4326),
        number_of_chargers=2,
        status="OPEN",
        speed_category="Fast",
        current_type="AC",
        last_updated="2026-01-01T00:00:00Z",
    )


@pytest.mark.django_db
def test_create_review_for_bike_station_returns_username_and_server_date(
    auth_client, user, bike_station
):
    response = auth_client.post(
        URL,
        {"point_id": bike_station.point_id, "rating": 5, "comment": "Molt bé"},
        format="json",
    )

    assert response.status_code == 201
    assert response.data["username"] == user.username
    assert response.data["point_id"] == bike_station.point_id
    assert response.data["rating"] == 5
    assert response.data["comment"] == "Molt bé"
    assert response.data["date"]
    assert Review.objects.count() == 1


@pytest.mark.django_db
def test_create_review_for_charging_point_without_comment(auth_client, charging_point):
    response = auth_client.post(
        URL,
        {"point_id": charging_point.point_id, "rating": 4},
        format="json",
    )

    assert response.status_code == 201
    assert response.data["comment"] == ""
    assert Review.objects.get().point_id == charging_point.point_id


@pytest.mark.parametrize("rating", [0, 6])
@pytest.mark.django_db
def test_rating_out_of_range_is_rejected(auth_client, bike_station, rating):
    response = auth_client.post(
        URL,
        {"point_id": bike_station.point_id, "rating": rating},
        format="json",
    )

    assert response.status_code == 400
    assert Review.objects.count() == 0


@pytest.mark.django_db
def test_unknown_point_is_rejected(auth_client):
    response = auth_client.post(
        URL, {"point_id": "missing", "rating": 3}, format="json"
    )
    assert response.status_code == 400
    assert Review.objects.count() == 0


@pytest.mark.django_db
def test_guest_cannot_publish_review(bike_station):
    client = APIClient()
    guest = client.post(reverse("guest-session"), {}, format="json")
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {guest.data['access']}")

    response = client.post(
        URL, {"point_id": bike_station.point_id, "rating": 3}, format="json"
    )

    assert response.status_code == 403
    assert Review.objects.count() == 0


@pytest.mark.django_db
def test_unauthenticated_user_cannot_publish_review(bike_station):
    response = APIClient().post(
        URL, {"point_id": bike_station.point_id, "rating": 3}, format="json"
    )
    assert response.status_code == 401
    assert Review.objects.count() == 0


@pytest.mark.django_db
def test_list_reviews_returns_all_reviews_for_bike_station(
    bike_station, user, charging_point, db
):
    other_user = User.objects.create_user(
        email="second-reviewer@waygo.com",
        username="second-reviewer",
        name="Second Reviewer",
        password="TestPassword123!",
        is_active=True,
    )
    first = Review.objects.create(
        point=bike_station, user=user, rating=5, comment="Great"
    )
    second = Review.objects.create(
        point=bike_station, user=other_user, rating=3, comment=""
    )
    Review.objects.create(point=charging_point, user=user, rating=4)

    response = APIClient().get(review_list_url(bike_station.point_id))

    assert response.status_code == 200
    assert len(response.data) == 2
    by_id = {review["id"]: review for review in response.data}
    assert by_id[first.id]["username"] == user.username
    assert by_id[first.id]["point_id"] == bike_station.point_id
    assert by_id[first.id]["date"]
    assert by_id[first.id]["rating"] == 5
    assert by_id[first.id]["comment"] == "Great"
    assert by_id[second.id]["username"] == other_user.username


@pytest.mark.django_db
def test_list_reviews_for_charging_point(charging_point, user):
    review = Review.objects.create(
        point=charging_point, user=user, rating=4, comment="Convenient"
    )

    response = APIClient().get(review_list_url(charging_point.point_id))

    assert response.status_code == 200
    assert len(response.data) == 1
    assert response.data[0]["id"] == review.id
    assert response.data[0]["point_id"] == charging_point.point_id


@pytest.mark.django_db
def test_list_reviews_for_point_without_reviews_returns_empty_list(bike_station):
    response = APIClient().get(review_list_url(bike_station.point_id))

    assert response.status_code == 200
    assert response.data == []


@pytest.mark.django_db
def test_list_reviews_for_unknown_point_returns_404():
    response = APIClient().get(review_list_url("missing"))

    assert response.status_code == 404


@pytest.mark.django_db
def test_owner_can_patch_rating_only(auth_client, user, bike_station):
    review = Review.objects.create(
        point=bike_station, user=user, rating=2, comment="Original"
    )

    response = auth_client.patch(
        review_update_url(review.id), {"rating": 5}, format="json"
    )

    assert response.status_code == 200
    review.refresh_from_db()
    assert review.rating == 5
    assert review.comment == "Original"


@pytest.mark.django_db
def test_owner_can_patch_comment_only(auth_client, user, bike_station):
    review = Review.objects.create(
        point=bike_station, user=user, rating=4, comment="Original"
    )

    response = auth_client.patch(
        review_update_url(review.id), {"comment": "Updated"}, format="json"
    )

    assert response.status_code == 200
    review.refresh_from_db()
    assert review.rating == 4
    assert review.comment == "Updated"


@pytest.mark.django_db
def test_user_cannot_patch_another_users_review(user, bike_station):
    owner = User.objects.create_user(
        email="owner@waygo.com",
        username="owner",
        name="Owner",
        password="TestPassword123!",
        is_active=True,
    )
    review = Review.objects.create(
        point=bike_station, user=owner, rating=4, comment="Keep this"
    )
    client = APIClient()
    client.force_authenticate(user=user)

    response = client.patch(review_update_url(review.id), {"rating": 1}, format="json")

    assert response.status_code == 404
    review.refresh_from_db()
    assert review.rating == 4
    assert review.comment == "Keep this"


@pytest.mark.parametrize("rating", [0, 6])
@pytest.mark.django_db
def test_invalid_rating_does_not_change_existing_review(
    auth_client, user, bike_station, rating
):
    review = Review.objects.create(
        point=bike_station, user=user, rating=3, comment="Keep this"
    )

    response = auth_client.patch(
        review_update_url(review.id), {"rating": rating}, format="json"
    )

    assert response.status_code == 400
    review.refresh_from_db()
    assert review.rating == 3
    assert review.comment == "Keep this"


@pytest.mark.django_db
def test_patch_review_requires_authentication(user, bike_station):
    review = Review.objects.create(point=bike_station, user=user, rating=3)

    response = APIClient().patch(
        review_update_url(review.id), {"rating": 4}, format="json"
    )

    assert response.status_code == 401
    review.refresh_from_db()
    assert review.rating == 3


@pytest.mark.django_db
def test_patch_does_not_allow_put(auth_client, user, bike_station):
    review = Review.objects.create(point=bike_station, user=user, rating=3)

    response = auth_client.put(
        review_update_url(review.id), {"rating": 4}, format="json"
    )

    assert response.status_code == 405


@pytest.mark.django_db
def test_owner_can_delete_review(auth_client, user, bike_station):
    review = Review.objects.create(
        point=bike_station, user=user, rating=4, comment="To delete"
    )

    response = auth_client.delete(review_delete_url(review.id))

    assert response.status_code == 204
    assert not Review.objects.filter(id=review.id).exists()


@pytest.mark.django_db
def test_user_cannot_delete_another_users_review(user, bike_station):
    owner = User.objects.create_user(
        email="delete-owner@waygo.com",
        username="delete-owner",
        name="Owner",
        password="TestPassword123!",
        is_active=True,
    )
    review = Review.objects.create(
        point=bike_station, user=owner, rating=4, comment="Keep this"
    )
    client = APIClient()
    client.force_authenticate(user=user)

    response = client.delete(review_delete_url(review.id))

    assert response.status_code == 404
    assert Review.objects.filter(id=review.id).exists()


@pytest.mark.django_db
def test_delete_review_requires_authentication(user, bike_station):
    review = Review.objects.create(point=bike_station, user=user, rating=3)

    response = APIClient().delete(review_delete_url(review.id))

    assert response.status_code == 401
    assert Review.objects.filter(id=review.id).exists()


@pytest.mark.django_db
def test_delete_nonexistent_review_returns_404(auth_client):
    response = auth_client.delete(review_delete_url(999999))

    assert response.status_code == 404


@pytest.mark.django_db
def test_authenticated_user_can_like_another_users_review_and_see_saved_count(
    reactor_client, reactor, user, bike_station
):
    review = Review.objects.create(point=bike_station, user=user, rating=5)

    response = reactor_client.post(
        review_reaction_url(review.id), {"kind": "like"}, format="json"
    )

    assert response.status_code == 200
    assert response.data == {
        "review_id": review.id,
        "reaction": "like",
        "likes_count": 1,
        "dislikes_count": 0,
    }
    assert (
        ReviewReaction.objects.filter(
            review=review, user=reactor, kind=ReviewReaction.Kind.LIKE
        ).count()
        == 1
    )

    listed_review = reactor_client.get(review_list_url(bike_station.point_id)).data[0]
    assert listed_review["likes_count"] == 1
    assert listed_review["dislikes_count"] == 0
    assert listed_review["my_reaction"] == "like"


@pytest.mark.django_db
def test_repeating_same_reaction_does_not_duplicate_it(
    reactor_client, reactor, user, bike_station
):
    review = Review.objects.create(point=bike_station, user=user, rating=5)
    url = review_reaction_url(review.id)

    reactor_client.post(url, {"kind": "like"}, format="json")
    response = reactor_client.post(url, {"kind": "like"}, format="json")

    assert response.status_code == 200
    assert response.data["likes_count"] == 1
    assert ReviewReaction.objects.filter(review=review, user=reactor).count() == 1


@pytest.mark.django_db
def test_switching_reaction_replaces_the_previous_one(
    reactor_client, reactor, user, bike_station
):
    review = Review.objects.create(point=bike_station, user=user, rating=5)
    url = review_reaction_url(review.id)
    reactor_client.post(url, {"kind": "dislike"}, format="json")

    response = reactor_client.post(url, {"kind": "like"}, format="json")

    assert response.status_code == 200
    assert response.data["reaction"] == "like"
    assert response.data["likes_count"] == 1
    assert response.data["dislikes_count"] == 0
    assert ReviewReaction.objects.filter(review=review, user=reactor).count() == 1


@pytest.mark.django_db
def test_user_can_remove_their_reaction(reactor_client, reactor, user, bike_station):
    review = Review.objects.create(point=bike_station, user=user, rating=5)
    reactor_client.post(
        review_reaction_url(review.id), {"kind": "dislike"}, format="json"
    )

    response = reactor_client.delete(review_reaction_url(review.id))

    assert response.status_code == 200
    assert response.data["reaction"] is None
    assert response.data["likes_count"] == 0
    assert response.data["dislikes_count"] == 0
    assert not ReviewReaction.objects.filter(review=review, user=reactor).exists()


@pytest.mark.django_db
def test_user_cannot_react_to_their_own_review(auth_client, user, bike_station):
    review = Review.objects.create(point=bike_station, user=user, rating=5)

    response = auth_client.post(
        review_reaction_url(review.id), {"kind": "like"}, format="json"
    )

    assert response.status_code == 403
    assert ReviewReaction.objects.filter(review=review).count() == 0


@pytest.mark.django_db
def test_invalid_reaction_is_rejected_without_creating_reaction(
    reactor_client, user, bike_station
):
    review = Review.objects.create(point=bike_station, user=user, rating=5)

    response = reactor_client.post(
        review_reaction_url(review.id), {"kind": "neutral"}, format="json"
    )

    assert response.status_code == 400
    assert ReviewReaction.objects.filter(review=review).count() == 0


@pytest.mark.django_db
def test_reaction_requires_authenticated_registered_user(user, bike_station):
    review = Review.objects.create(point=bike_station, user=user, rating=5)

    response = APIClient().post(
        review_reaction_url(review.id), {"kind": "like"}, format="json"
    )

    assert response.status_code == 401
    assert ReviewReaction.objects.filter(review=review).count() == 0


@pytest.mark.django_db
def test_guest_cannot_react_to_review(user, bike_station):
    review = Review.objects.create(point=bike_station, user=user, rating=5)
    client = APIClient()
    guest = client.post(reverse("guest-session"), {}, format="json")
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {guest.data['access']}")

    response = client.post(
        review_reaction_url(review.id), {"kind": "like"}, format="json"
    )

    assert response.status_code == 403
    assert ReviewReaction.objects.filter(review=review).count() == 0


class _DummyHTTPResponse:
    def __init__(self, payload: dict):
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False


def _gemini_response(verdict: str, confidence: float, reasoning: str):
    return _DummyHTTPResponse(
        {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "verdict": verdict,
                                        "confidence": confidence,
                                        "reasoning": reasoning,
                                    }
                                )
                            }
                        ]
                    }
                }
            ]
        }
    )


@pytest.fixture(autouse=True)
def _clear_cache_between_tests():
    cache.clear()
    yield
    cache.clear()


@override_settings(
    CELERY_TASK_ALWAYS_EAGER=True,
    CELERY_TASK_EAGER_PROPAGATES=True,
    GEMINI_API_KEY="test-key",
    AI_MODERATION_AUTO_BLOCK_THRESHOLD=0.90,
)
@patch("apps.reviews.tasks.urllib.request.urlopen")
@pytest.mark.django_db(transaction=True)
def test_create_report_escalates_ambiguous_case_to_pending(
    mock_urlopen, reactor_client, user, bike_station
):
    mock_urlopen.return_value = _gemini_response(
        "NEEDS_REVIEW", 0.55, "Crítica ambigua; requiere revisión manual."
    )
    review = Review.objects.create(
        point=bike_station, user=user, rating=1, comment="Comentari crític."
    )

    response = reactor_client.post(
        REPORT_URL,
        {
            "review": review.id,
            "reason": ReviewReport.Reason.INAPPROPRIATE_CONTENT,
            "description": "Em sembla ofensiu.",
        },
        format="json",
    )

    assert response.status_code == 201
    report = ReviewReport.objects.get(pk=response.data["id"])
    assert report.status == ReviewReport.Status.PENDING
    assert report.ai_verdict == ReviewReport.AIVerdict.NEEDS_REVIEW
    review.refresh_from_db()
    user.refresh_from_db()
    assert review.is_hidden is False
    assert user.is_blocked is False


@override_settings(
    CELERY_TASK_ALWAYS_EAGER=True,
    CELERY_TASK_EAGER_PROPAGATES=True,
    GEMINI_API_KEY="test-key",
)
@patch("apps.reviews.tasks.urllib.request.urlopen")
@pytest.mark.django_db
def test_duplicate_report_returns_409_conflict(
    mock_urlopen, reactor_client, user, bike_station
):
    mock_urlopen.return_value = _gemini_response("SAFE", 0.95, "Sin infracción.")
    review = Review.objects.create(point=bike_station, user=user, rating=2)
    payload = {"review": review.id, "reason": ReviewReport.Reason.SPAM}

    first = reactor_client.post(REPORT_URL, payload, format="json")
    second = reactor_client.post(REPORT_URL, payload, format="json")

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.data["code"] == "DUPLICATE_REPORT"


@pytest.mark.django_db
def test_user_cannot_report_own_review(auth_client, user, bike_station):
    review = Review.objects.create(point=bike_station, user=user, rating=4)

    response = auth_client.post(
        REPORT_URL,
        {"review": review.id, "reason": ReviewReport.Reason.OTHER},
        format="json",
    )

    assert response.status_code == 400
    assert ReviewReport.objects.count() == 0


@override_settings(
    CELERY_TASK_ALWAYS_EAGER=True,
    CELERY_TASK_EAGER_PROPAGATES=True,
    GEMINI_API_KEY="test-key",
    AI_MODERATION_AUTO_BLOCK_THRESHOLD=0.90,
)
@patch("apps.reviews.tasks.urllib.request.urlopen")
@pytest.mark.django_db(transaction=True)
def test_ai_auto_block_hides_review_and_blocks_author(
    mock_urlopen, reactor_client, user, bike_station
):
    mock_urlopen.return_value = _gemini_response(
        "AUTO_BLOCK",
        0.98,
        "Contiene discurso de odio explícito e insultos graves.",
    )
    review = Review.objects.create(
        point=bike_station, user=user, rating=1, comment="Insults greus"
    )

    response = reactor_client.post(
        REPORT_URL,
        {"review": review.id, "reason": ReviewReport.Reason.HARASSMENT},
        format="json",
    )

    assert response.status_code == 201
    report = ReviewReport.objects.get(pk=response.data["id"])
    review.refresh_from_db()
    user.refresh_from_db()

    assert report.status == ReviewReport.Status.RESOLVED
    assert report.ai_verdict == ReviewReport.AIVerdict.AUTO_BLOCK
    assert review.is_hidden is True
    assert user.is_blocked is True

    public_list = APIClient().get(review_list_url(bike_station.point_id))
    assert public_list.status_code == 200
    assert public_list.data == []


@pytest.mark.django_db
def test_blocked_user_gets_403_account_blocked_on_write_but_can_read_profile(
    auth_client, user, bike_station
):
    user.is_blocked = True
    user.save(update_fields=["is_blocked"])

    create_res = auth_client.post(
        URL,
        {"point_id": bike_station.point_id, "rating": 5, "comment": "Hola"},
        format="json",
    )
    assert create_res.status_code == 403
    assert create_res.data["code"] == "ACCOUNT_BLOCKED"

    me_res = auth_client.get("/api/auth/me/")
    assert me_res.status_code == 200
    assert me_res.data["is_blocked"] is True

    profile_res = auth_client.get("/api/auth/profile/")
    assert profile_res.status_code == 200
    assert profile_res.data["is_blocked"] is True


@pytest.mark.django_db
def test_admin_action_resolve_hide_and_block_user(user, reactor, bike_station):
    admin_user = User.objects.create_superuser(
        email="admin@waygo.com",
        username="admin",
        name="Admin",
        password="TestPassword123!",
    )
    review = Review.objects.create(point=bike_station, user=user, rating=1)
    report = ReviewReport.objects.create(
        review=review,
        reporter=reactor,
        reason=ReviewReport.Reason.HARASSMENT,
    )
    admin_instance = ReviewReportAdmin(ReviewReport, AdminSite())
    request = RequestFactory().post("/admin/reviews/reviewreport/")
    request.user = admin_user

    admin_instance.resolve_hide_and_block_user(
        request, ReviewReport.objects.filter(pk=report.pk)
    )

    report.refresh_from_db()
    review.refresh_from_db()
    user.refresh_from_db()

    assert report.status == ReviewReport.Status.RESOLVED
    assert report.resolved_by == admin_user
    assert report.resolved_at is not None
    assert review.is_hidden is True
    assert user.is_blocked is True
