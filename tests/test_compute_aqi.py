from datetime import UTC, datetime, timedelta

import pytest
from django.contrib.gis.geos import MultiPolygon, Point, Polygon

from apps.aqi.compute import city_aqi, compute_recent, compute_station_aqi
from apps.aqi.models import StationAQI
from apps.geo.models import Area, Region, Station
from apps.ground.models import Measurement, Sensor

END = datetime(2026, 12, 18, 9, 30, tzinfo=UTC)
HOUR = timedelta(hours=1)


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


def make_station(region, pid, lon, levels, hours=24):
    """Station with one sensor per pollutant, constant hourly values ending at END."""
    station = Station.objects.create(
        provider="openaq",
        provider_id=pid,
        name=f"Station {pid}",
        region=region,
        location=Point(lon, 28.6, srid=4326),
    )
    for i, (param, value) in enumerate(levels.items()):
        sensor = Sensor.objects.create(
            station=station, provider_id=f"{pid}-{i}", parameter=param, units="µg/m³"
        )
        Measurement.objects.bulk_create(
            Measurement(
                sensor=sensor,
                period_start=END - k * HOUR,
                value=value,
                raw_value=value,
                raw_units="µg/m³",
                fetched_at=END,
            )
            for k in range(hours)
        )
    return station


@pytest.mark.django_db
def test_station_aqi_is_computed_and_stored(region):
    station = make_station(region, "1", 77.2, {"pm25": 105, "pm10": 175, "no2": 40})

    r = compute_station_aqi([END])

    assert (r.rows, r.insufficient) == (1, 0)
    row = StationAQI.objects.get(station=station, period_start=END)
    assert row.aqi == pytest.approx(250)
    assert (row.category, row.prominent) == ("Poor", "pm25")
    assert row.concentrations["pm10"] == pytest.approx(175)


@pytest.mark.django_db
def test_not_enough_hours_gives_no_aqi(region):
    make_station(region, "1", 77.2, {"pm25": 105, "pm10": 175, "no2": 40}, hours=10)

    r = compute_station_aqi([END])

    assert (r.rows, r.insufficient) == (0, 1)
    assert not StationAQI.objects.exists()


@pytest.mark.django_db
def test_two_sensors_for_one_pollutant_are_averaged(region):
    station = make_station(region, "1", 77.2, {"pm25": 90, "pm10": 175, "no2": 40})
    extra = Sensor.objects.create(station=station, provider_id="x", parameter="pm25", units="")
    Measurement.objects.bulk_create(
        Measurement(
            sensor=extra,
            period_start=END - k * HOUR,
            value=120,
            raw_value=120,
            raw_units="µg/m³",
            fetched_at=END,
        )
        for k in range(24)
    )

    compute_station_aqi([END])

    row = StationAQI.objects.get(station=station)
    assert row.concentrations["pm25"] == pytest.approx(105)  # (90 + 120) / 2


@pytest.mark.django_db
def test_recompute_updates_rows(region):
    make_station(region, "1", 77.2, {"pm25": 105, "pm10": 175, "no2": 40})
    compute_recent(hours=1, now=END + HOUR)
    Measurement.objects.filter(sensor__parameter="pm25").update(value=45)

    compute_recent(hours=1, now=END + HOUR)

    assert StationAQI.objects.count() == 1
    assert StationAQI.objects.get().aqi == pytest.approx(150)  # now pm10 is highest


@pytest.mark.django_db
def test_city_aqi_averages_stations_inside_areas(region):
    make_station(region, "1", 77.2, {"pm25": 105, "pm10": 175, "no2": 40})  # 250, in Delhi
    make_station(region, "2", 77.25, {"pm25": 45, "pm10": 50, "no2": 40})  # 75, in Delhi
    make_station(region, "3", 77.5, {"pm25": 30, "pm10": 50, "no2": 40})  # 50, outside
    compute_station_aqi([END])

    assert city_aqi(region, END) == (pytest.approx(162.5), 2)
    assert city_aqi(region, END, inside_areas_only=False) == (pytest.approx(125), 3)
