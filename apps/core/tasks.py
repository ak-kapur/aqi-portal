import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task
def heartbeat():
    """Scheduled every minute by Beat; proves beat -> redis -> worker works."""
    logger.info("heartbeat")
    return "ok"
