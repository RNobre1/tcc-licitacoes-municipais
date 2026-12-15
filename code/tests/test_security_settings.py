import re
from pathlib import Path

import pytest
from django.conf import settings
from django.test import Client, override_settings
from django.urls import reverse
from django.utils.crypto import get_random_string

from config.environment import load_environment


def test_cookie_secure_flags_follow_debug():
    from config.environment import load_security_environment

    prod = load_security_environment(
        {"CSRF_TRUSTED_ORIGINS": "https://app.tailnet.ts.net"}, debug=False
    )
    assert prod["SESSION_COOKIE_SECURE"] is True
    assert prod["CSRF_COOKIE_SECURE"] is True

    dev = load_security_environment({}, debug=True)
    assert dev["SESSION_COOKIE_SECURE"] is False
    assert dev["CSRF_COOKIE_SECURE"] is False


def test_proxy_ssl_header_setting():
    from config.environment import load_security_environment

    prod = load_security_environment({}, debug=False)
    assert prod["SECURE_PROXY_SSL_HEADER"] == ("HTTP_X_FORWARDED_PROTO", "https")
    assert settings.SECURE_PROXY_SSL_HEADER == ("HTTP_X_FORWARDED_PROTO", "https")


def test_https_origin_post_behind_proxy_header_passes_csrf(db, django_user_model):
    host = "public.example.ts.net"
    password = get_random_string(16)
    django_user_model.objects.create_user(username="field-user", password=password)
    login_url = reverse("login")

    with override_settings(
        DEBUG=False,
        ALLOWED_HOSTS=[host],
        CSRF_TRUSTED_ORIGINS=[],
        SESSION_COOKIE_SECURE=False,
        CSRF_COOKIE_SECURE=False,
    ):
        client = Client(enforce_csrf_checks=True)
        get_resp = client.get(login_url, HTTP_HOST=host, HTTP_X_FORWARDED_PROTO="https")
        assert get_resp.status_code == 200
        csrf_token = client.cookies[settings.CSRF_COOKIE_NAME].value

        ok_resp = client.post(
            login_url,
            {"username": "field-user", "password": password, "csrfmiddlewaretoken": csrf_token},
            HTTP_HOST=host,
            HTTP_ORIGIN=f"https://{host}",
            HTTP_X_FORWARDED_PROTO="https",
        )
        assert ok_resp.status_code == 302

        client_no_proto = Client(enforce_csrf_checks=True)
        client_no_proto.get(login_url, HTTP_HOST=host)
        csrf_token_no_proto = client_no_proto.cookies[settings.CSRF_COOKIE_NAME].value

        rejected_resp = client_no_proto.post(
            login_url,
            {
                "username": "field-user",
                "password": password,
                "csrfmiddlewaretoken": csrf_token_no_proto,
            },
            HTTP_HOST=host,
            HTTP_ORIGIN=f"https://{host}",
        )
        assert rejected_resp.status_code == 403


def test_csrf_trusted_origins_parsed_and_validated():
    from config.environment import load_security_environment

    parsed = load_security_environment(
        {"CSRF_TRUSTED_ORIGINS": "https://a.ts.net, https://b.ts.net:8443"},
        debug=False,
    )
    assert parsed["CSRF_TRUSTED_ORIGINS"] == ["https://a.ts.net", "https://b.ts.net:8443"]

    empty = load_security_environment({"CSRF_TRUSTED_ORIGINS": ""}, debug=False)
    assert empty["CSRF_TRUSTED_ORIGINS"] == []

    for bad_origin in (
        "http://a.ts.net",
        "https://*.ts.net",
        "a.ts.net",
        "https://a.ts.net/",
        "https://a.ts.net/path",
        "https://a.ts.net/path/",
        "https://a.ts.net?q=1",
        "https://",
    ):
        with pytest.raises(RuntimeError) as exc_info:
            load_security_environment({"CSRF_TRUSTED_ORIGINS": bad_origin}, debug=False)
        msg = str(exc_info.value)
        assert "CSRF_TRUSTED_ORIGINS" in msg
        assert bad_origin not in msg


def test_allowed_hosts_rejects_wildcards_when_debug_is_false():
    for bad_hosts in ("*", "localhost,*", ".ts.net", "127.0.0.1, .tailnet.ts.net"):
        with pytest.raises(RuntimeError, match="ALLOWED_HOSTS"):
            load_environment(
                {"SECRET_KEY": "any-valid-key", "DEBUG": "False", "ALLOWED_HOSTS": bad_hosts}
            )

    _, _, empty_hosts, _ = load_environment(
        {"SECRET_KEY": "any-valid-key", "DEBUG": "False", "ALLOWED_HOSTS": ""}
    )
    assert empty_hosts == []


def test_debug_forces_loopback_allowed_hosts_regardless_of_env():
    debug, _, allowed_hosts, _ = load_environment(
        {
            "SECRET_KEY": "any-valid-key",
            "DEBUG": "True",
            "ALLOWED_HOSTS": "public.example.ts.net, *",
        }
    )
    assert debug is True
    assert allowed_hosts == ["127.0.0.1", "localhost", "[::1]"]


def test_hsts_ssl_redirect_and_forwarded_host_settings():
    from config.environment import load_security_environment

    prod = load_security_environment({}, debug=False)
    assert prod["SECURE_HSTS_SECONDS"] == 86400
    assert prod["SECURE_HSTS_INCLUDE_SUBDOMAINS"] is False
    assert prod["SECURE_HSTS_PRELOAD"] is False
    assert prod["SECURE_SSL_REDIRECT"] is False
    assert prod["USE_X_FORWARDED_HOST"] is False

    assert settings.SECURE_HSTS_SECONDS == 86400
    assert settings.SECURE_HSTS_INCLUDE_SUBDOMAINS is False
    assert settings.SECURE_HSTS_PRELOAD is False
    assert settings.SECURE_SSL_REDIRECT is False
    assert settings.USE_X_FORWARDED_HOST is False


def test_all_environment_variables_are_documented_in_env_example():
    base_dir = Path(__file__).resolve().parent.parent
    env_py = (base_dir / "config" / "environment.py").read_text(encoding="utf-8")
    semantic_init = (base_dir / "semantic_index" / "__init__.py").read_text(encoding="utf-8")
    env_example = (base_dir / ".env.example").read_text(encoding="utf-8")

    env_names = set(re.findall(r'\benv\.get\(\s*"([A-Z0-9_]+)"', env_py))
    semantic_names = set(re.findall(r'\bos\.getenv\(\s*"([A-Z0-9_]+)"', semantic_init))
    required_names = env_names | semantic_names
    assert "QDRANT_URL" in required_names
    assert "CSRF_TRUSTED_ORIGINS" in required_names

    defined_in_example = set(re.findall(r"^([A-Z0-9_]+)=", env_example, flags=re.MULTILINE))
    missing = required_names - defined_in_example
    assert not missing, f"Environment variables missing from .env.example: {sorted(missing)}"
