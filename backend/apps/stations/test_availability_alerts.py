from unittest.mock import Mock

import pytest
from django.contrib.gis.geos import Point
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.users.models import FirebaseInstallation, User

from .availability import notify_available_point
from .models import (
    AvailabilityAlert,
    BikeStation,
    Charger,
    ChargerType,
    ChargingPoint,
)


@pytest.fixture
def user(db):
    return User.objects.create_user(
        email="alerts@example.com",
        username="alerts-user",
        name="Alerts",
        password="ClaveSegura2026!",
    )


@pytest.fixture
def client(user):
    api_client = APIClient()
    api_client.force_authenticate(user=user)
    return api_client


@pytest.fixture
def installation(user):
    return FirebaseInstallation.objects.create(user=user, fid="firebase-installation-1")


@pytest.fixture
def bike_station(db):
    return BikeStation.objects.create(
        point_id="bicing_1",
        name="Plaça Catalunya",
        address="Barcelona",
        location=Point(2.1701, 41.3871, srid=4326),
        available_electric_bikes=0,
        available_mechanical_bikes=0,
        available_slots=10,
        capacity=10,
        system=BikeStation.SystemType.BICING,
        operational=True,
        last_updated=timezone.now(),
    )


@pytest.fixture
def charging_point(db):
    return ChargingPoint.objects.create(
        point_id="ev_test_1",
        name="Carregador de prova",
        address="Barcelona",
        location=Point(2.1701, 41.3871, srid=4326),
        last_updated=timezone.now(),
        number_of_chargers=1,
        status=ChargingPoint.Status.OPEN,
        speed_category=ChargingPoint.SpeedCategory.FAST,
        current_type=ChargingPoint.CurrentType.AC,
    )


@pytest.mark.django_db
def test_post_creates_bike_alert_for_owned_station(
    client, user, bike_station, installation
):
    response = client.post(
        reverse("availability-alert-create"),
        {"kind": "bike", "point_id": bike_station.point_id},
        format="json",
    )

    assert response.status_code == 201
    alert = AvailabilityAlert.objects.get()
    assert alert.user == user
    assert alert.point_id == bike_station.point_id
    assert alert.kind == AvailabilityAlert.Kind.BIKE
    assert alert.active is True
    assert response.data["point_name"] == bike_station.name


@pytest.mark.django_db
def test_get_lists_only_authenticated_users_pending_alerts(
    client, user, bike_station, charging_point
):
    bike_alert = AvailabilityAlert.objects.create(
        user=user,
        point=bike_station.mobilitypoint_ptr,
        kind=AvailabilityAlert.Kind.BIKE,
    )
    inactive_alert = AvailabilityAlert.objects.create(
        user=user,
        point=charging_point.mobilitypoint_ptr,
        kind=AvailabilityAlert.Kind.CHARGING,
        active=False,
        notified_at=timezone.now(),
    )
    other_user = User.objects.create_user(
        email="other-alerts@example.com",
        username="other-alerts-user",
        name="Other alerts",
        password="ClaveSegura2026!",
    )
    AvailabilityAlert.objects.create(
        user=other_user,
        point=charging_point.mobilitypoint_ptr,
        kind=AvailabilityAlert.Kind.CHARGING,
    )

    response = client.get(reverse("availability-alert-create"))

    assert response.status_code == 200
    assert len(response.data) == 1
    result = response.data[0]
    assert result["id"] == bike_alert.pk
    assert result["kind"] == AvailabilityAlert.Kind.BIKE
    assert result["point_id"] == bike_station.point_id
    assert result["point_name"] == bike_station.name
    assert result["active"] is True
    assert result["notified_at"] is None
    assert inactive_alert.pk not in [item["id"] for item in response.data]


@pytest.mark.django_db
def test_get_availability_alerts_requires_authentication():
    response = APIClient().get(reverse("availability-alert-create"))

    assert response.status_code == 401


@pytest.mark.django_db
def test_delete_removes_own_pending_alert(client, user, bike_station):
    alert = AvailabilityAlert.objects.create(
        user=user,
        point=bike_station.mobilitypoint_ptr,
        kind=AvailabilityAlert.Kind.BIKE,
    )

    response = client.delete(
        reverse("availability-alert-delete", kwargs={"alert_id": alert.pk})
    )

    assert response.status_code == 204
    assert not AvailabilityAlert.objects.filter(pk=alert.pk).exists()


@pytest.mark.django_db
def test_delete_cannot_remove_another_users_alert(client, bike_station):
    other_user = User.objects.create_user(
        email="other-alerts@example.com",
        username="other-alerts-user",
        name="Other alerts",
        password="ClaveSegura2026!",
    )
    alert = AvailabilityAlert.objects.create(
        user=other_user,
        point=bike_station.mobilitypoint_ptr,
        kind=AvailabilityAlert.Kind.BIKE,
    )

    response = client.delete(
        reverse("availability-alert-delete", kwargs={"alert_id": alert.pk})
    )

    assert response.status_code == 404
    assert AvailabilityAlert.objects.filter(pk=alert.pk, active=True).exists()


@pytest.mark.django_db
def test_delete_does_not_find_an_inactive_alert(client, user, bike_station):
    alert = AvailabilityAlert.objects.create(
        user=user,
        point=bike_station.mobilitypoint_ptr,
        kind=AvailabilityAlert.Kind.BIKE,
        active=False,
        notified_at=timezone.now(),
    )

    response = client.delete(
        reverse("availability-alert-delete", kwargs={"alert_id": alert.pk})
    )

    assert response.status_code == 404
    assert AvailabilityAlert.objects.filter(pk=alert.pk, active=False).exists()


@pytest.mark.django_db
def test_delete_availability_alert_requires_authentication(user, bike_station):
    alert = AvailabilityAlert.objects.create(
        user=user,
        point=bike_station.mobilitypoint_ptr,
        kind=AvailabilityAlert.Kind.BIKE,
    )

    response = APIClient().delete(
        reverse("availability-alert-delete", kwargs={"alert_id": alert.pk})
    )

    assert response.status_code == 401
    assert AvailabilityAlert.objects.filter(pk=alert.pk, active=True).exists()


@pytest.mark.django_db
def test_post_requires_registered_fid(client, bike_station):
    response = client.post(
        reverse("availability-alert-create"),
        {"kind": "bike", "point_id": bike_station.point_id},
        format="json",
    )

    assert response.status_code == 400
    assert not AvailabilityAlert.objects.exists()


@pytest.mark.django_db
def test_post_rejects_unknown_or_wrong_kind_point(client, installation, bike_station):
    url = reverse("availability-alert-create")

    unknown_response = client.post(
        url, {"kind": "bike", "point_id": "bicing_missing"}, format="json"
    )
    wrong_kind_response = client.post(
        url, {"kind": "charging", "point_id": bike_station.point_id}, format="json"
    )

    assert unknown_response.status_code == 400
    assert wrong_kind_response.status_code == 400
    assert not AvailabilityAlert.objects.exists()


@pytest.mark.django_db
def test_post_duplicate_returns_existing_active_alert(
    client, bike_station, installation
):
    url = reverse("availability-alert-create")
    data = {"kind": "bike", "point_id": bike_station.point_id}

    first_response = client.post(url, data, format="json")
    second_response = client.post(url, data, format="json")

    assert first_response.status_code == 201
    assert second_response.status_code == 200
    assert AvailabilityAlert.objects.filter(active=True).count() == 1


@pytest.mark.django_db
def test_post_immediately_dispatches_if_bikes_are_already_available(
    client, bike_station, installation, monkeypatch
):
    bike_station.available_mechanical_bikes = 1
    bike_station.save(update_fields=["available_mechanical_bikes"])
    dispatches = []
    monkeypatch.setattr(
        "apps.stations.alert_views.notify_available_point.delay",
        lambda *args: dispatches.append(args),
    )

    response = client.post(
        reverse("availability-alert-create"),
        {"kind": "bike", "point_id": bike_station.point_id},
        format="json",
    )

    assert response.status_code == 201
    assert dispatches == [(AvailabilityAlert.Kind.BIKE, bike_station.point_id)]


@pytest.mark.django_db
def test_post_creates_charging_alert(client, charging_point, installation):
    response = client.post(
        reverse("availability-alert-create"),
        {"kind": "charging", "point_id": charging_point.point_id},
        format="json",
    )

    assert response.status_code == 201
    alert = AvailabilityAlert.objects.get()
    assert alert.kind == AvailabilityAlert.Kind.CHARGING
    assert alert.point_id == charging_point.point_id


@pytest.mark.django_db
def test_post_immediately_dispatches_if_charger_is_available(
    client, charging_point, installation, monkeypatch
):
    charger_type = ChargerType.objects.create(charger_id="type2", name="Type 2")
    Charger.objects.create(
        charger_id="ev_chg_EVSE-1",
        charging_point=charging_point,
        charger_type=charger_type,
        power=22,
        schedule="24/7",
        status=Charger.Status.AVAILABLE,
    )
    dispatches = []
    monkeypatch.setattr(
        "apps.stations.alert_views.notify_available_point.delay",
        lambda *args: dispatches.append(args),
    )

    response = client.post(
        reverse("availability-alert-create"),
        {"kind": "charging", "point_id": charging_point.point_id},
        format="json",
    )

    assert response.status_code == 201
    assert dispatches == [(AvailabilityAlert.Kind.CHARGING, charging_point.point_id)]


@pytest.mark.django_db
def test_task_sends_fid_and_deletes_alert_after_success(
    user, bike_station, installation, monkeypatch
):
    alert = AvailabilityAlert.objects.create(
        user=user,
        point=bike_station.mobilitypoint_ptr,
        kind=AvailabilityAlert.Kind.BIKE,
    )
    sent_messages = []
    monkeypatch.setattr("apps.stations.availability._firebase_app", lambda: object())
    monkeypatch.setattr(
        "apps.stations.availability.messaging.send",
        lambda message, app: sent_messages.append(message) or "message-id",
    )

    notify_available_point.run(AvailabilityAlert.Kind.BIKE, bike_station.point_id)

    assert len(sent_messages) == 1
    assert sent_messages[0].fid == installation.fid
    assert sent_messages[0].data["point_id"] == bike_station.point_id
    assert not AvailabilityAlert.objects.filter(pk=alert.pk).exists()


@pytest.mark.django_db(transaction=True)
def test_dynamic_bicing_dispatches_alert_when_station_goes_from_empty_to_available(
    bike_station, monkeypatch
):
    from apps.stations import tasks

    response = Mock()
    response.json.return_value = {
        "last_updated": "1795000000",
        "data": {
            "stations": [
                {
                    "station_id": "1",
                    "num_bikes_available_types": {"mechanical": 2, "ebike": 0},
                    "num_docks_available": 8,
                    "status": "IN_SERVICE",
                }
            ]
        },
    }
    response.raise_for_status.return_value = None
    dispatches = []
    monkeypatch.setattr(tasks.requests, "get", lambda *args, **kwargs: response)
    monkeypatch.setattr(
        tasks.notify_available_point,
        "delay",
        lambda *args: dispatches.append(args),
    )

    tasks.update_dynamic_bicing.run()

    bike_station.refresh_from_db()
    assert bike_station.available_mechanical_bikes == 2
    assert dispatches == [(AvailabilityAlert.Kind.BIKE, bike_station.point_id)]


@pytest.mark.django_db(transaction=True)
def test_dynamic_charging_dispatches_alert_when_a_charger_becomes_available(
    charging_point, monkeypatch
):
    from apps.stations import tasks

    charger_type = ChargerType.objects.create(charger_id="type2", name="Type 2")
    Charger.objects.create(
        charger_id="ev_chg_EVSE-1",
        charging_point=charging_point,
        charger_type=charger_type,
        power=22,
        schedule="24/7",
        status=Charger.Status.UNKNOWN,
    )
    response = Mock(status_code=200)
    response.json.return_value = [
        {
            "id": "test_1",
            "coordinates": {"latitude": 41.3871, "longitude": 2.1701},
            "evses": [{"evse_id": "EVSE-1", "status": "AVAILABLE"}],
        }
    ]
    response.raise_for_status.return_value = None
    dispatches = []
    monkeypatch.setattr(tasks.requests, "get", lambda *args, **kwargs: response)
    monkeypatch.setattr(
        tasks.notify_available_point,
        "delay",
        lambda *args: dispatches.append(args),
    )

    tasks.update_dynamic_charging_points.run()

    charging_point.refresh_from_db()
    charger = Charger.objects.get(charger_id="ev_chg_EVSE-1")
    assert charger.status == Charger.Status.AVAILABLE
    assert charging_point.status == ChargingPoint.Status.OPEN
    assert dispatches == [(AvailabilityAlert.Kind.CHARGING, charging_point.point_id)]
