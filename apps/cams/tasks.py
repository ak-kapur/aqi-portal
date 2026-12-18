import logging

from celery import shared_task
from django.conf import settings

from apps.weather.openmeteo import OpenMeteoClient

from .fetch import fetch_cams_all

logger = logging.getLogger(__name__)


@shared_task
def fetch_cams_task():
    """Hourly (Beat): store a new CAMS run once it is published (every 12 h).

    Most runs only read the small metadata file and stop: run already stored.
    """
    with OpenMeteoClient(base_url=settings.OPENMETEO_AQ_BASE_URL) as client:
        result = fetch_cams_all(client)
    logger.info("CAMS: %s", result)
    return result.status
