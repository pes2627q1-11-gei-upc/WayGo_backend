import logging
import time
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

import requests
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q

from .availability import notify_available_point
from .models import Charger, ChargingPoint

logger = logging.getLogger(__name__)

REVE_BASE_URL = "https://www.mapareve.es/api/external/v1"
EVSE_COOLDOWN = 900
STATIC_SYNC_FLAG_KEY = "reve:static_sync_active"

BUDGET_TH = {
    "background": 650,
    "realtime": 900,
    "static": 950,
}

OCPI_STATUS_MAP = {
    "AVAILABLE": Charger.Status.AVAILABLE,
    "CHARGING": Charger.Status.OCCUPIED,
    "BLOCKED": Charger.Status.OCCUPIED,
    "RESERVED": Charger.Status.OCCUPIED,
    "INOPERATIVE": Charger.Status.OUT_OF_ORDER,
    "OUTOFORDER": Charger.Status.OUT_OF_ORDER,
    "PLANNED": Charger.Status.OUT_OF_ORDER,
    "REMOVED": Charger.Status.OUT_OF_ORDER,
    "UNKNOWN": Charger.Status.UNKNOWN,
}


class ReveBudgetExceeded(Exception):
    """Raised when a REVE API call cannot proceed due to hourly quota limits."""


def try_consume_reve_budget(priority: str = "background") -> bool:
    limit = BUDGET_TH[priority]
    hour_bucket = int(time.time() // 3600)
    key = f"reve:budget:{hour_bucket}"

    cache.add(key, 0, timeout=3700)
    new_count = cache.incr(key)
    if new_count > limit:
        try:
            cache.decr(key)
        except ValueError:
            pass
        return False
    return True


def is_evse_on_cd(evse_id: str) -> bool:
    return cache.get(f"reve:evse_cd:{evse_id}") is not None


def claim_evse_cd(evse_id: str) -> bool:
    return cache.add(f"reve:evse_cd:{evse_id}", 1, timeout=EVSE_COOLDOWN)


def extract_evse_id(charger_id: str) -> str:
    raw = charger_id.removeprefix("ev_chg_")
    if "*" in raw:
        parts = raw.rsplit("_", 1)
        if len(parts) == 2 and parts[1].isdigit():
            return parts[0]
    return raw


def fetch_evse_status(evse_id: str, priority: str = "background") -> str | None:
    if not claim_evse_cd(evse_id):
        return None

    if not try_consume_reve_budget(priority=priority):
        cache.delete(f"reve:evse_cd:{evse_id}")
        logger.info(
            "REVE hourly budget reached for priority %s, skipping EVSE %s",
            priority,
            evse_id,
        )
        return None

    url = f"{REVE_BASE_URL}/evses/{evse_id}/status"
    headers = {"x-api-key": settings.REVE_API_TOKEN}

    try:
        response = requests.get(url, headers=headers, timeout=15)
        if response.status_code == 429:
            logger.warning("REVE 429 rate limit hit on /evses/%s/status.", evse_id)
            return None
        if response.status_code == 404:
            cache.set(f"reve:evse_cd:{evse_id}", 1, timeout=86400)
            logger.info("REVE 404 for /evses/%s/status; suppressed for 24h.", evse_id)
            return None
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as e:
        logger.warning("REVE request failed for /evses/%s/status: %s", evse_id, e)
        return None

    if isinstance(data, str):
        raw_status = data
    elif isinstance(data, dict):
        raw_status = data.get("status") or data.get("evse_status") or "UNKNOWN"
    else:
        raw_status = "UNKNOWN"

    return OCPI_STATUS_MAP.get(str(raw_status).upper().strip(), Charger.Status.UNKNOWN)


def refresh_charging_point_on_demand(
    station: ChargingPoint, stale_after: timedelta = timedelta(minutes=15)
) -> ChargingPoint:
    now_utc = datetime.now(tz=dt_timezone.utc)
    if station.last_updated and (now_utc - station.last_updated) < stale_after:
        return station

    chargers = list(station.chargers.all())
    if not chargers:
        return station

    evse_ids = sorted({extract_evse_id(c.charger_id) for c in chargers})
    status_by_evse: dict[str, str] = {}
    for evse_id in evse_ids:
        mapped = fetch_evse_status(evse_id, priority="realtime")
        if mapped is not None:
            status_by_evse[evse_id] = mapped

    if not status_by_evse:
        return station

    with transaction.atomic():
        had_available = any(c.status == Charger.Status.AVAILABLE for c in chargers)
        for evse_id, mapped_status in status_by_evse.items():
            base_id = f"ev_chg_{evse_id}"
            Charger.objects.filter(
                Q(charger_id=base_id) | Q(charger_id__startswith=f"{base_id}_")
            ).update(status=mapped_status)

        updated_statuses = list(
            Charger.objects.filter(charging_point=station).values_list(
                "status", flat=True
            )
        )

        has_available = Charger.Status.AVAILABLE in updated_statuses
        if has_available:
            new_status = ChargingPoint.Status.OPEN
        elif all(s == Charger.Status.UNKNOWN for s in updated_statuses):
            new_status = ChargingPoint.Status.UNKNOWN
        else:
            new_status = ChargingPoint.Status.CLOSE

        station.status = new_status
        station.last_updated = now_utc
        station.save(update_fields=["status", "last_updated"])

        if not had_available and has_available:
            transaction.on_commit(
                lambda pid=station.point_id: notify_available_point.delay(
                    "charging", pid
                )
            )

    return station
