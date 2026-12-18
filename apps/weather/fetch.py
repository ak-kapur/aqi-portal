"""Fetch hourly weather for every active station and upsert WeatherHour rows."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import batched

from django.utils import timezone

from apps.geo.models import Station

from .models import WeatherHour
from .openmeteo import OpenMeteoError

logger = logging.getLogger(__name__)

# Open-Meteo variable -> WeatherHour field
VARIABLES = {
    "temperature_2m": "temperature",
    "relative_humidity_2m": "humidity",
    "wind_speed_10m": "wind_speed",
    "wind_direction_10m": "wind_direction",
    "precipitation": "precipitation",
    "surface_pressure": "pressure",
    "boundary_layer_height": "boundary_layer_height",
}
FIELDS = list(VARIABLES.values())
BATCH = 50  # stations per request: keeps the URL short


@dataclass
class WeatherResult:
    stations: int = 0
    rows: int = 0
    failed_batches: int = 0


def _rows(station, hourly, fetched_at):
    """Open-Meteo `hourly` block (parallel arrays) -> unsaved WeatherHour rows."""
    rows = []
    for i, stamp in enumerate(hourly["time"]):
        values = {field: hourly[var][i] for var, field in VARIABLES.items()}
        if all(v is None for v in values.values()):
            continue  # hour outside the model's range
        rows.append(
            WeatherHour(
                station=station,
                time=datetime.fromisoformat(stamp).replace(tzinfo=UTC),
                fetched_at=fetched_at,
                **values,
            )
        )
    return rows


def fetch_weather(client, stations, past_days=1, forecast_days=3) -> WeatherResult:
    """Fetch past + forecast hours for the stations, in batches; upsert.

    A failing batch is logged and skipped so the rest still update.
    """
    result = WeatherResult()
    for batch in batched(stations, BATCH):
        result.stations += len(batch)
        coords = [(s.location.y, s.location.x) for s in batch]
        try:
            responses = client.points(
                "/forecast",
                coords,
                hourly=",".join(VARIABLES),
                past_days=past_days,
                forecast_days=forecast_days,
                timezone="UTC",
                wind_speed_unit="ms",
            )
        except OpenMeteoError as exc:
            result.failed_batches += 1
            logger.warning("weather batch of %d stations failed: %s", len(batch), exc)
            continue

        fetched_at = timezone.now()
        objs = []
        for station, data in zip(batch, responses, strict=True):
            objs.extend(_rows(station, data["hourly"], fetched_at))
        # INSERT ... ON CONFLICT (station, time) DO UPDATE: forecasts get refreshed
        WeatherHour.objects.bulk_create(
            objs,
            update_conflicts=True,
            unique_fields=["station", "time"],
            update_fields=[*FIELDS, "fetched_at"],
        )
        result.rows += len(objs)
    return result


def fetch_weather_all(client, **kwargs) -> WeatherResult:
    stations = Station.objects.filter(is_active=True).order_by("id")
    return fetch_weather(client, list(stations), **kwargs)
