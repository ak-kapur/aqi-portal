import pytest
from django.contrib.gis.geos import MultiPolygon, Point, Polygon

from apps.geo.models import Area, Region, Station, link_stations_to_areas

# two 0.01 degree squares side by side; they share the border at lon 77.01
WEST = (77.0, 28.6, 77.01, 28.61)
EAST = (77.01, 28.6, 77.02, 28.61)


@pytest.fixture
def region():
    return Region.objects.get(slug="delhi-ncr")


@pytest.fixture
def areas(region):
    def make(code, bbox):
        return Area.objects.create(
            region=region,
            kind=Area.Kind.MCD_WARD,
            code=code,
            name=code,
            geom=MultiPolygon(Polygon.from_bbox(bbox), srid=4326),
            source="test",
            licence="test",
        )

    return make("MCD-001", WEST), make("MCD-002", EAST)


def station(region, lon, lat, provider_id="1"):
    return Station.objects.create(
        provider=Station.Provider.OPENAQ,
        provider_id=provider_id,
        name=f"Station {provider_id}",
        region=region,
        location=Point(lon, lat, srid=4326),
    )


@pytest.mark.django_db
def test_station_gets_the_area_it_is_in(region, areas):
    west, east = areas
    assert station(region, 77.005, 28.605, "1").area == west
    assert station(region, 77.015, 28.605, "2").area == east


@pytest.mark.django_db
def test_station_outside_all_areas_has_no_area(region, areas):
    gurugram = station(region, 77.0266, 28.4595)
    assert gurugram.area is None


@pytest.mark.django_db
def test_station_on_shared_border_gets_lowest_code(region, areas):
    assert station(region, 77.01, 28.605).area.code == "MCD-001"


@pytest.mark.django_db
def test_moving_a_station_updates_its_area(region, areas):
    west, east = areas
    s = station(region, 77.005, 28.605)

    s.location = Point(77.015, 28.605, srid=4326)
    s.save(update_fields=["location"])  # area must be saved too

    s.refresh_from_db()
    assert s.area == east


@pytest.mark.django_db
def test_link_stations_after_areas_change(region):
    # station saved before any boundaries exist
    s = station(region, 77.005, 28.605)
    assert s.area is None

    Area.objects.create(
        region=region,
        kind=Area.Kind.MCD_WARD,
        code="MCD-001",
        name="WEST",
        geom=MultiPolygon(Polygon.from_bbox(WEST), srid=4326),
        source="test",
        licence="test",
    )
    assert link_stations_to_areas(region) == 1

    s.refresh_from_db()
    assert s.area.code == "MCD-001"
