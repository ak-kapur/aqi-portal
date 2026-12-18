"""Turn stored hourly Measurements into station AQI rows, and average them per city."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta

from django.db.models import Avg, Count
from django.utils import timezone

from apps.ground.models import Measurement

from .cpcb import AVERAGING_HOURS, station_aqi
from .models import StationAQI

LOOKBACK = timedelta(hours=23)  # a 24-hour window ending at the hour itself
UPDATE_FIELDS = ["aqi", "category", "prominent", "sub_indices", "concentrations", "computed_at"]
# Stations scoring below this are left out of the city average (not yet scored = kept)
MIN_TRUST = 50


@dataclass
class ComputeResult:
    hours: int = 0
    rows: int = 0  # station-hours with an AQI
    insufficient: int = 0  # station-hours without enough data


def _series(start, end):
    """{station_id: {pollutant: {hour: value}}} for active stations.

    Two sensors for the same pollutant at one station are averaged per hour.
    """
    rows = (
        Measurement.objects.filter(
            period_start__gte=start,
            period_start__lte=end,
            sensor__station__is_active=True,
            sensor__parameter__in=AVERAGING_HOURS,
            flags__len=0,  # only readings that passed the quality checks
        )
        .values_list("sensor__station_id", "sensor__parameter", "period_start")
        .annotate(value=Avg("value"))
    )
    data = defaultdict(lambda: defaultdict(dict))
    for station_id, pollutant, hour, value in rows:
        data[station_id][pollutant][hour] = value
    return data


def compute_station_aqi(hours) -> ComputeResult:
    """Compute and upsert StationAQI for each station at each of the given hours."""
    hours = sorted(set(hours))
    result = ComputeResult(hours=len(hours))
    if not hours:
        return result

    data = _series(hours[0] - LOOKBACK, hours[-1])
    now = timezone.now()
    objs = []
    for station_id, series in data.items():
        for hour in hours:
            r = station_aqi(series, hour)
            if r is None:
                result.insufficient += 1
                continue
            objs.append(
                StationAQI(
                    station_id=station_id,
                    period_start=hour,
                    aqi=r.aqi,
                    category=r.category,
                    prominent=r.prominent,
                    sub_indices=r.sub_indices,
                    concentrations=r.concentrations,
                    computed_at=now,
                )
            )

    StationAQI.objects.bulk_create(
        objs,
        update_conflicts=True,
        unique_fields=["station", "period_start"],
        update_fields=UPDATE_FIELDS,
    )
    result.rows = len(objs)
    return result


def compute_recent(hours, now=None) -> ComputeResult:
    """Recompute AQI for every hour that has readings in the last `hours` hours."""
    now = now or timezone.now()
    recent = (
        Measurement.objects.filter(period_start__gte=now - timedelta(hours=hours))
        .values_list("period_start", flat=True)
        .distinct()
    )
    return compute_station_aqi(recent)


def city_aqi(region, hour, inside_areas_only=True):
    """Average of station AQIs at `hour`, as the CPCB city bulletin does it.

    inside_areas_only: only stations inside the region's boundary areas
    (for Delhi-NCR: Delhi itself, which is the AQI GRAP is based on).
    Stations with a trust score under MIN_TRUST are left out.
    Returns (aqi or None, number of stations used).
    """
    qs = StationAQI.objects.filter(
        station__region=region, station__is_active=True, period_start=hour
    ).exclude(station__trust__score__lt=MIN_TRUST)
    if inside_areas_only:
        qs = qs.filter(station__area__isnull=False)
    agg = qs.aggregate(aqi=Avg("aqi"), n=Count("id"))
    return agg["aqi"], agg["n"]
