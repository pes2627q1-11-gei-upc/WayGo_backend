import logging
import time
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal, ROUND_HALF_UP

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


def _with_vat(price: float | int, vat: float | int | None) -> Decimal:
    base = Decimal(str(price))
    if vat:
        base = base * (Decimal("1") + Decimal(str(vat)) / Decimal("100"))
    return base.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def parse_ocpi_tariffs(tariffs: list[dict], now: datetime | None = None) -> dict | None:
    if not tariffs:
        return None

    now = now or datetime.now(tz=dt_timezone.utc)
    active_tariff = None

    for t in tariffs:
        start_s = t.get("start_date_time")
        end_s = t.get("end_date_time")
        try:
            start_dt = (
                datetime.fromisoformat(start_s.replace("Z", "+00:00"))
                if start_s
                else None
            )
            end_dt = (
                datetime.fromisoformat(end_s.replace("Z", "+00:00")) if end_s else None
            )
        except ValueError:
            start_dt = end_dt = None

        if start_dt and now < start_dt:
            continue
        if end_dt and now > end_dt:
            continue
        active_tariff = t
        break

    if active_tariff is None:
        active_tariff = tariffs[0]

    energy_price: Decimal | None = None
    time_per_min: Decimal | None = None
    flat_fee: Decimal | None = None
    parking_per_hour: Decimal | None = None
    parking_grace_mins: int | None = None

    for el in active_tariff.get("elements") or []:
        restrictions = el.get("restrictions") or {}
        if restrictions.get("reservation"):
            continue

        for comp in el.get("price_components") or []:
            ctype = comp.get("type")
            raw_price = comp.get("price")
            if raw_price is None:
                continue
            vat = comp.get("vat")
            step_size = comp.get("step_size") or 1
            gross = _with_vat(raw_price, vat)

            if ctype == "ENERGY":
                if energy_price is None or gross < energy_price:
                    energy_price = gross

            elif ctype == "TIME":
                per_min = (gross * Decimal("60") / Decimal(str(step_size))).quantize(
                    Decimal("0.0001"), rounding=ROUND_HALF_UP
                )
                if time_per_min is None or per_min < time_per_min:
                    time_per_min = per_min

            elif ctype == "FLAT":
                if gross > 0 and (flat_fee is None or gross < flat_fee):
                    flat_fee = gross

            elif ctype == "PARKING_TIME":
                if gross == 0 and restrictions.get("max_duration"):
                    parking_grace_mins = int(restrictions["max_duration"]) // 60
                elif gross > 0:
                    parking_per_hour = gross.quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                    if parking_grace_mins is None and restrictions.get("min_duration"):
                        parking_grace_mins = int(restrictions["min_duration"]) // 60

    is_free = (
        (energy_price is not None and energy_price == 0)
        and (time_per_min is None or time_per_min == 0)
        and (flat_fee is None or flat_fee == 0)
    )

    return {
        "currency": active_tariff.get("currency") or "EUR",
        "price_per_kwh": energy_price,
        "price_per_minute": time_per_min,
        "connection_fee": flat_fee.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if flat_fee
        else None,
        "parking_fee_per_hour": parking_per_hour,
        "parking_grace_minutes": parking_grace_mins,
        "is_free": is_free,
        "tariff_raw": active_tariff,
    }


def fetch_connector_tariffs_page(
    page: int = 1,
    page_size: int = 100,
    date_from: str | None = None,
    priority: str = "static",
) -> list[dict] | None:
    token = getattr(settings, "REVE_API_TOKEN", "")
    if not token:
        logger.warning("REVE_API_TOKEN is not configured; skipping tariff fetch.")
        return None

    if not try_consume_reve_budget(priority=priority):
        return None

    params: dict[str, int | str] = {"page": page, "limit": min(page_size, 100)}
    if date_from:
        params["date_from"] = date_from

    try:
        response = requests.get(
            f"{REVE_BASE_URL}/connectors/tariffs",
            headers={"x-api-key": token},
            params=params,
            timeout=20,
        )
        if response.status_code == 429:
            logger.warning(
                "REVE 429 rate limit hit on /connectors/tariffs (page %s).", page
            )
            return None
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, list) else data.get("data", [])
    except Exception as exc:
        logger.warning("REVE tariff request failed (page %s): %s", page, exc)
        return None
