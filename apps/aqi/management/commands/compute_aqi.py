from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError

from apps.aqi.compute import city_aqi, compute_recent
from apps.aqi.cpcb import category
from apps.aqi.models import StationAQI
from apps.geo.models import Region

IST = timedelta(hours=5, minutes=30)


class Command(BaseCommand):
    help = "Compute station AQI (CPCB) from stored readings and show the city average."

    def add_arguments(self, parser):
        parser.add_argument("--hours", type=int, default=6, help="recompute this many past hours")
        parser.add_argument("--region", default="delhi-ncr")

    def handle(self, *args, **opts):
        try:
            region = Region.objects.get(slug=opts["region"])
        except Region.DoesNotExist as exc:
            raise CommandError(f"unknown region {opts['region']!r}") from exc

        r = compute_recent(opts["hours"])
        self.stdout.write(
            self.style.SUCCESS(
                f"{r.hours} hours: {r.rows} station AQIs, {r.insufficient} without enough data"
            )
        )

        latest = (
            StationAQI.objects.filter(station__region=region)
            .order_by("-period_start")
            .values_list("period_start", flat=True)
            .first()
        )
        if latest is None:
            return
        # hour keys are the hour's start; people read AQI "as of" the hour's end
        as_of = latest + timedelta(hours=1) + IST
        for label, inside in (("Delhi", True), ("Delhi-NCR", False)):
            aqi, n = city_aqi(region, latest, inside_areas_only=inside)
            if aqi is not None:
                self.stdout.write(
                    f"{label} AQI as of {as_of:%Y-%m-%d %H:%M} IST: {aqi:.0f} "
                    f"({category(aqi)}), {n} stations"
                )
