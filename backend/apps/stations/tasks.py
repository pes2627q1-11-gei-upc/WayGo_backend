import logging
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

import requests
from celery import group, shared_task
from django.conf import settings
from django.contrib.gis.geos import Point
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q

from .models import BikeStation, Charger, ChargerType, ChargingPoint, IngestionLog

DYNAMIC_LOCK_KEY = "lock:update_dynamic_charging_points"
DYNAMIC_LOCK_TTL = 60 * 15

logger = logging.getLogger(__name__)

# ==========================================
# 1. STATIC TASKS (Run weekly & on startup)
# ==========================================

# Bounding box for Catalonia (Constraint RT2)[cite: 49]
CATALONIA_BBOX = {
    "min_lon": 0.15,
    "max_lon": 3.35,
    "min_lat": 40.50,
    "max_lat": 42.90,
}

OCPI_STATUS_MAP = {
    "AVAILABLE": "AVAILABLE",
    "CHARGING": "OCCUPIED",
    "RESERVED": "RESERVED",
    "OUTOFORDER": "OUT_OF_ORDER",
    "INOPERATIVE": "OUT_OF_ORDER",
    "PLANNED": "OUT_OF_ORDER",
    "REMOVED": "OUT_OF_ORDER",
    "UNKNOWN": "UNKNOWN",
}


def is_in_catalonia(lon: float, lat: float) -> bool:
    return (
        CATALONIA_BBOX["min_lon"] <= lon <= CATALONIA_BBOX["max_lon"]
        and CATALONIA_BBOX["min_lat"] <= lat <= CATALONIA_BBOX["max_lat"]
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


def parse_ocpi_charging_point(raw_item: dict) -> bool:
    raw_id = raw_item.get("id")
    if not raw_id:
        return False
    coords = raw_item.get("coordinates") or {}
    try:
        lon = float(coords.get("longitude"))
        lat = float(coords.get("latitude"))
    except (TypeError, ValueError):
        logger.warning(f"Skipping ChargingPoint {raw_id}: invalid coordinates.")
        return False

    if not is_in_catalonia(lon, lat):
        logger.debug(
            f"Skipping CP {raw_id}: outside Catalonia ({lon}, {lat})."
        )
        return False

    evses = _as_list(raw_item.get("evses", []))
    parsed_chargers = []
    station_has_available = False
    for evse in evses:
        evse_uid = str(evse.get("evse_id") or evse.get("id") or "").strip()
        connectors = _as_list(evse.get("connectors", []))
        if not evse_uid or not connectors:
            logger.warning(
                f"Skipping EVSE {evse_uid} for ChargingPoint {raw_id}: missing ID or connectors."
            )
            continue

        raw_status = str(evse.get("status") or "UNKNOWN").upper().strip()
        initial_status = OCPI_STATUS_MAP.get(raw_status, Charger.Status.UNKNOWN)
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
            power_kw = raw_watts / 1000.0
            evse_has_valid_charger = True

            standard = str(conn.get("standard") or "UNKNOWN").strip()
            power_type = str(conn.get("power_type") or "AC").upper()
            current = "DC" if power_type.startswith("DC") else "AC"

            charger_uid = evse_uid if len(connectors) == 1 else f"{evse_uid}_{idx + 1}"
            parsed_chargers.append(
                {
                    "charger_id": f"ev_chg_{charger_uid}",
                    "standard": standard,
                    "power": round(power_kw, 2),
                    "current": current,
                    "initial_status": initial_status,
                }
            )

            if evse_has_valid_charger and raw_status == "AVAILABLE":
                station_has_available = True

    if not parsed_chargers:
        logger.warning(f"Skipping ChargingPoint {raw_id}: no valid chargers found.")
        return False

    max_power = max(c["power"] for c in parsed_chargers)
    if max_power >= 100:
        speed_category = ChargingPoint.SpeedCategory.SUPER_FAST
    elif max_power >= 22:
        speed_category = ChargingPoint.SpeedCategory.FAST
    else:
        speed_category = ChargingPoint.SpeedCategory.SEMI_FAST

    currents = {c["current"] for c in parsed_chargers}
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

    defaults = {
        "name": name,
        "address": full_address,
        "location": Point(lon, lat, srid=4326),
        "number_of_chargers": len(parsed_chargers),
        "speed_category": speed_category,
        "current_type": current_type,
    }

    initial_status = (
        ChargingPoint.Status.OPEN
        if station_has_available
        else ChargingPoint.Status.CLOSE
    )

    station, _ = ChargingPoint.objects.update_or_create(
        point_id=point_id,
        defaults=defaults,
        create_defaults={
            **defaults,
            "status": initial_status,
            "last_updated": datetime.now(tz=dt_timezone.utc),
            },
    )

    active_charger_ids = [c["charger_id"] for c in parsed_chargers]
    station.chargers.exclude(charger_id__in=active_charger_ids).delete()

    for c_data in parsed_chargers:
        c_type, _ = ChargerType.objects.get_or_create(
            charger_id=c_data["standard"],
            defaults={"name": c_data["standard"]},
        )
        charger_defaults = {
            "charging_point": station,
            "charger_type": c_type,
            "power": c_data["power"],
            "price": 0.0,
            "schedule": schedule,
        }
        Charger.objects.update_or_create(
            charger_id=c_data["charger_id"],
            defaults=charger_defaults,
            create_defaults={**charger_defaults, "status": c_data["initial_status"]},
        )

    return True


@shared_task(
    bind=True,
    # Automatically retry if the API is down or times out
    autoretry_for=(requests.exceptions.RequestException,),
    retry_backoff=True,  # Exponential backoff (retries after 1s, 2s, 4s...)
    max_retries=3,
    rate_limit="5/s",
)
def fetch_static_charging_points(
    self,
    page: int = 1,
    page_size: int = 100,
    total_processed: int = 0,
    date_from: str | None = None,
    sync_started_at: str | None = None,
):
    # API 1: Fetch and create base ChargingPoint and Charger models
    url_base = "https://www.mapareve.es/api/external/v1/locations?"

    if page == 1:
        logger.info(f"Starting static EV sync with page_size={page_size}.")
        sync_started_at = datetime.now(tz=dt_timezone.utc).isoformat()
        log = IngestionLog.objects.filter(
            feed=IngestionLog.FeedType.CHARGING_STATIC
        ).first()
        if log and log.last_synced_at:
            date_from = log.last_synced_at.strftime("%Y-%m-%dT%H:%M:%SZ")

    params = {
        "only_dynamic_info": "false",
        "page": page,
        "limit": page_size,
    }
    if date_from:
        params["date_from"] = date_from

    headers = {"x-api-key": settings.REVE_API_TOKEN}

    response = requests.get(url_base, headers=headers, params=params, timeout=30)
    response.raise_for_status()
    payload = response.json()

    page_processed = 0

    if not payload:
        if sync_started_at:
            IngestionLog.objects.update_or_create(
                feed=IngestionLog.FeedType.CHARGING_STATIC,
                defaults={
                    "last_synced_at": sync_started_at,
                    "records_processed": total_processed,
                },
            )
        logger.info(
            f"Static EV sync complete at page {page}. Total saved: {total_processed}."
        )
        return {"pages_fetched": page - 1, "total_processed": total_processed}

    with transaction.atomic():
        for item in payload:
            if parse_ocpi_charging_point(item):
                page_processed += 1

    new_total = total_processed + page_processed

    if len(payload) == page_size:
        fetch_static_charging_points.delay(
            page=page + 1,
            page_size=page_size,
            total_processed=new_total,
            sync_started_at=sync_started_at,
            date_from=date_from,
        )
    else:
        logger.info(
            f"Static EV sync complete at partial page {page}. Total saved: {new_total}."
        )
        if sync_started_at:
            IngestionLog.objects.update_or_create(
                feed=IngestionLog.FeedType.CHARGING_STATIC,
                defaults={
                    "last_synced_at": sync_started_at,
                    "records_processed": new_total,
                },
            )
        logger.info(
            f"Static EV sync complete at partial page {page}. Total saved: {new_total}."
        )

    return {
        "page": page,
        "page_processed": page_processed,
        "total_processed": new_total,
    }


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
    processed_count = 0

    with transaction.atomic():
        for item in stations:
            raw_id = item.get("station_id")
            if raw_id is None:
                continue

            try:
                lon = float(item.get("lon"))
                lat = float(item.get("lat"))
                capacity = int(item.get("capacity", 0))
            except (TypeError, ValueError):
                logger.warning(
                    f"Skipping Bicing station {raw_id}: invalid numeric fields."
                )
                continue

            # Enforce RT2: coordinates must be in Catalonia[cite: 49]
            if not is_in_catalonia(lon, lat):
                logger.debug(
                    f"Skipping Bicing station {raw_id}: outside Catalonia ({lon}, {lat})."
                )
                continue

            point_id = f"bicing_{raw_id}"
            location = Point(lon, lat, srid=4326)
            name = str(item.get("name", f"Bicing {raw_id}")).strip()
            address = str(item.get("address", "")).strip()

            defaults = {
                "name": name,
                "address": address,
                "location": location,
                "capacity": capacity,
                "system": BikeStation.SystemType.BICING,
            }

            # Add initial dynamic values BEFORE inserting a brand-new station
            if not BikeStation.objects.filter(point_id=point_id).exists():
                defaults.update(
                    {
                        "available_electric_bikes": 0,
                        "available_mechanical_bikes": 0,
                        "available_slots": 0,
                        "operational": True,
                        "last_updated": feed_updated_at,
                    }
                )

            BikeStation.objects.update_or_create(
                point_id=point_id,
                defaults=defaults,
            )

            processed_count += 1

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
    url = "https://gbfs.nextbike.net/maps/gbfs/v2/nextbike_bs/es/station_information.json"
    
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
    processed_count = 0

    with transaction.atomic():
        for item in stations:
            raw_id = item.get("station_id")
            if raw_id is None:
                continue

            try:
                lon = float(item.get("lon"))
                lat = float(item.get("lat"))
                capacity = int(item.get("capacity", 0))
            except (TypeError, ValueError):
                logger.warning(
                    f"Skipping Ambici station {raw_id}: invalid numeric fields."
                )
                continue

            # Enforce RT2: coordinates must be in Catalonia[cite: 49]
            if not is_in_catalonia(lon, lat):
                logger.debug(
                    f"Skipping Ambici station {raw_id}: outside Catalonia ({lon}, {lat})."
                )
                continue

            point_id = f"ambici_{raw_id}"
            location = Point(lon, lat, srid=4326)
            name = str(item.get("name", f"Ambici {raw_id}")).strip()
            address = str(item.get("address", "")).strip()

            defaults = {
                "name": name,
                "address": address,
                "location": location,
                "capacity": capacity,
                "system": BikeStation.SystemType.AMBICI,
            }

            # Add initial dynamic values BEFORE inserting a brand-new station
            if not BikeStation.objects.filter(point_id=point_id).exists():
                defaults.update(
                    {
                        "available_electric_bikes": 0,
                        "available_mechanical_bikes": 0,
                        "available_slots": 0,
                        "operational": True,
                        "last_updated": feed_updated_at,
                    }
                )

            BikeStation.objects.update_or_create(
                point_id=point_id,
                defaults=defaults,
            )

            processed_count += 1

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
# 2. DYNAMIC TASKS (Run frequently)
# ==========================================


@shared_task(
    bind=True,
    # Automatically retry if the API is down or times out
    autoretry_for=(requests.exceptions.RequestException,),
    retry_backoff=True,  # Exponential backoff (retries after 1s, 2s, 4s...)
    max_retries=2,
)
def update_dynamic_charging_points(
    self,
    page: int = 1,
    page_size: int = 100,
    total_updated: int = 0,
    sync_started_at: str | None = None,
    date_from: str | None = None,
):
    # API 4: Fetch real-time status (OPEN/CLOSE) and update existing ChargingPoints
    if page == 1:
        if not cache.add(DYNAMIC_LOCK_KEY, "locked", timeout=DYNAMIC_LOCK_TTL):
            logger.info(
                "Skipping dynamic EV sync: previous paginated chain is still running."
            )
            return {"status": "skipped_already_running"}
    try:
        url_base = "https://www.mapareve.es/api/external/v1/locations?"

        if page == 1:
            logger.info(f"Starting dynamic EV sync with page_size={page_size}.")
            sync_started_at = datetime.now(tz=dt_timezone.utc).isoformat()
            log = IngestionLog.objects.filter(
                feed=IngestionLog.FeedType.CHARGING_DYNAMIC
            ).first()
            if log and log.last_synced_at:
                date_from = log.last_synced_at.strftime("%Y-%m-%dT%H:%M:%SZ")
            else:
                st_log = IngestionLog.objects.filter(
                    feed=IngestionLog.FeedType.CHARGING_STATIC
                ).first()
                date_from = (
                    st_log.last_synced_at.strftime("%Y-%m-%dT%H:%M:%SZ")
                    if (st_log and st_log.last_synced_at)
                    else (sync_started_at - timedelta(hours=24)).strftime(
                        "%Y-%m-%dT%H:%M:%SZ"
                    )
                )

        params = {
            "only_dynamic_info": "true",
            "page": page,
            "limit": page_size,
        }
        if date_from:
            params["date_from"] = date_from

        headers = {"x-api-key": settings.REVE_API_TOKEN}

        response = requests.get(url_base, headers=headers, params=params, timeout=30)
        if response.status_code == 429:
            cache.delete(DYNAMIC_LOCK_KEY)
            logger.warning(
                f"REVE rate limit (429) hit on dynamic page {page} for date_from={date_from}."
            )
            return {"status": "rate_limited", "page": page}

        response.raise_for_status()
        payload = response.json()

        if not payload:
            if sync_started_at:
                IngestionLog.objects.update_or_create(
                    feed=IngestionLog.FeedType.CHARGING_DYNAMIC,
                    defaults={
                        "last_synced_at": sync_started_at,
                        "records_processed": total_updated,
                    },
                )
            logger.info(
                f"Dynamic EV sync complete at page {page}. Total saved: {total_updated}."
            )
            cache.delete(DYNAMIC_LOCK_KEY)
            return {"pages_fetched": page - 1, "total_updated": total_updated}

        page_processed = 0
        now_ts = datetime.now(tz=dt_timezone.utc)

        with transaction.atomic():
            for item in payload:
                raw_id = item.get("id")
                if not raw_id:
                    continue

                point_id = f"ev_{str(raw_id).strip()}"
                evses = _as_list(item.get("evses", []))
                if not evses:
                    logger.warning(f"Skipping ChargingPoint {raw_id}: no EVSEs found.")
                    continue

                station_has_available = False
                station_matched = False

                for evse in evses:
                    evse_uid = str(evse.get("evse_id") or evse.get("id") or "").strip()
                    if not evse_uid:
                        logger.warning(
                            f"Skipping EVSE for ChargingPoint {raw_id}: missing ID."
                        )
                        continue

                    raw_status = str(evse.get("status") or "UNKNOWN").upper().strip()
                    mapped_status = OCPI_STATUS_MAP.get(raw_status, "UNKNOWN")
                    if mapped_status == "AVAILABLE":
                        station_has_available = True

                    base_charger_id = f"ev_chg_{evse_uid}"
                    rows = Charger.objects.filter(
                        Q(charger_id=base_charger_id)
                        | Q(charger_id__startswith=f"{base_charger_id}_")
                    ).update(status=mapped_status)

                    if rows > 0:
                        station_matched = True
                        page_processed += rows

                    if station_matched:
                        new_status = (
                            ChargingPoint.Status.OPEN
                            if station_has_available
                            else ChargingPoint.Status.CLOSE
                        )
                        ChargingPoint.objects.filter(point_id=point_id).update(
                            status=new_status, last_updated=now_ts
                        )

        new_total = total_updated + page_processed

        if len(payload) == page_size:
            cache.touch(DYNAMIC_LOCK_KEY, timeout=DYNAMIC_LOCK_TTL)
            update_dynamic_charging_points.delay(
                page=page + 1,
                page_size=page_size,
                total_updated=new_total,
                sync_started_at=sync_started_at,
                date_from=date_from,
            )
        else:
            logger.info(
                f"Dynamic EV sync complete at partial page {page}. Total saved: {new_total}."
            )
            if sync_started_at:
                IngestionLog.objects.update_or_create(
                    feed=IngestionLog.FeedType.CHARGING_DYNAMIC,
                    defaults={
                        "last_synced_at": sync_started_at,
                        "records_processed": new_total,
                    },
                )
            cache.delete(DYNAMIC_LOCK_KEY)
            logger.info(
                f"Dynamic EV sync complete at partial page {page}. Total saved: {new_total}."
            )

        return {
            "page": page,
            "page_processed": page_processed,
            "total_updated": new_total,
        }

    except Exception:
        if self.request.retries >= self.max_retries:
            cache.delete(DYNAMIC_LOCK_KEY)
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
    updated_count = 0

    with transaction.atomic():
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

            # GBFS status is "IN_SERVICE", "PLANNED", "MAINTENANCE", or "END_OF_LIFE"
            is_operational = item.get("status") == "IN_SERVICE"
            point_id = f"bicing_{raw_id}"

            rows = BikeStation.objects.filter(point_id=point_id).update(
                available_mechanical_bikes=mechanical,
                available_electric_bikes=ebike,
                available_slots=slots,
                operational=is_operational,
                last_updated=feed_updated_at,
            )
            updated_count += rows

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
    updated_count = 0

    with transaction.atomic():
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

            # GBFS status is "IN_SERVICE", "PLANNED", "MAINTENANCE", or "END_OF_LIFE"
            is_operational = bool(item.get("is_installed", 1)) and bool(
                item.get("is_renting", 1)
            )
            point_id = f"ambici_{raw_id}"

            rows = BikeStation.objects.filter(point_id=point_id).update(
                available_mechanical_bikes=mechanical,
                available_electric_bikes=ebike,
                available_slots=slots,
                operational=is_operational,
                last_updated=feed_updated_at,
            )
            updated_count += rows

    return f"Dynamic Ambici sync complete: {updated_count} stations updated."
