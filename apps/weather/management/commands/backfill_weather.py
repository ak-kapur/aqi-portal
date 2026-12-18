from datetime import date, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.weather.fetch import ARCHIVE_START, active_stations, backfill_weather
from apps.weather.openmeteo import OpenMeteoClient


class Command(BaseCommand):
    help = "Backfill hourly weather from Open-Meteo's historical-forecast archive (safe to re-run)."

    def add_arguments(self, parser):
        parser.add_argument("--start", type=date.fromisoformat, default=ARCHIVE_START)
        parser.add_argument("--end", type=date.fromisoformat, help="default: yesterday (UTC)")

    def handle(self, *args, **opts):
        start = opts["start"]
        end = opts["end"] or timezone.now().date() - timedelta(days=1)
        if start > end:
            raise CommandError("--start is after --end")
        stations = active_stations()
        self.stdout.write(
            f"backfilling {start} .. {end} for {len(stations)} stations (one request a minute)"
        )
        with OpenMeteoClient(base_url=settings.OPENMETEO_HISTORICAL_BASE_URL) as client:
            r = backfill_weather(client, stations, start, end)
        style = self.style.SUCCESS if not r.failed_batches else self.style.WARNING
        self.stdout.write(style(f"{r.rows} hourly rows stored, {r.failed_batches} batches failed"))
