import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("aqi_portal")
# Read every CELERY_* setting from Django settings
app.config_from_object("django.conf:settings", namespace="CELERY")
# Find tasks.py in each installed app
app.autodiscover_tasks()
