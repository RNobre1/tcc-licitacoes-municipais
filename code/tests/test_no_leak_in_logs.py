import ast
import io
import logging
from pathlib import Path

import pytest
from django.conf import settings
from django.test import Client, override_settings
from django.urls import reverse

from pricing import views as pricing_views

pytestmark = pytest.mark.django_db

# A valid expected price under D12, so the value is actually parsed and used.
SENTINEL_PRICE = "7.331,42"
# Every rendering of the same value that must never reach a log line.
SENTINEL_FORMS = ("7.331,42", "7331,42", "7331.42")
FORBIDDEN_MAIL_CALLS = frozenset(
    {"send_mail", "send_mass_mail", "mail_admins", "mail_managers", "EmailMessage"}
)


def _assert_no_sentinel_in_logs(caplog, sentinel: str) -> None:
    assert sentinel == SENTINEL_PRICE
    for form in SENTINEL_FORMS:
        for record in caplog.records:
            assert form not in record.getMessage()
            assert form not in str(record.msg)
            assert form not in repr(record.args)
            assert form not in (record.exc_text or "")
        assert form not in caplog.text


def test_screening_search_exception_logs_without_leaking_expected_price(
    logged_in_client, demo_procurements, monkeypatch, caplog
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


def test_decide_post_logs_nothing_with_expected_price(
    logged_in_client, demo_procurements, monkeypatch, caplog
):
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


def test_csrf_referer_failure_logs_warning_without_query_string(caplog):
    csrf_client = Client(enforce_csrf_checks=True)
    referer = f"https://other.ts.net/items/12/screening/?expected_price={SENTINEL_PRICE}"

    with caplog.at_level(0):
        response = csrf_client.post(
            reverse("pricing:decide", args=[1]),
            {"decision": "accept"},
            secure=True,
            HTTP_REFERER=referer,
        )

    assert response.status_code == 403
    csrf_records = [
        record
        for record in caplog.records
        if record.name == "django.security.csrf" and record.levelno == logging.WARNING
    ]
    assert len(csrf_records) == 1
    message = csrf_records[0].getMessage()
    assert "Referer checking failed" in message
    assert "https://other.ts.net/items/12/screening/" in message
    assert "does not match any trusted origins." in message
    assert "expected_price" not in message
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


def test_no_non_test_module_imports_or_calls_django_mail():
    code_dir = Path(__file__).resolve().parent.parent
    violations: list[str] = []

    for path in sorted(code_dir.rglob("*.py")):
        rel_parts = path.relative_to(code_dir).parts
        if rel_parts[0] in {"tests", ".venv"} or "__pycache__" in rel_parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        rel = path.relative_to(code_dir)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "django.core.mail" or alias.name.startswith(
                        "django.core.mail."
                    ):
                        violations.append(f"{rel}:{node.lineno}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if mod == "django.core.mail" or mod.startswith("django.core.mail."):
                    violations.append(f"{rel}:{node.lineno}: from {mod} import ...")
            elif isinstance(node, ast.Call):
                func = node.func
                name = (
                    func.id
                    if isinstance(func, ast.Name)
                    else func.attr
                    if isinstance(func, ast.Attribute)
                    else None
                )
                if name in FORBIDDEN_MAIL_CALLS:
                    violations.append(f"{rel}:{node.lineno}: call {name}()")

    assert not violations, f"Unexpected email usage in non-test modules: {violations}"
