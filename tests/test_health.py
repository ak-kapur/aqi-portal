import pytest
from django.conf import settings

from apps.core import views
from apps.core.tasks import heartbeat


@pytest.mark.django_db
def test_health_ok(client):
    resp = client.get("/health/")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "checks": {"database": "ok", "cache": "ok"}}


@pytest.mark.django_db
def test_health_reports_broken_cache(client, monkeypatch):
    def broken():
        raise ConnectionError("redis down")

    monkeypatch.setattr(views, "_check_cache", broken)
    resp = client.get("/health/")
    assert resp.status_code == 503
    assert resp.json()["checks"] == {"database": "ok", "cache": "error"}


def test_heartbeat_is_scheduled():
    entry = settings.CELERY_BEAT_SCHEDULE["heartbeat"]
    assert entry["task"] == heartbeat.name
    assert heartbeat() == "ok"
