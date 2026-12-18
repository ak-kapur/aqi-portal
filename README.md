# AQI Portal: Delhi-NCR Air Quality Intelligence

Current air quality across Delhi-NCR, a 24-72 hour forecast, and the GRAP stage with
recommended actions.

> Work in progress. Done: phase 1 (project skeleton, Docker stack, CI), phase 2
> (geo models: regions, Delhi's 250 MCD wards + NDMC + cantonment, stations) and
> phase 3 (hourly CPCB/DPCC readings via OpenAQ, quality checks and station trust
> scores, CPCB AQI per station and for the city).

## How the data flows

Every hour (Celery Beat, at :20):

1. **Fetch** the last 6 hours of hourly readings for every active reference monitor
   from OpenAQ (late data is picked up on the next runs).
2. **Check** each reading: out of range, zero, stuck (6+ identical hours), spike
   (3x the surrounding hours), PM2.5 above PM10, low coverage. Flagged readings are
   kept but not used.
3. **Score** each station's trust (0-100) from completeness, validity and agreement
   with stations within 10 km.
4. **Compute AQI** with the CPCB formula from clean readings only; city AQI is the
   average of trusted stations, as in the CPCB bulletin.

Also every hour (at :05): **weather** for each station from Open-Meteo (yesterday +
next 3 days: temperature, humidity, wind, rain, pressure, boundary layer height).

And at :50: the **CAMS forecast** (5 days of PM2.5, PM10, NO2, O3, SO2, CO), stored
once per 12-hourly run and never overwritten, so it can later be scored against what
was measured. It is turned into AQI with the same CPCB formula and serves as the
benchmark our own forecast must beat.

## Stack

Django + Django REST Framework, Celery + Celery Beat, Redis, PostgreSQL + PostGIS,
Docker Compose, pytest, ruff, GitHub Actions.

## Run locally

Requires Docker Desktop.

```bash
cp .env.example .env
docker compose up --build
```

- Health check: http://localhost:8080/health/
- Tests: `docker compose run --rm web pytest`
- Lint: `docker compose run --rm web ruff check .`
- Load Delhi ward boundaries (safe to re-run):
  `docker compose run --rm web python manage.py import_areas data/boundaries/delhi_wards_2022.geojson`
- Admin: `docker compose run --rm web python manage.py createsuperuser`, then
  http://localhost:8080/admin/
- Ground data (needs `OPENAQ_API_KEY` in `.env`, free at explore.openaq.org):
  `sync_stations`, `fetch_readings --days 3`, `check_quality`, `compute_aqi --hours 72`
  (each as `docker compose run --rm web python manage.py <command>`)
- Weather and CAMS forecast (no key needed): `fetch_weather`, `fetch_cams`
- History for training (slow, safe to re-run): `backfill_weather` (~20 min),
  `backfill_readings` (~4 h, throttled to share the OpenAQ limit with the hourly job)

## History available

- Ground readings start on **18 Feb 2025**: OpenAQ (API and S3 archive) has no
  CPCB/DPCC data for Delhi stations between 2019 and that date.
- Weather comes from Open-Meteo's historical-forecast archive: the forecast as it was
  issued at the time, not hindsight reanalysis, so training sees only weather that a
  live model could have known. Boundary layer height is in it from 1 Sep 2024.

## Data and attribution

- Station readings: CPCB, DPCC and state boards, via the OpenAQ API.
- Ward boundaries (2022 MCD delimitation): GSDL, via bharatlas, CC-BY-4.0.
  Details in [data/boundaries/README.md](data/boundaries/README.md).
- Weather data by [Open-Meteo.com](https://open-meteo.com/), CC-BY-4.0.
- Air quality forecast: generated using Copernicus Atmosphere Monitoring Service
  information (2026), via Open-Meteo. Neither the European Commission nor ECMWF is
  responsible for any use of this information.
