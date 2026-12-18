"""Small OpenAQ v3 client: auth header, timeouts, retries with backoff, pagination."""

import logging
import time
from collections.abc import Iterator

import httpx
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

logger = logging.getLogger(__name__)

# Worth retrying: rate limited (429) or a server-side problem (5xx)
RETRY_STATUSES = {429, 500, 502, 503, 504}
PAGE_SIZE = 1000  # API maximum per page
MAX_WAIT = 60  # seconds


class OpenAQError(RuntimeError):
    """A request failed for good: bad key, bad request, or retries used up."""


class OpenAQClient:
    def __init__(
        self,
        api_key=None,
        base_url=None,
        timeout=30.0,
        max_retries=4,
        min_interval=None,
        sleep=time.sleep,
        clock=time.monotonic,
    ):
        api_key = settings.OPENAQ_API_KEY if api_key is None else api_key
        if not api_key:
            raise ImproperlyConfigured("OPENAQ_API_KEY is not set")
        # key goes in a header, never in the URL, so it does not end up in logs
        self._http = httpx.Client(
            base_url=base_url or settings.OPENAQ_BASE_URL,
            headers={"X-API-Key": api_key},
            timeout=timeout,
        )
        self.max_retries = max_retries
        # spacing between requests keeps us under the per-minute rate limit
        if min_interval is None:
            min_interval = settings.OPENAQ_MIN_INTERVAL
        self.min_interval = min_interval
        self._next_request_at = 0.0
        self._sleep = sleep  # injectable so tests do not really wait
        self._clock = clock

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._http.close()

    def get(self, path, **params) -> dict:
        """GET a JSON endpoint, retrying temporary failures with backoff."""
        for attempt in range(self.max_retries + 1):
            self._throttle()
            try:
                resp = self._http.get(path, params=params)
            except httpx.TransportError as exc:  # timeout, connection refused, ...
                problem, wait = type(exc).__name__, self._backoff(attempt)
            else:
                if resp.is_success:
                    return resp.json()
                if resp.status_code not in RETRY_STATUSES:
                    raise OpenAQError(f"GET {path} -> HTTP {resp.status_code}")
                problem, wait = f"HTTP {resp.status_code}", self._wait_for(resp, attempt)

            if attempt == self.max_retries:
                break
            logger.warning("OpenAQ %s on %s, retry %d in %ss", problem, path, attempt + 1, wait)
            self._sleep(wait)
        raise OpenAQError(f"GET {path} failed after {self.max_retries + 1} attempts: {problem}")

    def _throttle(self):
        wait = self._next_request_at - self._clock()
        if wait > 0:
            self._sleep(wait)
        self._next_request_at = self._clock() + self.min_interval

    @staticmethod
    def _backoff(attempt):
        return min(2**attempt, MAX_WAIT)  # 1, 2, 4, 8 ... seconds

    def _wait_for(self, resp, attempt):
        # On 429 the API says how many seconds until the rate-limit window resets
        reset = resp.headers.get("x-ratelimit-reset", "")
        if resp.status_code == 429 and reset.isdigit():
            return min(int(reset), MAX_WAIT)
        return self._backoff(attempt)

    def iter_results(self, path, **params) -> Iterator[dict]:
        """Yield every result across pages."""
        page = 1
        while True:
            results = self.get(path, limit=PAGE_SIZE, page=page, **params)["results"]
            yield from results
            if len(results) < PAGE_SIZE:
                return
            page += 1

    def locations(self, bbox) -> Iterator[dict]:
        """Locations inside bbox = (min_lon, min_lat, max_lon, max_lat)."""
        return self.iter_results("/locations", bbox=",".join(f"{v:g}" for v in bbox))
