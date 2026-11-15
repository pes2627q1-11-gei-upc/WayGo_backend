import requests
import logging
from celery import shared_task, group
from django.contrib.gis.geos import Point

from django.conf import settings
from .models import ChargingPoint, BikeStation, Charger, ChargerType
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
    """Wrapper to run all static builds in parallel."""
    # group() executes these tasks concurrently in the background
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

@shared_task
def update_dynamic_bicing(self):
    # API 5: Fetch available bikes/slots and update existing Bicing stations
    url = "https://opendata-ajuntament.barcelona.cat/data/dataset/6aa3416d-ce1a-494d-861b-7bd07f069600/resource/1b215493-9e63-4a12-8980-2d7e0fa19f85/download"

    headers = {"Authorization": settings.BICING_API_TOKEN}
    
    try:
        response = requests.get(url, timeout=15)
        response.raise_for_status() # Raises an error for 4xx/5xx HTTP codes
        data = response.json()
        
        # Open a database transaction
        with transaction.atomic():
            for item in data.get('results', []):
                # ==========================================
                # ADAPTATION ZONE: Parse JSON and map to Django 
                # ==========================================
                
                point_id = str(item['id'])
                lon = float(item['coordinates']['longitude'])
                lat = float(item['coordinates']['latitude'])
                
                # 1. Create the spatial point
                location = Point(lon, lat, srid=4326)
                
                # 2. Update or create the model
                BikeStation.objects.update_or_create(
                    point_id=point_id,
                    defaults={
                        'name': item.get('station_name', 'Unknown'),
                        'location': location,
                        # ... other fields
                    }
                )
                
        logger.info(f"Successfully processed {len(data.get('results', []))} records.")
        
    except Exception as e:
        logger.error(f"Task failed: {str(e)}")
        raise # Reraise so Celery logs the failure and triggers the retry
    pass

@shared_task
def update_dynamic_ambici(self):
    # API 6: Fetch available bikes/slots and update existing AMBici stations
    pass