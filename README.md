# AQI Portal: Delhi-NCR Air Quality Intelligence

Current air quality across Delhi-NCR, a 24-72 hour forecast, and the GRAP stage with
recommended actions.

> Work in progress. Phase 1 of 8: project skeleton, Docker stack and CI.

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
