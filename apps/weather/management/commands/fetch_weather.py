from django.core.management.base import BaseCommand, CommandError

from apps.weather.fetch import fetch_weather_all
from apps.weather.openmeteo import OpenMeteoClient, OpenMeteoError


class Command(BaseCommand):
    help = "Fetch hourly weather (past + forecast) for every active station from Open-Meteo."

    def add_arguments(self, parser):
        parser.add_argument("--past-days", type=int, default=1, help="0-92")
        parser.add_argument("--forecast-days", type=int, default=3, help="0-16")

    def handle(self, *args, **opts):
        try:
            with OpenMeteoClient() as client:
                r = fetch_weather_all(
                    client, past_days=opts["past_days"], forecast_days=opts["forecast_days"]
                )
        except OpenMeteoError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(
                f"{r.stations} stations: {r.rows} hourly rows stored, "
                f"{r.failed_batches} batches failed"
            )
        )
