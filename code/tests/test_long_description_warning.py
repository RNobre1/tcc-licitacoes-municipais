import datetime
import re
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from django.contrib.staticfiles import finders
from django.core.cache import cache
from django.urls import reverse
from qdrant_client import models as qmodels

from ingestion.models import PublicItem
from pricing import views
from pricing.models import ScreeningDecision, ScreeningQuery
from pricing.search_outcome import OUTCOME_SENTENCES, SearchOutcome
from procurement.forms import LONG_DESCRIPTION_WARNING_LENGTH, LONG_DESCRIPTION_WARNING_MESSAGE
from procurement.models import Procurement, RequestedItem
from semantic_index.search import ScoredPublicItem
from tests.fake_embedding_model import FakeEmbeddingModel

pytestmark = pytest.mark.django_db


def _make_item(*, short_description: str = "", description: str) -> RequestedItem:
    proc = Procurement.objects.create(title="Processo sintético descrição longa")
    return RequestedItem.objects.create(
        procurement=proc,
        short_description=short_description,
        description=description,
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )


def _healthy_qdrant(public_item_id: int) -> MagicMock:
    window_start, window_end = views.get_screening_date_window()
    client = MagicMock(name="qdrant")
    client.collection_exists.return_value = True
    client.count.return_value = SimpleNamespace(count=1)

    def scroll(**kwargs):
        ascending = kwargs["order_by"].direction == qmodels.Direction.ASC
        day = window_start if ascending else window_end - datetime.timedelta(days=1)
        return ([SimpleNamespace(id=1, payload={"published_on": day.isoformat()})], None)

    client.scroll.side_effect = scroll
    client.query_points.return_value = SimpleNamespace(
        points=[SimpleNamespace(id=public_item_id, score=0.91)]
    )
    return client


def test_long_description_warning_static_script_exists_and_templates_reference_it(
    client, monkeypatch
):
    assert finders.find("js/long_description_warning.js"), (
        "static/js/long_description_warning.js must exist"
    )
    monkeypatch.setattr(views, "search_function", lambda **kwargs: [])
    monkeypatch.setattr(views, "corpus_info_function", lambda: None)

    proc = Procurement.objects.create(title="Processo para checar script")
    item = RequestedItem.objects.create(
        procurement=proc,
        description="Item comum",
        quantity=Decimal("1"),
        unit="CAT:UN",
    )

    urls = [
        reverse("procurement:detail", args=[proc.id]),
        reverse("procurement:item_edit", args=[item.id]),
        reverse("pricing:screening", args=[item.id]),
    ]
    for url in urls:
        html = client.get(url).content.decode()
        assert '<script src="/static/js/long_description_warning.js" defer></script>' in html, url
        assert f'data-long-description-limit="{LONG_DESCRIPTION_WARNING_LENGTH}"' in html, url


def test_screening_renders_long_description_warning_only_above_threshold(client, monkeypatch):
    monkeypatch.setattr(views, "search_function", lambda **kwargs: [])
    monkeypatch.setattr(views, "corpus_info_function", lambda: None)

    at_limit_item = _make_item(description="a" * LONG_DESCRIPTION_WARNING_LENGTH)
    at_limit_html = client.get(
        reverse("pricing:screening", args=[at_limit_item.id])
    ).content.decode()
    assert LONG_DESCRIPTION_WARNING_MESSAGE not in at_limit_html

    above_limit_item = _make_item(description="a" * (LONG_DESCRIPTION_WARNING_LENGTH + 1))
    above_limit_resp = client.get(reverse("pricing:screening", args=[above_limit_item.id]))
    assert above_limit_resp.status_code == 200
    above_limit_html = above_limit_resp.content.decode()
    assert LONG_DESCRIPTION_WARNING_MESSAGE in above_limit_html
    assert "notice-warning" in above_limit_html
    assert "500 caracteres" not in above_limit_html

    # Rewritten overlong query keeps RF43 cap notice without stacking long description warning
    short_item = _make_item(description="Papel sulfite A4")
    rewritten_resp = client.get(
        reverse("pricing:screening", args=[short_item.id]),
        {"query": "papel " * 110},
    )
    rewritten_html = rewritten_resp.content.decode()
    assert "A consulta foi limitada a 500 caracteres." in rewritten_html
    assert LONG_DESCRIPTION_WARNING_MESSAGE not in rewritten_html


def test_screening_does_not_suppress_candidates_for_above_limit_item(client, monkeypatch):
    pi = PublicItem.objects.create(
        id=9701,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=70,
        item_number=1,
        description="Item candidato compatível",
        unit="PACOTE",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("30.00"),
        awarded_unit_price=Decimal("26.50"),
        has_result=True,
        secret_budget=False,
        published_on=datetime.date.today() - datetime.timedelta(days=5),
        agency_name="Prefeitura Fictícia",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )
    item = _make_item(description="b" * (LONG_DESCRIPTION_WARNING_LENGTH + 1))
    monkeypatch.setattr(
        views,
        "search_function",
        lambda **kwargs: [ScoredPublicItem(item=pi, score=0.89)],
    )
    monkeypatch.setattr(views, "corpus_info_function", lambda: None)

    resp = client.get(reverse("pricing:screening", args=[item.id]))
    assert resp.status_code == 200
    html = resp.content.decode()
    assert LONG_DESCRIPTION_WARNING_MESSAGE in html
    assert f'id="candidate-{pi.id}"' in html


def test_20000_char_synthetic_description_passes_entire_search_chain_without_error(
    client, monkeypatch
):
    cache.clear()
    try:
        very_long_desc = " ".join(["especificacao sintetica"] * 900)
        assert len(very_long_desc) >= 20_000
        item = _make_item(short_description="Equipamento sintético", description=very_long_desc)
        expected_query = f"Equipamento sintético {very_long_desc}"
        assert len(expected_query) >= 20_000

        today = datetime.date.today()
        pi = PublicItem.objects.create(
            id=9702,
            cnpj="00000000000007",
            year=2026,
            purchase_sequence=71,
            item_number=1,
            description="Equipamento sintético compatível",
            unit="PACOTE",
            quantity=Decimal("10"),
            estimated_unit_price=Decimal("120.00"),
            awarded_unit_price=Decimal("110.00"),
            has_result=True,
            secret_budget=False,
            published_on=today - datetime.timedelta(days=3),
            agency_name="Prefeitura Fictícia",
            agency_cnpj="00000000000007",
            state="PA",
            modality=6,
            item_kind="product",
        )

        fake_model = FakeEmbeddingModel()
        qdrant = _healthy_qdrant(pi.id)
        monkeypatch.setattr(views, "_EMBEDDING_MODEL", fake_model)
        monkeypatch.setattr("semantic_index.get_qdrant_client", lambda *a, **k: qdrant)
        monkeypatch.setattr(views, "search_function", views.default_search_function)
        monkeypatch.setattr(views, "corpus_info_function", views.get_corpus_info)

        response = client.get(reverse("pricing:screening", args=[item.id]))
        assert response.status_code == 200
        html = response.content.decode()

        assert fake_model.embedded_queries == [expected_query]
        assert qdrant.query_points.call_count == 1
        recorded = ScreeningQuery.objects.get(item=item)
        assert recorded.query_text == expected_query
        assert recorded.is_item_text is True

        assert f'id="candidate-{pi.id}"' in html
        assert LONG_DESCRIPTION_WARNING_MESSAGE in html
        assert "notice-error" not in html
        assert OUTCOME_SENTENCES[SearchOutcome.FAILED] not in html
        assert OUTCOME_SENTENCES[SearchOutcome.TIMED_OUT] not in html
        assert "500 caracteres" not in html
        assert re.search(r'<input type="text" id="query" name="query" value="[^"]+"', html)

        decide_resp = client.post(
            reverse("pricing:decide", args=[pi.id]),
            {"decision": "accept", "item_id": item.id, "query": expected_query},
        )
        assert decide_resp.status_code == 200
        assert decide_resp.context["current_query"] == expected_query
        assert ScreeningDecision.objects.get(item=item, candidate_id=pi.id).decision == "accept"
    finally:
        cache.clear()
