"""CPCB AQI from a CAMS forecast run, with the same formula as for ground data."""

from collections import defaultdict
from datetime import timedelta

from apps.aqi.cpcb import station_aqi

from .fetch import VARIABLES
from .models import CamsForecast

POLLUTANTS = list(VARIABLES.values())
LOOKBACK = timedelta(hours=23)


def run_series(issued_at, start, end, stations):
    """{station_id: {pollutant: {time: value}}} for one run between start and end."""
    rows = CamsForecast.objects.filter(
        issued_at=issued_at, time__gte=start, time__lte=end, station__in=stations
    ).values_list("station_id", "time", *POLLUTANTS)
    data = defaultdict(lambda: defaultdict(dict))
    for station_id, time, *values in rows:
        for pollutant, value in zip(POLLUTANTS, values, strict=True):
            if value is not None:
                data[station_id][pollutant][time] = value
    return data


def city_forecast_aqi(region, issued_at, hour, inside_areas_only=True):
    """Average CAMS AQI over the region's stations at `hour`, from one run.

    Only valid once the run covers enough of the 24 h window (16 h), i.e. from
    about issue + 15 h. Returns (aqi or None, number of stations used).
    """
    stations = region.stations.filter(is_active=True)
    if inside_areas_only:
        stations = stations.filter(area__isnull=False)
    data = run_series(issued_at, hour - LOOKBACK, hour, stations)
    aqis = [r.aqi for s in data.values() if (r := station_aqi(s, hour)) is not None]
    return (sum(aqis) / len(aqis) if aqis else None), len(aqis)
