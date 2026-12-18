"""Keep our Station and Sensor tables in step with OpenAQ's station list."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from django.contrib.gis.geos import Point
from django.db import transaction
from django.utils import timezone

from apps.geo.models import WGS84, Station

from .models import Sensor

# A station with no reading for this long is treated as switched off
ACTIVE_DAYS = 30
OPENAQ = Station.Provider.OPENAQ


@dataclass
class SyncResult:
    created: int = 0
    updated: int = 0
    deactivated: int = 0
    skipped_low_cost: int = 0
    skipped_stale: int = 0
    sensors: int = 0


def _utc(value):
    """OpenAQ time object ({"utc": "...Z", "local": ...}) -> aware datetime, or None."""
    if not value or not value.get("utc"):
        return None
    return datetime.fromisoformat(value["utc"])


def sync_stations(region, client, now=None) -> SyncResult:
    """Add or update reference monitors in the region's box; deactivate silent ones.

    Low-cost sensors (isMonitor false) are skipped: official AQI uses reference monitors.
    Stations that stopped long ago are not added (old duplicate listings).
    """
    if region.bbox is None:
        raise ValueError(f"region {region.slug} has no bbox")
    cutoff = (now or timezone.now()) - timedelta(days=ACTIVE_DAYS)

    # Do all HTTP before opening a transaction: never hold a DB transaction during I/O
    locations = list(client.locations(region.bbox.extent))

    result = SyncResult()
    seen = set()
    with transaction.atomic():
        existing = {
            s.provider_id: s
            for s in Station.objects.filter(
                provider=OPENAQ, provider_id__in=[str(loc["id"]) for loc in locations]
            )
        }
        for loc in locations:
            if not loc.get("isMonitor"):
                result.skipped_low_cost += 1
                continue

            last = _utc(loc.get("datetimeLast"))
            active = last is not None and last >= cutoff
            station = existing.get(str(loc["id"]))
            if station is None and not active:
                result.skipped_stale += 1
                continue

            if station is None:
                station = Station(provider=OPENAQ, provider_id=str(loc["id"]), region=region)
                result.created += 1
            else:
                result.updated += 1
                if station.is_active and not active:
                    result.deactivated += 1

            coords = loc["coordinates"]
            station.name = loc["name"][:200]
            station.operator = ((loc.get("owner") or {}).get("name") or "")[:100]
            station.location = Point(coords["longitude"], coords["latitude"], srid=WGS84)
            station.last_reading_at = last
            station.is_active = active
            station.save()  # also refreshes station.area
            seen.add(station.provider_id)

            for s in loc.get("sensors", []):
                Sensor.objects.update_or_create(
                    provider_id=str(s["id"]),
                    defaults={
                        "station": station,
                        "parameter": s["parameter"]["name"],
                        "units": s["parameter"]["units"],
                    },
                )
                result.sensors += 1

        # Stations we have that OpenAQ no longer lists in this box
        gone = Station.objects.filter(provider=OPENAQ, region=region, is_active=True).exclude(
            provider_id__in=seen
        )
        result.deactivated += gone.update(is_active=False)
    return result
