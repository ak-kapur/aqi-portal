from datetime import UTC, datetime, timedelta

import pytest
from django.contrib.gis.geos import Point
from django.utils import timezone

from apps.cams import fetch
from apps.cams.aqi import city_forecast_aqi
from apps.cams.fetch import fetch_cams
from apps.cams.models import CamsForecast
from apps.geo.models import Region, Station
from apps.weather.openmeteo import OpenMeteoError

RUN_00Z = datetime(2026, 12, 18, 0, tzinfo=UTC)
RUN_12Z = datetime(2026, 12, 18, 12, tzinfo=UTC)


def response(times, units="μg/m³", **overrides):
    """One point of an Open-Meteo air-quality response; every value 10.0 by default."""
    hourly = {"time": times}
    for var in fetch.VARIABLES:
        hourly[var] = overrides.get(var, [10.0] * len(times))
    return {"hourly_units": {var: units for var in fetch.VARIABLES}, "hourly": hourly}


class FakeClient:
    """`runs`: run start served by each metadata read, in order (last one repeats)."""

    def __init__(self, runs, make_response):
        self.runs = list(runs)
        self.make_response = make_response
        self.point_calls = 0

    def get(self, path):
        assert path == fetch.META_PATH
        run = self.runs.pop(0) if len(self.runs) > 1 else self.runs[0]
        return {"last_run_initialisation_time": int(run.timestamp())}

    def points(self, path, coords, **params):
        self.point_calls += 1
        if isinstance(self.make_response, Exception):
            raise self.make_response
        return [self.make_response(c) for c in coords]


@pytest.fixture
def region():
    return Region.objects.get(slug="delhi-ncr")


@pytest.fixture
def stations(region):
    make = lambda pid, lon, lat: Station.objects.create(  # noqa: E731
        provider="openaq",
        provider_id=pid,
        name=f"S{pid}",
        region=region,
        location=Point(lon, lat, srid=4326),
    )
    return [make("1", 77.187, 28.563), make("2", 77.315, 28.647)]


@pytest.mark.django_db
def test_stores_run_from_issue_time_with_co_in_mg(stations):
    # Open-Meteo starts at midnight; the 12Z run only owns 12:00 onwards
    times = ["2026-12-18T11:00", "2026-12-18T12:00", "2026-12-18T13:00"]
    client = FakeClient([RUN_12Z], lambda c: response(times, carbon_monoxide=[900.0] * 3))

    r = fetch_cams(client, stations)

    assert (r.status, r.issued_at, r.rows, r.failed_batches) == ("stored", RUN_12Z, 4, 0)
    first = CamsForecast.objects.filter(station=stations[0]).order_by("time").first()
    assert first.time == RUN_12Z
    assert (first.co, first.pm25) == (pytest.approx(0.9), 10.0)


@pytest.mark.django_db
def test_each_run_is_kept(stations):
    times = ["2026-12-18T12:00"]
    fetch_cams(FakeClient([RUN_00Z], lambda c: response(times, pm2_5=[50.0])), stations)
    fetch_cams(FakeClient([RUN_12Z], lambda c: response(times, pm2_5=[70.0])), stations)

    rows = CamsForecast.objects.filter(station=stations[0], time=RUN_12Z)
    assert sorted(rows.values_list("pm25", flat=True)) == [50.0, 70.0]


@pytest.mark.django_db
def test_run_already_stored_is_not_downloaded_again(stations):
    times = ["2026-12-18T12:00"]
    fetch_cams(FakeClient([RUN_12Z], lambda c: response(times)), stations)
    client = FakeClient([RUN_12Z], lambda c: pytest.fail("must not download"))

    assert fetch_cams(client, stations).status == "already_stored"
    assert client.point_calls == 0


@pytest.mark.django_db
def test_nothing_stored_if_a_new_run_appears_mid_download(stations):
    client = FakeClient([RUN_00Z, RUN_12Z], lambda c: response(["2026-12-18T12:00"]))

    assert fetch_cams(client, stations).status == "run_changed"
    assert not CamsForecast.objects.exists()


@pytest.mark.django_db
def test_unexpected_units_fail_the_batch(stations):
    client = FakeClient([RUN_00Z], lambda c: response(["2026-12-18T01:00"], units="ppb"))

    r = fetch_cams(client, stations)

    assert (r.failed_batches, r.rows) == (1, 0)


@pytest.mark.django_db
def test_download_error_fails_the_batch(stations):
    r = fetch_cams(FakeClient([RUN_00Z], OpenMeteoError("HTTP 503")), stations)
    assert (r.failed_batches, r.rows) == (1, 0)


@pytest.mark.django_db
def test_city_forecast_aqi_uses_cpcb_formula(region, stations):
    hour = RUN_00Z + timedelta(hours=30)
    now = timezone.now()
    CamsForecast.objects.bulk_create(
        CamsForecast(
            station=s,
            issued_at=RUN_00Z,
            time=hour - timedelta(hours=k),
            pm25=90.0,  # sub-index 200
            pm10=100.0,  # 100
            no2=40.0,  # 50
            fetched_at=now,
        )
        for s in stations
        for k in range(24)
    )

    assert city_forecast_aqi(region, RUN_00Z, hour, inside_areas_only=False) == (200.0, 2)
    # a different run has no data
    assert city_forecast_aqi(region, RUN_12Z, hour, inside_areas_only=False) == (None, 0)
