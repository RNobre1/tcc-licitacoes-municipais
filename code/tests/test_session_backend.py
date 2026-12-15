import datetime

import pytest
from django.conf import settings
from django.contrib.sessions.models import Session
from django.urls import reverse
from django.utils import timezone

pytestmark = pytest.mark.django_db


def test_settings_session_engine_uses_database_backend():
    """SESSION_ENGINE must use database backend (D10)."""
    assert settings.SESSION_ENGINE == "django.contrib.sessions.backends.db"


def test_session_persists_in_database(client):
    """Session data must be persisted in the database django_session table."""
    session = client.session
    session["test_key"] = "test_value"
    session.save()

    session_record = Session.objects.filter(session_key=session.session_key).first()
    assert session_record is not None
    decoded = session_record.get_decoded()
    assert decoded.get("test_key") == "test_value"


def test_session_lifetime_settings():
    assert settings.SESSION_COOKIE_AGE == 4 * 60 * 60
    assert settings.SESSION_SAVE_EVERY_REQUEST is True
    assert settings.SESSION_EXPIRE_AT_BROWSER_CLOSE is False


@pytest.mark.enforce_login
def test_later_request_advances_session_expiry_by_four_hours(logged_in_client, monkeypatch):
    t0 = datetime.datetime(2026, 12, 15, 12, 0, 0, tzinfo=datetime.UTC)
    current = [t0]
    monkeypatch.setattr(timezone, "now", lambda: current[0])

    home_url = reverse("procurement:home")
    resp1 = logged_in_client.get(home_url)
    assert resp1.status_code == 200

    session_key = logged_in_client.cookies[settings.SESSION_COOKIE_NAME].value
    first_expire = Session.objects.get(session_key=session_key).expire_date
    assert first_expire == t0 + datetime.timedelta(hours=4)

    t1 = t0 + datetime.timedelta(minutes=30)
    current[0] = t1
    resp2 = logged_in_client.get(home_url)
    assert resp2.status_code == 200

    second_expire = Session.objects.get(session_key=session_key).expire_date
    assert second_expire == t1 + datetime.timedelta(hours=4)
    assert second_expire > first_expire
