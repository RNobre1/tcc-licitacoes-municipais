import logging
from unittest.mock import MagicMock

import pytest
from django.conf import settings
from django.core.cache import cache
from django.urls import reverse
from django.utils.crypto import get_random_string

pytestmark = [pytest.mark.enforce_login, pytest.mark.django_db]


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


class _FakeClock:
    def __init__(self, start: float = 1000.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_caches_explicitly_configured_for_locmem():
    assert settings.is_overridden("CACHES")
    assert settings.CACHES["default"]["BACKEND"] == (
        "django.core.cache.backends.locmem.LocMemCache"
    )
    assert settings.CACHES["default"]["OPTIONS"]["MAX_ENTRIES"] == 10000
    assert cache._max_entries == 10000


def test_five_free_failures_then_429_without_password_check_or_sleep(
    anonymous_client, django_user_model, monkeypatch, caplog
):
    from config import views as config_views

    clock = _FakeClock(1000.0)
    monkeypatch.setattr(config_views, "throttle_clock", clock)

    def _forbid_sleep(_seconds):
        raise AssertionError("time.sleep must never be called on login path")

    monkeypatch.setattr("time.sleep", _forbid_sleep)

    password = get_random_string(16)
    django_user_model.objects.create_user(username="field-user", password=password)

    login_url = reverse("login")
    typed_user = "typed-sentinel-user"
    wrong_pw = "SecretSentinelPassword!99"
    client_ip = "198.51.100.42"

    with caplog.at_level(logging.WARNING):
        for _ in range(5):
            resp = anonymous_client.post(
                login_url,
                {"username": typed_user, "password": wrong_pw},
                REMOTE_ADDR=client_ip,
            )
            assert resp.status_code == 200

        authenticate_spy = MagicMock(side_effect=AssertionError("password must not be checked"))
        monkeypatch.setattr("django.contrib.auth.forms.authenticate", authenticate_spy)

        refused = anonymous_client.post(
            login_url,
            {"username": typed_user, "password": password},
            REMOTE_ADDR=client_ip,
        )

    assert refused.status_code == 429
    assert "Muitas tentativas de entrada. Aguarde alguns minutos e tente de novo." in (
        refused.content.decode("utf-8")
    )
    assert not authenticate_spy.called

    # Key in cache must be a keyed hash, never the raw IP address.
    raw_cache = getattr(cache, "_cache", {})
    assert raw_cache
    assert all(client_ip not in str(k) for k in raw_cache)

    warning_records = [r for r in caplog.records if r.levelno == logging.WARNING]
    config_warnings = [r for r in warning_records if r.name == "config.views"]
    assert len(config_warnings) == 6
    assert "5" in config_warnings[-1].getMessage()
    for record in warning_records:
        msg = record.getMessage()
        assert client_ip not in msg
        assert typed_user not in msg
        assert wrong_pw not in msg
        assert password not in msg


def test_exponential_backoff_cap_expiry_and_reset_on_success(
    anonymous_client, django_user_model, monkeypatch
):
    from config import views as config_views

    clock = _FakeClock(5000.0)
    monkeypatch.setattr(config_views, "throttle_clock", clock)

    password = get_random_string(16)
    django_user_model.objects.create_user(username="field-user", password=password)
    login_url = reverse("login")
    client_ip = "203.0.113.10"

    # 5 free failures -> next wait is 2^(5-5) = 1s
    for _ in range(5):
        assert (
            anonymous_client.post(
                login_url,
                {"username": "field-user", "password": "wrong"},
                REMOTE_ADDR=client_ip,
            ).status_code
            == 200
        )

    assert (
        anonymous_client.post(
            login_url,
            {"username": "field-user", "password": "wrong"},
            REMOTE_ADDR=client_ip,
        ).status_code
        == 429
    )

    # After 1s, 6th failure runs -> next wait is 2^(6-5) = 2s
    clock.advance(1.0)
    assert (
        anonymous_client.post(
            login_url,
            {"username": "field-user", "password": "wrong"},
            REMOTE_ADDR=client_ip,
        ).status_code
        == 200
    )
    clock.advance(1.5)
    assert (
        anonymous_client.post(
            login_url,
            {"username": "field-user", "password": "wrong"},
            REMOTE_ADDR=client_ip,
        ).status_code
        == 429
    )

    # Drive up past cap (failures = 15 -> 2^10 = 1024 -> capped at 900s)
    for failures in range(7, 16):
        expected_wait = min(2 ** (failures - 1 - 5), 900)
        clock.advance(expected_wait)
        assert (
            anonymous_client.post(
                login_url,
                {"username": "field-user", "password": "wrong"},
                REMOTE_ADDR=client_ip,
            ).status_code
            == 200
        )

    # At 899s after 15th failure: still 429; at 900s: allowed and valid login resets counter.
    clock.advance(899.0)
    assert (
        anonymous_client.post(
            login_url,
            {"username": "field-user", "password": password},
            REMOTE_ADDR=client_ip,
        ).status_code
        == 429
    )
    clock.advance(1.0)
    ok_resp = anonymous_client.post(
        login_url,
        {"username": "field-user", "password": password},
        REMOTE_ADDR=client_ip,
    )
    assert ok_resp.status_code == 302

    # Counter was reset: 5 free failures again, then 24h expiry resets counter too.
    c2 = anonymous_client.__class__()
    for _ in range(5):
        assert (
            c2.post(
                login_url,
                {"username": "field-user", "password": "wrong"},
                REMOTE_ADDR=client_ip,
            ).status_code
            == 200
        )

    clock.advance(24 * 60 * 60)
    for _ in range(5):
        assert (
            c2.post(
                login_url,
                {"username": "field-user", "password": "wrong"},
                REMOTE_ADDR=client_ip,
            ).status_code
            == 200
        )


def test_throttle_does_not_lock_account_for_another_client_ip(
    anonymous_client, django_user_model, monkeypatch
):
    from config import views as config_views

    clock = _FakeClock(1000.0)
    monkeypatch.setattr(config_views, "throttle_clock", clock)

    password = get_random_string(16)
    django_user_model.objects.create_user(username="field-user", password=password)
    login_url = reverse("login")

    for _ in range(5):
        anonymous_client.post(
            login_url,
            {"username": "field-user", "password": "wrong"},
            REMOTE_ADDR="198.51.100.1",
        )
    assert (
        anonymous_client.post(
            login_url,
            {"username": "field-user", "password": password},
            REMOTE_ADDR="198.51.100.1",
        ).status_code
        == 429
    )

    other_client = anonymous_client.__class__()
    ok_resp = other_client.post(
        login_url,
        {"username": "field-user", "password": password},
        REMOTE_ADDR="198.51.100.2",
    )
    assert ok_resp.status_code == 302


def test_ipv6_addresses_share_counter_per_64_while_ipv4_stays_per_address(
    anonymous_client, django_user_model, monkeypatch
):
    from config import views as config_views

    clock = _FakeClock(1000.0)
    monkeypatch.setattr(config_views, "throttle_clock", clock)

    password = get_random_string(16)
    django_user_model.objects.create_user(username="field-user", password=password)
    login_url = reverse("login")

    # Exhaust free attempts from one IPv6 address in 2001:db8:1:2::/64
    for _ in range(5):
        assert (
            anonymous_client.post(
                login_url,
                {"username": "field-user", "password": "wrong"},
                REMOTE_ADDR="2001:db8:1:2::1",
            ).status_code
            == 200
        )

    # Another address in the same /64 shares the counter and is throttled
    same_64_resp = anonymous_client.post(
        login_url,
        {"username": "field-user", "password": password},
        REMOTE_ADDR="2001:db8:1:2:abcd::99",
    )
    assert same_64_resp.status_code == 429

    # Different /64 is unaffected
    other_64_client = anonymous_client.__class__()
    other_64_resp = other_64_client.post(
        login_url,
        {"username": "field-user", "password": password},
        REMOTE_ADDR="2001:db8:1:3::1",
    )
    assert other_64_resp.status_code == 302

    # IPv4 addresses in the same /24 remain independent
    for _ in range(5):
        anonymous_client.post(
            login_url,
            {"username": "field-user", "password": "wrong"},
            REMOTE_ADDR="198.51.100.10",
        )
    assert (
        anonymous_client.post(
            login_url,
            {"username": "field-user", "password": password},
            REMOTE_ADDR="198.51.100.10",
        ).status_code
        == 429
    )
    # IPv4-mapped IPv6 address shares the IPv4 throttle counter
    assert (
        anonymous_client.post(
            login_url,
            {"username": "field-user", "password": password},
            REMOTE_ADDR="::ffff:198.51.100.10",
        ).status_code
        == 429
    )
    ipv4_neighbor_client = anonymous_client.__class__()
    assert (
        ipv4_neighbor_client.post(
            login_url,
            {"username": "field-user", "password": password},
            REMOTE_ADDR="198.51.100.11",
        ).status_code
        == 302
    )
