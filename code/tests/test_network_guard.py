import http.server
import socket
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest

from tests import network_guard
from tests.network_guard import ExternalNetworkBlocked, is_allowed_destination

CODE_DIR = Path(__file__).resolve().parents[1]
PROBE = CODE_DIR / "tests" / "probes" / "probe_swallowed_block.py"

CONFIGURED_NAMES = network_guard.allowed_names_from_environment(
    {"DATABASE_HOST": "db.internal", "QDRANT_URL": "http://qdrant.internal:6333"}
)


@pytest.fixture
def loopback_url():
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = b"ok"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()
    server.server_close()


def test_loopback_server_still_answers_through_httpx(loopback_url):
    response = httpx.get(loopback_url, timeout=2.0, trust_env=False)
    assert response.status_code == 200
    assert response.text == "ok"


def test_loopback_server_still_answers_through_urllib(loopback_url):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(loopback_url, timeout=2.0) as response:
        assert response.read() == b"ok"


def test_pncp_host_is_refused_through_httpx():
    with pytest.raises(httpx.ConnectError, match="External network refused"):
        httpx.get("https://pncp.gov.br/api/pncp/v1/orgaos", timeout=2.0, trust_env=False)
    assert network_guard.take_blocked_attempts() == ["pncp.gov.br"]


def test_pncp_host_is_refused_through_urllib():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with pytest.raises(urllib.error.URLError) as excinfo:
        opener.open("https://pncp.gov.br/", timeout=2.0)
    assert isinstance(excinfo.value.reason, ExternalNetworkBlocked)
    assert network_guard.take_blocked_attempts() == ["pncp.gov.br"]


def test_pncp_host_is_refused_from_a_worker_thread():
    def connect_to_pncp():
        socket.create_connection(("pncp.gov.br", 443), timeout=2.0)

    with ThreadPoolExecutor(max_workers=1) as pool, pytest.raises(ExternalNetworkBlocked):
        pool.submit(connect_to_pncp).result(timeout=5.0)
    assert network_guard.take_blocked_attempts() == ["pncp.gov.br"]


def test_public_address_is_refused_at_connect_without_any_name():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(2.0)
        with pytest.raises(ExternalNetworkBlocked):
            sock.connect(("8.8.8.8", 53))
    assert network_guard.take_blocked_attempts() == ["8.8.8.8"]


def test_a_swallowed_block_still_fails_the_test_that_made_it():
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(PROBE)],
        cwd=CODE_DIR,
        capture_output=True,
        text=True,
        timeout=120,
    )
    output = result.stdout + result.stderr
    assert result.returncode != 0, output
    assert "The test tried the external network" in output
    assert "pncp.gov.br" in output


@pytest.mark.parametrize(
    "host", ["127.0.0.1", "::1", "localhost", "db.internal", "qdrant.internal"]
)
def test_policy_allows_loopback_and_configured_hosts(host):
    assert is_allowed_destination(host, allowed_names=CONFIGURED_NAMES, allowed_ips=frozenset())


@pytest.mark.parametrize("host", ["pncp.gov.br", "8.8.8.8", "10.0.0.5"])
def test_policy_refuses_other_hosts(host):
    assert not is_allowed_destination(host, allowed_names=CONFIGURED_NAMES, allowed_ips=frozenset())


def test_policy_allows_the_addresses_a_configured_name_resolved_to():
    assert is_allowed_destination(
        "10.0.0.5",
        allowed_names=CONFIGURED_NAMES,
        allowed_ips=frozenset({"10.0.0.5"}),
    )


def test_policy_defaults_to_loopback_when_the_environment_names_no_host():
    assert network_guard.allowed_names_from_environment({}) == frozenset({"localhost", "127.0.0.1"})
