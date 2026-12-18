# Data migration: every environment (dev, CI, prod) gets the Delhi-NCR region row.
from django.db import migrations


def add_delhi_ncr(apps, schema_editor):
    # Historical model, not a direct import: matches the schema at this migration
    Region = apps.get_model("geo", "Region")
    Region.objects.get_or_create(
        slug="delhi-ncr", defaults={"name": "Delhi-NCR", "timezone": "Asia/Kolkata"}
    )


class Migration(migrations.Migration):
    dependencies = [("geo", "0001_initial")]

    operations = [migrations.RunPython(add_delhi_ncr, migrations.RunPython.noop)]
