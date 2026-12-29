import json
import re
import socket
import threading
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command
from django.test import Client, override_settings
from django.urls import reverse

from pricing import views as pricing_views


class _StaticAssetParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.asset_urls: list[str] = []

    def handle_starttag(self, tag, attrs):
        attr_map = dict(attrs)
        if tag == "link" and attr_map.get("rel") == "stylesheet" and attr_map.get("href"):
            self.asset_urls.append(attr_map["href"])
        elif tag == "script" and attr_map.get("src"):
            self.asset_urls.append(attr_map["src"])


def test_whitenoise_middleware_and_static_root_configured():
    sec_idx = settings.MIDDLEWARE.index("django.middleware.security.SecurityMiddleware")
    wn_idx = settings.MIDDLEWARE.index("whitenoise.middleware.WhiteNoiseMiddleware")
    assert wn_idx == sec_idx + 1
    assert settings.STATIC_ROOT == settings.BASE_DIR / "staticfiles"

    gitignore = (settings.BASE_DIR.parent / ".gitignore").read_text(encoding="utf-8")
    assert "staticfiles/" in gitignore.splitlines()


@pytest.mark.django_db
def test_static_assets_referenced_in_templates_are_served_when_debug_is_false(
    tmp_path, django_user_model, demo_procurements, monkeypatch
):
    monkeypatch.setattr(pricing_views, "search_function", lambda **kwargs: [])
    monkeypatch.setattr(pricing_views, "corpus_info_function", lambda: None)

    with override_settings(DEBUG=False, STATIC_ROOT=str(tmp_path)):
        call_command("collectstatic", "--noinput", verbosity=0)

        client = Client()
        login_resp = client.get(reverse("login"))
        assert login_resp.status_code == 200

        user = django_user_model.objects.create_user(username="field-user")
        client.force_login(user)
        screening_resp = client.get(reverse("pricing:screening", args=[1]))
        assert screening_resp.status_code == 200

        parser = _StaticAssetParser()
        parser.feed(login_resp.content.decode("utf-8"))
        parser.feed(screening_resp.content.decode("utf-8"))

        asset_urls = list(dict.fromkeys(parser.asset_urls))
        assert asset_urls

        for url in asset_urls:
            resp = client.get(url)
            assert resp.status_code == 200, f"GET {url} returned {resp.status_code}"
            content_type = resp.headers.get("Content-Type", "").lower()
            assert any(ct in content_type for ct in ("text/css", "javascript")), (
                f"Unexpected Content-Type for {url}: {content_type!r}"
            )


def test_build_waitress_options_enforces_loopback_proxy_and_non_debug():
    from config.server import build_waitress_options

    opts = build_waitress_options({}, debug=False)
    assert opts["host"] == "127.0.0.1"
    assert opts["port"] == 8000
    assert opts["trusted_proxy"] == "127.0.0.1"
    assert opts["trusted_proxy_count"] == 1
    assert set(opts["trusted_proxy_headers"]) == {"x-forwarded-for", "x-forwarded-proto"}
    assert opts["clear_untrusted_proxy_headers"] is True
    assert opts["max_request_body_size"] == 1048576

    custom_port = build_waitress_options({"APP_PORT": "9001"}, debug=False)
    assert custom_port["port"] == 9001

    with pytest.raises(RuntimeError):
        build_waitress_options({"APP_HOST": "0.0.0.0"}, debug=False)

    with pytest.raises(RuntimeError):
        build_waitress_options({"APP_PORT": "not-a-port"}, debug=False)

    with pytest.raises(RuntimeError):
        build_waitress_options({}, debug=True)


def test_uv_lock_contains_no_paste_or_translogger():
    uv_lock = (Path(__file__).resolve().parent.parent / "uv.lock").read_text(encoding="utf-8")
    package_names = re.findall(r'^name = "([^"]+)"$', uv_lock, flags=re.MULTILINE)
    assert not any("paste" in name.lower() for name in package_names)
    assert not any("translogger" in name.lower() for name in package_names)


def test_makefile_serve_and_env_example_app_port():
    base_dir = Path(__file__).resolve().parent.parent
    makefile = (base_dir / "Makefile").read_text(encoding="utf-8")
    assert re.search(r"^serve:\s*check-deploy\b", makefile, flags=re.MULTILINE)
    assert "collectstatic --noinput" in makefile
    assert "config.server" in makefile

    env_example = (base_dir / ".env.example").read_text(encoding="utf-8")
    assert re.search(r"^APP_PORT=", env_example, flags=re.MULTILINE)


def test_waitress_forwards_real_client_ip_and_scheme_from_trusted_loopback_proxy():
    import waitress

    from config.server import build_waitress_options

    def echo_wsgi(environ, start_response):
        payload = json.dumps(
            {
                "remote_addr": environ.get("REMOTE_ADDR"),
                "url_scheme": environ.get("wsgi.url_scheme"),
            }
        ).encode("utf-8")
        start_response("200 OK", [("Content-Type", "application/json")])
        return [payload]

    options = build_waitress_options({"APP_PORT": "0"}, debug=False)
    server = waitress.create_server(echo_wsgi, **options)
    port = server.effective_port
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2):
            pass

        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/",
            headers={
                "X-Forwarded-For": "203.0.113.7",
                "X-Forwarded-Proto": "https",
            },
        )
        with urllib.request.urlopen(req, timeout=2) as resp:
            assert resp.status == 200
            data = json.loads(resp.read().decode("utf-8"))

        assert data["remote_addr"] == "203.0.113.7"
        assert data["url_scheme"] == "https"

        # (a) Multi-element X-Forwarded-For uses the rightmost element (trusted_proxy_count=1).
        multi_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/",
            headers={
                "X-Forwarded-For": "198.51.100.99, 203.0.113.7",
                "X-Forwarded-Proto": "https",
            },
        )
        with urllib.request.urlopen(multi_req, timeout=2) as resp:
            assert resp.status == 200
            multi_data = json.loads(resp.read().decode("utf-8"))
        assert multi_data["remote_addr"] == "203.0.113.7"

        # (b) Request without X-Forwarded-For keeps REMOTE_ADDR 127.0.0.1.
        direct_req = urllib.request.Request(f"http://127.0.0.1:{port}/")
        with urllib.request.urlopen(direct_req, timeout=2) as resp:
            assert resp.status == 200
            direct_data = json.loads(resp.read().decode("utf-8"))
        assert direct_data["remote_addr"] == "127.0.0.1"
    finally:

        def _stop_server():
            server.task_dispatcher.shutdown()
            server.asyncore.close_all(map=server._map, ignore_all=True)

        server.trigger.pull_trigger(_stop_server)
        thread.join(timeout=2)


def test_waitress_rejects_oversized_request_body():
    import waitress

    from config.server import build_waitress_options

    def ok_wsgi(environ, start_response):
        start_response("200 OK", [("Content-Type", "text/plain")])
        return [b"ok"]

    options = build_waitress_options({"APP_PORT": "0"}, debug=False)
    server = waitress.create_server(ok_wsgi, **options)
    port = server.effective_port
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        oversized = 1048576 + 1
        with socket.create_connection(("127.0.0.1", port), timeout=2) as sock:
            headers = (
                f"POST / HTTP/1.1\r\n"
                f"Host: 127.0.0.1\r\n"
                f"Content-Length: {oversized}\r\n"
                f"Connection: close\r\n"
                f"\r\n"
            ).encode("ascii")
            sock.sendall(headers)
            sock.settimeout(0.2)
            try:
                response_head = sock.recv(4096).decode("latin1")
            except TimeoutError:
                sock.settimeout(2.0)
                sock.sendall(b"x" * oversized)
                response_head = sock.recv(4096).decode("latin1")

        assert response_head.startswith("HTTP/1.1 413")
    finally:

        def _stop_server():
            server.task_dispatcher.shutdown()
            server.asyncore.close_all(map=server._map, ignore_all=True)

        server.trigger.pull_trigger(_stop_server)
        thread.join(timeout=2)


def _started_server(monkeypatch, search):
    """Run `main` with the search and Waitress replaced; return the calls in order."""
    import waitress

    from config import server

    calls = []

    def recorded_search(*args, **kwargs):
        calls.append("search")
        return search()

    monkeypatch.setattr(pricing_views, "search_function", recorded_search)
    monkeypatch.setattr(waitress, "serve", lambda *args, **kwargs: calls.append("serve"))
    with override_settings(DEBUG=False):
        server.main()
    return calls


def test_the_server_answers_only_after_the_first_search(monkeypatch):
    """The first search loads the model and takes some 15 seconds: nobody should wait for it."""
    assert _started_server(monkeypatch, lambda: []) == ["search", "serve"]


def test_the_server_starts_even_when_the_first_search_fails(monkeypatch, capsys):
    def broken():
        raise ConnectionError("qdrant is down")

    assert _started_server(monkeypatch, broken) == ["search", "serve"]
    assert "ConnectionError" in capsys.readouterr().err
