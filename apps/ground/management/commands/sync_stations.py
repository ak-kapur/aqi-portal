from django.core.management.base import BaseCommand, CommandError

from apps.geo.models import Region
from apps.ground.openaq import OpenAQClient, OpenAQError
from apps.ground.sync import sync_stations


class Command(BaseCommand):
    help = "Sync reference monitoring stations and their sensors from OpenAQ."

    def add_arguments(self, parser):
        parser.add_argument("--region", default="delhi-ncr", help="region slug")

    def handle(self, *args, **opts):
        try:
            region = Region.objects.get(slug=opts["region"])
        except Region.DoesNotExist as exc:
            raise CommandError(f"unknown region {opts['region']!r}") from exc

        try:
            with OpenAQClient() as client:
                r = sync_stations(region, client)
        except (OpenAQError, ValueError) as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(
                f"{region.slug}: {r.created} created, {r.updated} updated, "
                f"{r.deactivated} deactivated, {r.sensors} sensors"
            )
        )
        self.stdout.write(
            f"skipped: {r.skipped_low_cost} low-cost sensors, {r.skipped_stale} stale listings"
        )
