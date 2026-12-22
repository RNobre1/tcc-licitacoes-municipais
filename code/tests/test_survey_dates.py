import datetime
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from pricing import views
from pricing.estimation import EstimationMethod
from pricing.models import PriceSurvey
from procurement.models import Procurement, RequestedItem

pytestmark = pytest.mark.django_db


def _make_procurement_with_items(count: int = 1) -> tuple[Procurement, list[RequestedItem]]:
    proc = Procurement.objects.create(title="Processo para datas da pesquisa")
    items = [
        RequestedItem.objects.create(
            procurement=proc,
            short_description=f"Item {i + 1}",
            description=f"Descrição detalhada do item {i + 1}",
            quantity=Decimal("10"),
            unit="CAT:PCT",
        )
        for i in range(count)
    ]
    return proc, items


def test_first_screening_records_started_at_and_creates_price_survey_if_missing(
    client, monkeypatch
):
    proc, [item] = _make_procurement_with_items(1)
    t0 = datetime.datetime(2026, 12, 22, 18, 42, tzinfo=datetime.UTC)
    monkeypatch.setattr(timezone, "now", lambda: t0)
    monkeypatch.setattr(views, "search_function", lambda **kwargs: [])
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(0, None, None, is_partial=False),
    )

    assert not PriceSurvey.objects.filter(procurement=proc).exists()

    response = client.get(reverse("pricing:screening", args=[item.id]))
    assert response.status_code == 200

    survey = PriceSurvey.objects.get(procurement=proc)
    assert survey.started_at == t0
    assert survey.closed_at is None


def test_second_screening_on_another_item_does_not_change_started_at(client, monkeypatch):
    proc, [item_a, item_b] = _make_procurement_with_items(2)
    t0 = datetime.datetime(2026, 12, 22, 14, 0, tzinfo=datetime.UTC)
    t1 = datetime.datetime(2026, 12, 22, 16, 30, tzinfo=datetime.UTC)
    now = [t0]
    monkeypatch.setattr(timezone, "now", lambda: now[0])
    monkeypatch.setattr(views, "search_function", lambda **kwargs: [])
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(0, None, None, is_partial=False),
    )

    assert client.get(reverse("pricing:screening", args=[item_a.id])).status_code == 200
    assert PriceSurvey.objects.get(procurement=proc).started_at == t0

    now[0] = t1
    # Same query text on item_a (no new ScreeningQuery) and first search on item_b
    assert client.get(reverse("pricing:screening", args=[item_a.id])).status_code == 200
    assert client.get(reverse("pricing:screening", args=[item_b.id])).status_code == 200

    survey = PriceSurvey.objects.get(procurement=proc)
    assert survey.started_at == t0


def test_screening_blank_description_and_failed_search_record_started_at_while_404_does_not(
    client, monkeypatch
):
    t0 = datetime.datetime(2026, 12, 22, 15, 0, tzinfo=datetime.UTC)
    monkeypatch.setattr(timezone, "now", lambda: t0)
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(0, None, None, is_partial=False),
    )

    # 404 item does not create any survey
    assert client.get(reverse("pricing:screening", args=[999999])).status_code == 404
    assert PriceSurvey.objects.count() == 0

    # Blank description still opens screening and records started_at
    proc_blank = Procurement.objects.create(title="Processo item vazio")
    blank_item = RequestedItem.objects.create(
        procurement=proc_blank,
        short_description="",
        description="",
        quantity=Decimal("1"),
        unit="CAT:UN",
    )
    assert client.get(reverse("pricing:screening", args=[blank_item.id])).status_code == 200
    assert PriceSurvey.objects.get(procurement=proc_blank).started_at == t0

    # Failed search (e.g. Qdrant down) still opens screening and records started_at
    proc_fail, [fail_item] = _make_procurement_with_items(1)

    def broken_search(**kwargs):
        raise RuntimeError("Qdrant unavailable")

    monkeypatch.setattr(views, "search_function", broken_search)
    assert client.get(reverse("pricing:screening", args=[fail_item.id])).status_code == 200
    assert PriceSurvey.objects.get(procurement=proc_fail).started_at == t0


def test_first_screening_fills_started_at_on_existing_price_survey_without_overwriting_method(
    client, monkeypatch
):
    proc, [item] = _make_procurement_with_items(1)
    t0 = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t1 = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    now = [t0]
    monkeypatch.setattr(timezone, "now", lambda: now[0])
    monkeypatch.setattr(views, "search_function", lambda **kwargs: [])
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(0, None, None, is_partial=False),
    )

    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEDIAN.value,
        methodology_justification="Mediana definida antes da triagem.",
    )
    survey = PriceSurvey.objects.get(procurement=proc)
    assert survey.started_at is None

    now[0] = t1
    assert client.get(reverse("pricing:screening", args=[item.id])).status_code == 200

    survey.refresh_from_db()
    assert survey.started_at == t1
    assert survey.estimation_method == EstimationMethod.MEDIAN.value
    assert survey.methodology_justification == "Mediana definida antes da triagem."


def test_procurement_and_item_registration_do_not_record_started_at(client):
    create_resp = client.post(reverse("procurement:create"), {"title": "Nova compra"})
    assert create_resp.status_code == 302
    proc = Procurement.objects.get(title="Nova compra")
    assert not PriceSurvey.objects.filter(procurement=proc).exists()

    add_resp = client.post(
        reverse("procurement:detail", args=[proc.id]),
        {
            "short_description": "Caneta",
            "description": "Caneta esferográfica azul",
            "quantity": "10",
            "unit": "CAT:UN",
            "requesting_department": "Educação",
        },
    )
    assert add_resp.status_code == 302
    assert not PriceSurvey.objects.filter(procurement=proc).exists()
