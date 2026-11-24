import pytest
from django.contrib.gis.geos import Point
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.stations.models import Charger, ChargerType, ChargingPoint


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def bcn_charging_point(db):
    """Fixture to create a base charging point in Barcelona."""
    cp = ChargingPoint.objects.create(
        point_id="CP-TEST-001",
        name="Test Station",
        address="Test Address, BCN",
        location=Point(2.17694, 41.40361, srid=4326),
        last_updated=timezone.now(),
        number_of_chargers=1,
        status="OPEN",
        speed_category="Fast",
        current_type="DC",
    )
    c_type = ChargerType.objects.create(charger_id="CCS2", name="CCS2")
    Charger.objects.create(
        charger_id="CHG-TEST-1",
        charging_point=cp,
        charger_type=c_type,
        power=50.0,
        price=0.45,
        schedule="24/7",
    )
    return cp


@pytest.mark.django_db
class TestChargingPointAPI:
    def test_list_charging_points(self, api_client, bcn_charging_point):
        """US #93: Verify the list endpoint returns lightweight GeoJSON."""
        url = reverse(
            "charging-point-list"
        )  # Assumes router basename is 'charging-point'
        response = api_client.get(url)

        assert response.status_code == 200
        data = response.json()
        assert data["type"] == "FeatureCollection"
        assert len(data["features"]) == 1

        # Check that heavy details (like nested chargers) are omitted for map performance
        properties = data["features"][0]["properties"]
        assert "chargers" not in properties
        assert properties["point_id"] == bcn_charging_point.point_id

    def test_detail_charging_point(self, api_client, bcn_charging_point):
        """US #99: Verify the detail endpoint returns full metadata."""
        url = reverse("charging-point-detail", args=[bcn_charging_point.point_id])
        response = api_client.get(url)

        assert response.status_code == 200
        feature = response.json()

        properties = feature["properties"]
        assert properties["name"] == bcn_charging_point.name
        # Chargers should be nested in the detail view
        assert len(properties["chargers"]) == 1
        assert properties["chargers"][0]["power"] == 50.0

    def test_invalid_charging_point_id(self, api_client):
        """US #101: Verify handling of non-existent identifiers."""
        url = reverse("charging-point-detail", args=["INVALID-ID-999"])
        response = api_client.get(url)

        assert response.status_code == 404
        assert "no existe" in response.json()["detail"]

    def test_bounding_box_filter(self, api_client, bcn_charging_point):
        """Verify spatial map filtering works correctly."""
        # Create a point far away (e.g., Madrid)
        ChargingPoint.objects.create(
            point_id="CP-MAD-001",
            name="Madrid Station",
            address="Madrid",
            location=Point(-3.70379, 40.41677, srid=4326),
            last_updated=timezone.now(),
            status="OPEN",
        )

        url = reverse("charging-point-list")
        # Bounding box around Barcelona: min_lon, min_lat, max_lon, max_lat
        bbox_query = "?in_bbox=2.0,41.2,2.3,41.5"

        response = api_client.get(f"{url}{bbox_query}")
        data = response.json()

        # Should only return the Barcelona point, omitting Madrid
        assert len(data["features"]) == 1
        assert (
            data["features"][0]["properties"]["point_id"] == bcn_charging_point.point_id
        )
