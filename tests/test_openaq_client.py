import httpx
import pytest
import respx
from django.core.exceptions import ImproperlyConfigured

from apps.ground import openaq
from apps.ground.openaq import OpenAQClient, OpenAQError

BASE = "https://openaq.test/v3"


@pytest.fixture
def waits():
    return []  # seconds the client asked to sleep


@pytest.fixture
def client(waits):
    with OpenAQClient(
        api_key="test-key", base_url=BASE, max_retries=2, min_interval=0, sleep=waits.append
    ) as c:
        yield c


@respx.mock
def test_sends_key_in_header_and_returns_json(client):
    route = respx.get(f"{BASE}/locations/17").respond(json={"results": [{"id": 17}]})

    assert client.get("/locations/17") == {"results": [{"id": 17}]}
    assert route.calls.last.request.headers["X-API-Key"] == "test-key"
    assert "test-key" not in str(route.calls.last.request.url)


@respx.mock
def test_retries_rate_limit_using_reset_header(client, waits):
    route = respx.get(f"{BASE}/locations").mock(
        side_effect=[
            httpx.Response(429, headers={"x-ratelimit-reset": "7"}),
            httpx.Response(200, json={"results": []}),
        ]
    )

    assert client.get("/locations") == {"results": []}
    assert route.call_count == 2
    assert waits == [7]


@respx.mock
def test_retries_server_errors_and_timeouts_then_gives_up(client, waits):
    route = respx.get(f"{BASE}/locations").mock(
        side_effect=[httpx.Response(503), httpx.ConnectTimeout("slow"), httpx.Response(502)]
    )

    with pytest.raises(OpenAQError, match="failed after 3 attempts: HTTP 502"):
        client.get("/locations")
    assert route.call_count == 3
    assert waits == [1, 2]  # exponential backoff


@respx.mock
def test_bad_key_is_not_retried(client, waits):
    route = respx.get(f"{BASE}/locations").respond(401)

    with pytest.raises(OpenAQError, match="HTTP 401"):
        client.get("/locations")
    assert route.call_count == 1
    assert waits == []


@respx.mock
def test_iter_results_follows_pages(client, monkeypatch):
    monkeypatch.setattr(openaq, "PAGE_SIZE", 2)
    route = respx.get(f"{BASE}/locations").mock(
        side_effect=[
            httpx.Response(200, json={"results": [{"id": 1}, {"id": 2}]}),
            httpx.Response(200, json={"results": [{"id": 3}]}),
        ]
    )

    ids = [r["id"] for r in client.locations((76.8, 28.2, 77.6, 28.95))]

    assert ids == [1, 2, 3]
    first, second = (call.request.url.params for call in route.calls)
    assert (first["page"], second["page"]) == ("1", "2")
    assert first["bbox"] == "76.8,28.2,77.6,28.95"


@respx.mock
def test_requests_are_spaced_to_respect_rate_limit():
    respx.get(f"{BASE}/x").respond(json={})
    now = [100.0]  # fake clock that only moves when we "sleep"
    waits = []

    def sleep(seconds):
        waits.append(round(seconds, 2))
        now[0] += seconds

    with OpenAQClient(
        api_key="k", base_url=BASE, min_interval=1.1, sleep=sleep, clock=lambda: now[0]
    ) as c:
        c.get("/x")
        now[0] += 0.3  # 0.3 s of work between calls
        c.get("/x")
        c.get("/x")

    assert waits == [0.8, 1.1]  # first call immediate, then topped up to 1.1 s apart


def test_missing_key_is_refused(settings):
    settings.OPENAQ_API_KEY = ""
    with pytest.raises(ImproperlyConfigured):
        OpenAQClient()
