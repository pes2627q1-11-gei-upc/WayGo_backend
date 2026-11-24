# Data Ingestion & Configuration Guide (REVE EV, Bicing & AMBici)

This guide documents the architecture, setup, verification, and maintenance of the mobility data ingestion pipeline for Catalonia (**Mapa REVE** for EV charging points, **Bicing**, and **AMBici**).

## 1. Ingestion Architecture & Strategy

The pipeline relies on **Celery**, **Redis** (used as the message broker, `chord` result backend, and distributed cache for page staging and concurrency locks), and **PostgreSQL/PostGIS**:

### A. Static Tasks (`trigger_all_static_builds` — Daily / Manual)

* **Mapa REVE (`fetch_static_charging_points`):**

  1. **Discovery:** Fetches page 1 to read `total-pages` and filters coordinates within Catalonia's bounding box.

  2. **Parallel Staging (`fetch_and_stage_static_slice`):** Splits the remaining pages across **4 contiguous worker slices** ordered by hex UID (`ev_<hex_uid>`) and stages the parsed station/charger dictionaries in Redis.

  3. **B-Tree Batched Flush (`finalize_static_charging_points`):** Uses a Celery `chord` callback to flush 10-page batches in ascending B-tree index order, seeding `status` and `last_updated` **only on newly inserted rows** (`create_defaults`) so live availability is never overwritten, and pruning obsolete connectors.

* **Bicing (`fetch_static_bicing`) & AMBici (`fetch_static_ambici`):**

  * Use `_bulk_upsert_static_bike_stations` (`1 SELECT` + `bulk_create` / `bulk_update`), reducing ~1,500 individual queries down to **2 bulk queries** per run while preserving live bike and dock counts.

### B. Dynamic Tasks & Reconciliation (Periodic)

* **Mapa REVE (`update_dynamic_charging_points` — Every 5 min):**

  * Polls incremental status changes (`only_dynamic_info=true`) using `IngestionLog.last_synced_at` minus a **15-minute overlap window** (`OVERLAP_WINDOW`) to catch late-arriving upstream events.

  * Groups chargers by target status (`AVAILABLE`, `OCCUPIED`, `OUT_OF_ORDER`, `UNKNOWN`) for batch `.update()` queries and updates `status` (`OPEN`/`CLOSE`) and `last_updated` on `ChargingPoint`.

* **Bicing (`update_dynamic_bicing`) & AMBici (`update_dynamic_ambici` — Every 2–5 min):**

  * Update mechanical bikes, electric bikes, available docks, and operational flags in **2 queries** (`SELECT` + `bulk_update` sorted by `point_id`).

* **Stale Station Reconciliation (`mark_stale_charging_points_unknown` — Hourly):**

  * Marks both `ChargingPoint` and its associated `Charger` records as `UNKNOWN` if no dynamic update has been received within **36 hours** (`STALE_THRESHOLD`).

## 2. Update Code & Environment Variables

1. Pull the latest changes from your branch (`git pull`).

2. Ensure the required keys are configured in your local `.env` file (see `.env.example`):

   * `REVE_API_TOKEN`

   * `BICING_API_TOKEN`

   * `CELERY_BROKER_URL=redis://redis:6379/0`

   * `CELERY_RESULT_BACKEND=redis://redis:6379/0`

## 3. Start Containers & Apply Migrations

From the `backend/` directory, rebuild and start the services:

```bash
cd backend
docker compose up -d --build --remove-orphans
```

Apply database migrations:

```bash
docker compose exec backend python manage.py migrate
```

## 4. Trigger Initial Static Data Load

Run the management command to dispatch the parallel static sync for **REVE EV**, **Bicing**, and **AMBici**:

```bash
docker compose exec backend python manage.py sync_static_data
```

## 5. Verify Ingestion & Check Database Counts

1. **Monitor Celery worker logs:** Confirm that all 4 REVE slices complete and trigger `finalize_static_charging_points`, alongside the bulk upserts for Bicing and AMBici:

   ```bash
   docker compose logs -f celery_worker
   ```

2. **Verify PostgreSQL row counts, `IngestionLog` timestamps, and clean Redis locks:**

   ```bash
   docker compose exec backend python manage.py shell -c "from django.core.cache import cache; from django.db.models import Count; from apps.stations.models import ChargingPoint, Charger, BikeStation, IngestionLog; print('EV ChargingPoints:', ChargingPoint.objects.count(), '| Chargers:', Charger.objects.count()); print('BikeStations by system:', list(BikeStation.objects.values('system').annotate(total=Count('point_id')).order_by('system'))); print('IngestionLogs:', list(IngestionLog.objects.values('feed', 'records_processed', 'last_synced_at'))); print('Active Locks:', cache.get('lock:fetch_static_charging_points'), cache.get('lock:update_dynamic_charging_points'))"
   ```

## 6. Run the Ingestion Test Suite

Run all unit and integration tests (parallel `chord` staging, live status preservation, Bicing/AMBici bulk upserts, overlap window, `429` rate-limit handling, and `UNKNOWN` stale reconciliation):

```bash
docker compose exec backend python manage.py test apps.stations.tests --noinput -v 2
```

## 7. Troubleshooting & Utilities

### Inspecting Errors or Interrupted Worker Restarts

* Check recent logs from `celery_worker` or `backend`:

  ```bash
  docker compose logs --tail 100 celery_worker backend
  ```

* If `celery_worker` was restarted mid-sync and you need to re-trigger a task immediately without waiting for the Redis lock TTL to expire:

  ```bash
  docker compose exec backend python manage.py shell -c "from django.core.cache import cache; cache.delete_many(['lock:fetch_static_charging_points', 'lock:update_dynamic_charging_points', 'lock:trigger_all_static_builds']); print('Locks cleared')"
  ```

### Resetting Station Data

Use the `clear_stations` management command if you need to wipe all ingested stations from the database:

```bash
docker compose exec backend python manage.py clear_stations
```