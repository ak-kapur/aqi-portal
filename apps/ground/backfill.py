"""Backfill history in chunks: readings -> quality flags -> station AQI, chunk by chunk."""

import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta

from apps.aqi.compute import compute_station_aqi

from .checks import run_checks
from .models import Measurement
from .readings import aqi_sensors, ingest

logger = logging.getLogger(__name__)

# OpenAQ (API and S3 archive) has no CPCB/DPCC data from 2019 until this day
HISTORY_START = date(2025, 2, 18)
# 40 days x 24 h = 960 rows: one page (max 1000) per sensor per chunk
CHUNK_DAYS = 40


@dataclass
class BackfillResult:
    chunks: int = 0
    rows: int = 0
    failed_sensors: int = 0
    station_aqi: int = 0
    flags: dict = field(default_factory=dict)


def _utc(d: date) -> datetime:
    return datetime.combine(d, time(), tzinfo=UTC)


def backfill(client, start: date, end: date, chunk_days=CHUNK_DAYS) -> BackfillResult:
    """Fetch [start, end) chunk by chunk, then flag and compute AQI for that chunk.

    Every step upserts, so a stopped run can simply be started again.
    """
    result = BackfillResult()
    sensors = list(aqi_sensors())
    chunk_start = start
    while chunk_start < end:
        chunk_end = min(chunk_start + timedelta(days=chunk_days), end)
        lo, hi = _utc(chunk_start), _utc(chunk_end)

        ingested = ingest(client, sensors, lo, hi)
        checks = run_checks(lo, hi)
        hours = (
            Measurement.objects.filter(period_start__gte=lo, period_start__lt=hi)
            .values_list("period_start", flat=True)
            .distinct()
        )
        aqi = compute_station_aqi(hours)

        result.chunks += 1
        result.rows += ingested.rows
        result.failed_sensors += ingested.failed_sensors
        result.station_aqi += aqi.rows
        for flag, n in checks.flags.items():
            result.flags[flag] = result.flags.get(flag, 0) + n
        logger.info(
            "backfilled %s .. %s: %d rows, %d failed sensors, %d station AQIs",
            chunk_start,
            chunk_end,
            ingested.rows,
            ingested.failed_sensors,
            aqi.rows,
        )
        chunk_start = chunk_end
    return result
