import logging

from celery import shared_task

from .fetch import fetch_weather_all
from .openmeteo import OpenMeteoClient

logger = logging.getLogger(__name__)


@shared_task
def fetch_weather_task():
    """Hourly (Beat): yesterday + next 3 days of weather for every active station."""
    with OpenMeteoClient() as client:
        result = fetch_weather_all(client)
    logger.info("weather fetched: %s", result)
    return result.rows
