from datetime import UTC, datetime

import pytest

from apps.geo.models import Region, Station
from apps.ground.models import Sensor
from apps.ground.sync import sync_stations

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
RECENT = "2026-12-18T09:00:00Z"
OLD = "2022-10-31T00:00:00Z"


class FakeClient:
    """Stands in for OpenAQClient: returns a fixed station list, no HTTP."""

    def __init__(self, locations):
        self._locations = locations
        self.bbox = None

    def locations(self, bbox):
        self.bbox = bbox
        return iter(self._locations)


def location(id, lon=77.2, lat=28.6, last=RECENT, monitor=True, params=("pm25", "no2")):
    return {
        "id": id,
        "name": f"Station {id} - DPCC",
        "isMonitor": monitor,
        "owner": {"id": 1, "name": "Delhi Pollution Control Committee"},
        "coordinates": {"latitude": lat, "longitude": lon},
        "datetimeLast": {"utc": last, "local": last} if last else None,
        "sensors": [
            {"id": id * 100 + i, "parameter": {"name": p, "units": "µg/m³"}}
            for i, p in enumerate(params)
        ],
    }


@pytest.fixture
def region():
    return Region.objects.get(slug="delhi-ncr")


@pytest.mark.django_db
def test_region_has_search_box(region):
    assert region.bbox.extent == (76.8, 28.2, 77.6, 28.95)


@pytest.mark.django_db
def test_adds_active_reference_monitors_only(region):
    client = FakeClient(
        [
            location(1),
            location(2, lon=77.03, lat=28.46),  # Gurugram
            location(3, last=OLD),  # old duplicate listing
            location(4, monitor=False),  # low-cost sensor
            location(5, last=None),  # never reported
        ]
    )

    r = sync_stations(region, client, now=NOW)

    assert client.bbox == (76.8, 28.2, 77.6, 28.95)
    assert (r.created, r.updated, r.skipped_stale, r.skipped_low_cost) == (2, 0, 2, 1)
    assert sorted(Station.objects.values_list("provider_id", flat=True)) == ["1", "2"]
    s1 = Station.objects.get(provider_id="1")
    assert s1.operator == "Delhi Pollution Control Committee"
    assert s1.last_reading_at == datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
    assert (s1.location.x, s1.location.y) == (77.2, 28.6)
    assert sorted(s1.sensors.values_list("parameter", flat=True)) == ["no2", "pm25"]


@pytest.mark.django_db
def test_resync_updates_and_deactivates(region):
    sync_stations(region, FakeClient([location(1), location(2)]), now=NOW)

    # station 1 went silent, station 2 disappeared from the list
    r = sync_stations(region, FakeClient([location(1, last=OLD)]), now=NOW)

    assert (r.created, r.updated, r.deactivated) == (0, 1, 2)
    assert not Station.objects.filter(is_active=True).exists()
    assert Station.objects.count() == 2  # kept, not deleted (history stays linked)
    assert Sensor.objects.count() == 4  # no duplicate sensors


@pytest.mark.django_db
def test_station_that_reports_again_is_reactivated(region):
    sync_stations(region, FakeClient([location(1)]), now=NOW)
    sync_stations(region, FakeClient([location(1, last=OLD)]), now=NOW)

    sync_stations(region, FakeClient([location(1)]), now=NOW)

    assert Station.objects.get(provider_id="1").is_active


@pytest.mark.django_db
def test_region_without_box_is_refused(region):
    region.bbox = None
    with pytest.raises(ValueError, match="no bbox"):
        sync_stations(region, FakeClient([]), now=NOW)
