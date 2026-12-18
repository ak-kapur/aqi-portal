from datetime import UTC, datetime, timedelta

import pytest
from django.contrib.gis.geos import MultiPolygon, Point, Polygon

from apps.aqi.compute import city_aqi, compute_station_aqi
from apps.aqi.models import StationAQI
from apps.geo.models import Area, Region, Station
from apps.ground.checks import compute_trust, run_checks
from apps.ground.models import Measurement, Sensor, StationTrust

END = datetime(2026, 12, 18, 9, 30, tzinfo=UTC)
H = timedelta(hours=1)
START = END - 23 * H


@pytest.fixture
def region():
    region = Region.objects.get(slug="delhi-ncr")
    Area.objects.create(
        region=region,
        kind=Area.Kind.MCD_WARD,
        code="MCD-001",
        name="TEST",
        geom=MultiPolygon(Polygon.from_bbox((77.0, 28.5, 77.3, 28.8)), srid=4326),
        source="test",
        licence="test",
    )
    return region


def station(region, pid, lon, series):
    """series: {parameter: [24 hourly values ending at END]} (None = missing hour)."""
    s = Station.objects.create(
        provider="openaq",
        provider_id=pid,
        name=f"Station {pid}",
        region=region,
        location=Point(lon, 28.6, srid=4326),
    )
    for i, (param, values) in enumerate(series.items()):
        sensor = Sensor.objects.create(
            station=s, provider_id=f"{pid}-{i}", parameter=param, units="µg/m³"
        )
        Measurement.objects.bulk_create(
            Measurement(
                sensor=sensor,
                period_start=START + k * H,
                value=v,
                raw_value=v,
                raw_units="µg/m³",
                coverage=100.0,
                fetched_at=END,
            )
            for k, v in enumerate(values)
            if v is not None
        )
    return s


def steady(value, n=24):
    # small wobble so nothing looks stuck
    return [value + (k % 3) for k in range(n)]


@pytest.mark.django_db
def test_checks_flag_spike_and_aqi_ignores_it(region):
    pm25 = steady(60)
    pm25[20] = 794  # one bad hour
    s = station(region, "1", 77.2, {"pm25": pm25, "pm10": steady(150), "no2": steady(40)})

    r = run_checks(START, END)

    assert r.flags["spike"] == 1
    bad = Measurement.objects.get(sensor__parameter="pm25", period_start=START + 20 * H)
    # 794 is also above that hour's PM10 (150): two checks catch it
    assert bad.flags == ["pm25_gt_pm10", "spike"]
    assert bad.value == 794  # kept, never deleted

    compute_station_aqi([END])
    row = StationAQI.objects.get(station=s)
    assert row.concentrations["pm25"] < 62  # 23 clean hours averaged, 794 left out


@pytest.mark.django_db
def test_rerunning_checks_changes_nothing(region):
    station(region, "1", 77.2, {"pm25": steady(60), "pm10": steady(150), "no2": steady(40)})
    run_checks(START, END)

    assert run_checks(START, END).changed == 0


@pytest.mark.django_db
def test_pm25_above_pm10_flags_both(region):
    pm25 = steady(60)
    pm25[5] = 300
    pm10 = steady(150)
    pm10[5] = 200  # PM2.5 300 > PM10 200
    station(region, "1", 77.2, {"pm25": pm25, "pm10": pm10, "no2": steady(40)})

    run_checks(START, END)

    flagged = Measurement.objects.filter(flags__contains=["pm25_gt_pm10"])
    assert sorted(flagged.values_list("sensor__parameter", flat=True)) == ["pm10", "pm25"]


@pytest.mark.django_db
def test_trust_score_and_city_aqi_skips_untrusted_station(region):
    clean = {"pm25": steady(100), "pm10": steady(200), "no2": steady(40)}
    station(region, "1", 77.20, clean)
    station(region, "2", 77.21, clean)
    station(region, "3", 77.22, clean)
    # station 4: stuck at one value all day, PM2.5 far below its neighbours
    stuck = {"pm25": [5.0] * 24, "pm10": [7.0] * 24, "no2": [4.0] * 24}
    bad = station(region, "4", 77.23, stuck)

    run_checks(START, END)
    compute_trust(region, now=END + H)

    good = StationTrust.objects.get(station__provider_id="1")
    assert (good.completeness, good.validity, good.agreement) == (1.0, 1.0, 1.0)
    assert good.neighbours == 3
    assert good.score == pytest.approx(100)
    low = StationTrust.objects.get(station=bad)
    assert low.completeness == 1.0  # all its data arrived...
    assert low.validity == 0.0  # ...but every reading is flagged as stuck
    assert low.score == 0

    # its readings are all flagged, so it gets no AQI; the 3 good ones do
    compute_station_aqi([END])
    aqi, n = city_aqi(region, END)
    assert n == 3
    assert aqi == pytest.approx(StationAQI.objects.get(station__provider_id="1").aqi)
