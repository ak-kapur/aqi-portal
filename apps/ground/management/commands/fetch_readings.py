from django.core.management.base import BaseCommand, CommandError

from apps.ground.openaq import OpenAQClient, OpenAQError
from apps.ground.readings import ingest_recent


class Command(BaseCommand):
    help = "Fetch hourly readings for all active pollutant sensors (also used to backfill)."

    def add_arguments(self, parser):
        window = parser.add_mutually_exclusive_group()
        window.add_argument("--hours", type=int, default=6, help="how many past hours")
        window.add_argument("--days", type=int, help="backfill this many past days")

    def handle(self, *args, **opts):
        hours = opts["days"] * 24 if opts["days"] else opts["hours"]
        self.stdout.write(f"fetching the last {hours} hours (about 1 request/s, be patient)")
        try:
            with OpenAQClient() as client:
                r = ingest_recent(client, hours)
        except OpenAQError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(
                f"{r.sensors} sensors: {r.rows} rows stored, {r.skipped_rows} skipped, "
                f"{r.failed_sensors} sensors failed"
            )
        )
