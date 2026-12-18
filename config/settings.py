"""Django settings. All environment-specific values come from env vars (12-factor)."""

from pathlib import Path

import environ
from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(DEBUG=(bool, False))
if (BASE_DIR / ".env").exists():
    environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.gis",
    "rest_framework",
    "apps.core",
    "apps.geo",
    "apps.ground",
    "apps.aqi",
    "apps.weather",
    "apps.cams",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# postgis:// URL -> GeoDjango PostGIS backend
DATABASES = {"default": env.db("DATABASE_URL")}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": env("REDIS_CACHE_URL"),
    }
}

# Store and compute everything in UTC; convert to IST only for display
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Celery ---
CELERY_BROKER_URL = env("CELERY_BROKER_URL")
CELERY_TIMEZONE = "UTC"
CELERY_TASK_IGNORE_RESULT = True  # tasks write to Postgres; no result backend needed
CELERY_TASK_ACKS_LATE = True  # ack after the task finishes, so a crash re-queues it
CELERY_WORKER_PREFETCH_MULTIPLIER = 1  # one task at a time per process (long I/O tasks)
CELERY_BEAT_SCHEDULE = {
    "heartbeat": {"task": "apps.core.tasks.heartbeat", "schedule": 60.0},
    # station list changes rarely: once a day is enough
    "sync-stations": {
        "task": "apps.ground.tasks.sync_stations_task",
        "schedule": crontab(hour=2, minute=0),
    },
    # readings arrive ~1h late; :20 past each hour, re-fetching the last 6 hours
    "fetch-readings": {
        "task": "apps.ground.tasks.fetch_readings_task",
        "schedule": crontab(minute=20),
    },
    # one request for all stations; forecast hours refresh each run
    "fetch-weather": {
        "task": "apps.weather.tasks.fetch_weather_task",
        "schedule": crontab(minute=5),
    },
    # CAMS publishes every 12 h; checking hourly stores a new run within the hour
    "fetch-cams": {
        "task": "apps.cams.tasks.fetch_cams_task",
        "schedule": crontab(minute=50),
    },
}

# --- OpenAQ (ground stations) ---
# Empty is allowed (tests, CI); the client refuses to run without a key
OPENAQ_API_KEY = env("OPENAQ_API_KEY", default="")
OPENAQ_BASE_URL = env("OPENAQ_BASE_URL", default="https://api.openaq.org/v3")
# Free key: 60 requests/min, 2000/hour. 1.1 s apart = ~55/min, a little headroom
OPENAQ_MIN_INTERVAL = env.float("OPENAQ_MIN_INTERVAL", default=1.1)

# --- Open-Meteo (weather, CAMS) --- no key; free for non-commercial use
OPENMETEO_BASE_URL = env("OPENMETEO_BASE_URL", default="https://api.open-meteo.com/v1")
OPENMETEO_HISTORICAL_BASE_URL = env(
    "OPENMETEO_HISTORICAL_BASE_URL", default="https://historical-forecast-api.open-meteo.com/v1"
)
OPENMETEO_AQ_BASE_URL = env(
    "OPENMETEO_AQ_BASE_URL", default="https://air-quality-api.open-meteo.com"
)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
    },
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")},
}
