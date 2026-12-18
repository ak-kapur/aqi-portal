from django.core.management.base import BaseCommand, CommandError

from apps.geo.importers import AreaImportError, import_areas
from apps.geo.models import Region


class Command(BaseCommand):
    help = "Create or update boundary areas (wards etc.) from a GeoJSON/Shapefile/KML file."

    def add_arguments(self, parser):
        parser.add_argument("path", help="e.g. data/boundaries/delhi_wards_2022.geojson")
        parser.add_argument("--region", default="delhi-ncr", help="region slug")
        parser.add_argument("--source", default="GSDL via bharatlas")
        parser.add_argument("--licence", default="CC-BY-4.0")

    def handle(self, *args, **opts):
        try:
            region = Region.objects.get(slug=opts["region"])
        except Region.DoesNotExist as exc:
            raise CommandError(f"unknown region {opts['region']!r}") from exc

        try:
            result = import_areas(opts["path"], region, opts["source"], opts["licence"])
        except AreaImportError as exc:
            raise CommandError(f"import aborted, nothing written: {exc}") from exc

        self.stdout.write(
            self.style.SUCCESS(
                f"{result.total} areas in {region.slug}: "
                f"{result.created} created, {result.updated} updated; "
                f"{result.stations_linked} stations re-linked"
            )
        )
        if result.repaired:
            self.stdout.write(f"repaired invalid shapes: {', '.join(result.repaired)}")
