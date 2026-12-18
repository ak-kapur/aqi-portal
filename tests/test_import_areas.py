import json
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command

from apps.geo.models import Area

REAL_FILE = Path(__file__).resolve().parent.parent / "data/boundaries/delhi_wards_2022.geojson"

# 0.01 degree squares near Delhi; ring = lon/lat pairs, first == last
SQUARE = [[77.0, 28.6], [77.01, 28.6], [77.01, 28.61], [77.0, 28.61], [77.0, 28.6]]
# bow-tie: the outline crosses itself, so the polygon is invalid
BOW_TIE = [[77.1, 28.6], [77.11, 28.61], [77.11, 28.6], [77.1, 28.61], [77.1, 28.6]]


def feature(ring, **props):
    return {
        "type": "Feature",
        "properties": props,
        "geometry": {"type": "Polygon", "coordinates": [ring]},
    }


def ward(number, ring=SQUARE, **extra):
    return feature(
        ring,
        local_body="Municipal Corporation of Delhi",
        Ward_No=number,
        WardName=f"WARD {number}",
        Zone2022="Test Zone",
        AC_No=1,
        AC_Name="TEST AC",
        TotalPop=1000,
        **extra,
    )


def write(tmp_path, *features):
    path = tmp_path / "areas.geojson"
    path.write_text(json.dumps({"type": "FeatureCollection", "features": list(features)}))
    return path


def run(path):
    out = StringIO()
    call_command("import_areas", str(path), stdout=out)
    return out.getvalue()


@pytest.fixture
def sample(tmp_path):
    ndmc = feature(
        SQUARE,
        local_body="New Delhi Municipal Council",
        Ward_No=None,
        WardName=None,
        Zone2022="NEW DELHI",
        TotalPop=None,
    )
    return write(tmp_path, ward(1), ward(2, ring=BOW_TIE), ndmc)


@pytest.mark.django_db
def test_import_creates_areas_and_repairs_invalid_shapes(sample):
    out = run(sample)

    assert "3 areas in delhi-ncr: 3 created, 0 updated" in out
    assert "repaired invalid shapes: MCD-002" in out

    w1 = Area.objects.get(code="MCD-001")
    assert (w1.kind, w1.number, w1.name, w1.zone, w1.population) == (
        "mcd_ward",
        1,
        "WARD 1",
        "Test Zone",
        1000,
    )
    assert w1.licence == "CC-BY-4.0"

    bow_tie = Area.objects.get(code="MCD-002")
    assert bow_tie.geom.valid
    assert bow_tie.geom.num_geom == 2  # split into two triangles

    ndmc = Area.objects.get(code="NDMC")
    assert (ndmc.kind, ndmc.number, ndmc.population) == ("ndmc", None, None)


@pytest.mark.django_db
def test_import_twice_updates_instead_of_duplicating(sample):
    run(sample)
    out = run(sample)

    assert "3 areas in delhi-ncr: 0 created, 3 updated" in out
    assert Area.objects.count() == 3


@pytest.mark.django_db
def test_unknown_local_body_aborts_and_writes_nothing(tmp_path):
    path = write(tmp_path, ward(1), feature(SQUARE, local_body="Gurugram"))

    with pytest.raises(CommandError, match="unknown local_body 'Gurugram'"):
        run(path)
    assert Area.objects.count() == 0


@pytest.mark.django_db
def test_duplicate_ward_number_aborts(tmp_path):
    path = write(tmp_path, ward(7), ward(7))

    with pytest.raises(CommandError, match="duplicate area code MCD-007"):
        run(path)
    assert Area.objects.count() == 0


@pytest.mark.django_db
def test_real_delhi_ward_file():
    # Data contract for the committed file: if it is replaced, these must still hold
    out = run(REAL_FILE)

    assert "252 areas in delhi-ncr: 252 created" in out
    assert "repaired invalid shapes: MCD-056" in out
    wards = Area.objects.filter(kind=Area.Kind.MCD_WARD)
    assert sorted(wards.values_list("number", flat=True)) == list(range(1, 251))
    assert Area.objects.filter(kind=Area.Kind.NDMC).count() == 1
    assert Area.objects.filter(kind=Area.Kind.CANTONMENT).count() == 1
    assert all(a.geom.valid for a in Area.objects.all())
