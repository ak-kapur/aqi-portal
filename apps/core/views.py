import logging

from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse

logger = logging.getLogger(__name__)


def _check_database():
    # Also proves the PostGIS extension is installed
    with connection.cursor() as cursor:
        cursor.execute("SELECT PostGIS_Version()")
        cursor.fetchone()


def _check_cache():
    cache.set("health:ping", "pong", timeout=5)
    if cache.get("health:ping") != "pong":
        raise RuntimeError("cache read-back mismatch")


def health(request):
    """Liveness + dependency check for Docker, the load balancer and uptime monitors."""
    checks = {}
    for name, check in (("database", _check_database), ("cache", _check_cache)):
        try:
            check()
            checks[name] = "ok"
        except Exception:
            logger.exception("health check failed: %s", name)
            checks[name] = "error"

    healthy = all(v == "ok" for v in checks.values())
    return JsonResponse(
        {"status": "ok" if healthy else "degraded", "checks": checks},
        status=200 if healthy else 503,
    )
