from django.contrib.gis.geos import Point
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from .models import BikeStation, Charger, ChargerType, ChargingPoint


class StationFilterTests(APITestCase):
    def setUp(self):
        now = timezone.now()

        # Charger Types
        self.ccs = ChargerType.objects.create(
            charger_id="ccs_2",
            name="CCS Combo 2",
            image="https://example.com/ccs2.png",
        )
        self.type2 = ChargerType.objects.create(
            charger_id="type_2",
            name="Type 2",
            image="https://example.com/type2.png",
        )

        # Charging Point 1: Inside Barcelona bbox (lon ~2.17, lat ~41.38)
        # Has TWO available CCS chargers to verify distinct=True prevents duplicates
        self.cp_fast = ChargingPoint.objects.create(
            point_id="cp_1",
            name="Plaça Catalunya Fast Hub",
            address="Plaça de Catalunya, 1",
            location=Point(2.1700, 41.3870, srid=4326),
            last_updated=now,
            number_of_chargers=2,
            status=ChargingPoint.Status.OPEN,
            speed_category=ChargingPoint.SpeedCategory.FAST,
            current_type=ChargingPoint.CurrentType.DC,
        )
        Charger.objects.create(
            charger_id="ch_1a",
            charging_point=self.cp_fast,
            charger_type=self.ccs,
            power=50.0,
            price=0.45,
            schedule="24/7",
            status=Charger.Status.AVAILABLE,
        )
        Charger.objects.create(
            charger_id="ch_1b",
            charging_point=self.cp_fast,
            charger_type=self.ccs,
            power=100.0,
            price=0.55,
            schedule="24/7",
            status=Charger.Status.AVAILABLE,
        )

        # Charging Point 2: Inside Barcelona bbox, Super-fast, Occupied Type 2
        self.cp_super = ChargingPoint.objects.create(
            point_id="cp_2",
            name="Diagonal Supercharger",
            address="Av. Diagonal, 200",
            location=Point(2.1800, 41.3950, srid=4326),
            last_updated=now,
            number_of_chargers=1,
            status=ChargingPoint.Status.OPEN,
            speed_category=ChargingPoint.SpeedCategory.SUPER_FAST,
            current_type=ChargingPoint.CurrentType.DC,
        )
        Charger.objects.create(
            charger_id="ch_2a",
            charging_point=self.cp_super,
            charger_type=self.type2,
            power=150.0,
            price=0.65,
            schedule="24/7",
            status=Charger.Status.OCCUPIED,
        )

        # Charging Point 3: Outside Barcelona bbox (Madrid coordinates)
        self.cp_outside = ChargingPoint.objects.create(
            point_id="cp_3",
            name="Madrid Point",
            address="Puerta del Sol",
            location=Point(-3.7038, 40.4168, srid=4326),
            last_updated=now,
            number_of_chargers=1,
            status=ChargingPoint.Status.OPEN,
            speed_category=ChargingPoint.SpeedCategory.FAST,
            current_type=ChargingPoint.CurrentType.DC,
        )

        # Bike Stations
        self.bike_bicing = BikeStation.objects.create(
            point_id="bs_1",
            name="Estació Bicing 1",
            address="Carrer Aragó, 100",
            location=Point(2.1650, 41.3880, srid=4326),
            last_updated=now,
            available_electric_bikes=5,
            available_mechanical_bikes=3,
            available_slots=10,
            capacity=18,
            system=BikeStation.SystemType.BICING,
            operational=True,
        )
        self.bike_ambici = BikeStation.objects.create(
            point_id="bs_2",
            name="Estació AMBici 1",
            address="Cornellà Centre",
            location=Point(2.1680, 41.3890, srid=4326),
            last_updated=now,
            available_electric_bikes=0,
            available_mechanical_bikes=2,
            available_slots=12,
            capacity=14,
            system=BikeStation.SystemType.AMBICI,
            operational=False,
        )

        self.bcn_bbox = "2.10,41.35,2.22,41.42"
        self.charging_url = "/api/v1/stations/charging-points/"
        self.bike_url = "/api/v1/stations/bike-stations/"
        self.charger_types_url = "/api/v1/stations/charger-types/"

    def _extract_ids(self, response_data):
        """Helper to pull point_id values out of a GeoJSON FeatureCollection."""
        return [
            feature["properties"]["point_id"]
            for feature in response_data["features"]
        ]

    # --- ChargerType Endpoint Tests ---

    def test_list_charger_types(self):
        response = self.client.get(self.charger_types_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 2)
        ids = {item["charger_id"] for item in response.data}
        self.assertEqual(ids, {"ccs_2", "type_2"})

    # --- ChargingPoint Filter Tests ---

    def test_charging_points_multiple_values_same_filter(self):
        """Selecting both Fast and Super-fast should return both matching points."""
        response = self.client.get(
            self.charging_url,
            {
                "in_bbox": self.bcn_bbox,
                "speed_category": ["Fast", "Super-fast"],
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(set(self._extract_ids(response.data)), {"cp_1", "cp_2"})

    def test_charging_points_relational_filter_no_duplicates(self):
        """
        cp_1 has 2 AVAILABLE CCS chargers. Filtering by charger_status=AVAILABLE
        must return cp_1 only once (verifies distinct=True).
        """
        response = self.client.get(
            self.charging_url,
            {
                "in_bbox": self.bcn_bbox,
                "charger_status": ["AVAILABLE"],
                "charger_type": ["ccs_2"],
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ids = self._extract_ids(response.data)
        self.assertEqual(ids, ["cp_1"])

    def test_charging_points_numeric_thresholds(self):
        """Filter by min_power and max_price simultaneously."""
        response = self.client.get(
            self.charging_url,
            {
                "in_bbox": self.bcn_bbox,
                "min_power": 100,
                "max_price": 0.60,
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # cp_1 has a 100kW charger at 0.55; cp_2 is 0.65 (excluded by max_price)
        self.assertEqual(self._extract_ids(response.data), ["cp_1"])

    def test_charging_points_invalid_choice_returns_400(self):
        """django-filter returns 400 Bad Request on invalid enum values."""
        response = self.client.get(
            self.charging_url,
            {"speed_category": ["InvalidSpeed"]},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    # --- BikeStation Filter Tests ---

    def test_bike_stations_multi_system_and_operational(self):
        """Combine multi-select system filter with boolean operational filter."""
        response = self.client.get(
            self.bike_url,
            {
                "in_bbox": self.bcn_bbox,
                "system": ["Bicing", "AMBici"],
                "operational": "true",
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self._extract_ids(response.data), ["bs_1"])

    def test_bike_stations_availability_thresholds(self):
        """Filter stations with at least 3 electric bikes and 8 empty slots."""
        response = self.client.get(
            self.bike_url,
            {
                "in_bbox": self.bcn_bbox,
                "min_electric_bikes": 3,
                "min_slots": 8,
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self._extract_ids(response.data), ["bs_1"])