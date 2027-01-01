"""TDD tests for screening pagination (20 per page, up to 5 pages) and awarded-only filter."""

import datetime
import re
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from django.contrib.staticfiles import finders
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from ingestion.models import PublicItem, RawRecord
from pricing import views
from pricing.candidates import Candidate
from pricing.models import ScreeningDecision, ScreeningDecisionEvent, ScreeningPresentation
from pricing.search_outcome import OUTCOME_SENTENCES, SearchOutcome
from semantic_index.search import ScoredPublicItem
from tests.test_out_of_list_accepted import (
    _assert_unique_ids_and_safe_html,
    _make_item,
    _make_public_item,
)

pytestmark = pytest.mark.django_db


def _make_candidates(
    count: int,
    *,
    start_id: int = 50000,
    awarded: Decimal | None = Decimal("15.00"),
    estimated: Decimal | None = Decimal("18.00"),
    secret_budget: bool = False,
    item_id: int = 1,
) -> list[Candidate]:
    return [
        Candidate(
            id=start_id + i,
            description=f"Candidato paginado {i + 1}",
            unit="pacote",
            quantity=Decimal("10"),
            agency="Órgão fictício",
            date=datetime.date(2026, 11, 20),
            awarded_unit_price=awarded,
            estimated_unit_price=estimated,
            secret_budget=secret_budget,
            similarity=max(0.50, 0.99 - i * 0.002),
            item_id=item_id,
        )
        for i in range(count)
    ]


def _stub_corpus(monkeypatch, *, count: int = 100) -> None:
    window_start, window_end = views.get_screening_date_window()
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(
            indexed_items_count=count,
            start_date=window_start,
            end_date=window_end,
            is_partial=False,
            db_items_count=count,
        ),
    )


def _stub_search(monkeypatch, pool: list, recorded_limits: list[int] | None = None) -> None:
    def fake_search(*, query, date_window, limit):
        if recorded_limits is not None:
            recorded_limits.append(limit)
        return pool[:limit]

    monkeypatch.setattr(views, "search_function", fake_search)
    _stub_corpus(monkeypatch, count=max(len(pool), 1))


def _extract_pagination_links(html: str) -> dict[str, str]:
    nav_match = re.search(
        r'<nav[^>]*class="[^"]*screening-pagination[^"]*"[^>]*>(.*?)</nav>',
        html,
        re.S,
    )
    if nav_match is None:
        return {}
    nav_html = nav_match.group(1)
    links: dict[str, str] = {}
    for href, label in re.findall(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', nav_html, re.S):
        clean_label = " ".join(re.sub(r"<[^>]+>", "", label).split())
        links[clean_label] = href.replace("&amp;", "&")
    return links


def _make_pending_public_item(
    pk: int,
    *,
    estimated: str = "28.00",
    awarded: str | None = None,
    has_result: bool = True,
    secret_budget: bool = False,
) -> PublicItem:
    today = datetime.date.today()
    pi = PublicItem.objects.create(
        id=pk,
        cnpj=f"{pk:014d}",
        year=today.year,
        purchase_sequence=pk,
        item_number=1,
        description=f"Papel A4 pendente {pk}",
        unit="pacote",
        unit_normalized="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal(estimated),
        awarded_unit_price=Decimal(awarded) if awarded is not None else None,
        has_result=has_result,
        secret_budget=secret_budget,
        published_on=today - datetime.timedelta(days=5),
        agency_name="Prefeitura Fictícia",
        agency_cnpj=f"{pk:014d}",
        state="PA",
        modality=6,
        item_kind="material",
    )
    if has_result:
        raw = RawRecord.objects.create(
            endpoint=f"/api/pncp/v1/orgaos/{pi.cnpj}/compras/{pi.year}/{pi.purchase_sequence}/itens",
            fetched_at=timezone.now(),
            payload=[{"numeroItem": 1, "temResultado": True}],
            status_code=200,
        )
        pi.raw_records.add(raw)
    return pi


# --- Pagination tests -----------------------------------------------------------------------


def test_page_1_preserves_n6_limit_20_and_shows_next_page_link_when_full(client, monkeypatch):
    item = _make_item()
    pool = _make_candidates(45, item_id=item.id)
    recorded_limits: list[int] = []
    _stub_search(monkeypatch, pool, recorded_limits=recorded_limits)

    response = client.get(reverse("pricing:screening", args=[item.id]))
    assert response.status_code == 200
    assert recorded_limits == [20]
    assert [c.id for c in response.context["candidates"]] == [c.id for c in pool[:20]]
    assert response.context["current_page"] == 1
    assert response.context["has_previous_page"] is False
    assert response.context["has_next_page"] is True

    html = response.content.decode()
    _assert_unique_ids_and_safe_html(html)
    links = _extract_pagination_links(html)
    assert "Voltar aos preços anteriores" not in links
    assert "Mais preços deste item" in links
    assert parse_qs(urlparse(links["Mais preços deste item"]).query) == {"page": ["2"]}


def test_page_1_with_fewer_than_20_results_omits_pagination_nav(client, monkeypatch):
    item = _make_item()
    pool = _make_candidates(12, item_id=item.id)
    _stub_search(monkeypatch, pool)

    response = client.get(reverse("pricing:screening", args=[item.id]))
    assert response.status_code == 200
    assert response.context["has_previous_page"] is False
    assert response.context["has_next_page"] is False
    assert "screening-pagination" not in response.content.decode()


def test_page_2_returns_candidates_21_to_40_with_both_nav_links_and_range_note(client, monkeypatch):
    item = _make_item()
    pool = _make_candidates(45, item_id=item.id)
    _stub_search(monkeypatch, pool)

    response = client.get(reverse("pricing:screening", args=[item.id]), {"page": "2"})
    assert response.status_code == 200
    assert [c.id for c in response.context["candidates"]] == [c.id for c in pool[20:40]]
    assert response.context["current_page"] == 2
    assert response.context["has_previous_page"] is True
    assert response.context["has_next_page"] is True

    html = response.content.decode()
    _assert_unique_ids_and_safe_html(html)
    assert "Preços 21 a 40 mais parecidos, em compras publicadas no PNCP" in html
    links = _extract_pagination_links(html)
    assert "Voltar aos preços anteriores" in links
    assert "Mais preços deste item" in links
    # The plain first page says fresh=1: the bare address would resume the last search.
    assert parse_qs(urlparse(links["Voltar aos preços anteriores"]).query) == {"fresh": ["1"]}
    assert parse_qs(urlparse(links["Mais preços deste item"]).query) == {"page": ["3"]}


def test_partial_last_page_shows_remaining_items_without_next_link(client, monkeypatch):
    item = _make_item()
    pool = _make_candidates(45, item_id=item.id)
    _stub_search(monkeypatch, pool)

    response = client.get(reverse("pricing:screening", args=[item.id]), {"page": "3"})
    assert response.status_code == 200
    assert [c.id for c in response.context["candidates"]] == [c.id for c in pool[40:45]]
    assert response.context["current_page"] == 3
    assert response.context["has_previous_page"] is True
    assert response.context["has_next_page"] is False

    html = response.content.decode()
    assert "Preços 41 a 45 mais parecidos, em compras publicadas no PNCP" in html
    links = _extract_pagination_links(html)
    assert parse_qs(urlparse(links["Voltar aos preços anteriores"]).query) == {"page": ["2"]}
    assert "Mais preços deste item" not in links


def test_page_5_is_hard_cap_and_out_of_range_or_invalid_pages_clamp_safely(client, monkeypatch):
    item = _make_item()
    pool = _make_candidates(130, item_id=item.id)
    _stub_search(monkeypatch, pool)

    assert views.MAX_SCREENING_PAGES == 5

    res_p5 = client.get(reverse("pricing:screening", args=[item.id]), {"page": "5"})
    assert res_p5.status_code == 200
    assert res_p5.context["current_page"] == 5
    assert [c.id for c in res_p5.context["candidates"]] == [c.id for c in pool[80:100]]
    assert res_p5.context["has_next_page"] is False
    assert "Mais preços deste item" not in _extract_pagination_links(res_p5.content.decode())

    res_p99 = client.get(reverse("pricing:screening", args=[item.id]), {"page": "99"})
    assert res_p99.status_code == 200
    assert res_p99.context["current_page"] == 5
    assert [c.id for c in res_p99.context["candidates"]] == [c.id for c in pool[80:100]]

    for bad_page in ("0", "-3", "abc", ""):
        res_bad = client.get(reverse("pricing:screening", args=[item.id]), {"page": bad_page})
        assert res_bad.status_code == 200
        assert res_bad.context["current_page"] == 1
        assert [c.id for c in res_bad.context["candidates"]] == [c.id for c in pool[:20]]


def test_empty_page_2_when_corpus_has_exactly_20_shows_honest_message_and_back_link(
    client, monkeypatch
):
    item = _make_item()
    pool = _make_candidates(20, item_id=item.id)
    _stub_search(monkeypatch, pool)

    response = client.get(reverse("pricing:screening", args=[item.id]), {"page": "2"})
    assert response.status_code == 200
    assert response.context["candidates"] == []
    assert response.context["has_previous_page"] is True
    assert response.context["has_next_page"] is False

    html = response.content.decode()
    assert "Não há mais preços candidatos nesta página." in html
    assert OUTCOME_SENTENCES[SearchOutcome.NO_MATCH] not in html
    links = _extract_pagination_links(html)
    assert "Voltar aos preços anteriores" in links


def test_page_2_fetches_pncp_prices_only_for_page_2_candidates(client, monkeypatch):
    cache.clear()
    item = _make_item()
    public_items = [_make_pending_public_item(61000 + i) for i in range(40)]
    scored = [
        ScoredPublicItem(item=pi, score=0.95 - i * 0.005) for i, pi in enumerate(public_items)
    ]
    _stub_search(monkeypatch, scored)

    fetched_pks: list[int] = []

    def fake_fetch(public_item, timeout=2.0, fetch_fn=None):
        fetched_pks.append(public_item.pk)
        return RawRecord(
            endpoint=f"/api/pncp/v1/orgaos/{public_item.cnpj}/compras/{public_item.year}/{public_item.purchase_sequence}/itens/1/resultados",
            fetched_at=timezone.now(),
            payload=[
                {"valorUnitarioHomologado": 19.50, "situacaoCompraItemResultadoNome": "Informado"}
            ],
            status_code=200,
        )

    monkeypatch.setattr(views, "fetch_item_results_network", fake_fetch)

    response = client.get(reverse("pricing:screening", args=[item.id]), {"page": "2"})
    assert response.status_code == 200
    page_1_pks = {pi.pk for pi in public_items[:20]}
    page_2_pks = {pi.pk for pi in public_items[20:40]}
    assert fetched_pks
    assert set(fetched_pks).issubset(page_2_pks)
    assert set(fetched_pks).isdisjoint(page_1_pks)


def test_pagination_and_query_reset_preserve_query_expected_price_and_filter(client, monkeypatch):
    item = _make_item()
    pool = _make_candidates(60, item_id=item.id)
    _stub_search(monkeypatch, pool)

    response = client.get(
        reverse("pricing:screening", args=[item.id]),
        {
            "query": "papel reciclado A4",
            "expected_price": "15,50",
            "awarded_only": "1",
            "page": "2",
        },
    )
    assert response.status_code == 200
    html = response.content.decode()
    links = _extract_pagination_links(html)

    prev_qs = parse_qs(urlparse(links["Voltar aos preços anteriores"]).query)
    next_qs = parse_qs(urlparse(links["Mais preços deste item"]).query)
    assert prev_qs == {
        "query": ["papel reciclado A4"],
        "expected_price": ["15,50"],
        "awarded_only": ["1"],
    }
    assert next_qs == {
        "query": ["papel reciclado A4"],
        "expected_price": ["15,50"],
        "awarded_only": ["1"],
        "page": ["3"],
    }

    reset_match = re.search(
        r'<p class="query-reset-link">\s*<a href="([^"]+)"[^>]*>Voltar ao texto do item</a>',
        html,
    )
    assert reset_match is not None
    reset_qs = parse_qs(urlparse(reset_match.group(1).replace("&amp;", "&")).query)
    assert reset_qs == {"expected_price": ["15,50"], "awarded_only": ["1"]}


def test_page_2_records_presentation_with_real_positions_and_links_decision_event(
    client, django_user_model, monkeypatch
):
    user = django_user_model.objects.create_user("servidora-pag", password="secret")
    client.force_login(user)

    item = _make_item()
    public_items = [_make_public_item(62000 + i, awarded=f"{20 + i}.00") for i in range(40)]
    scored = [
        ScoredPublicItem(item=pi, score=0.95 - i * 0.005) for i, pi in enumerate(public_items)
    ]
    _stub_search(monkeypatch, scored)

    response = client.get(reverse("pricing:screening", args=[item.id]), {"page": "2"})
    assert response.status_code == 200

    presentation = ScreeningPresentation.objects.filter(item=item, presented_to=user).last()
    assert presentation is not None
    assert len(presentation.candidates) == 20
    assert presentation.candidates[0]["position"] == 21
    assert presentation.candidates[0]["candidate_id"] == public_items[20].pk
    assert presentation.candidates[-1]["position"] == 40
    assert presentation.candidates[-1]["candidate_id"] == public_items[39].pk

    decide_res = client.post(
        reverse("pricing:decide", args=[public_items[20].pk]),
        {"decision": "accept", "item_id": item.id},
    )
    assert decide_res.status_code == 200
    event = ScreeningDecisionEvent.objects.filter(
        item=item, candidate_id=public_items[20].pk
    ).last()
    assert event is not None
    assert event.presentation_id == presentation.id


def test_accepted_candidate_from_page_1_appears_in_out_of_list_on_page_2(client, monkeypatch):
    item = _make_item()
    public_items = [_make_public_item(63000 + i, awarded=f"{25 + i}.00") for i in range(40)]
    scored = [
        ScoredPublicItem(item=pi, score=0.95 - i * 0.005) for i, pi in enumerate(public_items)
    ]
    _stub_search(monkeypatch, scored)

    ScreeningDecision.record(item=item, candidate_id=public_items[0].pk, decision="accept")

    response = client.get(reverse("pricing:screening", args=[item.id]), {"page": "2"})
    assert response.status_code == 200
    assert [c.id for c in response.context["out_of_list_candidates"]] == [public_items[0].pk]
    assert response.context["estimate"]["count"] == 1

    html = response.content.decode()
    _assert_unique_ids_and_safe_html(html)
    assert "Preços que você já aceitou e não estão nesta lista" in html
    assert f'id="out-of-list-candidate-{public_items[0].pk}"' in html


def test_pages_do_not_repeat_or_skip_a_price_when_ties_change_order_with_the_limit(
    client, monkeypatch
):
    """Equal descriptions have equal scores, and the index orders a tie differently for each limit.

    Seen in the real collection on 2026-12-29: 24 of 52 items repeated or skipped a price.
    """
    item = _make_item()
    pool = _make_candidates(110, item_id=item.id)
    recorded_limits: list[int] = []

    def tied_search(*, query, date_window, limit):
        recorded_limits.append(limit)
        head, tied = pool[:15], pool[15:]
        turn = limit % len(tied)
        return (head + tied[turn:] + tied[:turn])[:limit]

    monkeypatch.setattr(views, "search_function", tied_search)
    _stub_corpus(monkeypatch, count=len(pool))
    url = reverse("pricing:screening", args=[item.id])

    pages = [
        [c.id for c in client.get(url, {"page": str(number)}).context["candidates"]]
        for number in range(1, views.MAX_SCREENING_PAGES + 1)
    ]

    assert [len(page) for page in pages] == [20] * 5
    assert pages[0] == [c.id for c in tied_search(query="", date_window=None, limit=20)]
    shown = [candidate_id for page in pages for candidate_id in page]
    assert len(set(shown)) == len(shown) == 100


# --- Awarded-only filter tests --------------------------------------------------------------


def test_awarded_only_filter_is_off_by_default_and_shows_estimated_prices(client, monkeypatch):
    item = _make_item()
    mixed = [
        _make_candidates(1, start_id=64001, awarded=Decimal("10.00"), item_id=item.id)[0],
        _make_candidates(
            1, start_id=64002, awarded=None, estimated=Decimal("12.00"), item_id=item.id
        )[0],
        _make_candidates(
            1,
            start_id=64003,
            awarded=None,
            estimated=Decimal("0.00"),
            secret_budget=True,
            item_id=item.id,
        )[0],
    ]
    _stub_search(monkeypatch, mixed)

    response = client.get(reverse("pricing:screening", args=[item.id]))
    assert response.status_code == 200
    assert response.context["awarded_only"] is False
    assert [c.id for c in response.context["candidates"]] == [64001, 64002, 64003]

    html = response.content.decode()
    _assert_unique_ids_and_safe_html(html)
    assert 'id="awarded_only"' in html
    assert 'name="awarded_only"' in html
    assert "Só homologados" in html
    assert re.search(r'<input[^>]*id="awarded_only"[^>]*checked', html) is None
    assert '<span class="estimated-marker">estimado</span>' in html


def test_awarded_only_hides_estimated_secret_budget_and_no_price_candidates(client, monkeypatch):
    item = _make_item()
    mixed = [
        _make_candidates(1, start_id=65001, awarded=Decimal("10.00"), item_id=item.id)[0],
        _make_candidates(
            1, start_id=65002, awarded=None, estimated=Decimal("12.00"), item_id=item.id
        )[0],
        _make_candidates(
            1,
            start_id=65003,
            awarded=None,
            estimated=Decimal("0.00"),
            secret_budget=True,
            item_id=item.id,
        )[0],
        _make_candidates(
            1,
            start_id=65004,
            awarded=None,
            estimated=Decimal("0.00"),
            secret_budget=False,
            item_id=item.id,
        )[0],
        _make_candidates(1, start_id=65005, awarded=Decimal("11.50"), item_id=item.id)[0],
    ]
    _stub_search(monkeypatch, mixed)

    response = client.get(reverse("pricing:screening", args=[item.id]), {"awarded_only": "1"})
    assert response.status_code == 200
    assert response.context["awarded_only"] is True
    assert [c.id for c in response.context["candidates"]] == [65001, 65005]
    assert all(c.price_kind == "awarded" for c in response.context["candidates"])

    html = response.content.decode()
    _assert_unique_ids_and_safe_html(html)
    assert re.search(r'<input[^>]*id="awarded_only"[^>]*checked', html) is not None
    assert '<span class="estimated-marker">estimado</span>' not in html
    assert "Os 2 preços homologados mais parecidos, em compras publicadas no PNCP" in html


def test_awarded_only_scans_beyond_first_20_to_fill_page_and_paginates_cleanly(client, monkeypatch):
    item = _make_item()
    estimated_25 = _make_candidates(
        25,
        start_id=66000,
        awarded=None,
        estimated=Decimal("22.00"),
        item_id=item.id,
    )
    awarded_25 = _make_candidates(
        25,
        start_id=66100,
        awarded=Decimal("19.90"),
        estimated=Decimal("22.00"),
        item_id=item.id,
    )
    pool = estimated_25 + awarded_25
    recorded_limits: list[int] = []
    _stub_search(monkeypatch, pool, recorded_limits=recorded_limits)

    res_p1 = client.get(reverse("pricing:screening", args=[item.id]), {"awarded_only": "1"})
    assert res_p1.status_code == 200
    assert recorded_limits == [views.FILTER_SCAN_CAP]
    assert [c.id for c in res_p1.context["candidates"]] == [c.id for c in awarded_25[:20]]
    assert res_p1.context["has_next_page"] is True
    assert res_p1.context["has_previous_page"] is False

    res_p2 = client.get(
        reverse("pricing:screening", args=[item.id]),
        {"awarded_only": "1", "page": "2"},
    )
    assert res_p2.status_code == 200
    assert [c.id for c in res_p2.context["candidates"]] == [c.id for c in awarded_25[20:25]]
    assert res_p2.context["has_previous_page"] is True
    assert res_p2.context["has_next_page"] is False
    assert (
        "Preços homologados 21 a 25 mais parecidos, em compras publicadas no PNCP"
        in res_p2.content.decode()
    )


def test_awarded_only_still_fetches_pending_pncp_prices_and_includes_resolved_items(
    client, monkeypatch
):
    cache.clear()
    item = _make_item()
    pending_ok = _make_pending_public_item(67001, estimated="30.00", awarded=None, has_result=True)
    pending_fail = _make_pending_public_item(
        67002, estimated="31.00", awarded=None, has_result=True
    )
    estimated_only = _make_pending_public_item(
        67003, estimated="32.00", awarded=None, has_result=False
    )
    scored = [
        ScoredPublicItem(item=pending_ok, score=0.95),
        ScoredPublicItem(item=pending_fail, score=0.93),
        ScoredPublicItem(item=estimated_only, score=0.91),
    ]
    _stub_search(monkeypatch, scored)

    def fake_fetch(public_item, timeout=2.0, fetch_fn=None):
        if public_item.pk == pending_ok.pk:
            return RawRecord(
                endpoint=f"/api/pncp/v1/orgaos/{public_item.cnpj}/compras/{public_item.year}/{public_item.purchase_sequence}/itens/1/resultados",
                fetched_at=timezone.now(),
                payload=[
                    {
                        "valorUnitarioHomologado": 24.50,
                        "situacaoCompraItemResultadoNome": "Informado",
                    }
                ],
                status_code=200,
            )
        raise RuntimeError("PNCP unavailable")

    monkeypatch.setattr(views, "fetch_item_results_network", fake_fetch)

    response = client.get(reverse("pricing:screening", args=[item.id]), {"awarded_only": "1"})
    assert response.status_code == 200
    assert [c.id for c in response.context["candidates"]] == [pending_ok.pk]
    assert response.context["candidates"][0].price == Decimal("24.50")
    assert response.context["candidates"][0].price_kind == "awarded"
    # Honest notice that 1 pending candidate could not be queried at PNCP
    assert response.context["pncp_notice"] != ""


@pytest.mark.parametrize(
    ("missing", "sentence"),
    [
        (1, "Falta consultar no PNCP o resultado de 1 candidato."),
        (3, "Falta consultar no PNCP o resultado de 3 candidatos."),
    ],
)
def test_awarded_only_notice_does_not_say_that_the_missing_ones_are_on_the_list(
    client, monkeypatch, missing, sentence
):
    """With the filter on, a candidate that PNCP did not answer about is not on the screen."""
    cache.clear()
    item = _make_item()
    pending = [_make_pending_public_item(67100 + i) for i in range(missing)]
    known = _make_public_item(67200, awarded="21.00")
    scored = [
        ScoredPublicItem(item=pi, score=0.95 - i * 0.01) for i, pi in enumerate([*pending, known])
    ]
    _stub_search(monkeypatch, scored)

    def fail(public_item, timeout=2.0, fetch_fn=None):
        raise RuntimeError("PNCP unavailable")

    monkeypatch.setattr(views, "fetch_item_results_network", fail)
    url = reverse("pricing:screening", args=[item.id])

    filtered = client.get(url, {"awarded_only": "1"}).content.decode()
    assert sentence in filtered
    assert "com o preço estimado" not in filtered

    cache.clear()
    assert "com o preço estimado" in client.get(url).content.decode()


def test_awarded_only_respects_page_fetch_budget_across_scanned_chunks(client, monkeypatch):
    cache.clear()
    item = _make_item()
    # Chunk 1 (20 pending items that time out) + Chunk 2 (5 already-awarded items + 5 pending items)
    chunk1 = [
        _make_pending_public_item(68000 + i, awarded=None, has_result=True) for i in range(20)
    ]
    chunk2_pending = [
        _make_pending_public_item(68100 + i, awarded=None, has_result=True) for i in range(5)
    ]
    chunk2_awarded = [_make_public_item(68200 + i, awarded=f"{15 + i}.00") for i in range(5)]
    scored = [
        ScoredPublicItem(item=pi, score=0.95 - i * 0.005)
        for i, pi in enumerate(chunk1 + chunk2_pending + chunk2_awarded)
    ]
    _stub_search(monkeypatch, scored)

    fetched_pks: list[int] = []

    def slow_fetch(public_item, timeout=2.0, fetch_fn=None):
        fetched_pks.append(public_item.pk)
        raise RuntimeError("slow")

    # Simulate budget already exhausted after chunk 1 completes
    monkeypatch.setattr(views, "PAGE_FETCH_BUDGET_SECONDS", 0.0)
    monkeypatch.setattr(views, "fetch_item_results_network", slow_fetch)

    response = client.get(reverse("pricing:screening", args=[item.id]), {"awarded_only": "1"})
    assert response.status_code == 200
    # Zero network fetches launched when budget is 0.0, yet already-awarded DB items still appear!
    assert fetched_pks == []
    assert [c.id for c in response.context["candidates"]] == [pi.pk for pi in chunk2_awarded]


def test_awarded_only_with_only_estimated_matches_shows_filter_empty_notice(client, monkeypatch):
    item = _make_item()
    only_estimated = _make_candidates(
        5,
        start_id=69000,
        awarded=None,
        estimated=Decimal("40.00"),
        item_id=item.id,
    )
    _stub_search(monkeypatch, only_estimated)

    response = client.get(reverse("pricing:screening", args=[item.id]), {"awarded_only": "1"})
    assert response.status_code == 200
    assert response.context["candidates"] == []

    html = response.content.decode()
    assert (
        "Nenhum preço homologado encontrado entre os candidatos mais parecidos. "
        "Desmarque o filtro para ver os preços estimados."
    ) in html
    assert OUTCOME_SENTENCES[SearchOutcome.NO_MATCH] not in html


def test_awarded_only_filter_script_is_progressive_and_has_no_inline_handlers(client, monkeypatch):
    item = _make_item()
    _stub_search(monkeypatch, [])

    response = client.get(reverse("pricing:screening", args=[item.id]))
    assert response.status_code == 200
    html = response.content.decode()
    _assert_unique_ids_and_safe_html(html)

    assert "js/screening_filter.js" in html
    script_path = finders.find("js/screening_filter.js")
    assert script_path is not None
    script = Path(script_path).read_text(encoding="utf-8")
    assert "awarded_only" in script
    assert "change" in script


def test_awarded_only_records_filtered_presentation_separately_from_unfiltered(
    client, django_user_model, monkeypatch
):
    user = django_user_model.objects.create_user("servidora-filtro", password="secret")
    client.force_login(user)

    item = _make_item()
    awarded = _make_public_item(70001, awarded="20.00")
    estimated = _make_pending_public_item(70002, estimated="25.00", awarded=None, has_result=False)
    scored = [
        ScoredPublicItem(item=awarded, score=0.95),
        ScoredPublicItem(item=estimated, score=0.92),
    ]
    _stub_search(monkeypatch, scored)

    client.get(reverse("pricing:screening", args=[item.id]))
    client.get(reverse("pricing:screening", args=[item.id]), {"awarded_only": "1"})

    presentations = list(
        ScreeningPresentation.objects.filter(item=item, presented_to=user).order_by("id")
    )
    assert len(presentations) == 2
    assert [c["candidate_id"] for c in presentations[0].candidates] == [awarded.pk, estimated.pk]
    assert [c["candidate_id"] for c in presentations[1].candidates] == [awarded.pk]
    assert [presentation.awarded_only for presentation in presentations] == [False, True]


def test_the_filter_is_recorded_even_when_it_hides_nothing(client, django_user_model, monkeypatch):
    """With twenty awarded prices the two lists are equal, and only the record tells them apart."""
    user = django_user_model.objects.create_user("servidora-igual", password="secret")
    client.force_login(user)
    item = _make_item()
    scored = [
        ScoredPublicItem(item=_make_public_item(70100 + i, awarded="20.00"), score=0.95 - i * 0.01)
        for i in range(3)
    ]
    _stub_search(monkeypatch, scored)
    url = reverse("pricing:screening", args=[item.id])

    client.get(url)
    client.get(url, {"awarded_only": "1"})
    client.get(url, {"awarded_only": "1"})

    presentations = ScreeningPresentation.objects.filter(item=item).order_by("id")
    assert [presentation.awarded_only for presentation in presentations] == [False, True]
