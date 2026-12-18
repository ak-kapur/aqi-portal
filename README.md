# AQI Portal: Delhi-NCR Air Quality Intelligence

Current air quality across Delhi-NCR, a 24-72 hour forecast, and the GRAP stage with
recommended actions.

> Work in progress. Done: phase 1 (project skeleton, Docker stack, CI) and phase 2
> (geo models: regions, Delhi's 250 MCD wards + NDMC + cantonment, stations).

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

## Data and attribution

- Ward boundaries (2022 MCD delimitation): GSDL, via bharatlas, CC-BY-4.0.
  Details in [data/boundaries/README.md](data/boundaries/README.md).
