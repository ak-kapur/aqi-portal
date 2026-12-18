# Data migration: station search box for Delhi-NCR.
# Covers Delhi plus Gurugram, Faridabad, Noida, Greater Noida, Ghaziabad and Bahadurgarh.
# The legal NCR is wider (Meerut, Sonipat, Panipat, ...); widen here when needed.
from django.contrib.gis.geos import Polygon
from django.db import migrations

DELHI_NCR_BBOX = (76.8, 28.2, 77.6, 28.95)  # min_lon, min_lat, max_lon, max_lat


def set_bbox(apps, schema_editor):
    Region = apps.get_model("geo", "Region")
    bbox = Polygon.from_bbox(DELHI_NCR_BBOX)
    bbox.srid = 4326
    Region.objects.filter(slug="delhi-ncr").update(bbox=bbox)


class Migration(migrations.Migration):
    dependencies = [("geo", "0003_region_bbox_station_last_reading_at")]

    operations = [migrations.RunPython(set_bbox, migrations.RunPython.noop)]
