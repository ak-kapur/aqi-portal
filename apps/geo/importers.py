"""Load boundary areas from a vector file (GeoJSON, Shapefile, KML) into the database.

Expects the field layout of the Delhi 2022 ward file (see data/boundaries/README.md).
"""

import logging
from dataclasses import dataclass, field

from django.contrib.gis.gdal import DataSource
from django.contrib.gis.geos import GEOSGeometry, MultiPolygon
from django.db import transaction

from .models import WGS84, Area, Region, link_stations_to_areas

logger = logging.getLogger(__name__)

# local_body value in the file -> area kind
KINDS = {
    "Municipal Corporation of Delhi": Area.Kind.MCD_WARD,
    "New Delhi Municipal Council": Area.Kind.NDMC,
    "Delhi Cantonment Board": Area.Kind.CANTONMENT,
}
# areas that are one feature each and have no ward number: kind -> (code, name)
SINGLE_AREAS = {
    Area.Kind.NDMC: ("NDMC", "New Delhi Municipal Council"),
    Area.Kind.CANTONMENT: ("DCB", "Delhi Cantonment"),
}


class AreaImportError(ValueError):
    """The file does not match what the importer expects. Nothing is written."""


@dataclass
class ImportResult:
    created: int = 0
    updated: int = 0
    repaired: list[str] = field(default_factory=list)
    stations_linked: int = 0

    @property
    def total(self):
        return self.created + self.updated


def to_multipolygon(geom: GEOSGeometry) -> tuple[MultiPolygon, bool]:
    """Return (geometry as a valid WGS84 MultiPolygon, whether it had to be repaired)."""
    if geom.srid is None:
        raise AreaImportError("geometry has no coordinate system")
    if geom.srid != WGS84:
        geom.transform(WGS84)

    repaired = not geom.valid
    if repaired:
        geom = geom.make_valid()

    if geom.geom_type == "Polygon":
        parts = [geom]
    elif geom.geom_type == "MultiPolygon":
        parts = list(geom)
    else:
        # make_valid can return a GeometryCollection with stray lines or points: keep polygons
        parts = []
        for part in geom:
            if part.geom_type == "Polygon":
                parts.append(part)
            elif part.geom_type == "MultiPolygon":
                parts.extend(part)
    if not parts:
        raise AreaImportError(f"no polygon left in {geom.geom_type}")
    return MultiPolygon(parts, srid=WGS84), repaired


def _get(feature, name):
    """Field value, with empty strings and missing fields as None."""
    if name not in feature.fields:
        return None
    value = feature.get(name)
    if isinstance(value, str):
        value = value.strip() or None
    return value


def _row(feature):
    """Map one feature to (code, Area field values)."""
    local_body = _get(feature, "local_body")
    kind = KINDS.get(local_body)
    if kind is None:
        raise AreaImportError(f"feature {feature.fid}: unknown local_body {local_body!r}")

    if kind == Area.Kind.MCD_WARD:
        number = _get(feature, "Ward_No")
        if number is None:
            raise AreaImportError(f"feature {feature.fid}: MCD ward without Ward_No")
        number = int(number)
        code, name = f"MCD-{number:03d}", _get(feature, "WardName") or ""
    else:
        number = None
        code, name = SINGLE_AREAS[kind]

    values = {
        "kind": kind,
        "number": number,
        "name": name,
        "zone": _get(feature, "Zone2022") or "",
        "assembly_no": _get(feature, "AC_No"),
        "assembly_name": _get(feature, "AC_Name") or "",
        "population": _get(feature, "TotalPop"),
    }
    return code, values


def import_areas(path, region: Region, source: str, licence: str) -> ImportResult:
    """Create or update one Area per feature. All or nothing: one bad feature aborts."""
    layer = DataSource(str(path))[0]

    # Read and check everything before touching the database
    rows = {}
    result = ImportResult()
    for feature in layer:
        code, values = _row(feature)
        if code in rows:
            raise AreaImportError(f"duplicate area code {code} in file")
        values["geom"], repaired = to_multipolygon(feature.geom.geos)
        if repaired:
            result.repaired.append(code)
            logger.warning("repaired invalid geometry: %s", code)
        rows[code] = values

    with transaction.atomic():
        for code, values in rows.items():
            values.update(source=source, licence=licence)
            _, created = Area.objects.update_or_create(region=region, code=code, defaults=values)
            if created:
                result.created += 1
            else:
                result.updated += 1
        # boundaries may have moved: re-link stations in the same transaction
        result.stations_linked = link_stations_to_areas(region)
    return result
