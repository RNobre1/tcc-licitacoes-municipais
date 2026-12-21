import email.message
import http.server
import inspect
import io
import json
import threading
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from ingestion.client import (
    ItemCountMismatchError,
    PncpClient,
    PncpResponseError,
    fetch_item_results,
    fetch_items,
    fetch_publications,
    fetch_purchase,
    parse_retry_after,
    urllib_transport,
)

PNCP_RESPONSES_DIR = Path(__file__).resolve().parent / "api_responses" / "pncp"
CNPJ = "00000000000000"


def _read_json(filename: str):
    return json.loads((PNCP_RESPONSES_DIR / filename).read_text(encoding="utf-8"))


def items_transport(quantity, pages):
    def transport(url, params=None):
        if url.endswith("/quantidade"):
            return 200, quantity
        return 200, pages.get(params["pagina"], [])

    return transport


def test_fetch_publications_walks_pages_until_paginas_restantes_zero():
    page_1 = _read_json("publications_page_1.json")
    page_2 = _read_json("publications_page_2.json")

    calls = []

    def mock_transport(url: str, params: dict | None = None):
        calls.append((url, params))
        if params and params.get("pagina") == 1:
            return 200, page_1
        if params and params.get("pagina") == 2:
            return 200, page_2
        return 404, {"message": "Not found"}

    records = fetch_publications(
        params={"dataInicial": "20261101", "dataFinal": "20261102", "uf": "PA"},
        transport=mock_transport,
        save=False,
    )

    assert len(records) == 2
    assert len(calls) == 2

    assert calls[0][1]["pagina"] == 1
    assert calls[0][1]["tamanhoPagina"] == 50
    assert calls[1][1]["pagina"] == 2
    assert calls[1][1]["tamanhoPagina"] == 50

    # B4: endpoint stored as full path including API prefix, without host
    assert records[0].endpoint == "/api/consulta/v1/contratacoes/publicacao"
    assert records[0].params["pagina"] == 1
    assert records[0].params["tamanhoPagina"] == 50
    assert records[0].payload == page_1
    assert records[0].status_code == 200

    assert records[1].endpoint == "/api/consulta/v1/contratacoes/publicacao"
    assert records[1].params["pagina"] == 2
    assert records[1].params["tamanhoPagina"] == 50
    assert records[1].payload == page_2
    assert records[1].status_code == 200


def test_fetch_publications_raises_on_non_200_status():
    def error_transport(url: str, params: dict | None = None):
        return 500, {"message": "PNCP API temporarily unavailable"}

    with pytest.raises(PncpResponseError) as exc_info:
        fetch_publications(
            params={"dataInicial": "20261101", "dataFinal": "20261102"},
            transport=error_transport,
            save=False,
        )

    assert "500" in str(exc_info.value)
    assert exc_info.value.status == 500


def test_fetch_publications_raises_on_null_or_invalid_payload():
    def null_transport(url: str, params: dict | None = None):
        return 200, None

    with pytest.raises(PncpResponseError) as exc_info:
        fetch_publications(
            params={"dataInicial": "20261101"},
            transport=null_transport,
            save=False,
        )
    assert "payload" in str(exc_info.value).lower()


def test_fetch_publications_returns_empty_list_on_204_on_first_page():
    def no_content_transport(url, params=None):
        return 204, None

    records = fetch_publications(transport=no_content_transport, save=False)
    assert records == []


def test_fetch_publications_raises_on_204_on_later_page():
    def later_204_transport(url, params=None):
        p = params.get("pagina", 1) if params else 1
        if p == 1:
            return 200, {
                "data": [{"numeroControlePNCP": "00000000000000-1-000001/2026"}],
                "totalRegistros": 2,
                "totalPaginas": 2,
                "numeroPagina": 1,
                "paginasRestantes": 1,
            }
        return 204, None

    with pytest.raises(PncpResponseError) as exc_info:
        fetch_publications(transport=later_204_transport, save=False)
    assert exc_info.value.status == 204


def test_fetch_items_reads_quantidade_and_walks_pages():
    items_p1 = _read_json("items_page_1.json")
    items_p2 = _read_json("items_page_2.json")
    quantity = _read_json("items_quantity.json")

    calls = []

    def mock_transport(url: str, params: dict | None = None):
        calls.append((url, params))
        if url.endswith("/quantidade"):
            return 200, quantity
        if params and params.get("pagina") == 1:
            return 200, items_p1
        if params and params.get("pagina") == 2:
            return 200, items_p2
        return 200, []

    records = fetch_items(
        cnpj=CNPJ,
        ano=2026,
        sequencial=1,
        transport=mock_transport,
        save=False,
    )

    assert len(records) == 2
    assert len(calls) == 3  # 1 for quantidade, 2 for pages

    assert calls[0][0].endswith("/compras/2026/1/itens/quantidade")
    assert calls[1][1]["pagina"] == 1
    assert calls[1][1]["tamanhoPagina"] == 500
    assert calls[2][1]["pagina"] == 2
    assert calls[2][1]["tamanhoPagina"] == 500

    # B4: endpoint stored as full path including API prefix, without host
    assert records[0].endpoint == f"/api/pncp/v1/orgaos/{CNPJ}/compras/2026/1/itens"
    assert records[0].params["tamanhoPagina"] == 500
    assert records[0].payload == items_p1
    assert records[1].endpoint == f"/api/pncp/v1/orgaos/{CNPJ}/compras/2026/1/itens"
    assert records[1].params["tamanhoPagina"] == 500
    assert records[1].payload == items_p2

    total_items = sum(len(r.payload) for r in records)
    assert total_items == quantity


def test_fetch_items_raises_when_short_of_quantidade():
    items_p1 = _read_json("items_page_1.json")  # 3 items
    quantity = _read_json("items_quantity.json")  # 6 items

    def short_transport(url: str, params: dict | None = None):
        if url.endswith("/quantidade"):
            return 200, quantity
        if params and params.get("pagina") == 1:
            return 200, items_p1
        # Truncated: page 2 returns empty list, reaching only 3 of 6 items
        return 200, []

    with pytest.raises(ItemCountMismatchError) as exc_info:
        fetch_items(
            cnpj=CNPJ,
            ano=2026,
            sequencial=1,
            transport=short_transport,
            save=False,
        )

    err_msg = str(exc_info.value).lower()
    assert "collected 3" in err_msg
    assert "expected 6" in err_msg


def test_items_over_long_is_an_error():
    page = [{"numeroItem": 1}, {"numeroItem": 2}, {"numeroItem": 3}]
    with pytest.raises(ItemCountMismatchError) as caught:
        fetch_items(CNPJ, 2026, 1, transport=items_transport(4, {1: page, 2: page}), save=False)
    assert "collected 6" in str(caught.value) and "expected 4" in str(caught.value)


def test_the_endpoint_names_the_api_that_answered():
    pub = fetch_publications(
        transport=lambda url, params: (
            200,
            {"data": [], "numeroPagina": 1, "totalPaginas": 1, "paginasRestantes": 0},
        ),
        save=False,
    )
    assert pub[0].endpoint == "/api/consulta/v1/contratacoes/publicacao"
    items = fetch_items(
        CNPJ, 2026, 1, transport=items_transport(1, {1: [{"numeroItem": 1}]}), save=False
    )
    assert items[0].endpoint == f"/api/pncp/v1/orgaos/{CNPJ}/compras/2026/1/itens"


def test_a_body_without_the_envelope_is_an_error_not_a_complete_walk():
    with pytest.raises(PncpResponseError):
        fetch_publications(transport=lambda url, params: (200, {"message": "other"}), save=False)


def test_a_walk_that_never_advances_is_stopped():
    calls = []

    def stuck(url, params):
        calls.append(params["pagina"])
        if len(calls) > 20:
            pytest.fail("still walking after 20 requests")
        return 200, {"data": [], "totalPaginas": 2, "numeroPagina": 1, "paginasRestantes": 1}

    with pytest.raises(PncpResponseError):
        fetch_publications(transport=stuck, save=False)
    assert len(calls) <= 3


def test_fetch_publications_requires_numero_pagina_as_int():
    payload = {
        "data": [],
        "totalPaginas": 1,
        "paginasRestantes": 0,
    }
    with pytest.raises(PncpResponseError) as exc_info:
        fetch_publications(transport=lambda u, p: (200, payload), save=False)
    assert "numeroPagina" in str(exc_info.value)


def test_fetch_publications_requires_total_paginas_as_int():
    payload = {
        "data": [],
        "numeroPagina": 1,
        "paginasRestantes": 0,
    }
    with pytest.raises(PncpResponseError) as exc_info:
        fetch_publications(transport=lambda u, p: (200, payload), save=False)
    assert "totalPaginas" in str(exc_info.value)


def test_fetch_publications_stops_at_hard_page_cap():
    def endless_transport(url, params=None):
        p = params.get("pagina", 1) if params else 1
        return 200, {
            "data": [],
            "numeroPagina": p,
            "totalPaginas": 100000,
            "paginasRestantes": 1,
        }

    with pytest.raises(PncpResponseError) as exc_info:
        fetch_publications(transport=endless_transport, save=False)
    assert "cap" in str(exc_info.value).lower() or "limit" in str(exc_info.value).lower()


def test_fetch_publications_raises_on_count_mismatch_with_total_registros():
    def mismatch_transport(url, params):
        return 200, {
            "data": [{"numeroControlePNCP": "00000000000000-1-000001/2026"}],
            "totalRegistros": 4,
            "totalPaginas": 1,
            "numeroPagina": 1,
            "paginasRestantes": 0,
        }

    with pytest.raises(PncpResponseError) as caught:
        fetch_publications(transport=mismatch_transport, save=False)
    assert "count mismatch" in str(caught.value).lower()


def test_fetch_items_raises_on_duplicate_item_numbers():
    page = [{"numeroItem": 1}, {"numeroItem": 2}, {"numeroItem": 3}]
    with pytest.raises(PncpResponseError) as caught:
        fetch_items(CNPJ, 2026, 1, transport=items_transport(6, {1: page, 2: page}), save=False)
    assert "duplicate" in str(caught.value).lower()


def test_fetch_items_raises_on_non_200_quantity():
    def error_transport(url: str, params: dict | None = None):
        return 503, {"message": "Service Unavailable"}

    with pytest.raises(PncpResponseError) as exc_info:
        fetch_items(
            cnpj=CNPJ,
            ano=2026,
            sequencial=1,
            transport=error_transport,
            save=False,
        )

    assert "503" in str(exc_info.value)
    assert exc_info.value.status == 503


def test_fetch_items_raises_on_non_200_items_page():
    quantity = _read_json("items_quantity.json")

    def error_on_page_transport(url: str, params: dict | None = None):
        if url.endswith("/quantidade"):
            return 200, quantity
        return 500, {"message": "Internal Server Error"}

    with pytest.raises(PncpResponseError) as exc_info:
        fetch_items(
            cnpj=CNPJ,
            ano=2026,
            sequencial=1,
            transport=error_on_page_transport,
            save=False,
        )

    assert "500" in str(exc_info.value)
    assert exc_info.value.status == 500


def test_fetch_items_raises_on_null_or_invalid_items_page():
    quantity = _read_json("items_quantity.json")

    def null_items_transport(url: str, params: dict | None = None):
        if url.endswith("/quantidade"):
            return 200, quantity
        return 200, None

    with pytest.raises(PncpResponseError) as exc_info:
        fetch_items(
            cnpj=CNPJ,
            ano=2026,
            sequencial=1,
            transport=null_items_transport,
            save=False,
        )

    assert "payload" in str(exc_info.value).lower()


def test_pncp_client_instance_and_injected_transport():
    mock_transport = MagicMock(
        return_value=(
            200,
            {"data": [], "numeroPagina": 1, "totalPaginas": 1, "paginasRestantes": 0},
        )
    )
    client = PncpClient(base_url="https://example.test", transport=mock_transport)

    records = client.fetch_publications(params={"pagina": 1}, save=False)
    assert len(records) == 1
    mock_transport.assert_called_once_with(
        "https://example.test/api/consulta/v1/contratacoes/publicacao",
        {"pagina": 1, "tamanhoPagina": 50},
    )


def test_pncp_response_error_carries_status():
    err = PncpResponseError("Gateway timeout", status=504)
    assert err.status == 504


def test_urllib_transport_default_timeout_is_thirty_seconds():
    sig = inspect.signature(urllib_transport)
    assert sig.parameters["timeout"].default == 30.0


def test_urllib_transport_success():
    fake_response = MagicMock()
    fake_response.status = 200
    fake_response.read.return_value = b'{"success": true}'
    fake_response.__enter__.return_value = fake_response

    with patch("urllib.request.urlopen", return_value=fake_response):
        status, data = urllib_transport("https://pncp.gov.br/api/test", {"key": "value"})
        assert status == 200
        assert data == {"success": True}


def test_urllib_transport_http_error():
    fake_error = urllib.error.HTTPError(
        url="https://pncp.gov.br/api/test",
        code=404,
        msg="Not Found",
        hdrs={},
        fp=MagicMock(read=lambda: b'{"error": "not found"}'),
    )

    with patch("urllib.request.urlopen", side_effect=fake_error):
        status, data = urllib_transport("https://pncp.gov.br/api/test")
        assert status == 404
        assert data == {"error": "not found"}


def test_urllib_transport_non_json_body():
    fake_response = MagicMock()
    fake_response.status = 200
    fake_response.read.return_value = b"<html>Bad Gateway</html>"
    fake_response.__enter__.return_value = fake_response

    with patch("urllib.request.urlopen", return_value=fake_response):
        with pytest.raises(PncpResponseError) as exc_info:
            urllib_transport("https://pncp.gov.br/api/test")
        assert "valid json" in str(exc_info.value).lower()


def test_urllib_transport_handles_http_204_no_content():
    class NoContentHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(204)
            self.end_headers()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), NoContentHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/api/consulta/v1/empty"
        status, data = urllib_transport(url)
        assert status == 204
        assert data is None
    finally:
        server.shutdown()
        server.server_close()


def test_urllib_transport_sends_the_path_the_query_and_the_accept_header():
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            seen.append((self.path, self.headers.get("Accept")))
            body = b'{"ok": true}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/api/consulta/v1/x"
        assert urllib_transport(url, {"pagina": 2, "uf": "PA"}) == (200, {"ok": True})
    finally:
        server.shutdown()
        server.server_close()
    assert seen == [("/api/consulta/v1/x?pagina=2&uf=PA", "application/json")]


def test_urllib_transport_times_out():
    class HangingHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            import time

            time.sleep(1.0)
            self.send_response(200)
            self.end_headers()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), HangingHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/timeout"
        with pytest.raises((TimeoutError, urllib.error.URLError)):
            urllib_transport(url, timeout=0.05)
    finally:
        server.shutdown()
        server.server_close()


def test_fetch_item_results_success():
    results = _read_json("item_results.json")
    calls = []

    def mock_transport(url: str, params: dict | None = None):
        calls.append((url, params))
        if "/itens/1/resultados" in url:
            return 200, results
        return 404, {"message": "Not found"}

    record = fetch_item_results(
        cnpj=CNPJ,
        ano=2026,
        sequencial=1,
        numero_item=1,
        transport=mock_transport,
        save=False,
    )

    assert len(calls) == 1
    assert (
        calls[0][0]
        == f"https://pncp.gov.br/api/pncp/v1/orgaos/{CNPJ}/compras/2026/1/itens/1/resultados"
    )
    assert calls[0][1] is None
    assert record.endpoint == f"/api/pncp/v1/orgaos/{CNPJ}/compras/2026/1/itens/1/resultados"
    assert record.params == {}
    assert record.payload == results
    assert record.status_code == 200


def test_fetch_item_results_raises_on_non_200_status():
    def error_transport(url: str, params: dict | None = None):
        return 500, {"message": "Internal Server Error"}

    with pytest.raises(PncpResponseError) as exc_info:
        fetch_item_results(
            cnpj=CNPJ,
            ano=2026,
            sequencial=1,
            numero_item=1,
            transport=error_transport,
            save=False,
        )

    assert "500" in str(exc_info.value)
    assert exc_info.value.status == 500


def test_fetch_item_results_raises_on_invalid_payload():
    def invalid_transport(url: str, params: dict | None = None):
        return 200, {"error": "expected a list"}

    with pytest.raises(PncpResponseError) as exc_info:
        fetch_item_results(
            cnpj=CNPJ,
            ano=2026,
            sequencial=1,
            numero_item=1,
            transport=invalid_transport,
            save=False,
        )

    assert "invalid payload" in str(exc_info.value).lower()


def test_fetch_item_results_handles_204_no_content():
    def no_content_transport(url: str, params: dict | None = None):
        return 204, None

    record = fetch_item_results(
        cnpj=CNPJ,
        ano=2026,
        sequencial=1,
        numero_item=1,
        transport=no_content_transport,
        save=False,
    )
    assert record.status_code == 204
    assert record.payload == []


@pytest.mark.integration
@pytest.mark.django_db
def test_fetch_item_results_saves_record_when_save_is_true():
    from ingestion.models import RawRecord

    results = _read_json("item_results.json")

    def mock_transport(url, params):
        return 200, results

    record = fetch_item_results(
        cnpj=CNPJ,
        ano=2026,
        sequencial=1,
        numero_item=1,
        transport=mock_transport,
        save=True,
    )
    assert record.pk is not None
    saved = RawRecord.objects.get(pk=record.pk)
    assert saved.endpoint == f"/api/pncp/v1/orgaos/{CNPJ}/compras/2026/1/itens/1/resultados"
    assert saved.payload == results


def test_fetch_purchase_success():
    payload = {
        "anoCompra": 2026,
        "sequencialCompra": 1,
        "dataPublicacaoPncp": "2026-10-26T10:00:00",
        "modalidadeId": 6,
        "orgaoEntidade": {"cnpj": CNPJ, "razaoSocial": "Prefeitura Teste"},
        "unidadeOrgao": {"ufSigla": "PA"},
    }
    calls = []

    def mock_transport(url: str, params: dict | None = None):
        calls.append((url, params))
        if "/compras/2026/1" in url:
            return 200, payload
        return 404, {"message": "Not found"}

    record = fetch_purchase(
        cnpj=CNPJ,
        ano=2026,
        sequencial=1,
        transport=mock_transport,
        save=False,
    )

    assert len(calls) == 1
    assert calls[0][0] == f"https://pncp.gov.br/api/consulta/v1/orgaos/{CNPJ}/compras/2026/1"
    assert calls[0][1] is None
    assert record.endpoint == f"/api/consulta/v1/orgaos/{CNPJ}/compras/2026/1"
    assert record.params == {}
    assert record.payload == payload
    assert record.status_code == 200


def test_fetch_purchase_raises_on_non_200():
    def error_transport(url: str, params: dict | None = None):
        return 404, {"message": "Not found"}

    with pytest.raises(PncpResponseError) as exc_info:
        fetch_purchase(
            cnpj=CNPJ,
            ano=2026,
            sequencial=1,
            transport=error_transport,
            save=False,
        )
    assert exc_info.value.status == 404


def test_fetch_purchase_raises_on_invalid_payload():
    def invalid_transport(url: str, params: dict | None = None):
        return 200, "not a dictionary"

    with pytest.raises(PncpResponseError) as exc_info:
        fetch_purchase(
            cnpj=CNPJ,
            ano=2026,
            sequencial=1,
            transport=invalid_transport,
            save=False,
        )
    assert "invalid payload" in str(exc_info.value).lower()


def test_urllib_transport_handles_429_with_retry_after_without_json_decode():
    headers = email.message.Message()
    headers["Retry-After"] = "45"
    fake_error = urllib.error.HTTPError(
        url="https://pncp.gov.br/api/test",
        code=429,
        msg="Too Many Requests",
        hdrs=headers,
        fp=io.BytesIO(b"<html><body>429 Too Many Requests</body></html>"),
    )

    with patch("urllib.request.urlopen", side_effect=fake_error):
        status, data = urllib_transport("https://pncp.gov.br/api/test")
        assert status == 429
        assert isinstance(data, dict)
        assert data.get("retry_after") == 45.0


def test_urllib_transport_handles_429_without_retry_after_without_json_decode():
    headers = email.message.Message()
    fake_error = urllib.error.HTTPError(
        url="https://pncp.gov.br/api/test",
        code=429,
        msg="Too Many Requests",
        hdrs=headers,
        fp=io.BytesIO(b"<html><body>429 Too Many Requests</body></html>"),
    )

    with patch("urllib.request.urlopen", side_effect=fake_error):
        status, data = urllib_transport("https://pncp.gov.br/api/test")
        assert status == 429
        assert isinstance(data, dict)
        assert data.get("retry_after") is None


def test_urllib_transport_handles_non_2xx_html_body_without_raising_json_decode_error():
    headers = email.message.Message()
    fake_error = urllib.error.HTTPError(
        url="https://pncp.gov.br/api/test",
        code=502,
        msg="Bad Gateway",
        hdrs=headers,
        fp=io.BytesIO(b"<html><body>502 Bad Gateway</body></html>"),
    )

    with patch("urllib.request.urlopen", side_effect=fake_error):
        status, data = urllib_transport("https://pncp.gov.br/api/test")
        assert status == 502
        assert isinstance(data, dict)
        assert "502" in str(data.get("error", ""))


def test_parse_retry_after_parses_seconds_and_caps_at_600():
    assert parse_retry_after("15") == 15.0
    assert parse_retry_after("0") == 0.0
    assert parse_retry_after("600") == 600.0
    assert parse_retry_after("601") == 600.0
    assert parse_retry_after("10000") == 600.0


def test_parse_retry_after_rejects_inf_nan_and_negative():
    assert parse_retry_after("inf") is None
    assert parse_retry_after("+inf") is None
    assert parse_retry_after("-inf") is None
    assert parse_retry_after("nan") is None
    assert parse_retry_after("-1") is None
    assert parse_retry_after("-100") is None
    assert parse_retry_after("") is None
    assert parse_retry_after(None) is None
    assert parse_retry_after("invalid") is None


def test_parse_retry_after_parses_http_date():
    import datetime
    import email.utils

    fixed_now = datetime.datetime(2026, 11, 24, 12, 0, 0, tzinfo=datetime.UTC)

    future_dt = fixed_now + datetime.timedelta(seconds=45)
    assert parse_retry_after(email.utils.format_datetime(future_dt), now=fixed_now) == 45.0

    far_future_dt = fixed_now + datetime.timedelta(seconds=1200)
    assert parse_retry_after(email.utils.format_datetime(far_future_dt), now=fixed_now) == 600.0

    past_dt = fixed_now - datetime.timedelta(seconds=30)
    assert parse_retry_after(email.utils.format_datetime(past_dt), now=fixed_now) == 0.0

    # Naive HTTP date without timezone should return None
    assert parse_retry_after("Tue, 24 Nov 2026 12:00:45", now=fixed_now) is None

    # Default now uses current UTC time
    real_future = datetime.datetime.now(datetime.UTC) + datetime.timedelta(seconds=45)
    parsed_real = parse_retry_after(email.utils.format_datetime(real_future))
    assert parsed_real is not None
    assert 40.0 <= parsed_real <= 46.0


def test_urllib_transport_handles_429_with_http_date_and_caps_retry_after():
    import datetime
    import email.utils

    headers_cap = email.message.Message()
    headers_cap["Retry-After"] = "1200"
    err_cap = urllib.error.HTTPError(
        url="https://pncp.gov.br/api/test",
        code=429,
        msg="Too Many Requests",
        hdrs=headers_cap,
        fp=io.BytesIO(b"429"),
    )
    with patch("urllib.request.urlopen", side_effect=err_cap):
        status, data = urllib_transport("https://pncp.gov.br/api/test")
        assert status == 429
        assert data.get("retry_after") == 600.0

    headers_inf = email.message.Message()
    headers_inf["Retry-After"] = "inf"
    err_inf = urllib.error.HTTPError(
        url="https://pncp.gov.br/api/test",
        code=429,
        msg="Too Many Requests",
        hdrs=headers_inf,
        fp=io.BytesIO(b"429"),
    )
    with patch("urllib.request.urlopen", side_effect=err_inf):
        status, data = urllib_transport("https://pncp.gov.br/api/test")
        assert status == 429
        assert data.get("retry_after") is None

    future_dt = datetime.datetime.now(datetime.UTC) + datetime.timedelta(seconds=45)
    headers_date = email.message.Message()
    headers_date["Retry-After"] = email.utils.format_datetime(future_dt)
    err_date = urllib.error.HTTPError(
        url="https://pncp.gov.br/api/test",
        code=429,
        msg="Too Many Requests",
        hdrs=headers_date,
        fp=io.BytesIO(b"429"),
    )
    with patch("urllib.request.urlopen", side_effect=err_date):
        status, data = urllib_transport("https://pncp.gov.br/api/test")
        assert status == 429
        assert data.get("retry_after") is not None
        assert 40.0 <= data["retry_after"] <= 46.0


def test_pncp_response_error_never_embeds_response_payload():
    secret = "SECRET_PNCP_BODY_TOKEN"

    # fetch_publications non-200
    with pytest.raises(PncpResponseError) as exc_pub_status:
        fetch_publications(transport=lambda url, params: (500, {"leak": secret}), save=False)
    assert secret not in str(exc_pub_status.value)
    assert "500" in str(exc_pub_status.value)

    # fetch_publications invalid payload / field types
    for bad_payload in (
        [secret],
        {"data": secret, "paginasRestantes": 0, "numeroPagina": 1, "totalPaginas": 1},
        {"data": [], "paginasRestantes": secret, "numeroPagina": 1, "totalPaginas": 1},
        {"data": [], "paginasRestantes": 0, "numeroPagina": secret, "totalPaginas": 1},
        {"data": [], "paginasRestantes": 0, "numeroPagina": 1, "totalPaginas": secret},
    ):
        with pytest.raises(PncpResponseError) as exc_pub_bad:
            fetch_publications(transport=lambda url, params, p=bad_payload: (200, p), save=False)
        assert secret not in str(exc_pub_bad.value)

    # fetch_items quantity & page errors
    with pytest.raises(PncpResponseError) as exc_qty_status:
        fetch_items(
            CNPJ, 2026, 1, transport=lambda url, params: (502, {"leak": secret}), save=False
        )
    assert secret not in str(exc_qty_status.value)

    with pytest.raises(PncpResponseError) as exc_qty_bad:
        fetch_items(CNPJ, 2026, 1, transport=lambda url, params: (200, secret), save=False)
    assert secret not in str(exc_qty_bad.value)

    with pytest.raises(PncpResponseError) as exc_items_status:
        fetch_items(
            CNPJ,
            2026,
            1,
            transport=lambda url, params: (
                (200, 1) if url.endswith("/quantidade") else (500, {"leak": secret})
            ),
            save=False,
        )
    assert secret not in str(exc_items_status.value)

    for bad_items in ({"leak": secret}, [secret]):
        with pytest.raises(PncpResponseError) as exc_items_bad:
            fetch_items(
                CNPJ,
                2026,
                1,
                transport=lambda url, params, p=bad_items: (
                    (200, 1) if url.endswith("/quantidade") else (200, p)
                ),
                save=False,
            )
        assert secret not in str(exc_items_bad.value)

    # fetch_item_results non-200 and invalid type
    with pytest.raises(PncpResponseError) as exc_res_status:
        fetch_item_results(
            CNPJ,
            2026,
            1,
            1,
            transport=lambda url, params: (500, {"leak": secret}),
            save=False,
        )
    assert secret not in str(exc_res_status.value)

    with pytest.raises(PncpResponseError) as exc_res_bad:
        fetch_item_results(
            CNPJ,
            2026,
            1,
            1,
            transport=lambda url, params: (200, {"leak": secret}),
            save=False,
        )
    assert secret not in str(exc_res_bad.value)

    # fetch_purchase non-200 and invalid type
    with pytest.raises(PncpResponseError) as exc_pur_status:
        fetch_purchase(
            CNPJ, 2026, 1, transport=lambda url, params: (404, {"leak": secret}), save=False
        )
    assert secret not in str(exc_pur_status.value)

    with pytest.raises(PncpResponseError) as exc_pur_bad:
        fetch_purchase(CNPJ, 2026, 1, transport=lambda url, params: (200, [secret]), save=False)
    assert secret not in str(exc_pur_bad.value)
