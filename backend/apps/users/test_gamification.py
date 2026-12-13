import pytest
from django.contrib.gis.geos import Point
from django.urls import reverse
from rest_framework.test import APIClient

from apps.reviews.gamification import get_level_and_trophies
from apps.reviews.models import Review, ReviewReaction
from apps.stations.models import BikeStation
from apps.users.models import User


@pytest.fixture
def user(db):
    return User.objects.create_user(
        email="gamification@example.com",
        username="gamification-user",
        name="Gamification User",
        password="TestPassword123!",
        is_active=True,
    )


@pytest.fixture
def profile_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def bike_station(db):
    return BikeStation.objects.create(
        point_id="gamification-bike",
        name="Gamification station",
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


def get_gamification(client):
    response = client.get(reverse("profile"))
    assert response.status_code == 200
    return response.data["gamification"]


@pytest.mark.django_db
def test_profile_starts_with_iron_and_no_points(profile_client):
    assert get_gamification(profile_client) == {
        "points": 0,
        "level": "iron",
        "trophies": ["iron"],
    }


@pytest.mark.parametrize(
    ("points", "expected_level", "expected_trophies"),
    [
        (0, "iron", ["iron"]),
        (99, "iron", ["iron"]),
        (100, "bronze", ["iron", "bronze"]),
        (399, "bronze", ["iron", "bronze"]),
        (400, "silver", ["iron", "bronze", "silver"]),
        (999, "silver", ["iron", "bronze", "silver"]),
        (1000, "gold", ["iron", "bronze", "silver", "gold"]),
        (2499, "gold", ["iron", "bronze", "silver", "gold"]),
        (2500, "platinum", ["iron", "bronze", "silver", "gold", "platinum"]),
    ],
)
def test_points_determine_level_and_unlocked_trophies(
    points, expected_level, expected_trophies
):
    assert get_level_and_trophies(points) == (expected_level, expected_trophies)


@pytest.mark.django_db
def test_profile_points_use_review_count_and_received_reactions(
    profile_client, user, bike_station, db
):
    reviews = [
        Review.objects.create(point=bike_station, user=user, rating=rating)
        for rating in (5, 4, 3)
    ]
    reactors = [
        User.objects.create_user(
            email=f"reactor-{index}@example.com",
            username=f"reactor-{index}",
            name=f"Reactor {index}",
            password="TestPassword123!",
            is_active=True,
        )
        for index in (1, 2)
    ]
    ReviewReaction.objects.create(
        review=reviews[0], user=reactors[0], kind=ReviewReaction.Kind.LIKE
    )
    ReviewReaction.objects.create(
        review=reviews[0], user=reactors[1], kind=ReviewReaction.Kind.LIKE
    )
    ReviewReaction.objects.create(
        review=reviews[1], user=reactors[0], kind=ReviewReaction.Kind.DISLIKE
    )

    # 3 reviews * 10 + 2 likes * 5 - 1 dislike * 2 = 38.
    assert get_gamification(profile_client)["points"] == 38


@pytest.mark.django_db
def test_points_recalculate_when_reaction_changes_or_is_removed(
    profile_client, user, bike_station
):
    review = Review.objects.create(point=bike_station, user=user, rating=5)
    reactor = User.objects.create_user(
        email="reaction-user@example.com",
        username="reaction-user",
        name="Reaction User",
        password="TestPassword123!",
        is_active=True,
    )
    client = APIClient()
    client.force_authenticate(user=reactor)
    url = reverse("review-reaction", args=[review.pk])

    assert get_gamification(profile_client)["points"] == 10
    like_response = client.post(url, {"kind": "like"}, format="json")
    assert like_response.status_code == 200
    assert get_gamification(profile_client)["points"] == 15
    dislike_response = client.post(url, {"kind": "dislike"}, format="json")
    assert dislike_response.status_code == 200
    assert get_gamification(profile_client)["points"] == 8
    remove_response = client.delete(url)
    assert remove_response.status_code == 200
    assert get_gamification(profile_client)["points"] == 10


@pytest.mark.django_db
def test_points_recalculate_after_review_is_edited_or_deleted(
    profile_client, user, bike_station
):
    review = Review.objects.create(point=bike_station, user=user, rating=5)
    reactor = User.objects.create_user(
        email="review-reaction@example.com",
        username="review-reaction",
        name="Review Reaction",
        password="TestPassword123!",
        is_active=True,
    )
    ReviewReaction.objects.create(
        review=review, user=reactor, kind=ReviewReaction.Kind.LIKE
    )
    edit_url = reverse("review-update", args=[review.pk])
    delete_url = reverse("review-delete", args=[review.pk])

    assert get_gamification(profile_client)["points"] == 15
    edit_response = profile_client.patch(
        edit_url, {"comment": "Updated review"}, format="json"
    )
    assert edit_response.status_code == 200
    assert get_gamification(profile_client)["points"] == 15

    invalid_response = profile_client.patch(edit_url, {"rating": 6}, format="json")
    assert invalid_response.status_code == 400
    assert get_gamification(profile_client)["points"] == 15

    delete_response = profile_client.delete(delete_url)
    assert delete_response.status_code == 204
    assert get_gamification(profile_client)["points"] == 0
