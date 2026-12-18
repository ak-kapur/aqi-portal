"""Small Open-Meteo client: no key, timeouts, retries with backoff."""

import logging
import time

import httpx
from django.conf import settings

logger = logging.getLogger(__name__)

RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_WAIT = 60  # seconds


class OpenMeteoError(RuntimeError):
    """A request failed for good: bad request, or retries used up."""


class OpenMeteoClient:
    def __init__(self, base_url=None, timeout=30.0, max_retries=3, sleep=time.sleep):
        self._http = httpx.Client(base_url=base_url or settings.OPENMETEO_BASE_URL, timeout=timeout)
        self.max_retries = max_retries
        self._sleep = sleep  # injectable so tests do not really wait

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._http.close()

    def get(self, path, **params):
        """GET a JSON endpoint, retrying temporary failures with backoff."""
        for attempt in range(self.max_retries + 1):
            try:
                resp = self._http.get(path, params=params)
            except httpx.TransportError as exc:
                problem = type(exc).__name__
            else:
                if resp.is_success:
                    return resp.json()
                if resp.status_code not in RETRY_STATUSES:
                    # Open-Meteo explains bad requests in a "reason" field
                    detail = resp.text[:200]
                    raise OpenMeteoError(f"GET {path} -> HTTP {resp.status_code}: {detail}")
                problem = f"HTTP {resp.status_code}"

            if attempt == self.max_retries:
                break
            # 429 = a minute/hour quota used up: short backoff would not help
            limited = problem == "HTTP 429"
            wait = MAX_WAIT if limited else min(2**attempt, MAX_WAIT)
            logger.warning("Open-Meteo %s on %s, retry %d in %ss", problem, path, attempt + 1, wait)
            self._sleep(wait)
        raise OpenMeteoError(f"GET {path} failed after {self.max_retries + 1} attempts: {problem}")

    def points(self, path, coords, **params) -> list[dict]:
        """One response per (lat, lon), in order.

        Open-Meteo takes comma-separated coordinates; it returns a list for
        several points but a bare object for one, so normalise to a list.
        """
        data = self.get(
            path,
            latitude=",".join(f"{lat:.4f}" for lat, _ in coords),
            longitude=",".join(f"{lon:.4f}" for _, lon in coords),
            **params,
        )
        return data if isinstance(data, list) else [data]
