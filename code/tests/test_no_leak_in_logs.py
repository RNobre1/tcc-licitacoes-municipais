import io
import logging

import pytest
from django.conf import settings
from django.test import Client, override_settings
from django.urls import reverse

from pricing import views as pricing_views

pytestmark = pytest.mark.django_db

SENTINEL_PRICE = "7331.42"


def _assert_no_sentinel_in_logs(caplog, sentinel: str) -> None:
    for record in caplog.records:
        assert sentinel not in record.getMessage()
        assert sentinel not in (record.exc_text or "")
    assert sentinel not in caplog.text


def test_screening_search_exception_logs_without_leaking_expected_price(
    logged_in_client, monkeypatch, caplog
):
    def _boom(**kwargs):
        raise RuntimeError("Simulated semantic search failure")

    monkeypatch.setattr(pricing_views, "search_function", _boom)
    monkeypatch.setattr(pricing_views, "corpus_info_function", lambda: None)

    with caplog.at_level(logging.DEBUG):
        response = logged_in_client.get(
            reverse("pricing:screening", args=[1]),
            {"expected_price": SENTINEL_PRICE},
        )

    assert response.status_code == 200
    assert any(
        record.name == "pricing.views" and record.levelno == logging.WARNING
        for record in caplog.records
    )
    _assert_no_sentinel_in_logs(caplog, SENTINEL_PRICE)


def test_decide_post_logs_nothing_with_expected_price(logged_in_client, monkeypatch, caplog):
    monkeypatch.setattr(pricing_views, "search_function", lambda **kwargs: [])
    monkeypatch.setattr(pricing_views, "corpus_info_function", lambda: None)

    with caplog.at_level(logging.DEBUG):
        response = logged_in_client.post(
            reverse("pricing:decide", args=[1]),
            {"decision": "accept", "expected_price": SENTINEL_PRICE},
        )

    assert response.status_code == 200
    _assert_no_sentinel_in_logs(caplog, SENTINEL_PRICE)


def test_unhandled_exception_logs_django_request_without_leaking_expected_price(
    logged_in_client, monkeypatch, caplog
):
    def _boom(item_id):
        raise RuntimeError("Simulated unhandled failure")

    monkeypatch.setattr(pricing_views, "get_item", _boom)
    monkeypatch.setattr(pricing_views, "search_function", lambda **kwargs: [])
    monkeypatch.setattr(pricing_views, "corpus_info_function", lambda: None)

    # Reuse logged_in_client session cookies on a client with raise_request_exception=False.
    error_client = Client(raise_request_exception=False)
    error_client.cookies = logged_in_client.cookies

    with caplog.at_level(logging.DEBUG):
        response = error_client.get(
            reverse("pricing:screening", args=[1]),
            {"expected_price": SENTINEL_PRICE},
        )

    assert response.status_code == 500
    assert any(record.name == "django.request" for record in caplog.records)
    _assert_no_sentinel_in_logs(caplog, SENTINEL_PRICE)


def test_logging_disables_admin_email_handler_and_logs_warnings_in_production():
    assert settings.ADMINS == []
    logging_cfg = settings.LOGGING
    assert logging_cfg.get("disable_existing_loggers") is False

    handlers = logging_cfg.get("handlers", {})
    assert "console" in handlers
    for handler in handlers.values():
        assert handler.get("class") != "django.utils.log.AdminEmailHandler"

    loggers = logging_cfg.get("loggers", {})
    assert loggers.get("django.request", {}).get("level") == "WARNING"
    assert loggers.get("django.security", {}).get("level") == "WARNING"
    assert logging_cfg.get("root", {}).get("level") == "WARNING"


def test_django_request_warning_emits_to_stream_when_debug_is_false(monkeypatch):
    request_logger = logging.getLogger("django.request")
    probe = request_logger.makeRecord(
        "django.request",
        logging.WARNING,
        __file__,
        0,
        "S2 stream emission probe",
        (),
        None,
    )

    with override_settings(DEBUG=False):
        active_stream_handlers = []
        current = request_logger
        while current is not None:
            for handler in current.handlers:
                if (
                    type(handler) is logging.StreamHandler
                    and handler.level <= logging.WARNING
                    and all(flt.filter(probe) for flt in handler.filters)
                ):
                    active_stream_handlers.append(handler)
            if not current.propagate:
                break
            current = current.parent

        assert active_stream_handlers, (
            "No active StreamHandler found along django.request propagation chain with DEBUG=False"
        )

        captured = io.StringIO()
        for handler in active_stream_handlers:
            monkeypatch.setattr(handler, "stream", captured)

        request_logger.warning("S2 stream emission probe")

    assert "S2 stream emission probe" in captured.getvalue()
