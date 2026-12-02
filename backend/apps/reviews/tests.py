import pytest
from django.contrib.gis.geos import Point
from django.urls import reverse
from rest_framework.test import APIClient

from apps.stations.models import BikeStation, ChargingPoint
from apps.users.models import User

from .models import Review

URL = reverse("review-create")


def review_list_url(point_id):
    return reverse("review-list-by-point", args=[point_id])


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
