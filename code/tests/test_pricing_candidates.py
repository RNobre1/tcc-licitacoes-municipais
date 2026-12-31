from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from pricing.candidates import (
    Candidate,
    build_provenance_url,
    candidate_from_public_item,
)
from pricing.estimation import build_calculation_memo


def test_build_provenance_url_matches_pncp_pattern():
    url = build_provenance_url("00000000000007", 2026, 42)
    assert url == "https://pncp.gov.br/app/editais/00000000000007/2026/42"


def test_candidate_with_awarded_price():
    candidate = Candidate(
        id=1,
        description="Papel sulfite A4",
        unit="pacote",
        quantity=Decimal("100"),
        agency="Prefeitura Municipal",
        date=date(2026, 11, 10),
        provenance="https://pncp.gov.br/app/editais/00000000000001/2026/1",
        similarity=0.92,
        awarded_unit_price=Decimal("25.50"),
        estimated_unit_price=Decimal("30.00"),
        secret_budget=False,
    )
    assert candidate.price == Decimal("25.50")
    assert candidate.is_estimated is False
    assert candidate.price_kind == "awarded"
    assert candidate.usable_calculation_price == Decimal("25.50")
    assert candidate.has_usable_calculation_price is True


def test_candidate_with_estimated_price_only():
    candidate = Candidate(
        id=2,
        description="Papel sulfite A4",
        unit="pacote",
        quantity=Decimal("50"),
        agency="Câmara Municipal",
        date=date(2026, 10, 15),
        provenance="https://pncp.gov.br/app/editais/00000000000002/2026/1",
        similarity=0.88,
        awarded_unit_price=None,
        estimated_unit_price=Decimal("28.00"),
        secret_budget=False,
    )
    assert candidate.price == Decimal("28.00")
    assert candidate.is_estimated is True
    assert candidate.price_kind == "estimated"
    assert candidate.usable_calculation_price is None
    assert candidate.has_usable_calculation_price is False


def test_candidate_with_secret_budget():
    candidate = Candidate(
        id=3,
        description="Papel sulfite A4",
        unit="pacote",
        quantity=Decimal("200"),
        agency="Fundação Teste",
        date=date(2026, 9, 20),
        provenance="https://pncp.gov.br/app/editais/00000000000003/2026/1",
        similarity=0.85,
        awarded_unit_price=None,
        estimated_unit_price=Decimal("0.00"),
        secret_budget=True,
    )
    assert candidate.price is None
    assert candidate.is_estimated is False
    assert candidate.price_kind == "secret_budget"
    assert candidate.usable_calculation_price is None
    assert candidate.has_usable_calculation_price is False


def test_candidate_usable_calculation_price_rejects_awarded_zero():
    """N6: Zero is never a valid awarded price for calculation or display."""
    candidate = Candidate(
        id=4,
        description="Item com homologado zero",
        unit="pacote",
        quantity=Decimal("10"),
        agency="Órgão Fictício",
        date=date(2026, 11, 20),
        awarded_unit_price=Decimal("0.00"),
        estimated_unit_price=None,
        secret_budget=False,
    )
    assert candidate.price is None
    assert candidate.price_kind == "no_price"
    assert candidate.usable_calculation_price is None
    assert candidate.has_usable_calculation_price is False


def test_candidate_from_public_item_builder():
    mock_item = MagicMock()
    mock_item.pk = 101
    mock_item.description = "Caneta esferográfica azul"
    mock_item.unit = "unidade"
    mock_item.quantity = Decimal("500")
    mock_item.agency_name = "Prefeitura Teste"
    mock_item.state = "PA"
    mock_item.published_on = date(2026, 11, 1)
    mock_item.cnpj = "12345678000199"
    mock_item.year = 2026
    mock_item.purchase_sequence = 7
    mock_item.awarded_unit_price = Decimal("1.20")
    mock_item.estimated_unit_price = Decimal("1.50")
    mock_item.secret_budget = False

    candidate = candidate_from_public_item(mock_item, similarity=0.94, item_id=2)
    assert candidate.id == 101
    assert candidate.description == "Caneta esferográfica azul"
    assert candidate.unit == "unidade"
    assert candidate.quantity == Decimal("500")
    assert candidate.agency == "Prefeitura Teste"
    assert candidate.state == "PA"
    assert candidate.date == date(2026, 11, 1)
    assert candidate.source == "PNCP"
    assert candidate.provenance == "https://pncp.gov.br/app/editais/12345678000199/2026/7"
    assert candidate.similarity == 0.94
    assert candidate.price == Decimal("1.20")
    assert candidate.is_estimated is False
    assert candidate.price_kind == "awarded"
    assert candidate.item_id == 2


def test_build_calculation_memo_filters_out_estimated_and_secret_candidates():
    c_awarded = Candidate(
        id=1,
        description="Item A",
        unit="unidade",
        quantity=Decimal("1"),
        agency="Org A",
        date=date(2026, 1, 1),
        awarded_unit_price=Decimal("10.00"),
    )
    c_estimated = Candidate(
        id=2,
        description="Item B",
        unit="unidade",
        quantity=Decimal("1"),
        agency="Org B",
        date=date(2026, 1, 1),
        estimated_unit_price=Decimal("15.00"),
    )
    c_secret = Candidate(
        id=3,
        description="Item C",
        unit="unidade",
        quantity=Decimal("1"),
        agency="Org C",
        date=date(2026, 1, 1),
        secret_budget=True,
    )
    memo = build_calculation_memo([c_awarded, c_estimated, c_secret])
    assert [entry.price for entry in memo.entries] == [Decimal("10.00")]


def test_fetch_awarded_price_on_demand_success():
    from pricing.candidates import fetch_awarded_price_on_demand

    mock_item = MagicMock()
    mock_item.cnpj = "00000000000001"
    mock_item.year = 2026
    mock_item.purchase_sequence = 10
    mock_item.item_number = 3
    mock_item.awarded_unit_price = None

    raw_items_record = MagicMock()
    raw_items_record.endpoint = "/api/pncp/v1/orgaos/00000000000001/compras/2026/10/itens"
    raw_items_record.payload = [{"numeroItem": 3, "temResultado": True}]
    mock_item.raw_records.all.return_value = [raw_items_record]

    result_raw_record = MagicMock()
    result_raw_record.payload = [
        {
            "numeroItem": 3,
            "situacaoCompraItemResultadoNome": "Informado",
            "dataCancelamento": None,
            "valorUnitarioHomologado": 45.50,
        }
    ]

    mock_fetch = MagicMock(return_value=result_raw_record)

    fetch_awarded_price_on_demand(mock_item, fetch_fn=mock_fetch)

    assert mock_fetch.called
    assert mock_item.awarded_unit_price == Decimal("45.50")
    mock_item.save.assert_called_once()
    mock_item.raw_records.add.assert_called_once_with(result_raw_record)


def test_fetch_awarded_price_on_demand_failure_leaves_candidate_estimated():
    from pricing.candidates import fetch_awarded_price_on_demand

    mock_item = MagicMock()
    mock_item.cnpj = "00000000000001"
    mock_item.year = 2026
    mock_item.purchase_sequence = 10
    mock_item.item_number = 3
    mock_item.awarded_unit_price = None
    mock_item.estimated_unit_price = Decimal("50.00")
    mock_item.secret_budget = False

    raw_items_record = MagicMock()
    raw_items_record.endpoint = "/api/pncp/v1/orgaos/00000000000001/compras/2026/10/itens"
    raw_items_record.payload = [{"numeroItem": 3, "temResultado": True}]
    mock_item.raw_records.all.return_value = [raw_items_record]

    mock_fetch = MagicMock(side_effect=TimeoutError("PNCP timed out"))

    # Should not raise exception
    fetch_awarded_price_on_demand(mock_item, fetch_fn=mock_fetch)

    assert mock_item.awarded_unit_price is None
    candidate = candidate_from_public_item(mock_item)
    assert candidate.is_estimated is True
    assert candidate.price == Decimal("50.00")


def test_fetch_awarded_price_on_demand_remembers_failed_fetch_for_five_minutes():
    from django.core.cache import cache

    from pricing.candidates import fetch_awarded_price_on_demand

    item_pk = 98001
    cache.delete(f"pncp_fetch_failed_{item_pk}")
    mock_item = MagicMock()
    mock_item.pk = item_pk
    mock_item.cnpj = "00000000000007"
    mock_item.year = 2026
    mock_item.purchase_sequence = 10
    mock_item.item_number = 3
    mock_item.awarded_unit_price = None

    raw_items_record = MagicMock()
    raw_items_record.endpoint = "/api/pncp/v1/orgaos/00000000000007/compras/2026/10/itens"
    raw_items_record.payload = [{"numeroItem": 3, "temResultado": True}]
    mock_item.raw_records.all.return_value = [raw_items_record]
    mock_fetch = MagicMock(side_effect=TimeoutError("PNCP timed out"))

    fetch_awarded_price_on_demand(mock_item, fetch_fn=mock_fetch)
    fetch_awarded_price_on_demand(mock_item, fetch_fn=mock_fetch)

    assert mock_fetch.call_count == 1
    assert cache.get(f"pncp_fetch_failed_{item_pk}") is True


def test_fetch_awarded_price_on_demand_does_not_cache_failure_on_empty_response():
    """N2: Empty PNCP response must not set failure cache key and must allow immediate retry."""
    from django.core.cache import cache

    from pricing.candidates import fetch_awarded_price_on_demand

    item_pk = 98002
    cache.delete(f"pncp_fetch_failed_{item_pk}")
    mock_item = MagicMock()
    mock_item.pk = item_pk
    mock_item.cnpj = "00000000000007"
    mock_item.year = 2026
    mock_item.purchase_sequence = 10
    mock_item.item_number = 3
    mock_item.awarded_unit_price = None

    raw_items_record = MagicMock()
    raw_items_record.endpoint = "/api/pncp/v1/orgaos/00000000000007/compras/2026/10/itens"
    raw_items_record.payload = [{"numeroItem": 3, "temResultado": True}]
    mock_item.raw_records.all.return_value = [raw_items_record]

    empty_record = MagicMock()
    empty_record.payload = []
    valid_record = MagicMock()
    valid_record.payload = [
        {
            "numeroItem": 3,
            "situacaoCompraItemResultadoNome": "Informado",
            "dataCancelamento": None,
            "valorUnitarioHomologado": 33.00,
        }
    ]
    mock_fetch = MagicMock(side_effect=[empty_record, valid_record])

    fetch_awarded_price_on_demand(mock_item, fetch_fn=mock_fetch)
    assert cache.get(f"pncp_fetch_failed_{item_pk}") is None
    assert mock_item.awarded_unit_price is None

    fetch_awarded_price_on_demand(mock_item, fetch_fn=mock_fetch)
    assert mock_fetch.call_count == 2
    assert mock_item.awarded_unit_price == Decimal("33.00")


def test_fetch_awarded_price_on_demand_skips_when_no_result():
    from pricing.candidates import fetch_awarded_price_on_demand

    mock_item = MagicMock()
    mock_item.item_number = 1
    mock_item.awarded_unit_price = None

    raw_items_record = MagicMock()
    raw_items_record.endpoint = "/api/pncp/v1/orgaos/00000000000001/compras/2026/10/itens"
    raw_items_record.payload = [{"numeroItem": 1, "temResultado": False}]
    mock_item.raw_records.all.return_value = [raw_items_record]

    mock_fetch = MagicMock()
    fetch_awarded_price_on_demand(mock_item, fetch_fn=mock_fetch)
    assert not mock_fetch.called


def test_fetch_awarded_price_on_demand_skips_when_already_has_awarded_price():
    from pricing.candidates import fetch_awarded_price_on_demand

    mock_item = MagicMock()
    mock_item.awarded_unit_price = Decimal("20.00")

    mock_fetch = MagicMock()
    fetch_awarded_price_on_demand(mock_item, fetch_fn=mock_fetch)
    assert not mock_fetch.called


def test_candidate_price_respects_secret_budget_even_when_prices_present():
    """Mutant killer 1: Candidate.price must return None when secret_budget=True."""
    cand = Candidate(
        id=99,
        description="Item sigiloso com preço",
        unit="unidade",
        quantity=Decimal("1"),
        agency="Órgão",
        date=date.today(),
        awarded_unit_price=Decimal("50.00"),
        estimated_unit_price=Decimal("60.00"),
        secret_budget=True,
    )
    assert cand.price is None
    assert cand.price_kind == "secret_budget"
    assert cand.usable_calculation_price is None


def test_candidate_without_price_and_not_secret_budget_is_no_price():
    """N5: Any item without price that is not secret budget gets 'no_price' kind."""
    cand = Candidate(
        id=100,
        description="Item sem preço nenhum",
        unit="unidade",
        quantity=Decimal("1"),
        agency="Órgão",
        date=date.today(),
        awarded_unit_price=None,
        estimated_unit_price=None,
        secret_budget=False,
    )
    assert cand.price is None
    assert cand.price_kind == "no_price"
    assert cand.usable_calculation_price is None


def test_fetch_awarded_price_on_demand_uses_short_timeout(monkeypatch):
    """Mutant killer 4: fetch_awarded_price_on_demand passes timeout=2.0 (not 20.0)."""
    import httpx

    from pricing import candidates
    from pricing.candidates import fetch_awarded_price_on_demand

    recorded_timeouts: list[dict[str, float] | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        recorded_timeouts.append(request.extensions.get("timeout"))
        return httpx.Response(204)

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(candidates, "_PNCP_HTTP_CLIENT", mock_client)

    mock_pi = MagicMock()
    mock_pi.cnpj = "00000000000001"
    mock_pi.year = 2026
    mock_pi.purchase_sequence = 1
    mock_pi.item_number = 1
    mock_pi.awarded_unit_price = None

    raw_rec = MagicMock()
    raw_rec.endpoint = "/compras/2026/1/itens"
    raw_rec.payload = [{"numeroItem": 1, "temResultado": True}]
    mock_pi.raw_records.all.return_value = [raw_rec]

    try:
        fetch_awarded_price_on_demand(mock_pi)
        assert recorded_timeouts == [{"connect": 2.0, "read": 2.0, "write": 2.0, "pool": 2.0}]
    finally:
        mock_client.close()


def test_fetch_awarded_price_on_demand_selects_valid_result_skipping_cancelled():
    """B2: A cancelled result at 99 ahead of an informed one at 10 must store 10."""
    from pricing.candidates import fetch_awarded_price_on_demand

    mock_item = MagicMock()
    mock_item.cnpj = "00000000000001"
    mock_item.year = 2026
    mock_item.purchase_sequence = 1
    mock_item.item_number = 1
    mock_item.awarded_unit_price = None

    raw_rec = MagicMock()
    raw_rec.endpoint = "/compras/2026/1/itens"
    raw_rec.payload = [{"numeroItem": 1, "temResultado": True}]
    mock_item.raw_records.all.return_value = [raw_rec]

    cancelled_then_informed = [
        {
            "numeroItem": 1,
            "situacaoCompraItemResultadoNome": "Informado",
            "dataCancelamento": "2026-05-01T10:00:00",
            "valorUnitarioHomologado": 99.00,
        },
        {
            "numeroItem": 1,
            "situacaoCompraItemResultadoNome": "Informado",
            "dataCancelamento": None,
            "valorUnitarioHomologado": 10.00,
        },
    ]

    class FakeRecord:
        payload = cancelled_then_informed

    def fake_fetch(**kwargs):
        return FakeRecord()

    fetch_awarded_price_on_demand(mock_item, fetch_fn=fake_fetch)
    assert mock_item.awarded_unit_price == Decimal("10")


def test_pncp_http_client_is_thread_safe_singleton_with_bounded_pool(monkeypatch):
    import http.server
    import threading
    from concurrent.futures import ThreadPoolExecutor

    import httpx

    from pricing import candidates

    recorded_limits: list[httpx.Limits] = []
    real_limits = httpx.Limits

    def spy_limits(*args, **kwargs):
        lim = real_limits(*args, **kwargs)
        recorded_limits.append(lim)
        return lim

    monkeypatch.setattr(httpx, "Limits", spy_limits)
    monkeypatch.setattr(candidates, "_PNCP_HTTP_CLIENT", None)

    with ThreadPoolExecutor(max_workers=4) as executor:
        clients = list(executor.map(lambda _: candidates.get_pncp_http_client(), range(12)))

    first = clients[0]
    lock = threading.Lock()
    server_hits = 0
    two_held = threading.Event()
    release = threading.Event()

    class HoldingHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            nonlocal server_hits
            with lock:
                server_hits += 1
                if server_hits == 2:
                    two_held.set()
            if self.path == "/hold":
                release.wait(timeout=5.0)
            body = b"[]"
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), HoldingHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        assert all(c is first for c in clients)
        assert len(recorded_limits) == 1
        assert recorded_limits[0].max_connections == 2
        assert recorded_limits[0].max_keepalive_connections == 2
        assert recorded_limits[0].keepalive_expiry == candidates.PNCP_HTTP_KEEPALIVE_EXPIRY_SECONDS
        assert 5.0 < candidates.PNCP_HTTP_KEEPALIVE_EXPIRY_SECONDS <= 30.0

        # Behavioral check: hold 2 real connections on the singleton pool; 3rd must hit PoolTimeout.
        with ThreadPoolExecutor(max_workers=2) as holders:
            f1 = holders.submit(first.get, f"{base_url}/hold", timeout=5.0)
            f2 = holders.submit(first.get, f"{base_url}/hold", timeout=5.0)
            assert two_held.wait(timeout=2.0)

            import pytest

            with pytest.raises(httpx.PoolTimeout):
                first.get(f"{base_url}/overflow", timeout=httpx.Timeout(2.0, pool=0.05))
            assert server_hits == 2

            release.set()
            assert f1.result(timeout=2.0).status_code == 200
            assert f2.result(timeout=2.0).status_code == 200

        # Pool slots are reusable once released.
        assert first.get(f"{base_url}/after", timeout=2.0).status_code == 200
        assert server_hits == 3
    finally:
        release.set()
        candidates._reset_pncp_http_client()
        server.shutdown()
        server.server_close()


def test_fetch_item_results_network_reuses_client_and_parses_payload(monkeypatch):
    import httpx

    from pricing import candidates

    requested_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        assert request.headers.get("Accept") == "application/json"
        return httpx.Response(
            200,
            json=[
                {
                    "numeroItem": 1,
                    "situacaoCompraItemResultadoNome": "Informado",
                    "dataCancelamento": None,
                    "valorUnitarioHomologado": 12.34,
                }
            ],
        )

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(candidates, "_PNCP_HTTP_CLIENT", mock_client)

    try:
        item1 = MagicMock(cnpj="00000000000007", year=2026, purchase_sequence=10, item_number=1)
        item2 = MagicMock(cnpj="00000000000007", year=2026, purchase_sequence=11, item_number=2)

        r1 = candidates.fetch_item_results_network(item1, timeout=2.0)
        r2 = candidates.fetch_item_results_network(item2, timeout=2.0)

        assert len(requested_urls) == 2
        assert r1.status_code == 200 and r1.payload[0]["valorUnitarioHomologado"] == 12.34
        assert r2.status_code == 200 and r2.payload[0]["valorUnitarioHomologado"] == 12.34
        assert candidates.get_pncp_http_client() is mock_client
    finally:
        mock_client.close()


def test_fetch_item_results_network_retries_once_on_stale_socket_error(monkeypatch):
    import httpx
    import pytest

    from pricing import candidates

    for exc_cls in (httpx.RemoteProtocolError, httpx.ReadError):
        attempts = 0

        def handler(request: httpx.Request, cls=exc_cls) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise cls("stale keep-alive socket", request=request)
            return httpx.Response(
                200,
                json=[
                    {
                        "numeroItem": 1,
                        "situacaoCompraItemResultadoNome": "Informado",
                        "dataCancelamento": None,
                        "valorUnitarioHomologado": 42.10,
                    }
                ],
            )

        mock_client = httpx.Client(transport=httpx.MockTransport(handler))
        monkeypatch.setattr(candidates, "_PNCP_HTTP_CLIENT", mock_client)
        try:
            item = MagicMock(cnpj="00000000000007", year=2026, purchase_sequence=20, item_number=1)
            rec = candidates.fetch_item_results_network(item, timeout=2.0)
            assert attempts == 2
            assert rec.payload[0]["valorUnitarioHomologado"] == 42.10
        finally:
            mock_client.close()

        attempts_always_fail = 0

        def always_fail(request: httpx.Request, cls=exc_cls) -> httpx.Response:
            nonlocal attempts_always_fail
            attempts_always_fail += 1
            raise cls("broken socket", request=request)

        failing_client = httpx.Client(transport=httpx.MockTransport(always_fail))
        monkeypatch.setattr(candidates, "_PNCP_HTTP_CLIENT", failing_client)
        try:
            item = MagicMock(cnpj="00000000000007", year=2026, purchase_sequence=21, item_number=1)
            with pytest.raises(exc_cls):
                candidates.fetch_item_results_network(item, timeout=2.0)
            assert attempts_always_fail == 2
        finally:
            failing_client.close()


def test_fetch_awarded_price_on_demand_never_retries_timeout_and_caches_failure(monkeypatch):
    import httpx
    from django.core.cache import cache

    from pricing import candidates

    for idx, exc_cls in enumerate((httpx.ReadTimeout, httpx.ConnectTimeout)):
        item_pk = 98100 + idx
        cache.delete(f"pncp_fetch_failed_{item_pk}")
        attempts = 0

        def handler(request: httpx.Request, cls=exc_cls) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            raise cls("timed out", request=request)

        mock_client = httpx.Client(transport=httpx.MockTransport(handler))
        monkeypatch.setattr(candidates, "_PNCP_HTTP_CLIENT", mock_client)
        try:
            mock_item = MagicMock()
            mock_item.pk = item_pk
            mock_item.cnpj = "00000000000007"
            mock_item.year = 2026
            mock_item.purchase_sequence = 30 + idx
            mock_item.item_number = 1
            mock_item.awarded_unit_price = None

            raw_rec = MagicMock()
            raw_rec.endpoint = "/compras/2026/30/itens"
            raw_rec.payload = [{"numeroItem": 1, "temResultado": True}]
            mock_item.raw_records.all.return_value = [raw_rec]

            candidates.fetch_awarded_price_on_demand(mock_item, timeout=2.0)

            assert attempts == 1
            assert mock_item.awarded_unit_price is None
            assert cache.get(f"pncp_fetch_failed_{item_pk}") is True
        finally:
            cache.delete(f"pncp_fetch_failed_{item_pk}")
            mock_client.close()


def test_fetch_awarded_price_on_demand_does_not_log_response_bodies(monkeypatch, caplog):
    import logging

    import httpx
    from django.core.cache import cache

    from pricing import candidates

    item_pk = 98200
    cache.delete(f"pncp_fetch_failed_{item_pk}")
    secret_sentinel = "SENSITIVE_PNCP_BODY_TOKEN_98765"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text=secret_sentinel)

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(candidates, "_PNCP_HTTP_CLIENT", mock_client)
    try:
        mock_item = MagicMock()
        mock_item.pk = item_pk
        mock_item.cnpj = "00000000000007"
        mock_item.year = 2026
        mock_item.purchase_sequence = 40
        mock_item.item_number = 1
        mock_item.awarded_unit_price = None

        raw_rec = MagicMock()
        raw_rec.endpoint = "/compras/2026/40/itens"
        raw_rec.payload = [{"numeroItem": 1, "temResultado": True}]
        mock_item.raw_records.all.return_value = [raw_rec]

        with caplog.at_level(logging.DEBUG):
            candidates.fetch_awarded_price_on_demand(mock_item, timeout=2.0)

        assert secret_sentinel not in caplog.text
        assert cache.get(f"pncp_fetch_failed_{item_pk}") is True
    finally:
        cache.delete(f"pncp_fetch_failed_{item_pk}")
        mock_client.close()


@pytest.mark.django_db
def test_fetch_awarded_price_on_demand_pool_timeout_with_real_server_is_not_cached(
    monkeypatch,
):
    import http.server
    import json
    import threading
    from concurrent.futures import ThreadPoolExecutor

    import httpx
    from django.core.cache import cache

    import ingestion.client
    from pricing import candidates

    item_pk = 98300
    cache.delete(f"pncp_fetch_failed_{item_pk}")

    lock = threading.Lock()
    held_hits = 0
    two_held = threading.Event()
    release = threading.Event()

    class PoolContentionHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            nonlocal held_hits
            if self.path == "/hold":
                with lock:
                    held_hits += 1
                    if held_hits == 2:
                        two_held.set()
                release.wait(timeout=5.0)
                body = b"[]"
            else:
                body = json.dumps(
                    [
                        {
                            "numeroItem": 1,
                            "situacaoCompraItemResultadoNome": "Informado",
                            "dataCancelamento": None,
                            "valorUnitarioHomologado": 44.00,
                        }
                    ]
                ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), PoolContentionHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    real_client = httpx.Client(
        limits=httpx.Limits(max_connections=2, max_keepalive_connections=2, keepalive_expiry=15.0),
        timeout=2.0,
        http2=False,
    )
    monkeypatch.setattr(candidates, "_PNCP_HTTP_CLIENT", real_client)
    monkeypatch.setattr(ingestion.client, "DEFAULT_PNCP_BASE_URL", base_url)

    mock_item = MagicMock()
    mock_item.pk = item_pk
    mock_item.cnpj = "00000000000007"
    mock_item.year = 2026
    mock_item.purchase_sequence = 50
    mock_item.item_number = 1
    mock_item.awarded_unit_price = None
    raw_rec = MagicMock()
    raw_rec.endpoint = "/compras/2026/50/itens"
    raw_rec.payload = [{"numeroItem": 1, "temResultado": True}]
    mock_item.raw_records.all.return_value = [raw_rec]

    try:
        with ThreadPoolExecutor(max_workers=2) as holders:
            f1 = holders.submit(real_client.get, f"{base_url}/hold", timeout=5.0)
            f2 = holders.submit(real_client.get, f"{base_url}/hold", timeout=5.0)
            assert two_held.wait(timeout=2.0)

            candidates.fetch_awarded_price_on_demand(mock_item, timeout=0.05)

            assert mock_item.awarded_unit_price is None
            assert candidates.is_fetch_failure_cached(mock_item) is False

            release.set()
            assert f1.result(timeout=2.0).status_code == 200
            assert f2.result(timeout=2.0).status_code == 200

        # Subsequent open succeeds immediately because no 5-min failure was cached.
        candidates.fetch_awarded_price_on_demand(mock_item, timeout=2.0)
        assert mock_item.awarded_unit_price == Decimal("44")
    finally:
        release.set()
        cache.delete(f"pncp_fetch_failed_{item_pk}")
        real_client.close()
        server.shutdown()
        server.server_close()


def test_fetch_item_results_network_delegates_to_pncp_client_contract(monkeypatch):
    import httpx
    import pytest

    from ingestion.client import PncpClient, PncpResponseError
    from pricing import candidates

    delegated_calls: list[tuple[tuple, dict]] = []
    original_fetch_item_results = PncpClient.fetch_item_results

    def spy_fetch_item_results(self, *args, **kwargs):
        delegated_calls.append((args, kwargs))
        return original_fetch_item_results(self, *args, **kwargs)

    monkeypatch.setattr(PncpClient, "fetch_item_results", spy_fetch_item_results)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/1/resultados"):
            return httpx.Response(204)
        if request.url.path.endswith("/2/resultados"):
            return httpx.Response(200, text="{not-json")
        return httpx.Response(500, text="SECRET_BODY_SHOULD_NOT_LEAK")

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(candidates, "_PNCP_HTTP_CLIENT", mock_client)
    try:
        item_204 = MagicMock(cnpj="00000000000007", year=2026, purchase_sequence=60, item_number=1)
        rec = candidates.fetch_item_results_network(item_204, timeout=2.0)
        assert rec.status_code == 204
        assert rec.payload == []
        assert len(delegated_calls) == 1
        assert delegated_calls[0][1]["save"] is False

        item_bad_json = MagicMock(
            cnpj="00000000000007", year=2026, purchase_sequence=60, item_number=2
        )
        with pytest.raises(PncpResponseError) as exc_json:
            candidates.fetch_item_results_network(item_bad_json, timeout=2.0)
        assert exc_json.value.status == 200

        item_500 = MagicMock(cnpj="00000000000007", year=2026, purchase_sequence=60, item_number=3)
        with pytest.raises(PncpResponseError) as exc_500:
            candidates.fetch_item_results_network(item_500, timeout=2.0)
        assert exc_500.value.status == 500
        assert "SECRET_BODY_SHOULD_NOT_LEAK" not in str(exc_500.value)
    finally:
        mock_client.close()
