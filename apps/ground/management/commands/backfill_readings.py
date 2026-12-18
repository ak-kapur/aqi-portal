from datetime import date, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.ground.backfill import CHUNK_DAYS, HISTORY_START, backfill
from apps.ground.openaq import OpenAQClient, OpenAQError

# The hourly job also uses the key (~334 requests/h); 2.3 s apart leaves the
# backfill ~1,560/h, so both together stay under the 2,000/h limit.
BACKFILL_INTERVAL = 2.3


class Command(BaseCommand):
    help = "Backfill readings, quality flags and station AQI from OpenAQ (safe to re-run)."

    def add_arguments(self, parser):
        parser.add_argument("--start", type=date.fromisoformat, default=HISTORY_START)
        parser.add_argument("--end", type=date.fromisoformat, help="exclusive; default: today")
        parser.add_argument("--chunk-days", type=int, default=CHUNK_DAYS)
        parser.add_argument("--min-interval", type=float, default=BACKFILL_INTERVAL)

    def handle(self, *args, **opts):
        start = opts["start"]
        end = opts["end"] or timezone.now().date()
        if start >= end:
            raise CommandError("--start must be before --end")
        days = (end - start).days
        chunks = -(-days // opts["chunk_days"])
        self.stdout.write(f"backfilling {start} .. {end - timedelta(days=1)}: {chunks} chunks")
        try:
            with OpenAQClient(min_interval=opts["min_interval"]) as client:
                r = backfill(client, start, end, chunk_days=opts["chunk_days"])
        except OpenAQError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(
                f"{r.chunks} chunks: {r.rows} readings, {r.failed_sensors} sensor failures, "
                f"{r.station_aqi} station AQIs, flags {r.flags}"
            )
        )
