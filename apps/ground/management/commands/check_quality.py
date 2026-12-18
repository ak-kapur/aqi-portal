from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.geo.models import Region
from apps.ground.checks import compute_trust, run_checks
from apps.ground.models import StationTrust


class Command(BaseCommand):
    help = "Re-run quality checks on stored readings and recompute station trust scores."

    def add_arguments(self, parser):
        parser.add_argument("--hours", type=int, default=72, help="re-check this many past hours")

    def handle(self, *args, **opts):
        end = timezone.now()
        r = run_checks(end - timedelta(hours=opts["hours"]), end)
        flagged = ", ".join(f"{k}={v}" for k, v in r.flags.most_common()) or "none"
        summary = f"{r.checked} readings checked, {r.changed} changed; flags: {flagged}"
        self.stdout.write(self.style.SUCCESS(summary))

        for region in Region.objects.all():
            n = compute_trust(region, end)
            self.stdout.write(f"trust scored for {n} stations in {region.slug}")

        self.stdout.write("lowest trust:")
        for t in StationTrust.objects.select_related("station").order_by("score")[:8]:
            agreement = "n/a" if t.agreement is None else f"{t.agreement:.0%}"
            self.stdout.write(
                f"  {t.score:5.1f}  {t.station.name[:40]:40} complete {t.completeness:.0%}, "
                f"valid {t.validity:.0%}, agree {agreement} ({t.neighbours} nearby)"
            )
