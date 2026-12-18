"""Fetch the latest CAMS global forecast for every active station; keep each run."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import batched

from django.utils import timezone

from apps.geo.models import Station
from apps.weather.openmeteo import OpenMeteoError

from .models import CamsForecast

logger = logging.getLogger(__name__)

AQ_PATH = "/v1/air-quality"
META_PATH = "/data/cams_global/static/meta.json"  # says which run is being served
# Open-Meteo variable -> CamsForecast field (NH3 is empty for India in CAMS global)
VARIABLES = {
    "pm2_5": "pm25",
    "pm10": "pm10",
    "nitrogen_dioxide": "no2",
    "ozone": "o3",
    "sulphur_dioxide": "so2",
    "carbon_monoxide": "co",
}
MICROGRAMS = {"µg/m³", "μg/m³"}  # micro sign and Greek mu both occur
BATCH = 50


@dataclass
class CamsResult:
    issued_at: datetime | None = None
    stations: int = 0
    rows: int = 0
    failed_batches: int = 0
    status: str = "stored"  # stored | already_stored | run_changed


def latest_run(client) -> datetime:
    meta = client.get(META_PATH)
    return datetime.fromtimestamp(meta["last_run_initialisation_time"], UTC)


def _rows(station, data, issued_at, fetched_at):
    units = data["hourly_units"]
    bad = {var: units.get(var) for var in VARIABLES if units.get(var) not in MICROGRAMS}
    if bad:
        raise OpenMeteoError(f"unexpected CAMS units: {bad}")

    hourly, rows = data["hourly"], []
    for i, stamp in enumerate(hourly["time"]):
        time = datetime.fromisoformat(stamp).replace(tzinfo=UTC)
        if time < issued_at:
            continue  # hours before the run come from an older run
        values = {field: hourly[var][i] for var, field in VARIABLES.items()}
        if all(v is None for v in values.values()):
            continue
        if values["co"] is not None:
            values["co"] /= 1000  # µg/m³ -> mg/m³, as CPCB uses
        rows.append(
            CamsForecast(
                station=station, issued_at=issued_at, time=time, fetched_at=fetched_at, **values
            )
        )
    return rows


def fetch_cams(client, stations, forecast_days=5) -> CamsResult:
    """Store the latest CAMS run for the stations, unless it is already stored.

    The run is read before and after the download; if a new run was published
    in between, the data cannot be labelled safely, so nothing is stored (the
    next hourly attempt picks up the new run).
    """
    issued_at = latest_run(client)
    result = CamsResult(issued_at=issued_at)
    have = CamsForecast.objects.filter(issued_at=issued_at, station__in=stations)
    if have.values("station").distinct().count() == len(stations):
        result.status = "already_stored"
        return result

    objs = []
    for batch in batched(stations, BATCH):
        result.stations += len(batch)
        try:
            responses = client.points(
                AQ_PATH,
                [(s.location.y, s.location.x) for s in batch],
                hourly=",".join(VARIABLES),
                forecast_days=forecast_days,
                timezone="UTC",
                domains="cams_global",
            )
            fetched_at = timezone.now()
            for station, data in zip(batch, responses, strict=True):
                objs.extend(_rows(station, data, issued_at, fetched_at))
        except OpenMeteoError as exc:
            result.failed_batches += 1
            logger.warning("CAMS batch of %d stations failed: %s", len(batch), exc)

    if latest_run(client) != issued_at:
        result.status = "run_changed"
        return result

    # a re-run of the same CAMS run updates in place; other runs are untouched
    CamsForecast.objects.bulk_create(
        objs,
        update_conflicts=True,
        unique_fields=["station", "issued_at", "time"],
        update_fields=[*VARIABLES.values(), "fetched_at"],
    )
    result.rows = len(objs)
    return result


def fetch_cams_all(client, **kwargs) -> CamsResult:
    stations = Station.objects.filter(is_active=True).order_by("id")
    return fetch_cams(client, list(stations), **kwargs)
