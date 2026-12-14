import time
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.stations.models import (
    AvailabilityAlert,
    BikeStation,
    Charger,
    ChargerType,
    ChargingPoint,
    IngestionLog,
)
from apps.stations.reve import (
    fetch_connector_tariffs_page,
    parse_ocpi_tariffs,
    try_consume_reve_budget,
)
from apps.stations.tasks import (
    DYNAMIC_LOCK_KEY,
    MAX_TARIFF_PAGES_PER_RUN,
    STALE_THRESHOLD,
    STATIC_LOCK_KEY,
    TARIFF_LOCK_KEY,
    TARIFF_RESUME_PAGE_KEY,
    fetch_static_ambici,
    fetch_static_bicing,
    fetch_static_charging_points,
    mark_stale_charging_points_unknown,
    refresh_priority_chargers,
    sync_charger_operational_status,
    sync_connector_tariffs,
    trigger_all_static_builds,
    update_dynamic_ambici,
    update_dynamic_bicing,
)


def _mock_response(json_data, status_code=200, headers=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = headers or {}
    resp.json.return_value = json_data
    resp.raise_for_status.return_value = None
    return resp


@override_settings(
    CELERY_TASK_ALWAYS_EAGER=True,
    CELERY_TASK_EAGER_PROPAGATES=True,
    REVE_API_TOKEN="test-reve-token",
    BICING_API_TOKEN="test-bicing-token",
)
class StationSyncTasksTests(TestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    # ==========================================================================
    # 1. STATIC CHARGING POINTS (Mapa REVE - Parallel Chord + Redis Staging)
    # ==========================================================================

    @patch("apps.stations.tasks.requests.get")
    def test_fetch_static_charging_points_parallel_chord_and_status_preservation(
        self, mock_get
    ):
        # Pre-seed an existing station with a live OCCUPIED charger and an obsolete plug
        existing_station = ChargingPoint.objects.create(
            point_id="ev_0001",
            name="Old Name",
            address="Old Street",
            location=Point(2.17, 41.38, srid=4326),
            number_of_chargers=2,
            speed_category=ChargingPoint.SpeedCategory.SEMI_FAST,
            current_type=ChargingPoint.CurrentType.AC,
            status=ChargingPoint.Status.CLOSE,
            last_updated=datetime(2026, 1, 1, tzinfo=dt_timezone.utc),
        )
        ctype = ChargerType.objects.create(
            charger_id="IEC_62196_T2", name="IEC_62196_T2"
        )
        Charger.objects.create(
            charger_id="ev_chg_evse_existing",
            charging_point=existing_station,
            charger_type=ctype,
            power=7.4,
            price=0.0,
            schedule="-",
            status=Charger.Status.OCCUPIED,  # Live dynamic status must NOT be overwritten
        )
        Charger.objects.create(
            charger_id="ev_chg_obsolete_plug",
            charging_point=existing_station,
            charger_type=ctype,
            power=7.4,
            price=0.0,
            schedule="-",
            status=Charger.Status.AVAILABLE,
        )

        # Page 1: existing station (updated power/name) + outside-Catalonia station
        page_1_payload = [
            {
                "id": "0001",
                "name": "Updated Plaza Catalunya",
                "address": "Plaça de Catalunya, 1",
                "city": "Barcelona",
                "coordinates": {"longitude": 2.1701, "latitude": 41.3870},
                "opening_times": {"twentyfourseven": True},
                "evses": [
                    {
                        "evse_id": "evse_existing",
                        "status": "AVAILABLE",  # Static feed says AVAILABLE, DB has OCCUPIED
                        "connectors": [
                            {
                                "standard": "IEC_62196_T2",
                                "power_type": "AC_3_PHASE",
                                "max_electric_power": 22000,
                            }
                        ],
                    }
                ],
            },
            {
                "id": "9999",
                "name": "Madrid Station",
                "coordinates": {"longitude": -3.7038, "latitude": 40.4168},
                "evses": [
                    {
                        "evse_id": "evse_madrid",
                        "status": "AVAILABLE",
                        "connectors": [
                            {
                                "standard": "IEC_62196_T2",
                                "power_type": "AC",
                                "max_electric_power": 11000,
                            }
                        ],
                    }
                ],
            },
        ]

        # Page 2: brand-new fast DC station (should seed initial statuses from payload)
        page_2_payload = [
            {
                "id": "0002",
                "name": "Girona Supercharger",
                "address": "Carrer Nou, 10",
                "city": "Girona",
                "coordinates": {"longitude": 2.8214, "latitude": 41.9794},
                "evses": [
                    {
                        "evse_id": "evse_new_dc",
                        "status": "AVAILABLE",
                        "connectors": [
                            {
                                "standard": "IEC_62196_T2_COMBO",
                                "power_type": "DC",
                                "max_electric_power": 150000,
                            },
                            {
                                "standard": "CHADEMO",
                                "power_type": "DC",
                                "max_electric_power": 50000,
                            },
                        ],
                    }
                ],
            }
        ]

        def side_effect(url, headers=None, params=None, timeout=30):
            page = params["page"]
            if page == 1:
                return _mock_response(page_1_payload, headers={"total-pages": "2"})
            if page == 2:
                return _mock_response(page_2_payload, headers={"total-pages": "2"})
            return _mock_response([], headers={"total-pages": "2"})

        mock_get.side_effect = side_effect

        result = fetch_static_charging_points()
        self.assertEqual(result["status"], "dispatched")
        self.assertEqual(result["total_pages"], 2)

        # Madrid station must be filtered out; 2 Catalonia stations remain
        self.assertEqual(ChargingPoint.objects.count(), 2)
        self.assertFalse(ChargingPoint.objects.filter(point_id="ev_9999").exists())

        # Existing station updated metadata, kept live status, and removed obsolete plug
        existing_station.refresh_from_db()
        self.assertEqual(existing_station.name, "Updated Plaza Catalunya")
        self.assertEqual(
            existing_station.speed_category, ChargingPoint.SpeedCategory.FAST
        )
        self.assertEqual(existing_station.status, ChargingPoint.Status.CLOSE)
        self.assertFalse(
            Charger.objects.filter(charger_id="ev_chg_obsolete_plug").exists()
        )
        existing_chg = Charger.objects.get(charger_id="ev_chg_evse_existing")
        self.assertEqual(existing_chg.power, 22.0)
        self.assertEqual(existing_chg.status, Charger.Status.OCCUPIED)

        # Brand-new station seeded initial status OPEN and split 2 connectors cleanly
        new_station = ChargingPoint.objects.get(point_id="ev_0002")
        self.assertEqual(new_station.status, ChargingPoint.Status.OPEN)
        self.assertEqual(
            new_station.speed_category, ChargingPoint.SpeedCategory.SUPER_FAST
        )
        self.assertEqual(new_station.current_type, ChargingPoint.CurrentType.DC)
        self.assertEqual(new_station.chargers.count(), 2)
        self.assertEqual(
            Charger.objects.get(charger_id="ev_chg_evse_new_dc_1").status,
            Charger.Status.AVAILABLE,
        )

        # IngestionLog updated and distributed lock released
        log = IngestionLog.objects.get(feed=IngestionLog.FeedType.CHARGING_STATIC)
        self.assertEqual(log.records_processed, 2)
        self.assertIsNone(cache.get(STATIC_LOCK_KEY))

    @patch("apps.stations.tasks.requests.get")
    def test_fetch_static_charging_points_skips_when_locked(self, mock_get):
        cache.add(STATIC_LOCK_KEY, "locked", timeout=60)
        res = fetch_static_charging_points()
        self.assertEqual(res["status"], "skipped_already_running")
        mock_get.assert_not_called()

    # ==========================================================================
    # 2. STATIC BICING
    # ==========================================================================

    @patch("apps.stations.tasks.requests.get")
    def test_fetch_static_bicing_bulk_upsert_and_preserves_dynamic_counts(
        self, mock_get
    ):
        existing = BikeStation.objects.create(
            point_id="bicing_1",
            name="Old Bicing Name",
            address="Old Addr",
            location=Point(2.18, 41.39, srid=4326),
            capacity=20,
            system=BikeStation.SystemType.BICING,
            available_mechanical_bikes=7,
            available_electric_bikes=4,
            available_slots=9,
            operational=True,
            last_updated=datetime(2026, 1, 1, tzinfo=dt_timezone.utc),
        )

        mock_get.return_value = _mock_response(
            {
                "last_updated": 1700000000,
                "data": {
                    "stations": [
                        {
                            "station_id": 1,
                            "name": "Gran Via 1",
                            "address": "Gran Via de les Corts Catalanes, 1",
                            "lat": 41.385,
                            "lon": 2.173,
                            "capacity": 25,
                        },
                        {
                            "station_id": 2,
                            "name": "Diagonal 2",
                            "address": "Av. Diagonal, 2",
                            "lat": 41.395,
                            "lon": 2.161,
                            "capacity": 30,
                        },
                        {
                            "station_id": 999,
                            "name": "Outside Catalonia",
                            "lat": 39.47,
                            "lon": -0.37,
                            "capacity": 15,
                        },
                    ]
                },
            }
        )

        msg = fetch_static_bicing()
        self.assertIn("2 stations processed", msg)
        self.assertEqual(
            BikeStation.objects.filter(system=BikeStation.SystemType.BICING).count(), 2
        )

        # Static fields updated, live bike/slot counts preserved
        existing.refresh_from_db()
        self.assertEqual(existing.name, "Gran Via 1")
        self.assertEqual(existing.capacity, 25)
        self.assertEqual(existing.available_mechanical_bikes, 7)
        self.assertEqual(existing.available_electric_bikes, 4)
        self.assertEqual(existing.available_slots, 9)

        # New station seeded with zeros
        created = BikeStation.objects.get(point_id="bicing_2")
        self.assertEqual(created.capacity, 30)
        self.assertEqual(created.available_slots, 0)
        self.assertTrue(
            IngestionLog.objects.filter(
                feed=IngestionLog.FeedType.BICING_STATIC
            ).exists()
        )

    # ==========================================================================
    # 3. STATIC AMBICI
    # ==========================================================================

    @patch("apps.stations.tasks.requests.get")
    def test_fetch_static_ambici_bulk_upsert(self, mock_get):
        mock_get.return_value = _mock_response(
            {
                "last_updated": 1700000000,
                "data": {
                    "stations": [
                        {
                            "station_id": "101",
                            "name": "Estació Cornellà",
                            "address": "Plaça de l'Estació",
                            "lat": 41.357,
                            "lon": 2.071,
                            "capacity": 18,
                        },
                        {
                            "station_id": "102",
                            "name": "Estació Badalona",
                            "address": "Pompeu Fabra",
                            "lat": 41.449,
                            "lon": 2.246,
                            "capacity": 22,
                        },
                    ]
                },
            }
        )

        msg = fetch_static_ambici()
        self.assertIn("2 stations processed", msg)
        self.assertEqual(
            BikeStation.objects.filter(system=BikeStation.SystemType.AMBICI).count(), 2
        )
        st = BikeStation.objects.get(point_id="ambici_101")
        self.assertEqual(st.name, "Estació Cornellà")
        self.assertEqual(st.capacity, 18)
        self.assertTrue(
            IngestionLog.objects.filter(
                feed=IngestionLog.FeedType.AMBICI_STATIC
            ).exists()
        )

    # ==========================================================================
    # 4. DYNAMIC CHARGING POINTS (2-Stage Operational Sweep + Priority Refresh)
    # ==========================================================================

    @patch("requests.get")
    def test_sync_charger_operational_status_and_priority_refresh_end_to_end(
        self, mock_get
    ):
        User = get_user_model()
        user = User.objects.create_user(
            email="driver@waygo.app",
            password="strong-password-123",
        )

        # Station 1: will report operational_status=False in Stage A (no per-EVSE call needed)
        st1 = ChargingPoint.objects.create(
            point_id="ev_s1",
            name="Station 1",
            address="Addr 1",
            location=Point(2.17, 41.38, srid=4326),
            number_of_chargers=2,
            speed_category=ChargingPoint.SpeedCategory.FAST,
            current_type=ChargingPoint.CurrentType.AC,
            status=ChargingPoint.Status.OPEN,
            last_updated=datetime(2026, 1, 1, tzinfo=dt_timezone.utc),
        )
        # Station 2: has an active AvailabilityAlert -> prioritized in Stage B
        st2 = ChargingPoint.objects.create(
            point_id="ev_s2",
            name="Station 2",
            address="Addr 2",
            location=Point(2.18, 41.39, srid=4326),
            number_of_chargers=1,
            speed_category=ChargingPoint.SpeedCategory.FAST,
            current_type=ChargingPoint.CurrentType.DC,
            status=ChargingPoint.Status.CLOSE,
            last_updated=datetime(2026, 1, 1, tzinfo=dt_timezone.utc),
        )
        AvailabilityAlert.objects.create(
            user=user,
            point=st2,
            kind=AvailabilityAlert.Kind.CHARGING,
            active=True,
        )

        ctype = ChargerType.objects.create(charger_id="TYPE2", name="TYPE2")
        c1_a = Charger.objects.create(
            charger_id="ev_chg_ES*IBD*E1_1",
            charging_point=st1,
            charger_type=ctype,
            power=22.0,
            price=0.0,
            schedule="-",
            status=Charger.Status.AVAILABLE,
        )
        c1_b = Charger.objects.create(
            charger_id="ev_chg_ES*IBD*E1_2",
            charging_point=st1,
            charger_type=ctype,
            power=22.0,
            price=0.0,
            schedule="-",
            status=Charger.Status.AVAILABLE,
        )
        c2 = Charger.objects.create(
            charger_id="ev_chg_ES*IBD*E2",
            charging_point=st2,
            charger_type=ctype,
            power=50.0,
            price=0.0,
            schedule="-",
            status=Charger.Status.OCCUPIED,
        )

        stage_b_calls = []

        def side_effect(url, headers=None, params=None, timeout=30):
            if "/evses/operational_status" in url:
                if params["page"] == 1:
                    return _mock_response(
                        [{"evse_id": "ES*IBD*E1", "operational_status": False}]
                    )
                if params["page"] == 2:
                    return _mock_response(
                        [{"evse_id": "ES*IBD*E2", "operational_status": True}]
                    )
                return _mock_response([])

            # Stage B per-EVSE status endpoint
            stage_b_calls.append(url)
            self.assertIn("/evses/ES*IBD*E2/status", url)
            return _mock_response({"status": "AVAILABLE"})

        mock_get.side_effect = side_effect

        sync_charger_operational_status(page=1, page_size=1)

        st1.refresh_from_db()
        st2.refresh_from_db()
        c1_a.refresh_from_db()
        c1_b.refresh_from_db()
        c2.refresh_from_db()

        # Station 1 marked offline directly from Stage A without calling /evses/ES*IBD*E1/status
        self.assertEqual(st1.status, ChargingPoint.Status.CLOSE)
        self.assertEqual(c1_a.status, Charger.Status.OUT_OF_ORDER)
        self.assertEqual(c1_b.status, Charger.Status.OUT_OF_ORDER)

        # Station 2 refreshed in Stage B and transitioned to OPEN / AVAILABLE
        self.assertEqual(st2.status, ChargingPoint.Status.OPEN)
        self.assertEqual(c2.status, Charger.Status.AVAILABLE)
        self.assertEqual(len(stage_b_calls), 1)

        # Immediate second Stage B run respects 15-min per-EVSE cooldown (0 extra calls)
        res_second = refresh_priority_chargers()
        self.assertEqual(res_second["chargers_queried"], 0)
        self.assertEqual(len(stage_b_calls), 1)

        log = IngestionLog.objects.get(feed=IngestionLog.FeedType.CHARGING_DYNAMIC)
        self.assertEqual(log.records_processed, 2)
        self.assertIsNone(cache.get(DYNAMIC_LOCK_KEY))

    @patch("apps.stations.tasks.requests.get")
    def test_sync_charger_operational_status_releases_lock_on_429(self, mock_get):
        mock_get.return_value = _mock_response({}, status_code=429)
        res = sync_charger_operational_status(page=1, page_size=100)
        self.assertEqual(res["status"], "rate_limited")
        self.assertIsNone(cache.get(DYNAMIC_LOCK_KEY))

    def test_reve_priority_budget_reserves_headroom_for_realtime_and_static(self):
        hour_bucket = int(time.time() // 3600)
        cache.set(f"reve:budget:{hour_bucket}", 650, timeout=3700)

        # Background rotation is capped at 650
        self.assertFalse(try_consume_reve_budget(priority="background"))

        # Realtime user requests (up to 900) and static builds (up to 950) still succeed
        self.assertTrue(try_consume_reve_budget(priority="realtime"))
        self.assertTrue(try_consume_reve_budget(priority="static"))

    # ==========================================================================
    # 5. DYNAMIC BICING
    # ==========================================================================

    @patch("apps.stations.tasks.requests.get")
    def test_update_dynamic_bicing_bulk_updates_counts(self, mock_get):
        s1 = BikeStation.objects.create(
            point_id="bicing_10",
            name="Bicing 10",
            address="Addr 10",
            location=Point(2.17, 41.38, srid=4326),
            capacity=20,
            system=BikeStation.SystemType.BICING,
            available_mechanical_bikes=0,
            available_electric_bikes=0,
            available_slots=0,
            operational=False,
            last_updated=datetime(2026, 1, 1, tzinfo=dt_timezone.utc),
        )
        s2 = BikeStation.objects.create(
            point_id="bicing_11",
            name="Bicing 11",
            address="Addr 11",
            location=Point(2.18, 41.39, srid=4326),
            capacity=15,
            system=BikeStation.SystemType.BICING,
            available_mechanical_bikes=5,
            available_electric_bikes=5,
            available_slots=5,
            operational=True,
            last_updated=datetime(2026, 1, 1, tzinfo=dt_timezone.utc),
        )

        mock_get.return_value = _mock_response(
            {
                "last_updated": 1700001200,
                "data": {
                    "stations": [
                        {
                            "station_id": 10,
                            "status": "IN_SERVICE",
                            "num_bikes_available_types": {"mechanical": 8, "ebike": 3},
                            "num_docks_available": 9,
                        },
                        {
                            "station_id": 11,
                            "status": "MAINTENANCE",
                            "num_bikes_available_types": {"mechanical": 0, "ebike": 0},
                            "num_docks_available": 15,
                        },
                    ]
                },
            }
        )

        msg = update_dynamic_bicing()
        self.assertIn("2 stations updated", msg)

        s1.refresh_from_db()
        s2.refresh_from_db()
        self.assertEqual(s1.available_mechanical_bikes, 8)
        self.assertEqual(s1.available_electric_bikes, 3)
        self.assertEqual(s1.available_slots, 9)
        self.assertTrue(s1.operational)
        self.assertFalse(s2.operational)

    # ==========================================================================
    # 6. DYNAMIC AMBICI
    # ==========================================================================

    @patch("apps.stations.tasks.requests.get")
    def test_update_dynamic_ambici_bulk_updates_counts(self, mock_get):
        s1 = BikeStation.objects.create(
            point_id="ambici_201",
            name="AMBici 201",
            address="Addr 201",
            location=Point(2.08, 41.35, srid=4326),
            capacity=16,
            system=BikeStation.SystemType.AMBICI,
            available_mechanical_bikes=5,
            available_electric_bikes=0,
            available_slots=0,
            operational=False,
            last_updated=datetime(2026, 1, 1, tzinfo=dt_timezone.utc),
        )
        s2 = BikeStation.objects.create(
            point_id="ambici_202",
            name="AMBici 202",
            address="Addr 202",
            location=Point(2.09, 41.36, srid=4326),
            capacity=16,
            system=BikeStation.SystemType.AMBICI,
            available_mechanical_bikes=0,
            available_electric_bikes=4,
            available_slots=12,
            operational=True,
            last_updated=datetime(2026, 1, 1, tzinfo=dt_timezone.utc),
        )

        mock_get.return_value = _mock_response(
            {
                "last_updated": 1700001500,
                "data": {
                    "stations": [
                        {
                            "station_id": "201",
                            "num_bikes_available": 11,
                            "num_docks_available": 5,
                            "is_installed": 1,
                            "is_renting": 1,
                        },
                        {
                            "station_id": "202",
                            "num_bikes_available": 0,
                            "num_docks_available": 16,
                            "is_installed": 1,
                            "is_renting": 0,
                        },
                    ]
                },
            }
        )

        msg = update_dynamic_ambici()
        self.assertIn("2 stations updated", msg)

        s1.refresh_from_db()
        s2.refresh_from_db()
        self.assertEqual(s1.available_mechanical_bikes, 0)
        self.assertEqual(s1.available_electric_bikes, 11)
        self.assertEqual(s1.available_slots, 5)
        self.assertTrue(s1.operational)
        self.assertFalse(s2.operational)

    # ==========================================================================
    # 7. ORCHESTRATOR LOCK GUARD
    # ==========================================================================

    @patch("apps.stations.tasks.group")
    def test_trigger_all_static_builds_deduplicates_calls(self, mock_group):
        trigger_all_static_builds()
        mock_group.return_value.apply_async.assert_called_once()

        second_call = trigger_all_static_builds()
        self.assertIn("Skipped", second_call)
        mock_group.return_value.apply_async.assert_called_once()

    # ==========================================================================
    # 8. STALE DATA RECONCILIATION & OVERLAP
    # ==========================================================================

    def test_mark_stale_charging_points_unknown(self):
        now_utc = datetime.now(tz=dt_timezone.utc)
        stale_ts = now_utc - (STALE_THRESHOLD + timedelta(hours=2))
        fresh_ts = now_utc - timedelta(hours=1)

        stale_station = ChargingPoint.objects.create(
            point_id="ev_stale",
            name="Stale Station",
            address="Addr Stale",
            location=Point(2.17, 41.38, srid=4326),
            number_of_chargers=1,
            speed_category=ChargingPoint.SpeedCategory.FAST,
            current_type=ChargingPoint.CurrentType.AC,
            status=ChargingPoint.Status.OPEN,
            last_updated=stale_ts,
        )
        fresh_station = ChargingPoint.objects.create(
            point_id="ev_fresh",
            name="Fresh Station",
            address="Addr Fresh",
            location=Point(2.18, 41.39, srid=4326),
            number_of_chargers=1,
            speed_category=ChargingPoint.SpeedCategory.FAST,
            current_type=ChargingPoint.CurrentType.AC,
            status=ChargingPoint.Status.OPEN,
            last_updated=fresh_ts,
        )
        ctype = ChargerType.objects.create(charger_id="TYPE2", name="TYPE2")
        stale_chg = Charger.objects.create(
            charger_id="ev_chg_stale_1",
            charging_point=stale_station,
            charger_type=ctype,
            power=22.0,
            price=0.0,
            schedule="-",
            status=Charger.Status.AVAILABLE,
        )
        fresh_chg = Charger.objects.create(
            charger_id="ev_chg_fresh_1",
            charging_point=fresh_station,
            charger_type=ctype,
            power=22.0,
            price=0.0,
            schedule="-",
            status=Charger.Status.AVAILABLE,
        )

        res = mark_stale_charging_points_unknown()
        self.assertEqual(res, {"stale_stations": 1, "stale_chargers": 1})

        stale_station.refresh_from_db()
        stale_chg.refresh_from_db()
        fresh_station.refresh_from_db()
        fresh_chg.refresh_from_db()

        self.assertEqual(stale_station.status, ChargingPoint.Status.UNKNOWN)
        self.assertEqual(stale_chg.status, Charger.Status.UNKNOWN)
        self.assertEqual(fresh_station.status, ChargingPoint.Status.OPEN)
        self.assertEqual(fresh_chg.status, Charger.Status.AVAILABLE)

    @patch("apps.stations.tasks.requests.get")
    def test_fetch_static_charging_points_seeds_unknown_when_all_evses_unknown(
        self, mock_get
    ):
        mock_get.return_value = _mock_response(
            [
                {
                    "id": "unk01",
                    "name": "Unverified Station",
                    "address": "Carrer Desconegut, 5",
                    "city": "Barcelona",
                    "coordinates": {"longitude": 2.17, "latitude": 41.38},
                    "evses": [
                        {
                            "evse_id": "evse_unk",
                            "status": "UNKNOWN",
                            "connectors": [
                                {
                                    "standard": "IEC_62196_T2",
                                    "power_type": "AC",
                                    "max_electric_power": 11000,
                                }
                            ],
                        }
                    ],
                }
            ],
            headers={"total-pages": "1"},
        )

        fetch_static_charging_points()
        st = ChargingPoint.objects.get(point_id="ev_unk01")
        self.assertEqual(st.status, ChargingPoint.Status.UNKNOWN)
        self.assertIsNotNone(st.last_updated)

    # ==========================================================================
    # 9. OTHER
    # ==========================================================================

    def test_invalid_bbox_returns_normalized_400(self):
        response = self.client.get(
            "/api/v1/stations/charging-points/",
            {"in_bbox": "invalid_coords"},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("detail", response.data)
        self.assertIn("in_bbox", response.data["errors"])

    @patch("apps.stations.reve.requests.get")
    def test_charging_point_detail_exposes_tariff_fields(self):
        station = ChargingPoint.objects.create(
            point_id="ev_detail_tariff_1",
            name="Lleida Station",
            address="Av. Blondel 5, Lleida",
            location=Point(0.6200, 41.6176, srid=4326),
            number_of_chargers=1,
            speed_category=ChargingPoint.SpeedCategory.FAST,
            current_type=ChargingPoint.CurrentType.DC,
            status=ChargingPoint.Status.OPEN,
            last_updated=datetime.now(tz=dt_timezone.utc),
        )
        ctype = ChargerType.objects.create(charger_id="CHADEMO", name="CHAdeMO")
        Charger.objects.create(
            charger_id="ev_chg_ES*LLE*E1",
            charging_point=station,
            charger_type=ctype,
            power=50.0,
            price=0.0,
            currency="EUR",
            price_per_kwh=Decimal("0.4683"),
            parking_fee_per_hour=Decimal("3.00"),
            parking_grace_minutes=30,
            is_free=False,
            schedule="24/7",
            status=Charger.Status.AVAILABLE,
        )

        response = self.client.get(
            f"/api/v1/stations/charging-points/{station.point_id}/"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        chargers = response.data["properties"]["chargers"]
        self.assertEqual(len(chargers), 1)
        self.assertEqual(chargers[0]["currency"], "EUR")
        self.assertEqual(Decimal(str(chargers[0]["price_per_kwh"])), Decimal("0.4683"))
        self.assertEqual(
            Decimal(str(chargers[0]["parking_fee_per_hour"])), Decimal("3.00")
        )
        self.assertEqual(chargers[0]["parking_grace_minutes"], 30)
        self.assertFalse(chargers[0]["is_free"])

        # ==========================================================================

    # 10. CONNECTOR TARIFFS (OCPI Parsing, UUID Extraction, Cursor Sync & API)
    # ==========================================================================

    def test_parse_ocpi_tariffs_free_and_prefers_active_over_expired(self):
        free_tariffs = [
            {
                "currency": "EUR",
                "elements": [
                    {
                        "price_components": [
                            {
                                "type": "ENERGY",
                                "price": 0.0,
                                "vat": 21.0,
                                "step_size": 1,
                            }
                        ]
                    }
                ],
            }
        ]
        parsed_free = parse_ocpi_tariffs(free_tariffs)
        self.assertIsNotNone(parsed_free)
        self.assertTrue(parsed_free["is_free"])
        self.assertEqual(parsed_free["price_per_kwh"], Decimal("0.0000"))

        self.assertIsNone(parse_ocpi_tariffs([]))

        mixed_tariffs = [
            {
                "currency": "EUR",
                "start_date_time": "2020-01-01T00:00:00Z",
                "end_date_time": "2020-12-31T23:59:59Z",
                "elements": [
                    {
                        "price_components": [
                            {"type": "ENERGY", "price": 0.99, "vat": 21.0}
                        ]
                    }
                ],
            },
            {
                "currency": "EUR",
                "start_date_time": "2025-01-01T00:00:00Z",
                "end_date_time": "2099-12-31T23:59:59Z",
                "elements": [
                    {
                        "price_components": [
                            {"type": "ENERGY", "price": 0.30, "vat": 21.0}
                        ]
                    }
                ],
            },
        ]
        parsed_active = parse_ocpi_tariffs(mixed_tariffs)
        self.assertEqual(parsed_active["price_per_kwh"], Decimal("0.3630"))

    @override_settings(REVE_API_TOKEN="")
    @patch("apps.stations.reve.try_consume_reve_budget")
    def test_fetch_connector_tariffs_page_skips_without_token(self, mock_budget):
        self.assertIsNone(fetch_connector_tariffs_page(page=1))
        mock_budget.assert_not_called()

    @patch("apps.stations.reve.requests.get")
    def test_fetch_connector_tariffs_page_handles_429(self, mock_get):
        mock_get.return_value = _mock_response({}, status_code=429)
        self.assertIsNone(fetch_connector_tariffs_page(page=2))
        mock_get.assert_called_once()

    @patch("apps.stations.tasks.requests.get")
    def test_static_sync_populates_reve_evse_and_connector_uuids(self, mock_get):
        mock_get.return_value = _mock_response(
            [
                {
                    "id": "cat-uuid-1",
                    "name": "Girona Hub",
                    "address": "Carrer Nou, 10",
                    "city": "Girona",
                    "coordinates": {"longitude": 2.8214, "latitude": 41.9794},
                    "evses": [
                        {
                            "id": "11111111-1111-1111-1111-111111111111",
                            "evse_id": "ES*ABC*E100",
                            "status": "AVAILABLE",
                            "connectors": [
                                {
                                    "id": "22222222-2222-2222-2222-222222222222",
                                    "standard": "IEC_62196_T2_COMBO",
                                    "power_type": "DC",
                                    "max_electric_power": 150000,
                                }
                            ],
                        }
                    ],
                }
            ],
            headers={"total-pages": "1"},
        )

        fetch_static_charging_points()
        chg = Charger.objects.get(charger_id="ev_chg_ES*ABC*E100")
        self.assertEqual(
            str(chg.reve_evse_uuid), "11111111-1111-1111-1111-111111111111"
        )
        self.assertEqual(
            str(chg.reve_connector_uuid), "22222222-2222-2222-2222-222222222222"
        )

    @patch("apps.stations.tasks.fetch_connector_tariffs_page")
    def test_sync_connector_tariffs_backfill_cursor_resume_and_incremental(
        self, mock_fetch
    ):
        cp = ChargingPoint.objects.create(
            point_id="ev_cat_tariff_1",
            name="Tarragona Hub",
            address="Rambla Nova 1, Tarragona",
            location=Point(1.2445, 41.1189, srid=4326),
            number_of_chargers=2,
            speed_category=ChargingPoint.SpeedCategory.FAST,
            current_type=ChargingPoint.CurrentType.DC,
            status=ChargingPoint.Status.OPEN,
            last_updated=datetime.now(tz=dt_timezone.utc),
        )
        ctype = ChargerType.objects.create(charger_id="IEC_62196_T2_COMBO", name="CCS2")
        chg_conn = Charger.objects.create(
            charger_id="ev_chg_ES*CAT*E1",
            charging_point=cp,
            charger_type=ctype,
            reve_evse_uuid="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            reve_connector_uuid="bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
            power=50.0,
            price=0.0,
            schedule="24/7",
            status=Charger.Status.AVAILABLE,
        )
        chg_evse_fallback = Charger.objects.create(
            charger_id="ev_chg_ES*CAT*E2",
            charging_point=cp,
            charger_type=ctype,
            reve_evse_uuid="cccccccc-cccc-cccc-cccc-cccccccccccc",
            reve_connector_uuid=None,
            power=22.0,
            price=0.0,
            schedule="24/7",
            status=Charger.Status.AVAILABLE,
        )

        # 1. Simulate page_capped boundary saving resume cursor in Redis
        mock_fetch.return_value = [
            {
                "connector_id": f"00000000-0000-0000-0000-{i:012d}",
                "evse_id": f"10000000-0000-0000-0000-{i:012d}",
                "last_tariff_updated": "2026-12-10T10:00:00Z",
                "tariffs": [],
            }
            for i in range(100)
        ]
        capped_res = sync_connector_tariffs(
            page=MAX_TARIFF_PAGES_PER_RUN,
            page_size=100,
            sync_started_at=datetime.now(tz=dt_timezone.utc).isoformat(),
        )
        self.assertEqual(capped_res["status"], "page_capped")
        self.assertEqual(
            cache.get(TARIFF_RESUME_PAGE_KEY), MAX_TARIFF_PAGES_PER_RUN + 1
        )
        self.assertIsNone(cache.get(TARIFF_LOCK_KEY))

        # 2. Next dispatch resumes at MAX_TARIFF_PAGES_PER_RUN + 1, updates both chargers, and completes
        mock_fetch.reset_mock()
        mock_fetch.return_value = [
            {
                "connector_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
                "evse_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
                "last_tariff_updated": "2026-12-10T10:00:00Z",
                "tariffs": [
                    {
                        "currency": "EUR",
                        "elements": [
                            {
                                "price_components": [
                                    {"type": "ENERGY", "price": 0.40, "vat": 21.0}
                                ]
                            }
                        ],
                    }
                ],
            },
            {
                "connector_id": "99999999-9999-9999-9999-999999999999",
                "evse_id": "cccccccc-cccc-cccc-cccc-cccccccccccc",
                "last_tariff_updated": "2026-12-10T10:00:00Z",
                "tariffs": [
                    {
                        "currency": "EUR",
                        "elements": [
                            {
                                "price_components": [
                                    {"type": "ENERGY", "price": 0.25, "vat": 21.0}
                                ]
                            }
                        ],
                    }
                ],
            },
        ]

        done_res = sync_connector_tariffs()
        self.assertEqual(done_res["status"], "completed")
        self.assertEqual(done_res["chargers_updated"], 2)
        mock_fetch.assert_called_once_with(
            page=MAX_TARIFF_PAGES_PER_RUN + 1,
            page_size=100,
            date_from=None,
            priority="static",
        )
        self.assertIsNone(cache.get(TARIFF_RESUME_PAGE_KEY))
        self.assertIsNone(cache.get(TARIFF_LOCK_KEY))

        chg_conn.refresh_from_db()
        chg_evse_fallback.refresh_from_db()
        self.assertEqual(chg_conn.price_per_kwh, Decimal("0.4840"))
        self.assertEqual(chg_evse_fallback.price_per_kwh, Decimal("0.3025"))

        log = IngestionLog.objects.get(feed=IngestionLog.FeedType.CHARGING_TARIFFS)
        self.assertEqual(log.records_processed, 2)

        # 3. Subsequent run uses incremental date_from from watermark
        mock_fetch.reset_mock()
        mock_fetch.return_value = []
        inc_res = sync_connector_tariffs()
        self.assertEqual(inc_res["status"], "completed")
        expected_date_from = (log.last_synced_at - timedelta(minutes=10)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        mock_fetch.assert_called_once_with(
            page=1,
            page_size=100,
            date_from=expected_date_from,
            priority="static",
        )

    @patch("apps.stations.tasks.fetch_connector_tariffs_page", return_value=None)
    def test_sync_connector_tariffs_preserves_cursor_on_budget_abort(self, mock_fetch):
        cache.set(TARIFF_RESUME_PAGE_KEY, 42, timeout=3600)

        res = sync_connector_tariffs()
        self.assertEqual(res["status"], "aborted_budget_or_error")
        self.assertEqual(res["page"], 42)
        self.assertEqual(cache.get(TARIFF_RESUME_PAGE_KEY), 42)
        self.assertIsNone(cache.get(TARIFF_LOCK_KEY))

    def test_charging_point_detail_exposes_tariff_fields(self):
        station = ChargingPoint.objects.create(
            point_id="ev_detail_tariff_1",
            name="Lleida Station",
            address="Av. Blondel 5, Lleida",
            location=Point(0.6200, 41.6176, srid=4326),
            number_of_chargers=1,
            speed_category=ChargingPoint.SpeedCategory.FAST,
            current_type=ChargingPoint.CurrentType.DC,
            status=ChargingPoint.Status.OPEN,
            last_updated=datetime.now(tz=dt_timezone.utc),
        )
        ctype = ChargerType.objects.create(charger_id="CHADEMO", name="CHAdeMO")
        Charger.objects.create(
            charger_id="ev_chg_ES*LLE*E1",
            charging_point=station,
            charger_type=ctype,
            power=50.0,
            price=0.0,
            currency="EUR",
            price_per_kwh=Decimal("0.4683"),
            parking_fee_per_hour=Decimal("3.00"),
            parking_grace_minutes=30,
            is_free=False,
            schedule="24/7",
            status=Charger.Status.AVAILABLE,
        )

        response = self.client.get(
            f"/api/v1/stations/charging-points/{station.point_id}/"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # Find the nested charger list in response.data regardless of key name
        charger_list = next(
            (
                v
                for v in response.data.values()
                if isinstance(v, list)
                and v
                and isinstance(v[0], dict)
                and "charger_id" in v[0]
            ),
            [],
        )
        response = self.client.get(
            f"/api/v1/stations/charging-points/{station.point_id}/"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        chargers = response.data["properties"]["chargers"]
        self.assertEqual(len(chargers), 1)
        self.assertEqual(chargers[0]["currency"], "EUR")
        self.assertEqual(Decimal(str(chargers[0]["price_per_kwh"])), Decimal("0.4683"))
        self.assertEqual(
            Decimal(str(chargers[0]["parking_fee_per_hour"])), Decimal("3.00")
        )
        self.assertEqual(chargers[0]["parking_grace_minutes"], 30)
        self.assertFalse(chargers[0]["is_free"])


# ==========================================================================
# 11. Search Endpoint
# ==========================================================================


class MobilityPointSearchTests(APITestCase):
    def setUp(self):
        now = datetime.now(dt_timezone.utc)
        self.search_url = "/api/v1/stations/search/"

        # Charging point matching "Diagonal" at the start of its NAME (rank 1)
        self.cp_name_prefix = ChargingPoint.objects.create(
            point_id="cp_diag_1",
            name="Diagonal Mar Fast Charger",
            address="Carrer de Llull, 320",
            location=Point(2.2160, 41.4090, srid=4326),
            last_updated=now,
            number_of_chargers=2,
            status=ChargingPoint.Status.OPEN,
            speed_category=ChargingPoint.SpeedCategory.FAST,
            current_type=ChargingPoint.CurrentType.DC,
        )

        # Bike station matching "Diagonal" at the start of its ADDRESS (rank 2)
        self.bs_addr_prefix = BikeStation.objects.create(
            point_id="bs_diag_2",
            name="Estació Glòries",
            address="Diagonal, 208",
            location=Point(2.1920, 41.4035, srid=4326),
            last_updated=now,
            available_electric_bikes=4,
            available_mechanical_bikes=6,
            available_slots=10,
            capacity=20,
            system=BikeStation.SystemType.BICING,
            operational=True,
        )

        # Charging point matching "Diagonal" in the middle of its ADDRESS (rank 3)
        self.cp_substring = ChargingPoint.objects.create(
            point_id="cp_diag_3",
            name="Hub Francesc Macià",
            address="Avinguda Diagonal, 593",
            location=Point(2.1440, 41.3920, srid=4326),
            last_updated=now,
            number_of_chargers=1,
            status=ChargingPoint.Status.OPEN,
            speed_category=ChargingPoint.SpeedCategory.SUPER_FAST,
            current_type=ChargingPoint.CurrentType.DC,
        )

        # Unrelated station
        self.bs_other = BikeStation.objects.create(
            point_id="bs_other",
            name="Estació Sants",
            address="Plaça dels Països Catalans",
            location=Point(2.1400, 41.3790, srid=4326),
            last_updated=now,
            available_electric_bikes=2,
            available_mechanical_bikes=5,
            available_slots=8,
            capacity=15,
            system=BikeStation.SystemType.BICING,
            operational=True,
        )

    def test_search_relevance_ranking_and_payload_fields(self):
        """Prefix matches on name rank 1st, address prefix 2nd, substring matches 3rd."""
        response = self.client.get(self.search_url, {"q": "diagonal"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        ids = [item["point_id"] for item in response.data]
        self.assertEqual(ids, ["cp_diag_1", "bs_diag_2", "cp_diag_3"])

        # Verify serialized fields and coordinates (lat = y, lon = x)
        first = response.data[0]
        self.assertEqual(first["name"], "Diagonal Mar Fast Charger")
        self.assertEqual(first["address"], "Carrer de Llull, 320")
        self.assertEqual(first["kind"], "charging_point")
        self.assertAlmostEqual(first["longitude"], 2.2160)
        self.assertAlmostEqual(first["latitude"], 41.4090)

        second = response.data[1]
        self.assertEqual(second["kind"], "bike_station")

    def test_search_filter_by_kind(self):
        """Passing kind=bike returns only matching BikeStation suggestions."""
        response = self.client.get(
            self.search_url, {"q": "diagonal", "kind": "bike_station"}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([item["point_id"] for item in response.data], ["bs_diag_2"])

    def test_search_short_or_empty_query_returns_empty_list(self):
        """Queries shorter than 2 characters return 200 OK with an empty list."""
        for query in ["", " ", "d"]:
            response = self.client.get(self.search_url, {"q": query})
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual(response.data, [])

    def test_search_limit_applies_and_clamps_above_max(self):
        """Valid limit caps result count; limit > 100 clamps safely to 100 without error."""
        response = self.client.get(self.search_url, {"q": "diagonal", "limit": 2})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 2)

        # Clamping check (> 100 should succeed with 200 OK)
        clamped = self.client.get(self.search_url, {"q": "diagonal", "limit": 250})
        self.assertEqual(clamped.status_code, status.HTTP_200_OK)
        self.assertEqual(len(clamped.data), 3)

    def test_search_invalid_limit_returns_normalized_400(self):
        """Non-integer or < 1 limit returns normalized 400 error from custom_exception_handler."""
        for bad_limit in ["abc", "0", "-5"]:
            response = self.client.get(
                self.search_url, {"q": "diagonal", "limit": bad_limit}
            )
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("detail", response.data)
            self.assertIn("limit", response.data["errors"])
