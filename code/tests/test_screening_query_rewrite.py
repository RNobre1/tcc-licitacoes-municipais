import datetime
import html
import re
from decimal import Decimal

import pytest
from django.urls import reverse

from ingestion.models import PublicItem
from pricing import views
from pricing.models import ScreeningDecision, ScreeningQuery
from pricing.search_outcome import SearchOutcome
from procurement.models import Procurement, RequestedItem
from semantic_index.search import ScoredPublicItem

pytestmark = pytest.mark.django_db


def _make_item(*, short_description="Papel sulfite", description="A4 branco, resma com 500 folhas"):
    proc = Procurement.objects.create(title="Processo de aquisição sintética")
    return RequestedItem.objects.create(
        procurement=proc,
        short_description=short_description,
        description=description,
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )


def _make_public_item(pk: int = 5001) -> PublicItem:
    return PublicItem.objects.create(
        id=pk,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=10,
        item_number=pk - 5000,
        description="Papel sulfite A4 75g branco",
        unit="PACOTE",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("30.00"),
        awarded_unit_price=Decimal("26.50"),
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name="Prefeitura Fictícia",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )


def test_first_load_searches_item_text_prefills_form_and_records_one_row(client, monkeypatch):
    item = _make_item()
    captured: list[str] = []
    pi = _make_public_item()

    def fake_search(query, date_window, limit=20):
        captured.append(query)
        return [ScoredPublicItem(item=pi, score=0.92)]

    monkeypatch.setattr(views, "search_function", fake_search)

    url = reverse("pricing:screening", args=[item.id])
    response = client.get(url)
    assert response.status_code == 200
    body = response.content.decode()

    expected_query = "Papel sulfite A4 branco, resma com 500 folhas"
    assert captured == [expected_query]

    rows = list(ScreeningQuery.objects.filter(item=item))
    assert len(rows) == 1
    assert rows[0].query_text == expected_query
    assert rows[0].is_item_text is True
    assert rows[0].created_at is not None

    form = re.search(r'<form method="get".*?</form>', body, re.S).group(0)
    assert 'name="expected_price"' in form
    assert "<label" in form and "Palavras da busca" in form
    assert 'name="query"' in form
    assert f">{expected_query}</textarea>" in form
    assert ">Buscar</button>" in form
    assert "Voltar ao texto do item" not in form


def test_submitted_query_replaces_search_and_deduplicates_consecutive_identical_queries(
    client, monkeypatch
):
    item = _make_item()
    captured: list[str] = []

    def fake_search(query, date_window, limit=20):
        captured.append(query)
        return []

    monkeypatch.setattr(views, "search_function", fake_search)
    url = reverse("pricing:screening", args=[item.id])

    # First load -> 1 row
    client.get(url)
    # Reload with same default -> still 1 row
    client.get(url)
    assert ScreeningQuery.objects.filter(item=item).count() == 1

    # Rewritten query -> reaches search and records 2nd row
    resp_rewritten = client.get(url, {"query": "resma papel a4 75g"})
    assert resp_rewritten.status_code == 200
    body = resp_rewritten.content.decode()
    assert ">resma papel a4 75g</textarea>" in body

    rows = list(ScreeningQuery.objects.filter(item=item).order_by("id"))
    assert len(rows) == 2
    assert rows[1].query_text == "resma papel a4 75g"
    assert rows[1].is_item_text is False

    # Same rewritten query again (even with expected_price changed) -> no new row
    client.get(url, {"query": "resma papel a4 75g", "expected_price": "28,00"})
    assert ScreeningQuery.objects.filter(item=item).count() == 2
    assert captured == [
        "Papel sulfite A4 branco, resma com 500 folhas",
        "Papel sulfite A4 branco, resma com 500 folhas",
        "resma papel a4 75g",
        "resma papel a4 75g",
    ]


def test_blank_query_falls_back_to_item_text(client, monkeypatch):
    item = _make_item()
    captured: list[str] = []

    def fake_search(query, date_window, limit=20):
        captured.append(query)
        return []

    monkeypatch.setattr(views, "search_function", fake_search)
    url = reverse("pricing:screening", args=[item.id])

    resp = client.get(url, {"query": "   "})
    assert resp.status_code == 200
    expected_query = "Papel sulfite A4 branco, resma com 500 folhas"
    assert captured == [expected_query]
    assert f">{expected_query}</textarea>" in resp.content.decode()

    row = ScreeningQuery.objects.get(item=item)
    assert row.query_text == expected_query
    assert row.is_item_text is True


def test_overlong_query_is_capped_with_portuguese_message(client, monkeypatch):
    item = _make_item()
    captured: list[str] = []

    def fake_search(query, date_window, limit=20):
        captured.append(query)
        return []

    monkeypatch.setattr(views, "search_function", fake_search)
    url = reverse("pricing:screening", args=[item.id])

    overlong = "papel " * 100  # 600 chars
    resp = client.get(url, {"query": overlong})
    assert resp.status_code == 200
    expected_capped = ("papel " * 83) + "pa"
    assert len(expected_capped) == 500
    assert captured == [expected_capped]
    assert "500 caracteres" in resp.content.decode()
    assert ScreeningQuery.objects.get(item=item).query_text == expected_capped


def test_decide_carries_rewritten_query_and_records_no_extra_search_row(client, monkeypatch):
    item = _make_item()
    pi = _make_public_item(pk=5002)

    def fake_search(query, date_window, limit=20):
        return [ScoredPublicItem(item=pi, score=0.90)]

    monkeypatch.setattr(views, "search_function", fake_search)
    url = reverse("pricing:screening", args=[item.id])

    page = client.get(url, {"query": "papel reciclado a4", "expected_price": "27,00"})
    assert page.status_code == 200
    page_html = page.content.decode()
    assert '<input type="hidden" name="query" value="papel reciclado a4">' in page_html
    assert ScreeningQuery.objects.filter(item=item).count() == 1

    decide_resp = client.post(
        reverse("pricing:decide", args=[pi.id]),
        {
            "decision": "accept",
            "item_id": item.id,
            "expected_price": "27,00",
            "query": "papel reciclado a4",
        },
    )
    assert decide_resp.status_code == 200
    swap_html = decide_resp.content.decode()
    assert '<input type="hidden" name="query" value="papel reciclado a4">' in swap_html
    assert ScreeningDecision.objects.get(item=item, candidate_id=pi.id).decision == "accept"
    assert decide_resp.context["current_query"] == "papel reciclado a4"
    assert ScreeningQuery.objects.filter(item=item).count() == 1


def test_expected_price_sentinel_is_never_recorded_in_screening_query(client, monkeypatch):
    item = _make_item()
    monkeypatch.setattr(views, "search_function", lambda query, date_window, limit=20: [])
    url = reverse("pricing:screening", args=[item.id])

    field_names = {f.name for f in ScreeningQuery._meta.get_fields()}
    assert "expected_price" not in field_names

    client.get(url, {"expected_price": "7331,42"})
    client.get(url, {"query": "papel especial a4", "expected_price": "7331,42"})

    rows = list(ScreeningQuery.objects.filter(item=item))
    assert len(rows) == 2
    for row in rows:
        assert "7331" not in row.query_text


def test_reset_link_restores_item_text_and_preserves_expected_price(client, monkeypatch):
    item = _make_item()
    captured: list[str] = []

    def fake_search(query, date_window, limit=20):
        captured.append(query)
        return []

    monkeypatch.setattr(views, "search_function", fake_search)
    url = reverse("pricing:screening", args=[item.id])

    resp = client.get(url, {"query": "resma reciclada", "expected_price": "28,50"})
    body = resp.content.decode()
    assert f'href="{url}?expected_price=28,50"' in body
    assert "Voltar ao texto do item" in body

    reset_resp = client.get(f"{url}?expected_price=28,50")
    assert reset_resp.status_code == 200
    expected_query = "Papel sulfite A4 branco, resma com 500 folhas"
    assert captured[-1] == expected_query
    assert f">{expected_query}</textarea>" in reset_resp.content.decode()

    rows = list(ScreeningQuery.objects.filter(item=item).order_by("id"))
    assert [(r.query_text, r.is_item_text) for r in rows] == [
        ("resma reciclada", False),
        (expected_query, True),
    ]


def test_deleting_item_keeps_recorded_queries_with_copies_and_null_fk(client, monkeypatch):
    item = _make_item(
        short_description="Caneta esferográfica",
        description="Caneta azul ponta média 1,0 mm, caixa com 50 unidades",
    )
    item_id = item.id
    monkeypatch.setattr(views, "search_function", lambda query, date_window, limit=20: [])
    url = reverse("pricing:screening", args=[item_id])

    client.get(url)
    client.get(url, {"query": "caneta azul ponta media"})

    assert ScreeningQuery.objects.filter(item=item).count() == 2

    item.delete()

    remaining = list(ScreeningQuery.objects.filter(recorded_item_id=item_id).order_by("id"))
    assert len(remaining) == 2
    for row in remaining:
        assert row.item is None
        assert row.recorded_item_id == item_id
        assert row.item_short_description == "Caneta esferográfica"
        assert row.item_description == "Caneta azul ponta média 1,0 mm, caixa com 50 unidades"
    assert [row.query_text for row in remaining] == [
        "Caneta esferográfica Caneta azul ponta média 1,0 mm, caixa com 50 unidades",
        "caneta azul ponta media",
    ]


def test_item_text_over_500_chars_is_not_truncated_on_first_search_resubmit_or_decide(
    client, monkeypatch
):
    long_desc = " ".join(f"especificacao{i:03d}" for i in range(45))  # > 500 chars
    assert len(long_desc) > 500
    item = _make_item(short_description="Equipamento complexo", description=long_desc)
    expected_query = f"Equipamento complexo {long_desc}"
    assert len(expected_query) > 500

    pi = _make_public_item(pk=5003)
    captured: list[str] = []

    def fake_search(query, date_window, limit=20):
        captured.append(query)
        return [ScoredPublicItem(item=pi, score=0.91)]

    monkeypatch.setattr(views, "search_function", fake_search)
    url = reverse("pricing:screening", args=[item.id])

    # First load searches full composed text without truncation
    resp1 = client.get(url)
    assert resp1.status_code == 200
    html1 = resp1.content.decode()
    assert captured == [expected_query]
    assert f">{expected_query}</textarea>" in html1
    assert 'maxlength="500"' not in html1
    assert "500 caracteres" not in html1

    rows = list(ScreeningQuery.objects.filter(item=item))
    assert len(rows) == 1
    assert rows[0].query_text == expected_query
    assert rows[0].is_item_text is True

    # Re-submitting the pre-filled value must not truncate or record a false rewrite
    resp2 = client.get(url, {"query": expected_query})
    assert resp2.status_code == 200
    assert captured == [expected_query, expected_query]
    assert ScreeningQuery.objects.filter(item=item).count() == 1

    # decide() resolves the >500-char item query uncut and omits hidden input for item text
    decide_resp = client.post(
        reverse("pricing:decide", args=[pi.id]),
        {"decision": "accept", "item_id": item.id, "query": expected_query},
    )
    assert decide_resp.status_code == 200
    assert decide_resp.context["current_query"] == expected_query
    assert '<input type="hidden" name="query"' not in decide_resp.content.decode()


def test_nul_and_c0_control_chars_are_stripped_from_screening_search_and_decide(
    client, monkeypatch
):
    item = _make_item()
    pi = _make_public_item(pk=5010)
    captured: list[str] = []

    def fake_search(query, date_window, limit=20):
        captured.append(query)
        return [ScoredPublicItem(item=pi, score=0.90)]

    monkeypatch.setattr(views, "search_function", fake_search)
    url = reverse("pricing:screening", args=[item.id])

    response = client.get(url, {"query": "\x00abc"})
    assert response.status_code == 200
    body = response.content.decode()
    assert "\x00" not in body
    assert 'value="abc"' in body
    assert captured == ["abc"]

    rows = list(ScreeningQuery.objects.filter(item=item))
    assert len(rows) == 1
    assert rows[0].query_text == "abc"
    assert rows[0].is_item_text is False
    for row in ScreeningQuery.objects.all():
        assert "\x00" not in row.query_text

    # Other C0 control characters are stripped while ordinary whitespace still collapses to spaces
    resp_controls = client.get(url, {"query": "Papel\t\nsulfite\r \x01\x07\x0b\x0c\x1b\x1fa4"})
    assert resp_controls.status_code == 200
    assert captured[-1] == "Papel sulfite a4"

    # Search path directly
    views.run_screening_search(item, query_override="\x00\x02resma\x1f", search_fn=fake_search)
    assert captured[-1] == "resma"

    # Decide path echoes the sanitised query without NUL or C0 control chars
    decide_resp = client.post(
        reverse("pricing:decide", args=[pi.id]),
        {"decision": "accept", "item_id": item.id, "query": "\x00abc\x07"},
    )
    assert decide_resp.status_code == 200
    decide_html = decide_resp.content.decode()
    assert "\x00" not in decide_html
    assert "\x07" not in decide_html
    assert decide_resp.context["current_query"] == "abc"
    assert '<input type="hidden" name="query" value="abc">' in decide_html


def test_control_chars_only_query_behaves_like_empty_rewrite(client, monkeypatch):
    item = _make_item()
    pi = _make_public_item(pk=5011)
    captured: list[str] = []

    def fake_search(query, date_window, limit=20):
        captured.append(query)
        return [ScoredPublicItem(item=pi, score=0.90)]

    monkeypatch.setattr(views, "search_function", fake_search)
    url = reverse("pricing:screening", args=[item.id])

    controls_only = "\x00\x01\x02\x07\x08\x0b\x0c\x0e\x1b\x1f"
    resp = client.get(url, {"query": controls_only})
    assert resp.status_code == 200
    expected_query = "Papel sulfite A4 branco, resma com 500 folhas"
    assert captured == [expected_query]
    assert f">{expected_query}</textarea>" in resp.content.decode()

    row = ScreeningQuery.objects.get(item=item)
    assert row.query_text == expected_query
    assert row.is_item_text is True

    # Direct search path treats control-only query_override like blank query
    called = False

    def spy_search(**kwargs):
        nonlocal called
        called = True
        return []

    blank_res = views.run_screening_search(item, query_override=controls_only, search_fn=spy_search)
    assert called is False
    assert blank_res.outcome == SearchOutcome.BLANK_DESCRIPTION

    # Decide path treats control-only query like empty rewrite
    decide_resp = client.post(
        reverse("pricing:decide", args=[pi.id]),
        {"decision": "accept", "item_id": item.id, "query": controls_only},
    )
    assert decide_resp.status_code == 200
    assert decide_resp.context["current_query"] == expected_query


@pytest.mark.parametrize("separator", ["\x0b", "\x0c", "\x1f"])
def test_c0_whitespace_separators_split_words_in_compose_and_resolve(separator):
    item_with_sep = _make_item(short_description="", description=f"Papel{separator}sulfite")
    assert views.compose_item_query(item_with_sep) == "Papel sulfite"
    assert views.resolve_screening_query(item_with_sep, f"Papel{separator}sulfite") == (
        "Papel sulfite",
        True,
        False,
    )

    plain_item = _make_item()
    assert views.resolve_screening_query(plain_item, f"Papel{separator}sulfite") == (
        "Papel sulfite",
        False,
        False,
    )


def test_sanitize_screening_query_matches_split_whitespace_across_all_c0():
    for code in range(0x20):
        ch = chr(code)
        sample = f"a{ch}b"
        expected = "a b" if len(sample.split()) == 2 else "ab"
        assert views.sanitize_screening_query(sample) == expected, f"Mismatch at 0x{code:02x}"


def test_resubmitting_displayed_query_for_item_with_c0_control_stays_item_text(client, monkeypatch):
    item = _make_item(short_description="Papel sulfite", description="A4\x07branco")
    monkeypatch.setattr(views, "search_function", lambda query, date_window, limit=20: [])
    url = reverse("pricing:screening", args=[item.id])

    resp1 = client.get(url)
    assert resp1.status_code == 200
    match = re.search(
        r'<textarea id="query" name="query"[^>]*>([^<]*)</textarea>',
        resp1.content.decode(),
    )
    assert match is not None
    displayed_query = html.unescape(match.group(1))

    resp2 = client.get(url, {"query": displayed_query})
    assert resp2.status_code == 200
    assert resp2.context["is_item_text"] is True
    assert ScreeningQuery.objects.filter(item=item).count() == 1
    assert "\x07" not in displayed_query


def test_screening_renders_hidden_query_input_only_when_rewritten(client, monkeypatch):
    item = _make_item()
    pi1 = _make_public_item(pk=5020)
    pi2 = _make_public_item(pk=5021)
    pi3 = _make_public_item(pk=5022)

    monkeypatch.setattr(
        views,
        "search_function",
        lambda **kwargs: [
            ScoredPublicItem(item=pi1, score=0.95),
            ScoredPublicItem(item=pi2, score=0.90),
            ScoredPublicItem(item=pi3, score=0.85),
        ],
    )
    url = reverse("pricing:screening", args=[item.id])

    default_resp = client.get(url)
    assert default_resp.status_code == 200
    assert '<input type="hidden" name="query"' not in default_resp.content.decode()

    item_text_resp = client.get(url, {"query": "Papel sulfite A4 branco, resma com 500 folhas"})
    assert item_text_resp.status_code == 200
    assert '<input type="hidden" name="query"' not in item_text_resp.content.decode()

    rewritten_resp = client.get(url, {"query": "resma reciclada"})
    assert rewritten_resp.status_code == 200
    rewritten_html = rewritten_resp.content.decode()
    assert rewritten_html.count('<input type="hidden" name="query" value="resma reciclada">') == 3


def test_decide_without_query_renders_same_fragment_as_decide_with_item_text(client):
    item = _make_item()
    pi = _make_public_item(pk=5023)
    item_query = "Papel sulfite A4 branco, resma com 500 folhas"
    decide_url = reverse("pricing:decide", args=[pi.id])

    resp_without_query = client.post(
        decide_url,
        {"decision": "accept", "item_id": item.id, "expected_price": "27,00"},
    )
    resp_with_item_text = client.post(
        decide_url,
        {
            "decision": "accept",
            "item_id": item.id,
            "expected_price": "27,00",
            "query": item_query,
        },
    )

    assert resp_without_query.status_code == 200
    assert resp_with_item_text.status_code == 200

    html_without = resp_without_query.content.decode()
    html_with = resp_with_item_text.content.decode()
    assert '<input type="hidden" name="query"' not in html_without
    assert '<input type="hidden" name="query"' not in html_with
    assert resp_without_query.context["current_query"] == item_query
    assert resp_with_item_text.context["current_query"] == item_query

    token_re = re.compile(r'name="csrfmiddlewaretoken" value="[^"]+"')
    assert token_re.sub('name="csrfmiddlewaretoken" value="TOKEN"', html_without) == token_re.sub(
        'name="csrfmiddlewaretoken" value="TOKEN"', html_with
    )
