from django.core import cache
import requests
import logging
from celery import shared_task, group
from django.contrib.gis.geos import Point

from django.conf import settings
from .models import ChargingPoint, BikeStation, Charger, ChargerType, IngestionLog
from datetime import datetime, timezone as dt_timezone
from django.db import transaction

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

def is_in_catalonia(lon: float, lat: float) -> bool:
    return (
        CATALONIA_BBOX["min_lon"] <= lon <= CATALONIA_BBOX["max_lon"]
        and CATALONIA_BBOX["min_lat"] <= lat <= CATALONIA_BBOX["max_lat"]
    )

@shared_task(
    bind=True, 
    # Automatically retry if the API is down or times out
    autoretry_for=(requests.exceptions.RequestException,), 
    retry_backoff=True, # Exponential backoff (retries after 1s, 2s, 4s...)
    max_retries=3
)
def fetch_static_charging_points(self):
    # API 1: Fetch and create base ChargingPoint and Charger models
    pass

@shared_task(
    bind=True, 
    # Automatically retry if the API is down or times out
    autoretry_for=(requests.exceptions.RequestException,), 
    retry_backoff=True, # Exponential backoff (retries after 1s, 2s, 4s...)
    max_retries=3
)
def fetch_static_bicing(self):
    # API 2: Fetch and create base BikeStation models for Bicing
    url = "https://opendata-ajuntament.barcelona.cat/data/dataset/bd2462df-6e1e-4e37-8205-a4b8e7313b84/resource/f60e9291-5aaa-417d-9b91-612a9de800aa/download"
    
    sync_started_at = dt_timezone.now()
    log = IngestionLog.objects.filter(feed=IngestionLog.FeedType.BICING_STATIC).first()
    since_ts = log.last_synced_at if log else None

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
                logger.warning(f"Skipping Bicing station {raw_id}: invalid numeric fields.")
                continue

            # Enforce RT2: coordinates must be in Catalonia[cite: 49]
            if not is_in_catalonia(lon, lat):
                logger.warning(f"Skipping Bicing station {raw_id}: outside Catalonia ({lon}, {lat}).")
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
                defaults.update({
                    "available_electric_bikes": 0,
                    "available_mechanical_bikes": 0,
                    "available_slots": 0,
                    "operational": True,
                    "last_updated": feed_updated_at,
                })

            BikeStation.objects.update_or_create(
                point_id=point_id,
                defaults=defaults,
            )

            processed_count += 1

    return f"Static Bicing sync complete: {processed_count} stations processed."

@shared_task
def fetch_static_ambici(self):
    # API 3: Fetch and create base BikeStation models for AMBici
    pass

@shared_task
def trigger_all_static_builds(self):
    lock_acquired = cache.add("lock:trigger_all_static_builds", "true", timeout=300)
    if not lock_acquired:
        return "Skipped: static build already queued or running."
    """Wrapper to run all static builds in parallel."""
    task_group = group(
        fetch_static_charging_points.s(),
        fetch_static_bicing.s(),
        fetch_static_ambici.s()
    )
    task_group.apply_async()


# ==========================================
# 2. DYNAMIC TASKS (Run frequently)
# ==========================================

@shared_task
def update_dynamic_charging_points(self):
    # API 4: Fetch real-time status (OPEN/CLOSE) and update existing ChargingPoints
    pass

@shared_task(
    bind=True, 
    # Automatically retry if the API is down or times out
    autoretry_for=(requests.exceptions.RequestException,), 
    retry_backoff=True, # Exponential backoff (retries after 1s, 2s, 4s...)
    max_retries=3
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
                logger.warning(f"Skipping Bicing dynamic update for {raw_id}: invalid counts.")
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

@shared_task
def update_dynamic_ambici(self):
    # API 6: Fetch available bikes/slots and update existing AMBici stations
    pass