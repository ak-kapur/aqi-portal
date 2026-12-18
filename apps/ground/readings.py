"""Fetch hourly readings from OpenAQ and store them as Measurements."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from django.utils import timezone

from .models import Measurement, Sensor
from .openaq import OpenAQError
from .units import AQI_PARAMETERS, UnsupportedUnits, to_cpcb_units

logger = logging.getLogger(__name__)

UPDATE_FIELDS = ["value", "raw_value", "raw_units", "coverage", "provider_flagged", "fetched_at"]


@dataclass
class IngestResult:
    sensors: int = 0
    rows: int = 0  # inserted or updated
    skipped_rows: int = 0  # no value, or units we cannot convert
    failed_sensors: int = 0


def aqi_sensors():
    """Pollutant sensors of active stations."""
    return Sensor.objects.filter(station__is_active=True, parameter__in=AQI_PARAMETERS)


def _iso(dt):
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _measurement(sensor, row, fetched_at):
    """One OpenAQ /hours result -> unsaved Measurement, or None if unusable."""
    value, units = row.get("value"), row["parameter"]["units"]
    if value is None:
        return None
    try:
        converted = to_cpcb_units(sensor.parameter, value, units)
    except UnsupportedUnits:
        return None
    return Measurement(
        sensor=sensor,
        period_start=datetime.fromisoformat(row["period"]["datetimeFrom"]["utc"]),
        value=converted,
        raw_value=value,
        raw_units=units,
        coverage=(row.get("coverage") or {}).get("percentCoverage"),
        provider_flagged=bool((row.get("flagInfo") or {}).get("hasFlags")),
        fetched_at=fetched_at,
    )


def ingest(client, sensors, start, end) -> IngestResult:
    """Fetch [start, end) hourly averages for each sensor and upsert them.

    One request per sensor (plus pages). A failing sensor is logged and skipped,
    so one bad station cannot stop the whole run. Each sensor's rows are written
    in one statement, outside any long transaction.
    """
    result = IngestResult()
    for sensor in sensors:
        result.sensors += 1
        try:
            rows = list(
                client.iter_results(
                    f"/sensors/{sensor.provider_id}/hours",
                    datetime_from=_iso(start),
                    datetime_to=_iso(end),
                )
            )
        except OpenAQError as exc:
            result.failed_sensors += 1
            logger.warning("readings failed for sensor %s: %s", sensor.provider_id, exc)
            continue

        fetched_at = timezone.now()
        objs = []
        for row in rows:
            m = _measurement(sensor, row, fetched_at)
            if m is None:
                result.skipped_rows += 1
            else:
                objs.append(m)

        # INSERT ... ON CONFLICT (sensor, period_start) DO UPDATE: re-fetching is safe
        Measurement.objects.bulk_create(
            objs,
            update_conflicts=True,
            unique_fields=["sensor", "period_start"],
            update_fields=UPDATE_FIELDS,
        )
        result.rows += len(objs)
    return result


def ingest_recent(client, hours, now=None) -> IngestResult:
    end = now or timezone.now()
    return ingest(client, aqi_sensors(), end - timedelta(hours=hours), end)
