"""Run quality checks over stored readings and score each station's trust."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from statistics import median

from django.db.models import Avg, Count, Min, Q
from django.utils import timezone

from apps.geo.models import Station

from . import quality
from .models import Measurement, StationTrust
from .units import AQI_PARAMETERS

# Extra hours loaded before the window so stuck runs and spikes see their context
CONTEXT = timedelta(hours=24)

TRUST_DAYS = 7
NEIGHBOUR_KM = 10
UTM_43N = 32643  # metres; covers Delhi-NCR
AGREEMENT_FACTOR = 2.0  # PM2.5 within 1/2x..2x of the neighbour median counts as agreeing
MIN_COMPARED_HOURS = 24


@dataclass
class CheckResult:
    checked: int = 0
    changed: int = 0
    flags: Counter = field(default_factory=Counter)


def run_checks(start, end) -> CheckResult:
    """Recompute flags for readings in [start, end]; only changed rows are written."""
    rows = list(
        Measurement.objects.filter(
            period_start__gte=start - CONTEXT,
            period_start__lte=end + timedelta(hours=quality.SPIKE_WINDOW),
            sensor__parameter__in=AQI_PARAMETERS,
        ).select_related("sensor")
    )
    by_sensor = defaultdict(list)
    pm = defaultdict(lambda: defaultdict(dict))  # station -> pm25/pm10 -> {hour: value}
    for m in rows:
        by_sensor[m.sensor_id].append(m)
        if m.sensor.parameter in ("pm25", "pm10"):
            pm[m.sensor.station_id][m.sensor.parameter][m.period_start] = m.value

    new_flags = {}
    for ms in by_sensor.values():
        f = quality.series_flags(
            ms[0].sensor.parameter, [(m.period_start, m.value, m.coverage) for m in ms]
        )
        for m in ms:
            new_flags[m.id] = f[m.period_start]

    bad_pm = {
        station: quality.pm_inconsistent_hours(series.get("pm25", {}), series.get("pm10", {}))
        for station, series in pm.items()
    }
    result = CheckResult()
    changed = []
    for m in rows:
        if not start <= m.period_start <= end:
            continue  # context only
        flags = new_flags[m.id]
        if m.sensor.parameter in ("pm25", "pm10") and m.period_start in bad_pm.get(
            m.sensor.station_id, ()
        ):
            flags.add(quality.PM25_GT_PM10)
        result.checked += 1
        result.flags.update(flags)
        flags = sorted(flags)
        if flags != m.flags:
            m.flags = flags
            changed.append(m)

    Measurement.objects.bulk_update(changed, ["flags"], batch_size=1000)
    result.changed = len(changed)
    return result


def _neighbours(stations):
    """{station_id: [ids within NEIGHBOUR_KM]}, distances in UTM metres."""
    projected = {s.id: s.location.transform(UTM_43N, clone=True) for s in stations}
    limit = NEIGHBOUR_KM * 1000
    return {
        a: [b for b, pb in projected.items() if b != a and pa.distance(pb) <= limit]
        for a, pa in projected.items()
    }


def _agreement(station_id, neighbour_ids, pm25):
    """Share of hours where the station's PM2.5 is within 2x of its neighbours' median."""
    compared = agreeing = 0
    for hour, value in pm25.get(station_id, {}).items():
        others = [pm25[n][hour] for n in neighbour_ids if hour in pm25.get(n, {})]
        if len(others) < 2:
            continue
        base = median(others)
        if base <= 0:
            continue
        compared += 1
        if 1 / AGREEMENT_FACTOR <= value / base <= AGREEMENT_FACTOR:
            agreeing += 1
    return agreeing / compared if compared >= MIN_COMPARED_HOURS else None


def compute_trust(region, now=None):
    """Score every active station in the region over the last TRUST_DAYS (or less data)."""
    now = now or timezone.now()
    first = Measurement.objects.aggregate(first=Min("period_start"))["first"]
    if first is None:
        return 0
    start = max(now - timedelta(days=TRUST_DAYS), first)
    expected_hours = max(1, round((now - start) / timedelta(hours=1)))

    stations = list(Station.objects.filter(region=region, is_active=True))
    in_window = Measurement.objects.filter(
        period_start__gte=start, period_start__lte=now, sensor__parameter__in=AQI_PARAMETERS
    )
    counts = {
        r["sensor__station_id"]: r
        for r in in_window.values("sensor__station_id").annotate(
            sensors=Count("sensor", distinct=True),
            present=Count("id"),
            clean=Count("id", filter=Q(flags__len=0)),
        )
    }
    sensors_per_station = dict(
        Station.objects.filter(id__in=[s.id for s in stations])
        .annotate(n=Count("sensors", filter=Q(sensors__parameter__in=AQI_PARAMETERS)))
        .values_list("id", "n")
    )
    # clean hourly PM2.5 per station (sensors averaged) for the neighbour comparison
    pm25 = defaultdict(dict)
    for sid, hour, value in (
        in_window.filter(sensor__parameter="pm25", flags__len=0)
        .values_list("sensor__station_id", "period_start")
        .annotate(v=Avg("value"))
    ):
        pm25[sid][hour] = value

    neighbours = _neighbours(stations)
    for s in stations:
        c = counts.get(s.id, {"present": 0, "clean": 0})
        expected = max(1, sensors_per_station.get(s.id, 0) * expected_hours)
        completeness = min(1.0, c["present"] / expected)
        validity = c["clean"] / c["present"] if c["present"] else 0.0
        agreement = _agreement(s.id, neighbours[s.id], pm25)
        # validity scales everything: data that arrives but fails the checks is worth nothing
        if agreement is None:
            score = 100 * validity * completeness
        else:
            score = 100 * validity * (0.6 * completeness + 0.4 * agreement)
        StationTrust.objects.update_or_create(
            station=s,
            defaults={
                "score": score,
                "completeness": completeness,
                "validity": validity,
                "agreement": agreement,
                "neighbours": len(neighbours[s.id]),
                "window_start": start,
                "computed_at": now,
            },
        )
    return len(stations)
