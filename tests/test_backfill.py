from datetime import UTC, date, datetime, timedelta

import pytest
from django.contrib.gis.geos import Point

from apps.aqi.models import StationAQI
from apps.geo.models import Region, Station
from apps.ground.backfill import backfill
from apps.ground.models import Measurement, Sensor

VALUES = {"1": 90.0, "2": 100.0, "3": 40.0}  # pm25, pm10, no2 -> sub-indices 200, 100, 50


class FakeClient:
    """Serves hourly values per sensor over whatever window is asked for."""

    def __init__(self):
        self.windows = []

    def iter_results(self, path, datetime_from, datetime_to):
        sensor_id = path.split("/")[2]
        self.windows.append((sensor_id, datetime_from, datetime_to))
        t = datetime.fromisoformat(datetime_from) + timedelta(minutes=30)
        end = datetime.fromisoformat(datetime_to)
        while t < end:
            yield {
                # +/-1 alternating: a constant would be flagged as a stuck sensor
                "value": VALUES[sensor_id] + (1 if t.hour % 2 else -1),
                "parameter": {"units": "µg/m³"},
                "period": {"datetimeFrom": {"utc": t.isoformat()}},
                "coverage": {"percentCoverage": 100.0},
                "flagInfo": {"hasFlags": False},
            }
            t += timedelta(hours=1)


@pytest.fixture
def station():
    station = Station.objects.create(
        provider="openaq",
        provider_id="17",
        name="R K Puram",
        region=Region.objects.get(slug="delhi-ncr"),
        location=Point(77.187, 28.563, srid=4326),
    )
    for pid, param in [("1", "pm25"), ("2", "pm10"), ("3", "no2")]:
        Sensor.objects.create(station=station, provider_id=pid, parameter=param, units="µg/m³")
    return station


@pytest.mark.django_db
def test_backfill_fetches_in_chunks_then_computes_aqi(station):
    client = FakeClient()

    r = backfill(client, date(2025, 3, 1), date(2025, 3, 4), chunk_days=2)

    # two chunks per sensor: [1st, 3rd) and [3rd, 4th)
    windows = sorted(w[1:] for w in client.windows if w[0] == "1")
    assert windows == [
        ("2025-03-01T00:00:00Z", "2025-03-03T00:00:00Z"),
        ("2025-03-03T00:00:00Z", "2025-03-04T00:00:00Z"),
    ]
    assert r.chunks == 2 and r.failed_sensors == 0
    assert Measurement.objects.count() == r.rows == 3 * 72
    # AQI needs 16+ hours in the 24 h window: hours from 15:30 on day 1 qualify
    last = StationAQI.objects.get(
        station=station, period_start=datetime(2025, 3, 3, 23, 30, tzinfo=UTC)
    )
    assert (last.aqi, last.prominent) == (200, "pm25")
    assert r.station_aqi == StationAQI.objects.count()
