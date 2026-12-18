import logging

from celery import shared_task
from django.core.cache import cache

from apps.aqi.compute import compute_recent
from apps.geo.models import Region

from .openaq import OpenAQClient
from .readings import ingest_recent
from .sync import sync_stations

logger = logging.getLogger(__name__)

RECENT_HOURS = 6  # re-fetch window: catches readings that arrive late
FETCH_LOCK = "lock:fetch-readings"
FETCH_LOCK_TIMEOUT = 50 * 60  # lock expires on its own if a worker dies mid-run


@shared_task
def sync_stations_task():
    """Daily (Beat): refresh the station list of every region that has a search box."""
    with OpenAQClient() as client:
        for region in Region.objects.filter(bbox__isnull=False):
            result = sync_stations(region, client)
            logger.info("stations synced for %s: %s", region.slug, result)


@shared_task
def fetch_readings_task(hours=RECENT_HOURS):
    """Hourly (Beat): fetch the last few hours of readings for all pollutant sensors.

    A Redis lock stops two runs overlapping (a run takes ~6 min because of the
    rate limit; a slow run must not pile up with the next one).
    """
    # cache.add only sets the key if it does not exist: atomic in Redis
    if not cache.add(FETCH_LOCK, "1", timeout=FETCH_LOCK_TIMEOUT):
        logger.warning("fetch_readings already running, skipped")
        return "skipped"
    try:
        with OpenAQClient() as client:
            result = ingest_recent(client, hours)
        logger.info("readings fetched: %s", result)
        # new or revised readings change the AQI of those hours: recompute them
        aqi = compute_recent(hours)
        logger.info("station AQI computed: %s", aqi)
        return result.rows
    finally:
        cache.delete(FETCH_LOCK)
