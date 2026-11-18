from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse
from rest_framework.test import APIClient

from apps.users.models import User

from . import services
from .models import Vehicle, VehicleUser


TESLA_LOGO_URL = (
    "https://raw.githubusercontent.com/filippofilip95/car-logos-dataset/"
    "master/logos/optimized/tesla.png"
)


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def first_user(db):
    return User.objects.create_user(
        email="first@example.com",
        username="first",
        name="First User",
        password="SafePassword123!",
    )


@pytest.fixture
def second_user(db):
    return User.objects.create_user(
        email="second@example.com",
        username="second",
        name="Second User",
        password="SafePassword123!",
    )


@pytest.fixture
def first_user_client(client, first_user):
    client.force_authenticate(user=first_user)
    return client


@pytest.fixture(autouse=True)
def mock_brand_logos(monkeypatch):
    logos = {"Tesla": TESLA_LOGO_URL}
    monkeypatch.setattr(
        "apps.vehicles.serializers.get_brand_logo_url",
        lambda brand: logos.get(brand),
    )


@pytest.fixture
def vehicle_payload():
    return {
        "license_plate": " 1234 abc ",
        "brand": "Tesla",
        "model": "Model 3",
    }


@pytest.mark.django_db
def test_register_vehicle_normalizes_plate_and_links_current_user(
    first_user_client, first_user, vehicle_payload
):
    response = first_user_client.post(
        reverse("vehicle-list-create"), vehicle_payload, format="json"
    )

    assert response.status_code == 201
    assert response.data == {
        "license_plate": "1234 ABC",
        "brand": "Tesla",
        "model": "Model 3",
        "image_url": TESLA_LOGO_URL,
        "active": True,
        "charger_types": [],
        "max_ac_power_kw": Decimal("0.00"),
        "max_dc_power_kw": Decimal("0.00"),
        "battery_capacity_kwh": Decimal("0.00"),
    }
    vehicle = Vehicle.objects.get(license_plate="1234 ABC")
    assert list(vehicle.users.all()) == [first_user]


@pytest.mark.django_db
def test_register_same_vehicle_links_second_user_to_existing_vehicle(
    first_user_client, client, first_user, second_user, vehicle_payload
):
    first_user_client.post(
        reverse("vehicle-list-create"),
        {"license_plate": "9999 ZZZ", "brand": "Volvo", "model": "EX30"},
        format="json",
    )
    first_response = first_user_client.post(
        reverse("vehicle-list-create"), vehicle_payload, format="json"
    )
    client.force_authenticate(user=second_user)

    second_response = client.post(
        reverse("vehicle-list-create"),
        {**vehicle_payload, "license_plate": "1234 ABC"},
        format="json",
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 201
    assert first_response.data["active"] is False
    assert second_response.data["active"] is True
    assert first_response.data["image_url"] == TESLA_LOGO_URL
    assert second_response.data["image_url"] == TESLA_LOGO_URL
    vehicle = Vehicle.objects.get(license_plate="1234 ABC")
    assert vehicle.users.count() == 2
    assert set(vehicle.users.values_list("pk", flat=True)) == {
        first_user.pk,
        second_user.pk,
    }
    assert VehicleUser.objects.get(user=first_user, vehicle=vehicle).active is False
    assert VehicleUser.objects.get(user=second_user, vehicle=vehicle).active is True


@pytest.mark.django_db
def test_first_vehicle_is_active_and_later_vehicle_is_inactive(
    first_user_client, vehicle_payload
):
    first_response = first_user_client.post(
        reverse("vehicle-list-create"), vehicle_payload, format="json"
    )
    second_response = first_user_client.post(
        reverse("vehicle-list-create"),
        {"license_plate": "9999 ZZZ", "brand": "Volvo", "model": "EX30"},
        format="json",
    )

    assert first_response.status_code == 201
    assert first_response.data["active"] is True
    assert second_response.status_code == 201
    assert second_response.data["active"] is False


@pytest.mark.django_db
def test_vehicle_image_url_uses_brand_logo_and_replaces_old_url(
    first_user_client, vehicle_payload
):
    response = first_user_client.post(
        reverse("vehicle-list-create"), vehicle_payload, format="json"
    )
    assert response.status_code == 201
    assert response.data["image_url"] == TESLA_LOGO_URL
    vehicle = Vehicle.objects.get(license_plate="1234 ABC")
    vehicle.image_url = "https://commons.wikimedia.org/previous-image.jpg"
    vehicle.save(update_fields=["image_url"])

    list_response = first_user_client.get(reverse("vehicle-list-create"))

    assert list_response.data[0]["image_url"] == TESLA_LOGO_URL

    repeat_response = first_user_client.post(
        reverse("vehicle-list-create"), vehicle_payload, format="json"
    )
    vehicle.refresh_from_db()
    assert repeat_response.status_code == 201
    assert vehicle.image_url == TESLA_LOGO_URL


@pytest.mark.django_db
def test_charger_type_options_are_exposed_for_frontend(first_user_client):
    response = first_user_client.get(reverse("vehicle-charger-types"))

    assert response.status_code == 200
    assert response.data == [
        {"value": "type_1", "label": "Tipus 1"},
        {"value": "type_2", "label": "Tipus 2"},
        {"value": "schuko", "label": "Schuko"},
        {"value": "ccs_combo_1", "label": "CCS Combo 1"},
        {"value": "ccs_combo_2", "label": "CCS Combo 2"},
        {"value": "chademo", "label": "CHAdeMO"},
        {"value": "nacs", "label": "NACS"},
        {"value": "gb_t", "label": "GB/T"},
    ]


@pytest.mark.django_db
def test_register_vehicle_accepts_two_chargers_and_manual_specs(
    first_user_client, vehicle_payload
):
    payload = {
        **vehicle_payload,
        "charger_types": ["type_2", "ccs_combo_2"],
        "max_ac_power_kw": 11,
        "max_dc_power_kw": 170,
        "battery_capacity_kwh": 75,
    }

    response = first_user_client.post(
        reverse("vehicle-list-create"), payload, format="json"
    )

    assert response.status_code == 201
    assert response.data["charger_types"] == ["type_2", "ccs_combo_2"]
    assert response.data["max_ac_power_kw"] == Decimal("11.00")
    assert response.data["max_dc_power_kw"] == Decimal("170.00")
    assert response.data["battery_capacity_kwh"] == Decimal("75.00")


@pytest.mark.django_db
def test_vehicle_specs_can_be_explicitly_null(first_user_client, vehicle_payload):
    payload = {
        **vehicle_payload,
        "max_ac_power_kw": None,
        "max_dc_power_kw": None,
        "battery_capacity_kwh": None,
    }

    response = first_user_client.post(
        reverse("vehicle-list-create"), payload, format="json"
    )

    assert response.status_code == 201
    assert response.data["max_ac_power_kw"] is None
    assert response.data["max_dc_power_kw"] is None
    assert response.data["battery_capacity_kwh"] is None


@pytest.mark.django_db
@pytest.mark.parametrize(
    "charger_types",
    [
        ["type_2", "ccs_combo_2", "nacs"],
        ["type_2", "type_2"],
        ["invalid_connector"],
    ],
)
def test_register_vehicle_rejects_invalid_charger_types(
    first_user_client, vehicle_payload, charger_types
):
    response = first_user_client.post(
        reverse("vehicle-list-create"),
        {**vehicle_payload, "charger_types": charger_types},
        format="json",
    )

    assert response.status_code == 400
    assert "charger_types" in response.data
    assert Vehicle.objects.count() == 0


def test_brand_logo_lookup_normalizes_brand_and_returns_none_if_missing(monkeypatch):
    logos = [
        {
            "name": "Mercedes-Benz",
            "slug": "mercedes-benz",
            "image": {"optimized": "https://logos.example/mercedes.png"},
        }
    ]
    monkeypatch.setattr(services.cache, "get", lambda key: logos)

    assert services.get_brand_logo_url("Mercedes Benz") == (
        "https://logos.example/mercedes.png"
    )
    assert services.get_brand_logo_url("Unknown Make") is None


@pytest.mark.django_db
def test_user_vehicle_pair_cannot_be_duplicated(
    first_user_client, first_user, vehicle_payload
):
    first_user_client.post(
        reverse("vehicle-list-create"), vehicle_payload, format="json"
    )
    vehicle = Vehicle.objects.get(license_plate="1234 ABC")

    with pytest.raises(IntegrityError), transaction.atomic():
        VehicleUser.objects.create(user=first_user, vehicle=vehicle, active=False)


@pytest.mark.django_db
def test_same_plate_with_different_model_is_rejected(
    first_user_client, second_user, client, vehicle_payload
):
    first_user_client.post(
        reverse("vehicle-list-create"), vehicle_payload, format="json"
    )
    client.force_authenticate(user=second_user)

    response = client.post(
        reverse("vehicle-list-create"),
        {**vehicle_payload, "license_plate": "1234 ABC", "model": "Model Y"},
        format="json",
    )

    assert response.status_code == 400
    assert "license_plate" in response.data
    assert Vehicle.objects.get(license_plate="1234 ABC").users.count() == 1


@pytest.mark.django_db
def test_vehicle_list_only_returns_current_users_vehicles(
    first_user_client, second_user, client, vehicle_payload
):
    first_user_client.post(
        reverse("vehicle-list-create"), vehicle_payload, format="json"
    )
    client.force_authenticate(user=second_user)

    response = client.get(reverse("vehicle-list-create"))

    assert response.status_code == 200
    assert response.data == []


@pytest.mark.django_db
def test_vehicle_registration_requires_registered_user(client, vehicle_payload):
    response = client.post(
        reverse("vehicle-list-create"), vehicle_payload, format="json"
    )

    assert response.status_code == 401


@pytest.mark.django_db
def test_guest_cannot_register_vehicle(client, vehicle_payload):
    guest_response = client.post(reverse("guest-session"), {}, format="json")
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {guest_response.data['access']}")

    response = client.post(
        reverse("vehicle-list-create"), vehicle_payload, format="json"
    )

    assert response.status_code == 403
    assert Vehicle.objects.count() == 0


@pytest.mark.django_db
def test_vehicle_delete_is_not_available_in_registration_scope(
    first_user_client, vehicle_payload
):
    first_user_client.post(
        reverse("vehicle-list-create"), vehicle_payload, format="json"
    )

    response = first_user_client.delete(
        reverse("vehicle-detail", kwargs={"license_plate": "1234 ABC"})
    )

    assert response.status_code == 405
    assert Vehicle.objects.filter(license_plate="1234 ABC").exists()


@pytest.mark.django_db
def test_vehicle_update_is_not_available_in_registration_scope(
    first_user_client, vehicle_payload
):
    first_user_client.post(
        reverse("vehicle-list-create"), vehicle_payload, format="json"
    )

    response = first_user_client.patch(
        reverse("vehicle-detail", kwargs={"license_plate": "1234 ABC"}),
        {"model": "Model Y"},
        format="json",
    )

    assert response.status_code == 405
    assert Vehicle.objects.get(license_plate="1234 ABC").model == "Model 3"
