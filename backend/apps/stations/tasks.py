import logging
import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

import requests
from celery import chord, group, shared_task
from django.conf import settings
from django.contrib.gis.geos import Point, Polygon
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils.dateparse import parse_datetime

from .availability import notify_available_point
from .models import BikeStation, Charger, ChargerType, ChargingPoint, IngestionLog
from .reve import (
    OCPI_STATUS_MAP,
    REVE_BASE_URL,
    STATIC_SYNC_FLAG_KEY,
    ReveBudgetExceeded,
    extract_evse_id,
    fetch_connector_tariffs_page,
    fetch_evse_status,
    is_evse_on_cd,
    parse_ocpi_tariffs,
    try_consume_reve_budget,
)

# Locks
OVERLAP_WINDOW = timedelta(minutes=15)
STATIC_LOCK_KEY = "lock:fetch_static_charging_points"
STATIC_LOCK_TTL = 60 * 30
STAGE_TTL = 60 * 45
STATIC_PAGE_SIZE = 100
PARALLEL_WORKERS = 4
BATCH_PAGES = 10
DYNAMIC_LOCK_KEY = "lock:update_dynamic_charging_points"
DYNAMIC_LOCK_TTL = 60 * 15
STALE_THRESHOLD = timedelta(hours=36)
STAGE_B_BATCH_SIZE = getattr(settings, "REVE_STAGE_B_BATCH_SIZE", 150)
PRIORITY_REFRESH_LOCK_KEY = "lock:refresh_priority_evses"
PRIORITY_REFRESH_LOCK_TTL = 60 * 14
MAX_STAGE_A_PAGES_PER_RUN = 15
TARIFF_LOCK_KEY = "reve:tariff_sync:lock"
TARIFF_LOCK_TTL = 600
TARIFF_RESUME_PAGE_KEY = "reve:tariff_sync:resume_page"
MAX_TARIFF_PAGES_PER_RUN = 100

logger = logging.getLogger(__name__)

# ==========================================
# 1. HELPERS
# ==========================================

# Bounding box for Catalonia (Constraint RT2)[cite: 49]
CATALONIA_BBOX = {
    "min_lon": 0.15,
    "max_lon": 3.35,
    "min_lat": 40.50,
    "max_lat": 42.90,
}

BARCELONA_BBOX = {
    "min_lon": 2.0524,
    "max_lon": 2.2280,
    "min_lat": 41.3200,
    "max_lat": 41.4695,
}


def _barcelona_polygon() -> Polygon:
    return Polygon.from_bbox(
        (
            BARCELONA_BBOX["min_lon"],
            BARCELONA_BBOX["min_lat"],
            BARCELONA_BBOX["max_lon"],
            BARCELONA_BBOX["max_lat"],
        )
    )


def is_in_catalonia(lon: float, lat: float) -> bool:
    return (
        CATALONIA_BBOX["min_lon"] <= lon <= CATALONIA_BBOX["max_lon"]
        and CATALONIA_BBOX["min_lat"] <= lat <= CATALONIA_BBOX["max_lat"]
    )


def is_in_barcelona(lon: float, lat: float) -> bool:
    return (
        BARCELONA_BBOX["min_lon"] <= lon <= BARCELONA_BBOX["max_lon"]
        and BARCELONA_BBOX["min_lat"] <= lat <= BARCELONA_BBOX["max_lat"]
    )


def _as_list(value) -> list:
    """Safely normalizes OCPI fields that may arrive as a single dict or a list of dicts."""
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return [value]
    return []


def _format_schedule(opening_times: dict | None) -> str:
    if not opening_times:
        return "-"
    if opening_times.get("twentyfourseven"):
        return "24/7"
    hours = opening_times.get("regular_hours") or []
    if hours:
        first = hours[0]
        return (
            f"{first.get('period_begin', '00:00')}-{first.get('period_end', '23:59')}"
        )
    return "-"


# Partial Task Helpers


def _extract_total_pages(response: requests.Response, page_size: int) -> int:
    headers = {k.lower(): v for k, v in response.headers.items()}
    if "total-pages" in headers:
        return max(1, int(headers["total-pages"]))
    if "x-total-pages" in headers:
        return max(1, int(headers["x-total-pages"]))
    if "total-count" in headers:
        return max(1, (int(headers["total-count"]) + page_size - 1) / page_size)
    if "x-total-count" in headers:
        return max(1, (int(headers["x-total-count"]) + page_size - 1) / page_size)
    return 1


def _parse_static_page_to_dicts(payload: list[dict]) -> tuple[list[dict], list[dict]]:
    stations: list[dict] = []
    chargers: list[dict] = []

    for raw_item in payload:
        raw_id = raw_item.get("id")
        if not raw_id:
            continue

        coords = raw_item.get("coordinates") or {}
        try:
            lon = float(coords.get("longitude"))
            lat = float(coords.get("latitude"))
        except (TypeError, ValueError):
            logger.warning(f"Skipping ChargingPoint {raw_id}: invalid coords")
            continue

        if not is_in_catalonia(lon, lat):
            logger.debug(f"Skipping CP {raw_id}: outside Catalonia ({lon}, {lat}).")
            continue

        evses = _as_list(raw_item.get("evses", []))
        item_chargers: list[dict] = []
        station_has_available = False

        for evse in evses:
            evse_uid = str(evse.get("evse_id") or evse.get("id") or "").strip()
            reve_evse_uuid = str(evse.get("id") or "").strip() or None
            connectors = _as_list(evse.get("connectors", []))
            if not evse_uid or not connectors:
                logger.warning(
                    f"Skipping EVSE {evse_uid} for ChargingPoint {raw_id}: missing ID or connectors."
                )
                continue

            raw_evse_status = str(evse.get("status") or "UNKNOWN").upper().strip()
            initial_charger_status = OCPI_STATUS_MAP.get(
                raw_evse_status, Charger.Status.UNKNOWN
            )
            evse_has_valid_charger = False

            for idx, conn in enumerate(connectors):
                try:
                    raw_watts = float(conn.get("max_electric_power") or 0)
                except (TypeError, ValueError):
                    raw_watts = 0.0

                if raw_watts <= 0:
                    logger.warning(
                        f"Skipping Connector {idx} for EVSE {evse_uid}: invalid max_electric_power."
                    )
                    continue

                power_kw = round(raw_watts / 1000.0, 2)
                evse_has_valid_charger = True

                standard = str(conn.get("standard") or "UNKNOWN").strip()
                power_type = str(conn.get("power_type") or "AC").upper()
                current = "DC" if power_type.startswith("DC") else "AC"
                reve_connector_uuid = str(conn.get("id") or "").strip() or None

                charger_uid = (
                    evse_uid if len(connectors) == 1 else f"{evse_uid}_{idx + 1}"
                )
                item_chargers.append(
                    {
                        "charger_id": f"ev_chg_{charger_uid}",
                        "point_id": f"ev_{str(raw_id).strip()}",
                        "reve_evse_uuid": reve_evse_uuid,
                        "reve_connector_uuid": reve_connector_uuid,
                        "standard": standard,
                        "power": power_kw,
                        "current": current,
                        "initial_status": initial_charger_status,
                    }
                )

            if evse_has_valid_charger and raw_evse_status == "AVAILABLE":
                station_has_available = True

        if not item_chargers:
            continue

        max_power = max(c["power"] for c in item_chargers)
        if max_power >= 100:
            speed_category = ChargingPoint.SpeedCategory.SUPER_FAST
        elif max_power >= 22:
            speed_category = ChargingPoint.SpeedCategory.FAST
        else:
            speed_category = ChargingPoint.SpeedCategory.SEMI_FAST

        currents = {c["current"] for c in item_chargers}
        if "AC" in currents and "DC" in currents:
            current_type = ChargingPoint.CurrentType.AC_DC
        elif "DC" in currents:
            current_type = ChargingPoint.CurrentType.DC
        else:
            current_type = ChargingPoint.CurrentType.AC

        street = str(raw_item.get("address") or "").strip().rstrip(",")
        city = str(raw_item.get("city") or "").strip()
        if street and city and city.lower() not in street.lower():
            full_address = f"{street}, {city}"
        else:
            full_address = street or city or "Dirección no disponible"

        name = str(raw_item.get("name") or "").strip()
        if not name:
            name = str(raw_item.get("cpo_name") or f"Punto de carga {raw_id}").strip()

        schedule = _format_schedule(raw_item.get("opening_times"))
        point_id = f"ev_{str(raw_id).strip()}"

        for c in item_chargers:
            c["schedule"] = schedule
        chargers.extend(item_chargers)

        if station_has_available:
            initial_station_status = ChargingPoint.Status.OPEN
        elif all(c["initial_status"] == Charger.Status.UNKNOWN for c in item_chargers):
            initial_station_status = ChargingPoint.Status.UNKNOWN
        else:
            initial_station_status = ChargingPoint.Status.CLOSE

        stations.append(
            {
                "point_id": point_id,
                "name": name,
                "address": full_address,
                "lon": lon,
                "lat": lat,
                "number_of_chargers": len(item_chargers),
                "speed_category": speed_category,
                "current_type": current_type,
                "initial_status": initial_station_status,
            }
        )

    return stations, chargers


def _apply_evse_status_updates(
    status_by_evse: dict[str, str], now_ts: datetime
) -> tuple[int, int]:

    if not status_by_evse:
        return 0, 0

    evses_by_status: dict[str, list[str]] = defaultdict(list)
    all_q = Q()
    for evse_id, mapped_status in status_by_evse.items():
        base_id = f"ev_chg_{evse_id}"
        evses_by_status[mapped_status].append(base_id)
        all_q |= Q(charger_id=base_id) | Q(charger_id__startswith=f"{base_id}_")

    affected_station_ids = sorted(
        set(Charger.objects.filter(all_q).values_list("charging_point_id", flat=True))
    )
    if not affected_station_ids:
        return 0, 0

    chargers_updated = 0
    with transaction.atomic():
        already_available_stations = set(
            Charger.objects.filter(
                charging_point_id__in=affected_station_ids,
                status=Charger.Status.AVAILABLE,
            ).values_list("charging_point_id", flat=True)
        )

        for status_val in sorted(evses_by_status.keys()):
            q_filter = Q()
            for base_id in sorted(set(evses_by_status[status_val])):
                q_filter |= Q(charger_id=base_id) | Q(
                    charger_id__startswith=f"{base_id}_"
                )
            chargers_updated += Charger.objects.filter(q_filter).update(
                status=status_val
            )

        station_statuses: dict[str, set[str]] = defaultdict(set)
        for cp_id, chg_status in Charger.objects.filter(
            charging_point_id__in=affected_station_ids
        ).values_list("charging_point_id", "status"):
            station_statuses[cp_id].add(chg_status)

        open_ids: list[str] = []
        close_ids: list[str] = []
        unknown_ids: list[str] = []
        newly_available_ids: list[str] = []

        for cp_id in affected_station_ids:
            statuses = station_statuses.get(cp_id, set())
            if Charger.Status.AVAILABLE in statuses:
                open_ids.append(cp_id)
                if cp_id not in already_available_stations:
                    newly_available_ids.append(cp_id)
            elif statuses and statuses == {Charger.Status.UNKNOWN}:
                unknown_ids.append(cp_id)
            else:
                close_ids.append(cp_id)

        stations_updated = 0
        if open_ids:
            stations_updated += ChargingPoint.objects.filter(
                point_id__in=open_ids
            ).update(status=ChargingPoint.Status.OPEN, last_updated=now_ts)
            for pid in newly_available_ids:
                transaction.on_commit(
                    lambda pid=pid: notify_available_point.delay("charging", pid)
                )
        if close_ids:
            stations_updated += ChargingPoint.objects.filter(
                point_id__in=close_ids
            ).update(status=ChargingPoint.Status.CLOSE, last_updated=now_ts)
        if unknown_ids:
            stations_updated += ChargingPoint.objects.filter(
                point_id__in=unknown_ids
            ).update(status=ChargingPoint.Status.UNKNOWN, last_updated=now_ts)

    return chargers_updated, stations_updated


def _fetch_and_stage_single_page(run_id: str, page: int, date_from: str | None) -> dict:

    if not try_consume_reve_budget(priority="static"):
        logger.warning(
            "REVE static hourly budget reached on static page %s; deferring.", page
        )
        raise ReveBudgetExceeded(f"Hourly static budget exceeded on page {page}")

    url = f"{REVE_BASE_URL}/locations"
    params = {
        "only_dynamic_info": "false",
        "page": page,
        "limit": STATIC_PAGE_SIZE,
    }
    if date_from:
        params["date_from"] = date_from

    headers = {"x-api-key": settings.REVE_API_TOKEN}

    response = requests.get(url, headers=headers, params=params, timeout=30)
    response.raise_for_status()
    payload = response.json() or []

    stations, chargers = _parse_static_page_to_dicts(payload)
    stage_key = f"reve:static:stage:{run_id}:page:{page}"
    cache.set(
        stage_key, {"stations": stations, "chargers": chargers}, timeout=STAGE_TTL
    )

    return {
        "page": page,
        "raw_count": len(payload),
        "header_total_pages": _extract_total_pages(response, STATIC_PAGE_SIZE),
    }


def _flush_station_and_charger_batch(
    sorted_stations: list[dict], sorted_chargers: list[dict]
):
    with transaction.atomic():
        standards = {c["standard"] for c in sorted_chargers}
        existing_types = {
            ct.charger_id: ct
            for ct in ChargerType.objects.filter(charger_id__in=standards)
        }
        missing_types = [
            ChargerType(charger_id=std, name=std)
            for std in standards
            if std not in existing_types
        ]
        if missing_types:
            ChargerType.objects.bulk_create(missing_types, ignore_conflicts=True)
            existing_types = {
                ct.charger_id: ct
                for ct in ChargerType.objects.filter(charger_id__in=standards)
            }

        active_chargers_by_station: dict[str, set[str]] = {}
        for c in sorted_chargers:
            active_chargers_by_station.setdefault(c["point_id"], set()).add(
                c["charger_id"]
            )

        for s in sorted_stations:
            station_defaults = {
                "name": s["name"],
                "address": s["address"],
                "location": Point(s["lon"], s["lat"], srid=4326),
                "number_of_chargers": s["number_of_chargers"],
                "speed_category": s["speed_category"],
                "current_type": s["current_type"],
            }
            station, _ = ChargingPoint.objects.update_or_create(
                point_id=s["point_id"],
                defaults=station_defaults,
                create_defaults={
                    **station_defaults,
                    "status": s["initial_status"],
                    "last_updated": datetime.now(tz=dt_timezone.utc),
                },
            )
            valid_cids = active_chargers_by_station.get(s["point_id"], set())
            station.chargers.exclude(charger_id__in=valid_cids).delete()

        station_pk_map = dict(
            ChargingPoint.objects.filter(
                point_id__in=[s["point_id"] for s in sorted_stations]
            ).values_list("point_id", "pk")
        )

        charger_objs = [
            Charger(
                charger_id=c["charger_id"],
                charging_point_id=station_pk_map[c["point_id"]],
                reve_evse_uuid=c.get("reve_evse_uuid"),
                reve_connector_uuid=c.get("reve_connector_uuid"),
                charger_type=existing_types[c["standard"]],
                power=c["power"],
                price=0.0,
                schedule=c["schedule"],
                status=c["initial_status"],
            )
            for c in sorted_chargers
            if c["point_id"] in station_pk_map
        ]
        if charger_objs:
            Charger.objects.bulk_create(
                charger_objs,
                batch_size=100,
                update_conflicts=True,
                unique_fields=["charger_id"],
                update_fields=[
                    "charging_point",
                    "reve_evse_uuid",
                    "reve_connector_uuid",
                    "charger_type",
                    "power",
                    "price",
                    "schedule",
                ],
            )


def _bulk_upsert_static_bike_stations(
    parsed_stations: list[dict],
    system: str,
    feed_updated_at: datetime,
) -> int:
    if not parsed_stations:
        return 0

    parsed_stations.sort(key=lambda s: s["point_id"])
    point_ids = [s["point_id"] for s in parsed_stations]

    with transaction.atomic():
        existing_map = BikeStation.objects.filter(point_id__in=point_ids).in_bulk(
            field_name="point_id"
        )

        to_create: list[BikeStation] = []
        to_update: list[BikeStation] = []

        for s in parsed_stations:
            pid = s["point_id"]
            existing = existing_map.get(pid)
            if existing is None:
                to_create.append(
                    BikeStation(
                        point_id=pid,
                        name=s["name"],
                        address=s["address"],
                        location=s["location"],
                        capacity=s["capacity"],
                        system=system,
                        available_electric_bikes=0,
                        available_mechanical_bikes=0,
                        available_slots=0,
                        operational=True,
                        last_updated=feed_updated_at,
                    )
                )
            else:
                existing.name = s["name"]
                existing.address = s["address"]
                existing.location = s["location"]
                existing.capacity = s["capacity"]
                existing.system = system
                to_update.append(existing)

        if to_create:
            try:
                BikeStation.objects.bulk_create(to_create, batch_size=500)
            except ValueError:
                for obj in to_create:
                    obj.save(force_insert=True)

        if to_update:
            BikeStation.objects.bulk_update(
                to_update,
                fields=["name", "address", "location", "capacity", "system"],
                batch_size=500,
            )

    return len(parsed_stations)


def _bulk_upsert_dynamic_bike_stations(
    updates_by_point_id: dict[str, dict], feed_updated_at: datetime
) -> int:
    if not updates_by_point_id:
        return 0

    sorted_ids = sorted(updates_by_point_id.keys())
    newly_available_pids: list[str] = []

    with transaction.atomic():
        existing_stations = list(
            BikeStation.objects.filter(point_id__in=sorted_ids).order_by("point_id")
        )

        for station in existing_stations:
            data = updates_by_point_id[station.point_id]
            was_empty = (
                station.available_mechanical_bikes + station.available_electric_bikes
                == 0
            )
            station.available_mechanical_bikes = data["mechanical"]
            station.available_electric_bikes = data["ebike"]
            station.available_slots = data["slots"]
            station.operational = data["operational"]
            station.last_updated = feed_updated_at

            if was_empty and (data["mechanical"] + data["ebike"]) > 0:
                newly_available_pids.append(station.point_id)

        if existing_stations:
            BikeStation.objects.bulk_update(
                existing_stations,
                fields=[
                    "available_mechanical_bikes",
                    "available_electric_bikes",
                    "available_slots",
                    "operational",
                    "last_updated",
                ],
                batch_size=500,
            )

        for pid in newly_available_pids:
            transaction.on_commit(
                lambda pid=pid: notify_available_point.delay("bike", pid)
            )

    return len(existing_stations)


# Task Sync Helpers


@shared_task(
    bind=True,
    autoretry_for=(
        requests.exceptions.Timeout,
        requests.exceptions.ConnectionError,
        ReveBudgetExceeded,
    ),
    retry_backoff=60,
    max_retries=5,
)
def fetch_and_stage_static_slice(
    self, run_id: str, pages: list[int], date_from: str | None
) -> dict:
    max_header_pages = 1
    pages_done = 0

    for page in pages:
        stage_key = f"reve:static:stage:{run_id}:page:{page}"
        if cache.get(stage_key) is not None:
            pages_done += 1
            continue

        cache.touch(STATIC_LOCK_KEY, timeout=STATIC_LOCK_TTL)
        meta = _fetch_and_stage_single_page(run_id, page, date_from)
        max_header_pages = max(max_header_pages, meta["header_total_pages"])
        pages_done += 1

    return {
        "pages_done": pages_done,
        "header_total_pages": max_header_pages,
    }


@shared_task(bind=True)
def finalize_static_charging_points(
    self,
    slice_results: list[dict],
    run_id: str,
    sync_started_at: str,
    date_from: str | None,
    initial_total_pages: int,
) -> dict:
    try:
        max_seen_pages = max(
            [initial_total_pages]
            + [r.get("header_total_pages", 1) for r in slice_results]
        )
        all_pages = list(range(1, initial_total_pages + 1))
        if max_seen_pages > initial_total_pages:
            for extra_page in range(initial_total_pages + 1, max_seen_pages + 1):
                _fetch_and_stage_single_page(run_id, extra_page, date_from)
                all_pages.append(extra_page)

        seen_point_ids: set[str] = set()
        seen_charger_ids: set[str] = set()
        total_stations_upserted = 0
        total_chargers_upserted = 0

        for batch_start in range(0, len(all_pages), BATCH_PAGES):
            cache.touch(STATIC_LOCK_KEY, STATIC_LOCK_TTL)
            batch_page_nums = all_pages[batch_start : batch_start + BATCH_PAGES]
            batch_keys = [
                f"reve:static:stage:{run_id}:page:{p}" for p in batch_page_nums
            ]
            staged_map = cache.get_many(batch_keys)

            batch_stations: dict[str, dict] = {}
            batch_chargers: dict[str, dict] = {}

            for key in batch_keys:
                data = staged_map.get(key)
                if not data:
                    continue
                for s in data["stations"]:
                    pid = s["point_id"]
                    if pid not in seen_point_ids:
                        batch_stations[pid] = s
                for c in data["chargers"]:
                    cid = c["charger_id"]
                    if cid not in seen_charger_ids:
                        batch_chargers[cid] = c

            seen_point_ids.update(batch_stations.keys())
            seen_charger_ids.update(batch_chargers.keys())

            sorted_stations = sorted(
                batch_stations.values(), key=lambda x: x["point_id"]
            )
            sorted_chargers = sorted(
                batch_chargers.values(), key=lambda x: x["charger_id"]
            )

            if sorted_stations:
                _flush_station_and_charger_batch(sorted_stations, sorted_chargers)
                total_stations_upserted += len(sorted_stations)
                total_chargers_upserted += len(sorted_chargers)

            cache.delete_many(batch_keys)

        started_dt = (
            parse_datetime(sync_started_at)
            if sync_started_at
            else datetime.now(tz=dt_timezone.utc)
        )
        IngestionLog.objects.update_or_create(
            feed=IngestionLog.FeedType.CHARGING_STATIC,
            defaults={
                "last_synced_at": started_dt,
                "records_processed": total_stations_upserted,
            },
        )

        return {
            "pages_fetched": len(all_pages),
            "stations_upserted": total_stations_upserted,
            "chargers_upserted": total_chargers_upserted,
        }

    finally:
        cache.delete(STATIC_LOCK_KEY)
        cache.delete(STATIC_SYNC_FLAG_KEY)


# ==========================================
# 1. STATIC TASKS
# ==========================================


@shared_task(bind=True)
def fetch_static_charging_points(self) -> dict:
    # API 1: Fetch and create base ChargingPoint and Charger models
    if not cache.add(STATIC_LOCK_KEY, "locked", timeout=STATIC_LOCK_TTL):
        logger.info("Skipping static EV sync: already running.")
        return {"status": "skipped_already_running"}

    cache.set(STATIC_SYNC_FLAG_KEY, "1", timeout=STATIC_LOCK_TTL)

    try:
        run_id = uuid.uuid4().hex
        now_utc = datetime.now(tz=dt_timezone.utc)
        sync_started_at = now_utc.isoformat()

        static_log = IngestionLog.objects.filter(
            feed=IngestionLog.FeedType.CHARGING_STATIC
        ).first()
        date_from = (
            static_log.last_synced_at.strftime("%Y-%m-%dT%H:%M:%SZ")
            if (static_log and static_log.last_synced_at)
            else None
        )

        page_1_meta = _fetch_and_stage_single_page(run_id, 1, date_from)
        total_pages = page_1_meta["header_total_pages"]

        if total_pages <= 1:
            return finalize_static_charging_points(
                [page_1_meta], run_id, sync_started_at, date_from, 1
            )

        remaining_pages = list(range(2, total_pages + 1))
        chunk_size = (len(remaining_pages) + PARALLEL_WORKERS - 1) // PARALLEL_WORKERS
        page_slices = [
            remaining_pages[i : i + chunk_size]
            for i in range(0, len(remaining_pages), chunk_size)
        ]

        header_tasks = [
            fetch_and_stage_static_slice.s(run_id, page_slice, date_from)
            for page_slice in page_slices
        ]

        callback = finalize_static_charging_points.s(
            run_id=run_id,
            sync_started_at=sync_started_at,
            date_from=date_from,
            initial_total_pages=total_pages,
        )

        chord(header_tasks)(callback)

        return {
            "status": "dispatched",
            "run_id": run_id,
            "total_pages": total_pages,
            "worker_slices": len(page_slices),
        }

    except Exception:
        cache.delete(STATIC_LOCK_KEY)
        cache.delete(STATIC_SYNC_FLAG_KEY)
        raise


@shared_task(
    bind=True,
    # Automatically retry if the API is down or times out
    autoretry_for=(requests.exceptions.RequestException,),
    retry_backoff=True,  # Exponential backoff (retries after 1s, 2s, 4s...)
    max_retries=3,
)
def fetch_static_bicing(self):
    # API 2: Fetch and create base BikeStation models for Bicing
    url = "https://opendata-ajuntament.barcelona.cat/data/dataset/bd2462df-6e1e-4e37-8205-a4b8e7313b84/resource/f60e9291-5aaa-417d-9b91-612a9de800aa/download"

    sync_started_at = datetime.now(tz=dt_timezone.utc)
    # log = IngestionLog.objects.filter(feed=IngestionLog.FeedType.BICING_STATIC).first()
    # since_ts = log.last_synced_at if log else None

    headers = {"Authorization": settings.BICING_API_TOKEN}

    response = requests.get(url, headers=headers, timeout=15)
    response.raise_for_status()
    payload = response.json()

    # Parse top-level Unix timestamp
    feed_ts = payload.get("last_updated")
    feed_updated_at = (
        datetime.fromtimestamp(int(feed_ts), tz=dt_timezone.utc)
        if feed_ts
        else datetime.now(tz=dt_timezone.utc)
    )

    stations = payload.get("data", {}).get("stations", [])
    parsed_stations: list[dict] = []

    for item in stations:
        raw_id = item.get("station_id")
        if raw_id is None:
            continue

        try:
            lon = float(item.get("lon"))
            lat = float(item.get("lat"))
            capacity = int(item.get("capacity", 0))
        except (TypeError, ValueError):
            logger.warning(f"Skipping Bicing station {raw_id}: invalid numeric fields.")
            continue

        if not is_in_catalonia(lon, lat):
            logger.debug(
                f"Skipping Bicing station {raw_id}: outside Catalonia ({lon}, {lat})."
            )
            continue

        parsed_stations.append(
            {
                "point_id": f"bicing_{raw_id}",
                "name": str(item.get("name", f"Bicing {raw_id}")).strip(),
                "address": str(item.get("address", "")).strip(),
                "location": Point(lon, lat, srid=4326),
                "capacity": capacity,
            }
        )

    processed_count = _bulk_upsert_static_bike_stations(
        parsed_stations, BikeStation.SystemType.BICING, feed_updated_at
    )

    if sync_started_at:
        IngestionLog.objects.update_or_create(
            feed=IngestionLog.FeedType.BICING_STATIC,
            defaults={
                "last_synced_at": sync_started_at,
                "records_processed": processed_count,
            },
        )

    return f"Static Bicing sync complete: {processed_count} stations processed."


@shared_task(
    bind=True,
    autoretry_for=(requests.exceptions.RequestException,),
    retry_backoff=True,
    max_retries=3,
)
def fetch_static_ambici(self):
    # API 3: Fetch and create base BikeStation models for AMBici
    url = (
        "https://gbfs.nextbike.net/maps/gbfs/v2/nextbike_bs/es/station_information.json"
    )

    sync_started_at = datetime.now(tz=dt_timezone.utc)
    # log = IngestionLog.objects.filter(feed=IngestionLog.FeedType.AMBICI_STATIC).first()
    # since_ts = log.last_synced_at if log else None

    response = requests.get(url, timeout=15)
    response.raise_for_status()
    payload = response.json()

    # Parse top-level Unix timestamp
    feed_ts = payload.get("last_updated")
    feed_updated_at = (
        datetime.fromtimestamp(int(feed_ts), tz=dt_timezone.utc)
        if feed_ts
        else datetime.now(tz=dt_timezone.utc)
    )

    stations = payload.get("data", {}).get("stations", [])
    parsed_stations: list[dict] = []

    for item in stations:
        raw_id = item.get("station_id")
        if raw_id is None:
            continue

        try:
            lon = float(item.get("lon"))
            lat = float(item.get("lat"))
            capacity = int(item.get("capacity", 0))
        except (TypeError, ValueError):
            logger.warning(f"Skipping Ambici station {raw_id}: invalid numeric fields.")
            continue

        if not is_in_catalonia(lon, lat):
            logger.debug(
                f"Skipping Ambici station {raw_id}: outside Catalonia ({lon}, {lat})."
            )
            continue

        parsed_stations.append(
            {
                "point_id": f"ambici_{raw_id}",
                "name": str(item.get("name", f"Ambici {raw_id}")).strip(),
                "address": str(item.get("address", "")).strip(),
                "location": Point(lon, lat, srid=4326),
                "capacity": capacity,
            }
        )

    processed_count = _bulk_upsert_static_bike_stations(
        parsed_stations, BikeStation.SystemType.AMBICI, feed_updated_at
    )

    if sync_started_at:
        IngestionLog.objects.update_or_create(
            feed=IngestionLog.FeedType.AMBICI_STATIC,
            defaults={
                "last_synced_at": sync_started_at,
                "records_processed": processed_count,
            },
        )

    return f"Static Ambici sync complete: {processed_count} stations processed."


@shared_task(bind=True)
def trigger_all_static_builds(self):
    lock_acquired = cache.add("lock:trigger_all_static_builds", "true", timeout=300)
    if not lock_acquired:
        return "Skipped: static build already queued or running."
    """Wrapper to run all static builds in parallel."""
    task_group = group(
        fetch_static_charging_points.s(),
        fetch_static_bicing.s(),
        fetch_static_ambici.s(),
    )
    task_group.apply_async()


# ==========================================
# 2. DYNAMIC TASKS
# ==========================================


@shared_task(
    bind=True,
    autoretry_for=(requests.exceptions.Timeout, requests.exceptions.ConnectionError),
    retry_backoff=True,
    max_retries=2,
)
def sync_charger_operational_status(
    self,
    page: int = 1,
    page_size: int = 100,
    total_chargers_updated: int = 0,
    total_stations_updated: int = 0,
    reawakened_evse_ids: list[str] | None = None,
    sync_started_at: str | None = None,
    date_from: str | None = None,
) -> dict:
    # API 4: Bulk operational status sweep

    reawakened = list(reawakened_evse_ids or [])

    if page == 1:
        if not cache.add(DYNAMIC_LOCK_KEY, "locked", timeout=DYNAMIC_LOCK_TTL):
            logger.info(
                "Skipping dynamic op-st sync: previous paginated chain is still running."
            )
            return {"status": "skipped_already_running"}

    try:
        if page == 1:
            logger.info(f"Starting dynamic op-st sync with page_size={page_size}.")
            now_utc = datetime.now(tz=dt_timezone.utc)
            sync_started_at = now_utc.isoformat()
            log = IngestionLog.objects.filter(
                feed=IngestionLog.FeedType.CHARGING_DYNAMIC
            ).first()
            if log and log.last_synced_at:
                safe_since = log.last_synced_at - OVERLAP_WINDOW
                date_from = safe_since.strftime("%Y-%m-%dT%H:%M:%SZ")
            else:
                st_log = IngestionLog.objects.filter(
                    feed=IngestionLog.FeedType.CHARGING_STATIC
                ).first()
                fallback_dt = (
                    st_log.last_synced_at
                    if (st_log and st_log.last_synced_at)
                    else (now_utc - timedelta(hours=24))
                )
                date_from = fallback_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        if not try_consume_reve_budget(priority="background"):
            cache.delete(DYNAMIC_LOCK_KEY)
            refresh_priority_chargers.delay(reawakened_evse_ids)
            return {"status": "budget_capped", "page": page}

        params = {
            "page": page,
            "limit": page_size,
        }
        if date_from:
            params["date_from"] = date_from

        headers = {"x-api-key": settings.REVE_API_TOKEN}

        response = requests.get(
            f"{REVE_BASE_URL}/evses/operational_status",
            headers=headers,
            params=params,
            timeout=30,
        )
        if response.status_code == 429:
            cache.delete(DYNAMIC_LOCK_KEY)
            logger.warning(
                f"REVE rate limit (429) hit on dynamic op-st page {page} for date_from={date_from}."
            )
            return {"status": "rate_limited", "page": page}

        response.raise_for_status()
        payload = response.json() or []

        if not payload:
            if sync_started_at:
                IngestionLog.objects.update_or_create(
                    feed=IngestionLog.FeedType.CHARGING_DYNAMIC,
                    defaults={
                        "last_synced_at": sync_started_at,
                        "records_processed": total_chargers_updated,
                    },
                )
            cache.delete(DYNAMIC_LOCK_KEY)
            refresh_priority_chargers.delay(reawakened_evse_ids=reawakened)
            return {
                "pages_fetched": page - 1,
                "chargers_updated": total_chargers_updated,
                "stations_updated": total_stations_updated,
                "reawakened_queued": len(reawakened),
            }

        item_by_evse: dict[str, bool] = {}
        q_lookup = Q()
        for item in payload:
            evse_uid = str(item.get("evse_id") or "").strip()
            if not evse_uid:
                continue
            item_by_evse[evse_uid] = bool(item.get("operational_status"))
            base_id = f"ev_chg_{evse_uid}"
            q_lookup |= Q(charger_id=base_id) | Q(charger_id__startswith=f"{base_id}_")

        local_chargers = list(
            Charger.objects.filter(
                q_lookup,
                charging_point__location__within=_barcelona_polygon(),
            ).values_list("charger_id", "status")
        )

        offline_updates: dict[str, str] = {}
        for cid, current_status in local_chargers:
            evse_uid = extract_evse_id(cid)
            if evse_uid not in item_by_evse:
                continue
            is_op = item_by_evse[evse_uid]
            if not is_op:
                offline_updates[evse_uid] = Charger.Status.OUT_OF_ORDER
            elif current_status in (
                Charger.Status.OUT_OF_ORDER,
                Charger.Status.UNKNOWN,
            ):
                if evse_uid not in reawakened:
                    reawakened.append(evse_uid)

        now_ts = datetime.now(tz=dt_timezone.utc)
        page_chg_upd, page_st_upd = _apply_evse_status_updates(offline_updates, now_ts)
        new_chg_total = total_chargers_updated + page_chg_upd
        new_st_total = total_stations_updated + page_st_upd

        if len(payload) == page_size:
            if page >= MAX_STAGE_A_PAGES_PER_RUN:
                logger.info(
                    "Stage A reached max_pages=%s; handing off to Stage B.",
                    MAX_STAGE_A_PAGES_PER_RUN,
                )
                cache.delete(DYNAMIC_LOCK_KEY)
                refresh_priority_chargers.delay(reawakened_evse_ids=reawakened)
                return {
                    "status": "page_capped_handoff",
                    "pages_fetched": page,
                    "chargers_updated": new_chg_total,
                    "stations_updated": new_st_total,
                    "reawakened_queued": len(reawakened),
                }

            cache.touch(DYNAMIC_LOCK_KEY, timeout=DYNAMIC_LOCK_TTL)
            sync_charger_operational_status.delay(
                page=page + 1,
                page_size=page_size,
                total_chargers_updated=new_chg_total,
                total_stations_updated=new_st_total,
                reawakened_evse_ids=reawakened,
                sync_started_at=sync_started_at,
                date_from=date_from,
            )
            return {
                "page": page,
                "chargers_updated": page_chg_upd,
                "stations_updated": page_st_upd,
                "total_chargers_updated": new_chg_total,
            }

        if sync_started_at:
            IngestionLog.objects.update_or_create(
                feed=IngestionLog.FeedType.CHARGING_DYNAMIC,
                defaults={
                    "last_synced_at": sync_started_at,
                    "records_processed": new_chg_total,
                },
            )

        cache.delete(DYNAMIC_LOCK_KEY)
        refresh_priority_chargers.delay(reawakened_evse_ids=reawakened)
        return {
            "page": page,
            "chargers_updated": page_chg_upd,
            "stations_updated": page_st_upd,
            "total_chargers_updated": new_chg_total,
            "reawakened_queued": len(reawakened),
        }

    except Exception:
        if self.request.retries >= self.max_retries:
            cache.delete(DYNAMIC_LOCK_KEY)
        raise


@shared_task(bind=True)
def refresh_priority_chargers(
    self,
    reawakened_evse_ids: list[str] | None = None,
    batch_size: int = STAGE_B_BATCH_SIZE,
) -> dict:

    if not cache.add(
        PRIORITY_REFRESH_LOCK_KEY, "locked", timeout=PRIORITY_REFRESH_LOCK_TTL
    ):
        return {"status": "skipped_already_running"}

    try:
        from .models import AvailabilityAlert

        static_active = cache.get(STATIC_SYNC_FLAG_KEY) is not None
        candidates: list[tuple[str, str]] = []
        send_evses: set[str] = set()

        alert_point_ids = list(
            AvailabilityAlert.objects.filter(
                kind=AvailabilityAlert.Kind.CHARGING,
                active=True,
            ).values_list("point_id", flat=True)
        )
        if alert_point_ids:
            for cid in Charger.objects.filter(
                charging_point_id__in=alert_point_ids
            ).values_list("charger_id", flat=True):
                evse_id = extract_evse_id(cid)
                if evse_id not in send_evses and not is_evse_on_cd(evse_id):
                    send_evses.add(evse_id)
                    candidates.append((evse_id, "realtime"))

        if not static_active:
            for evse_id in reawakened_evse_ids or []:
                if len(candidates) >= batch_size:
                    break
                if evse_id not in send_evses and not is_evse_on_cd(evse_id):
                    send_evses.add(evse_id)
                    candidates.append((evse_id, "background"))

        if len(candidates) < batch_size:
            bcn_chargers = (
                Charger.objects.filter(
                    charging_point__location__within=_barcelona_polygon(),
                )
                .exclude(status=Charger.Status.OUT_OF_ORDER)
                .order_by("charging_point__last_updated", "charger_id")
                .values_list("charger_id", flat=True)[: batch_size * 2]
            )
            for cid in bcn_chargers:
                if len(candidates) >= batch_size:
                    break
                cid = extract_evse_id(cid)
                evse_id = extract_evse_id(cid)
                if evse_id not in send_evses and not is_evse_on_cd(evse_id):
                    send_evses.add(evse_id)
                    candidates.append((evse_id, "background"))

        status_by_evse: dict[str, str] = {}

        for evse_id, priority in candidates:
            mapped = fetch_evse_status(evse_id, priority=priority)
            if mapped is not None:
                status_by_evse[evse_id] = mapped

        now_ts = datetime.now(tz=dt_timezone.utc)
        chargers_updated, stations_updated = _apply_evse_status_updates(
            status_by_evse, now_ts
        )

        return {
            "chargers_queried": len(status_by_evse),
            "chargers_updated": chargers_updated,
            "stations_updated": stations_updated,
            "static_sync_paused_background": static_active,
        }
    finally:
        cache.delete(PRIORITY_REFRESH_LOCK_KEY)


@shared_task(bind=True, max_retries=2, default_retry_delay=60)
def sync_connector_tariffs(
    self,
    page: int | None = None,
    page_size: int = 100,
    total_chargers_updated: int = 0,
    sync_started_at: str | None = None,
    date_from: str | None = None,
) -> dict:
    is_initial_dispatch = page is None

    if is_initial_dispatch:
        if not cache.add(TARIFF_LOCK_KEY, "1", timeout=TARIFF_LOCK_TTL):
            return {"status": "skipped_locked"}

        log = IngestionLog.objects.filter(
            feed=IngestionLog.FeedType.CHARGING_TARIFFS
        ).first()

        if log and log.last_synced_at:
            # Incremental mode: always start at page 1 with date_from
            page = 1
            date_from = (log.last_synced_at - timedelta(minutes=10)).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
            sync_started_at = datetime.now(tz=dt_timezone.utc).isoformat()
        else:
            # Initial backfill mode: resume from last saved page (defaults to 1)
            page = int(cache.get(TARIFF_RESUME_PAGE_KEY) or 1)
            date_from = None
            sync_started_at = datetime.now(tz=dt_timezone.utc).isoformat()

        pages_in_this_run = 1
    else:
        # Passed internally via self-chaining; track how many pages this run has fetched
        pages_in_this_run = getattr(self.request, "pages_in_this_run", 1)

    try:
        payload = fetch_connector_tariffs_page(
            page=page,
            page_size=page_size,
            date_from=date_from,
            priority="static",
        )
        if payload is None:
            # Save current page on budget/rate-limit abort so next run resumes here
            if not date_from:
                cache.set(TARIFF_RESUME_PAGE_KEY, page, timeout=60 * 60 * 24)
            cache.delete(TARIFF_LOCK_KEY)
            return {
                "status": "aborted_budget_or_error",
                "page": page,
                "chargers_updated": total_chargers_updated,
            }

        by_connector: dict[str, dict] = {}
        by_evse: dict[str, dict] = {}
        for item in payload:
            parsed = parse_ocpi_tariffs(item.get("tariffs") or [])
            if not parsed:
                continue
            parsed["tariff_updated_at"] = item.get("last_tariff_updated")
            if item.get("connector_id"):
                by_connector[str(item["connector_id"])] = parsed
            if item.get("evse_id"):
                by_evse[str(item["evse_id"])] = parsed

        page_updated = 0
        if by_connector or by_evse:
            matching_chargers = list(
                Charger.objects.filter(
                    Q(reve_connector_uuid__in=list(by_connector.keys()))
                    | Q(reve_evse_uuid__in=list(by_evse.keys()))
                )
            )
            to_update: list[Charger] = []
            for chg in matching_chargers:
                tariff = by_connector.get(str(chg.reve_connector_uuid)) or by_evse.get(
                    str(chg.reve_evse_uuid)
                )
                if not tariff:
                    continue
                chg.currency = tariff["currency"]
                chg.price_per_kwh = tariff["price_per_kwh"]
                chg.price_per_minute = tariff["price_per_minute"]
                chg.connection_fee = tariff["connection_fee"]
                chg.parking_fee_per_hour = tariff["parking_fee_per_hour"]
                chg.parking_grace_minutes = tariff["parking_grace_minutes"]
                chg.is_free = tariff["is_free"]
                chg.tariff_raw = tariff["tariff_raw"]
                if tariff["tariff_updated_at"]:
                    try:
                        chg.tariff_updated_at = datetime.fromisoformat(
                            tariff["tariff_updated_at"].replace("Z", "+00:00")
                        )
                    except ValueError:
                        pass
                to_update.append(chg)

            if to_update:
                Charger.objects.bulk_update(
                    to_update,
                    [
                        "currency",
                        "price_per_kwh",
                        "price_per_minute",
                        "connection_fee",
                        "parking_fee_per_hour",
                        "parking_grace_minutes",
                        "is_free",
                        "tariff_raw",
                        "tariff_updated_at",
                    ],
                    batch_size=500,
                )
                page_updated = len(to_update)

        new_total = total_chargers_updated + page_updated

        if len(payload) == page_size:
            next_page = page + 1
            if (page % MAX_TARIFF_PAGES_PER_RUN) == 0:
                if not date_from:
                    cache.set(TARIFF_RESUME_PAGE_KEY, next_page, timeout=60 * 60 * 24)
                cache.delete(TARIFF_LOCK_KEY)
                return {
                    "status": "page_capped",
                    "next_resume_page": next_page,
                    "chargers_updated": new_total,
                }

            cache.touch(TARIFF_LOCK_KEY, timeout=TARIFF_LOCK_TTL)
            sync_connector_tariffs.delay(
                page=next_page,
                page_size=page_size,
                total_chargers_updated=new_total,
                sync_started_at=sync_started_at,
                date_from=date_from,
            )
            return {
                "page": page,
                "chargers_updated": page_updated,
                "total_updated": new_total,
            }

        # Clean completion: clear resume cursor and advance watermark
        cache.delete(TARIFF_RESUME_PAGE_KEY)
        if sync_started_at:
            IngestionLog.objects.update_or_create(
                feed=IngestionLog.FeedType.CHARGING_TARIFFS,
                defaults={
                    "last_synced_at": datetime.fromisoformat(sync_started_at),
                    "records_processed": new_total,
                },
            )
        cache.delete(TARIFF_LOCK_KEY)
        return {
            "status": "completed",
            "pages_fetched": page,
            "chargers_updated": new_total,
        }
    except Exception:
        cache.delete(TARIFF_LOCK_KEY)
        raise


@shared_task(
    bind=True,
    # Automatically retry if the API is down or times out
    autoretry_for=(requests.exceptions.RequestException,),
    retry_backoff=True,  # Exponential backoff (retries after 1s, 2s, 4s...)
    max_retries=3,
)
def update_dynamic_bicing(self):
    # API 5: Fetch available bikes/slots and update existing Bicing stations
    url = "https://opendata-ajuntament.barcelona.cat/data/dataset/6aa3416d-ce1a-494d-861b-7bd07f069600/resource/1b215493-9e63-4a12-8980-2d7e0fa19f85/download"

    headers = {"Authorization": settings.BICING_API_TOKEN}

    response = requests.get(url, headers=headers, timeout=15)
    response.raise_for_status()
    payload = response.json()

    # Parse top-level Unix timestamp
    feed_ts = payload.get("last_updated")
    feed_updated_at = (
        datetime.fromtimestamp(int(feed_ts), tz=dt_timezone.utc)
        if feed_ts
        else datetime.now(tz=dt_timezone.utc)
    )

    stations = payload.get("data", {}).get("stations", [])
    updates_by_point_id: dict[str, dict] = {}

    for item in stations:
        raw_id = item.get("station_id")
        if raw_id is None:
            continue

        bike_types = item.get("num_bikes_available_types", {})
        try:
            mechanical = int(bike_types.get("mechanical", 0))
            ebike = int(bike_types.get("ebike", 0))
            slots = int(item.get("num_docks_available", 0))
        except (TypeError, ValueError):
            logger.warning(
                f"Skipping Bicing dynamic update for {raw_id}: invalid counts."
            )
            continue

        updates_by_point_id[f"bicing_{raw_id}"] = {
            "mechanical": mechanical,
            "ebike": ebike,
            "slots": slots,
            "operational": item.get("status") == "IN_SERVICE",
        }

    updated_count = _bulk_upsert_dynamic_bike_stations(
        updates_by_point_id, feed_updated_at
    )

    return f"Dynamic Bicing sync complete: {updated_count} stations updated."


@shared_task(
    bind=True,
    # Automatically retry if the API is down or times out
    autoretry_for=(requests.exceptions.RequestException,),
    retry_backoff=True,  # Exponential backoff (retries after 1s, 2s, 4s...)
    max_retries=3,
)
def update_dynamic_ambici(self):
    # API 6: Fetch available bikes/slots and update existing AMBici stations
    url = "https://gbfs.nextbike.net/maps/gbfs/v2/nextbike_bs/es/station_status.json"

    response = requests.get(url, timeout=15)
    response.raise_for_status()
    payload = response.json()

    # Parse top-level Unix timestamp
    feed_ts = payload.get("last_updated")
    feed_updated_at = (
        datetime.fromtimestamp(int(feed_ts), tz=dt_timezone.utc)
        if feed_ts
        else datetime.now(tz=dt_timezone.utc)
    )

    stations = payload.get("data", {}).get("stations", [])
    updates_by_point_id: dict[str, dict] = {}

    for item in stations:
        raw_id = item.get("station_id")
        if raw_id is None:
            continue

        try:
            # AMBici's fleet is 100% electric bikes
            ebike = int(item.get("num_bikes_available", 0))
            mechanical = 0
            slots = int(item.get("num_docks_available", 0))
        except (TypeError, ValueError):
            logger.warning(
                f"Skipping Ambici dynamic update for {raw_id}: invalid counts."
            )
            continue

        is_operational = bool(item.get("is_installed", 1)) and bool(
            item.get("is_renting", 1)
        )

        updates_by_point_id[f"ambici_{raw_id}"] = {
            "mechanical": mechanical,
            "ebike": ebike,
            "slots": slots,
            "operational": is_operational,
        }

    updated_count = _bulk_upsert_dynamic_bike_stations(
        updates_by_point_id, feed_updated_at
    )

    return f"Dynamic Ambici sync complete: {updated_count} stations updated."


@shared_task(bind=True)
def mark_stale_charging_points_unknown(self) -> dict:
    cutoff = datetime.now(tz=dt_timezone.utc) - STALE_THRESHOLD

    with transaction.atomic():
        stale_station_qs = ChargingPoint.objects.filter(
            last_updated__lt=cutoff
        ).exclude(status=ChargingPoint.Status.UNKNOWN)

        stale_pks = list(stale_station_qs.values_list("pk", flat=True))
        if not stale_pks:
            return {"stale_stations": 0, "stale_chargers": 0}

        chargers_marked = (
            Charger.objects.filter(charging_point_id__in=stale_pks)
            .exclude(status=Charger.Status.UNKNOWN)
            .update(status=Charger.Status.UNKNOWN)
        )
        stations_marked = ChargingPoint.objects.filter(pk__in=stale_pks).update(
            status=ChargingPoint.Status.UNKNOWN
        )

        return {
            "stale_stations": stations_marked,
            "stale_chargers": chargers_marked,
        }
