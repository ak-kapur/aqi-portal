from datetime import UTC, date, datetime

import httpx
import pytest
import respx
from django.contrib.gis.geos import Point

from apps.geo.models import Region, Station
from apps.weather import fetch
from apps.weather.fetch import backfill_weather, fetch_weather, fetch_weather_all
from apps.weather.models import WeatherHour
from apps.weather.openmeteo import OpenMeteoClient, OpenMeteoError

BASE = "https://openmeteo.test/v1"


def hourly(times, **overrides):
    """An Open-Meteo `hourly` block: every variable gets 1.0 unless overridden."""
    block = {"time": times}
    for var in fetch.VARIABLES:
        block[var] = overrides.get(var, [1.0] * len(times))
    return block


def point(times, **overrides):
    return {"latitude": 28.6, "longitude": 77.2, "hourly": hourly(times, **overrides)}


class FakeClient:
    """Returns one canned response per coordinate; an Exception fails the batch."""

    def __init__(self, make_response):
        self.make_response = make_response
        self.calls = []

    def points(self, path, coords, **params):
        self.calls.append((path, coords, params))
        if isinstance(self.make_response, Exception):
            raise self.make_response
        return [self.make_response(c) for c in coords]


@pytest.fixture
def stations():
    region = Region.objects.get(slug="delhi-ncr")
    make = lambda pid, lon, lat: Station.objects.create(  # noqa: E731
        provider="openaq",
        provider_id=pid,
        name=f"S{pid}",
        region=region,
        location=Point(lon, lat, srid=4326),
    )
    return [make("1", 77.187, 28.563), make("2", 77.315, 28.647)]


# --- client ---


@respx.mock
def test_client_sends_coordinates_and_normalises_single_point():
    route = respx.get(f"{BASE}/forecast").respond(json={"hourly": {}})

    with OpenMeteoClient(base_url=BASE) as c:
        out = c.points("/forecast", [(28.563, 77.187)], past_days=1)

    assert out == [{"hourly": {}}]  # bare object became a one-item list
    params = route.calls.last.request.url.params
    assert (params["latitude"], params["longitude"]) == ("28.5630", "77.1870")


@respx.mock
def test_client_retries_server_error_but_not_bad_request():
    waits = []
    route = respx.get(f"{BASE}/forecast").mock(
        side_effect=[httpx.Response(502), httpx.Response(200, json=[])]
    )
    with OpenMeteoClient(base_url=BASE, sleep=waits.append) as c:
        assert c.get("/forecast") == []
    assert (route.call_count, waits) == (2, [1])

    respx.get(f"{BASE}/bad").respond(400, json={"reason": "Cannot initialize hourly"})
    with OpenMeteoClient(base_url=BASE, sleep=waits.append) as c:
        with pytest.raises(OpenMeteoError, match="HTTP 400.*Cannot initialize"):
            c.get("/bad")


# --- fetch ---


@pytest.mark.django_db
def test_fetch_stores_one_row_per_station_hour(stations):
    times = ["2026-12-18T00:00", "2026-12-18T01:00"]
    client = FakeClient(
        lambda c: point(times, boundary_layer_height=[35.0, 820.0], wind_speed_10m=[0.4, None])
    )

    r = fetch_weather(client, stations)

    assert (r.stations, r.rows, r.failed_batches) == (2, 4, 0)
    path, coords, params = client.calls[0]
    assert coords == [(28.563, 77.187), (28.647, 77.315)]  # (lat, lon) order
    assert params["timezone"] == "UTC" and params["wind_speed_unit"] == "ms"

    w = WeatherHour.objects.get(station=stations[0], time=datetime(2026, 12, 18, 1, tzinfo=UTC))
    assert (w.boundary_layer_height, w.wind_speed, w.temperature) == (820.0, None, 1.0)


@pytest.mark.django_db
def test_refetch_overwrites_forecast_hours(stations):
    t = ["2026-12-19T06:00"]
    fetch_weather(FakeClient(lambda c: point(t, temperature_2m=[12.0])), stations)
    fetch_weather(FakeClient(lambda c: point(t, temperature_2m=[14.5])), stations)

    assert WeatherHour.objects.count() == 2
    assert set(WeatherHour.objects.values_list("temperature", flat=True)) == {14.5}


@pytest.mark.django_db
def test_hours_with_no_values_are_skipped(stations):
    empty = {var: [None] for var in fetch.VARIABLES}
    r = fetch_weather(FakeClient(lambda c: point(["2026-12-18T00:00"], **empty)), stations)
    assert r.rows == 0


@pytest.mark.django_db
def test_stations_are_batched_and_a_failed_batch_is_skipped(stations, monkeypatch):
    monkeypatch.setattr(fetch, "BATCH", 1)
    client = FakeClient(OpenMeteoError("HTTP 503"))

    r = fetch_weather(client, stations)

    assert len(client.calls) == 2  # one request per batch of 1
    assert (r.failed_batches, r.rows) == (2, 0)


@pytest.mark.django_db
def test_backfill_walks_date_chunks_and_pauses_between_requests(stations, monkeypatch):
    monkeypatch.setattr(fetch, "BATCH", 1)
    client = FakeClient(lambda c: point(["2024-09-01T00:00"]))
    waits = []

    r = backfill_weather(
        client, stations, date(2024, 9, 1), date(2024, 9, 10), chunk_days=7, sleep=waits.append
    )

    ranges = [(p["start_date"], p["end_date"]) for _, _, p in client.calls]
    # 2 chunks x 2 batches; the last chunk stops at the end date
    assert ranges == [("2024-09-01", "2024-09-07")] * 2 + [("2024-09-08", "2024-09-10")] * 2
    assert waits == [fetch.PAUSE] * 3  # no pause before the first request
    assert r.stations == 2 and r.failed_batches == 0


@respx.mock
def test_client_waits_a_full_minute_on_rate_limit():
    waits = []
    respx.get(f"{BASE}/forecast").mock(
        side_effect=[httpx.Response(429), httpx.Response(200, json={})]
    )
    with OpenMeteoClient(base_url=BASE, sleep=waits.append) as c:
        c.get("/forecast")
    assert waits == [60]


@pytest.mark.django_db
def test_only_active_stations_are_fetched(stations):
    Station.objects.filter(pk=stations[1].pk).update(is_active=False)
    client = FakeClient(lambda c: point(["2026-12-18T00:00"]))

    assert fetch_weather_all(client).stations == 1
