"""Fetch hourly weather for every active station and upsert WeatherHour rows."""

import logging
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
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
# Backfill: 50 stations x 92 days weighs ~330 "calls" (limits: 600/min, 5000/h,
# 10000/day). One request a minute keeps well inside all three.
CHUNK_DAYS = 92
PAUSE = 60.0
# Boundary layer height exists in the archive from this day on
ARCHIVE_START = date(2024, 9, 1)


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


def _fetch_batch(client, batch, result, **params):
    """One request for a batch of stations; upsert. A failure is logged and counted."""
    try:
        responses = client.points(
            "/forecast",
            [(s.location.y, s.location.x) for s in batch],
            hourly=",".join(VARIABLES),
            timezone="UTC",
            wind_speed_unit="ms",
            **params,
        )
    except OpenMeteoError as exc:
        result.failed_batches += 1
        logger.warning("weather batch of %d stations failed: %s", len(batch), exc)
        return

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


def fetch_weather(client, stations, past_days=1, forecast_days=3) -> WeatherResult:
    """Fetch past + forecast hours for the stations, in batches; upsert."""
    result = WeatherResult()
    for batch in batched(stations, BATCH):
        result.stations += len(batch)
        _fetch_batch(client, batch, result, past_days=past_days, forecast_days=forecast_days)
    return result


def backfill_weather(
    client, stations, start: date, end: date, chunk_days=CHUNK_DAYS, pause=PAUSE, sleep=time.sleep
) -> WeatherResult:
    """Fill [start, end] from the historical-forecast archive, in date chunks.

    The archive holds the short-range forecast as it was issued, i.e. weather
    the model could have known at the time (not hindsight reanalysis).
    Open-Meteo weighs a request by locations x days, so requests are paused.
    """
    result = WeatherResult(stations=len(stations))
    first = True
    chunk_start = start
    while chunk_start <= end:
        chunk_end = min(chunk_start + timedelta(days=chunk_days - 1), end)
        for batch in batched(stations, BATCH):
            if not first:
                sleep(pause)
            first = False
            _fetch_batch(
                client,
                batch,
                result,
                start_date=chunk_start.isoformat(),
                end_date=chunk_end.isoformat(),
            )
        logger.info("weather backfilled to %s: %s", chunk_end, result)
        chunk_start = chunk_end + timedelta(days=1)
    return result


def active_stations():
    return list(Station.objects.filter(is_active=True).order_by("id"))


def fetch_weather_all(client, **kwargs) -> WeatherResult:
    return fetch_weather(client, active_stations(), **kwargs)
