import pytest
from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.db import IntegrityError

from apps.geo.models import Area, Region, Station


def square(x, y, size=0.01):
    return MultiPolygon(Polygon.from_bbox((x, y, x + size, y + size)), srid=4326)


@pytest.fixture
def region():
    # created by the 0002 data migration
    return Region.objects.get(slug="delhi-ncr")


@pytest.mark.django_db
def test_delhi_ncr_region_is_seeded(region):
    assert region.name == "Delhi-NCR"
    assert region.timezone == "Asia/Kolkata"


@pytest.mark.django_db
def test_area_code_is_unique_per_region(region):
    fields = {
        "region": region,
        "kind": Area.Kind.MCD_WARD,
        "code": "MCD-001",
        "name": "NARELA",
        "geom": square(77.0, 28.8),
        "source": "test",
        "licence": "test",
    }
    Area.objects.create(**fields)
    with pytest.raises(IntegrityError):
        Area.objects.create(**fields)


@pytest.mark.django_db
def test_station_is_unique_per_provider(region):
    fields = {
        "provider": Station.Provider.OPENAQ,
        "provider_id": "123",
        "name": "Test station",
        "region": region,
        "location": Point(77.2, 28.6, srid=4326),
    }
    Station.objects.create(**fields)
    with pytest.raises(IntegrityError):
        Station.objects.create(**fields)
