from datetime import UTC, datetime

import pytest
from django.contrib.gis.geos import Point
from django.core.cache import cache

from apps.geo.models import Region, Station
from apps.ground import tasks
from apps.ground.models import Measurement, Sensor
from apps.ground.openaq import OpenAQError
from apps.ground.readings import ingest_recent
from apps.ground.units import UnsupportedUnits, to_cpcb_units

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)


def hour(start_utc, value, units="µg/m³", coverage=100.0, flagged=False):
    """One result row shaped like OpenAQ /sensors/{id}/hours."""
    return {
        "value": value,
        "flagInfo": {"hasFlags": flagged},
        "parameter": {"units": units},
        "period": {"datetimeFrom": {"utc": start_utc}},
        "coverage": {"percentCoverage": coverage},
    }


class FakeClient:
    """Returns canned /hours rows per sensor id; an Exception value makes that sensor fail."""

    def __init__(self, rows_by_sensor):
        self.rows_by_sensor = rows_by_sensor
        self.calls = []

    def iter_results(self, path, **params):
        self.calls.append((path, params))
        rows = self.rows_by_sensor.get(path.split("/")[2], [])
        if isinstance(rows, Exception):
            raise rows
        return iter(rows)


@pytest.fixture
def sensors():
    region = Region.objects.get(slug="delhi-ncr")
    station = Station.objects.create(
        provider="openaq",
        provider_id="17",
        name="R K Puram",
        region=region,
        location=Point(77.187, 28.563, srid=4326),
    )
    make = lambda pid, param: Sensor.objects.create(  # noqa: E731
        station=station, provider_id=pid, parameter=param, units="µg/m³"
    )
    return {
        "pm25": make("1", "pm25"),
        "co": make("2", "co"),
        "no2": make("3", "no2"),
        "temp": make("4", "temperature"),  # not an AQI pollutant: never fetched
    }


def test_units_co_goes_to_mg():
    assert to_cpcb_units("co", 1390.0, "µg/m³") == pytest.approx(1.39)
    assert to_cpcb_units("pm25", 186.0, "µg/m³") == 186.0
    with pytest.raises(UnsupportedUnits):
        to_cpcb_units("no2", 20.0, "ppb")


@pytest.mark.django_db
def test_ingest_stores_converted_hourly_values(sensors):
    client = FakeClient(
        {
            "1": [hour("2026-12-18T08:30:00Z", 186.0), hour("2026-12-18T07:30:00Z", 190.0)],
            "2": [hour("2026-12-18T08:30:00Z", 1390.0, coverage=75.0, flagged=True)],
            "3": [hour("2026-12-18T08:30:00Z", None), hour("2026-12-18T07:30:00Z", 9, "ppb")],
        }
    )

    r = ingest_recent(client, hours=6, now=NOW)

    assert (r.sensors, r.rows, r.skipped_rows, r.failed_sensors) == (3, 3, 2, 0)
    calls = dict(client.calls)
    assert sorted(calls) == ["/sensors/1/hours", "/sensors/2/hours", "/sensors/3/hours"]
    # temperature sensor (4) not requested; window is the last 6 hours
    assert calls["/sensors/1/hours"] == {
        "datetime_from": "2026-12-18T04:00:00Z",
        "datetime_to": "2026-12-18T10:00:00Z",
    }

    co = Measurement.objects.get(sensor=sensors["co"])
    assert co.period_start == datetime(2026, 12, 18, 8, 30, tzinfo=UTC)
    assert (co.value, co.raw_value, co.raw_units) == (pytest.approx(1.39), 1390.0, "µg/m³")
    assert (co.coverage, co.provider_flagged) == (75.0, True)


@pytest.mark.django_db
def test_refetch_updates_instead_of_duplicating(sensors):
    ingest_recent(FakeClient({"1": [hour("2026-12-18T08:30:00Z", 186.0)]}), 6, now=NOW)
    # the provider revised the value later
    ingest_recent(FakeClient({"1": [hour("2026-12-18T08:30:00Z", 180.0)]}), 6, now=NOW)

    assert Measurement.objects.count() == 1
    assert Measurement.objects.get().value == 180.0


@pytest.mark.django_db
def test_one_failing_sensor_does_not_stop_the_run(sensors):
    client = FakeClient(
        {
            "1": OpenAQError("HTTP 503 after retries"),
            "2": [hour("2026-12-18T08:30:00Z", 1500.0)],
        }
    )

    r = ingest_recent(client, 6, now=NOW)

    assert r.failed_sensors == 1
    assert Measurement.objects.filter(sensor=sensors["co"]).exists()


@pytest.mark.django_db
def test_inactive_station_is_not_fetched(sensors):
    Station.objects.update(is_active=False)
    client = FakeClient({})

    assert ingest_recent(client, 6, now=NOW).sensors == 0
    assert client.calls == []


@pytest.mark.django_db
def test_fetch_task_skips_when_another_run_holds_the_lock(monkeypatch):
    monkeypatch.setattr(tasks, "OpenAQClient", lambda: pytest.fail("must not fetch"))
    cache.set(tasks.FETCH_LOCK, "1", timeout=60)
    try:
        assert tasks.fetch_readings_task() == "skipped"
    finally:
        cache.delete(tasks.FETCH_LOCK)
