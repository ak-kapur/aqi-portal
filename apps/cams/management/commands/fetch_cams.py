from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.cams.aqi import city_forecast_aqi
from apps.cams.fetch import fetch_cams_all
from apps.geo.models import Region
from apps.weather.openmeteo import OpenMeteoClient, OpenMeteoError

IST = timedelta(hours=5, minutes=30)
BULLETIN_UTC_HOUR = 10  # 10:00 UTC = 15:30 IST, close to the 4 PM CPCB bulletin


class Command(BaseCommand):
    help = "Store the latest CAMS forecast run and print Delhi's forecast AQI per day."

    def handle(self, *args, **opts):
        try:
            with OpenMeteoClient(base_url=settings.OPENMETEO_AQ_BASE_URL) as client:
                r = fetch_cams_all(client)
        except OpenMeteoError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            f"CAMS run {r.issued_at:%Y-%m-%d %H:%M} UTC: {r.status}, {r.rows} rows, "
            f"{r.failed_batches} batches failed"
        )
        region = Region.objects.get(slug="delhi-ncr")
        day = r.issued_at.replace(hour=BULLETIN_UTC_HOUR)
        for _ in range(6):
            aqi, n = city_forecast_aqi(region, r.issued_at, day)
            if aqi is not None:
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Delhi CAMS AQI for {day + IST:%a %d %b %H:%M} IST: {aqi:.0f} "
                        f"({n} stations)"
                    )
                )
            day += timedelta(days=1)
