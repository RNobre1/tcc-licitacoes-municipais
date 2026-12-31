import datetime
import re
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from ingestion.models import PublicItem
from pricing import views
from pricing.estimation import EstimationMethod
from pricing.models import PriceSurvey, ScreeningDecision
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


def _make_public_item(pk: int, *, price: str = "20.00", unit: str = "pacote") -> PublicItem:
    return PublicItem.objects.create(
        id=pk,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=100 + pk,
        item_number=1,
        description=f"Papel sulfite candidato {pk}",
        unit=unit,
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("30.00"),
        awarded_unit_price=Decimal(price),
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name=f"Órgão {pk}",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )


def _survey_section(html: str) -> str:
    match = re.search(r'<section[^>]*id="price-survey"[^>]*>.*?</section>', html, re.S)
    assert match is not None
    return match.group(0)


def _mock_empty_screening(monkeypatch) -> None:
    monkeypatch.setattr(views, "search_function", lambda **kwargs: [])
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(0, None, None, is_partial=False),
    )


def test_first_screening_records_started_at_and_creates_price_survey_if_missing(
    client, monkeypatch
):
    proc, [item] = _make_procurement_with_items(1)
    t0 = datetime.datetime(2026, 12, 22, 18, 42, tzinfo=datetime.UTC)
    monkeypatch.setattr(timezone, "now", lambda: t0)
    _mock_empty_screening(monkeypatch)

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
    _mock_empty_screening(monkeypatch)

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
    _mock_empty_screening(monkeypatch)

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


def test_procurement_detail_displays_not_started_state_without_close_button(client):
    proc, _ = _make_procurement_with_items(1)
    html = client.get(reverse("procurement:detail", args=[proc.id])).content.decode()
    section = _survey_section(html)

    assert "Pesquisa ainda não iniciada" in section
    assert "Iniciada em" not in section
    assert "Encerrada em" not in section
    assert "Em andamento" not in section
    assert "Encerrar" not in section


def test_procurement_detail_pending_survey_hides_close_button_and_rejects_post_400(
    client, monkeypatch
):
    proc, [item] = _make_procurement_with_items(1)
    t_start = datetime.datetime(2026, 12, 22, 18, 42, tzinfo=datetime.UTC)
    monkeypatch.setattr(timezone, "now", lambda: t_start)
    _mock_empty_screening(monkeypatch)

    assert client.get(reverse("pricing:screening", args=[item.id])).status_code == 200

    html = client.get(reverse("procurement:detail", args=[proc.id])).content.decode()
    section = _survey_section(html)
    assert "Iniciada em 22/12/2026, às 15h42 (hora legal do Pará, UTC−3)" in section
    assert "Em andamento" in section
    assert "Encerrada em" not in section
    assert "Encerrar" not in section

    close_url = reverse("pricing:close_survey", args=[proc.id])
    assert client.post(close_url).status_code == 400
    assert PriceSurvey.objects.get(procurement=proc).closed_at is None


def test_started_survey_with_zero_items_hides_close_button_shows_reason_and_rejects_post_400(
    client, monkeypatch
):
    proc, [item] = _make_procurement_with_items(1)
    t_start = datetime.datetime(2026, 12, 22, 18, 42, tzinfo=datetime.UTC)
    monkeypatch.setattr(timezone, "now", lambda: t_start)
    _mock_empty_screening(monkeypatch)

    assert client.get(reverse("pricing:screening", args=[item.id])).status_code == 200
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média para série homogênea.",
    )
    item.delete()

    html = client.get(reverse("procurement:detail", args=[proc.id])).content.decode()
    section = _survey_section(html)
    assert "Iniciada em 22/12/2026, às 15h42 (hora legal do Pará, UTC−3)" in section
    assert "Em andamento" in section
    assert "Nenhum item cadastrado" in section
    assert "Encerrar" not in section

    close_resp = client.post(reverse("pricing:close_survey", args=[proc.id]))
    assert close_resp.status_code == 400
    assert "Nenhum item cadastrado" in close_resp.content.decode()
    assert PriceSurvey.objects.get(procurement=proc).closed_at is None


def test_close_survey_validation_not_started_404_405_and_csrf(client):
    proc, [item] = _make_procurement_with_items(1)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    for pk in (9101, 9102, 9103):
        pi = _make_public_item(pk, price="10.00")
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    close_url = reverse("pricing:close_survey", args=[proc.id])
    # Not started yet -> 400
    assert client.post(close_url).status_code == 400
    assert client.get(close_url).status_code == 405
    assert client.post(reverse("pricing:close_survey", args=[999999])).status_code == 404

    csrf_client = Client(enforce_csrf_checks=True)
    assert csrf_client.post(close_url).status_code == 403


def test_close_survey_succeeds_when_ready_renders_closed_state_and_is_idempotent(
    client, monkeypatch
):
    proc, [item] = _make_procurement_with_items(1)
    t_start = datetime.datetime(2026, 12, 22, 18, 42, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 20, 15, tzinfo=datetime.UTC)
    t_again = datetime.datetime(2026, 12, 23, 12, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])
    _mock_empty_screening(monkeypatch)

    assert client.get(reverse("pricing:screening", args=[item.id])).status_code == 200
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média da série.",
    )
    for pk in (9111, 9112, 9113):
        pi = _make_public_item(pk, price="15.00")
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    ready_html = client.get(reverse("procurement:detail", args=[proc.id])).content.decode()
    ready_section = _survey_section(ready_html)
    close_url = reverse("pricing:close_survey", args=[proc.id])
    assert "Em andamento" in ready_section
    assert f'action="{close_url}"' in ready_section
    assert "Encerrar pesquisa" in ready_section

    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    now[0] = t_close
    with CaptureQueriesContext(connection) as queries:
        close_resp = client.post(close_url)
    assert close_resp.status_code == 302
    assert any("pricing_pricesurvey" in q["sql"] and "FOR UPDATE" in q["sql"] for q in queries)
    assert close_resp["Location"] == f"{reverse('procurement:detail', args=[proc.id])}#price-survey"
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t_close

    closed_html = client.get(reverse("procurement:detail", args=[proc.id])).content.decode()
    closed_section = _survey_section(closed_html)
    assert "Iniciada em 22/12/2026, às 15h42 (hora legal do Pará, UTC−3)" in closed_section
    assert "Encerrada em 22/12/2026, às 17h15 (hora legal do Pará, UTC−3)" in closed_section
    assert "Em andamento" not in closed_section
    assert "Encerrar" not in closed_section

    # Re-closing at a later time leaves closed_at unchanged
    now[0] = t_again
    reclose_resp = client.post(close_url)
    assert reclose_resp.status_code == 302
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t_close


def test_post_closing_price_inclusion_changes_advance_closed_at(client, monkeypatch):
    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])
    _mock_empty_screening(monkeypatch)

    proc, [item] = _make_procurement_with_items(1)
    assert client.get(reverse("pricing:screening", args=[item.id])).status_code == 200
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média da série.",
    )
    pi1 = _make_public_item(9201, price="10.00")
    pi2 = _make_public_item(9202, price="10.00")
    pi3 = _make_public_item(9203, price="10.00")
    pi_out = _make_public_item(9204, price="50.00")
    pi_new = _make_public_item(9205, price="12.00")
    pi_rej = _make_public_item(9206, price="14.00")
    for pi in (pi1, pi2, pi3, pi_out):
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")
    ScreeningDecision.record(item=item, candidate_id=pi_rej.id, decision="reject")

    now[0] = t_close
    PriceSurvey.close(proc)
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t_close

    # 1. Accept new candidate
    t1 = datetime.datetime(2026, 12, 22, 14, 0, tzinfo=datetime.UTC)
    now[0] = t1
    ScreeningDecision.record(item=item, candidate_id=pi_new.id, decision="accept")
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t1

    # 2. Accept previously rejected candidate
    t2 = datetime.datetime(2026, 12, 22, 14, 10, tzinfo=datetime.UTC)
    now[0] = t2
    ScreeningDecision.record(item=item, candidate_id=pi_rej.id, decision="accept")
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t2

    # 3. Reject previously accepted (non-disregarded) candidate
    t3 = datetime.datetime(2026, 12, 22, 14, 20, tzinfo=datetime.UTC)
    now[0] = t3
    ScreeningDecision.record(item=item, candidate_id=pi_rej.id, decision="reject")
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t3

    # 4. Manually disregard an accepted candidate
    t4 = datetime.datetime(2026, 12, 22, 14, 30, tzinfo=datetime.UTC)
    now[0] = t4
    ScreeningDecision.disregard(item=item, candidate_id=pi_out.id, justification="Discrepante.")
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t4

    # 5. Restore manually disregarded candidate
    t5 = datetime.datetime(2026, 12, 22, 14, 40, tzinfo=datetime.UTC)
    now[0] = t5
    ScreeningDecision.restore_disregarded(item=item, candidate_id=pi_out.id)
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t5


def test_post_closing_effective_method_changes_advance_closed_at(client, monkeypatch):
    from pricing.models import ItemEstimation

    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])
    _mock_empty_screening(monkeypatch)

    proc, [item] = _make_procurement_with_items(1)
    assert client.get(reverse("pricing:screening", args=[item.id])).status_code == 200
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    for pk in (9211, 9212, 9213):
        pi = _make_public_item(pk, price="10.00")
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    now[0] = t_close
    PriceSurvey.close(proc)

    # 1. Changing survey method when item inherits it moves closed_at
    t1 = datetime.datetime(2026, 12, 22, 14, 0, tzinfo=datetime.UTC)
    now[0] = t1
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEDIAN.value,
        methodology_justification="Mediana.",
    )
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t1

    # 2. Overriding item method to a different effective method moves closed_at
    t2 = datetime.datetime(2026, 12, 22, 14, 15, tzinfo=datetime.UTC)
    now[0] = t2
    ItemEstimation.record_method(
        item=item,
        estimation_method=EstimationMethod.MIN.value,
        method_justification="Menor valor para este item.",
    )
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t2

    # 3. Resetting item method back to survey method (when different) moves closed_at
    t3 = datetime.datetime(2026, 12, 22, 14, 30, tzinfo=datetime.UTC)
    now[0] = t3
    ItemEstimation.record_method(
        item=item,
        estimation_method="",
        method_justification="",
    )
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t3


def test_post_closing_non_moving_changes_preserve_closed_at(client, monkeypatch):
    from pricing.models import ItemEstimation

    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    t_later = datetime.datetime(2026, 12, 22, 16, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])
    _mock_empty_screening(monkeypatch)

    proc, [item] = _make_procurement_with_items(1)
    assert client.get(reverse("pricing:screening", args=[item.id])).status_code == 200
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    pi1 = _make_public_item(9221, price="10.00")
    pi2 = _make_public_item(9222, price="10.00")
    pi_out = _make_public_item(9223, price="50.00")
    pi_rej = _make_public_item(9224, price="15.00")
    pi_never = _make_public_item(9225, price="18.00")
    for pi in (pi1, pi2, pi_out):
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")
    ScreeningDecision.record(item=item, candidate_id=pi_rej.id, decision="reject")
    ScreeningDecision.disregard(item=item, candidate_id=pi_out.id, justification="Discrepante.")
    ItemEstimation.record_sample_justification(
        item=item,
        sample_justification="Justificativa inicial.",
    )

    now[0] = t_close
    PriceSurvey.close(proc)
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t_close

    now[0] = t_later

    # Same decision / no-op inclusion transitions
    ScreeningDecision.record(item=item, candidate_id=pi1.id, decision="accept")
    ScreeningDecision.record(item=item, candidate_id=pi_out.id, decision="accept")
    ScreeningDecision.record(item=item, candidate_id=pi_never.id, decision="reject")
    ScreeningDecision.record(item=item, candidate_id=pi_rej.id, decision="reject")
    ScreeningDecision.record(item=item, candidate_id=pi_out.id, decision="reject")
    ScreeningDecision.restore_disregarded(item=item, candidate_id=pi1.id)

    # Updating methodology justification with the same survey method does not move
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Nova justificativa da metodologia.",
    )

    # Item method set to same effective method ("mean" == survey "mean") then reset back
    ItemEstimation.record_method(
        item=item,
        estimation_method=EstimationMethod.MEAN.value,
        method_justification="Explicita média.",
    )
    ItemEstimation.record_method(
        item=item,
        estimation_method="",
        method_justification="",
    )

    # Sample justification edit
    ItemEstimation.record_sample_justification(
        item=item,
        sample_justification="Justificativa atualizada.",
    )

    # Editing item description, short_description, quantity, unit
    edit_resp = client.post(
        reverse("procurement:item_edit", args=[item.id]),
        {
            "short_description": "Item editado",
            "description": "Descrição editada",
            "quantity": "99",
            "unit": "CAT:CX",
            "requesting_department": "Saúde",
        },
    )
    assert edit_resp.status_code == 302

    # Adding and deleting an item
    add_resp = client.post(
        reverse("procurement:detail", args=[proc.id]),
        {
            "short_description": "Item extra",
            "description": "Descrição extra",
            "quantity": "5",
            "unit": "CAT:UN",
            "requesting_department": "Obras",
        },
    )
    assert add_resp.status_code == 302
    extra_item = RequestedItem.objects.get(procurement=proc, short_description="Item extra")
    del_resp = client.post(reverse("procurement:item_delete", args=[extra_item.id]))
    assert del_resp.status_code == 302

    # Opening screening again
    assert client.get(reverse("pricing:screening", args=[item.id])).status_code == 200

    assert PriceSurvey.objects.get(procurement=proc).closed_at == t_close


def test_post_closing_no_op_disregard_same_override_and_all_overridden_survey(monkeypatch):
    from pricing.models import ItemEstimation

    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    t_later = datetime.datetime(2026, 12, 22, 17, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    # Survey with an item that overrides the method and an already-disregarded candidate
    proc, [item] = _make_procurement_with_items(1)
    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    ItemEstimation.record_method(
        item=item,
        estimation_method=EstimationMethod.MIN.value,
        method_justification="Menor valor.",
    )
    pi1 = _make_public_item(9231, price="10.00")
    pi2 = _make_public_item(9232, price="10.00")
    pi_out = _make_public_item(9233, price="50.00")
    for pi in (pi1, pi2, pi_out):
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")
    ScreeningDecision.disregard(item=item, candidate_id=pi_out.id, justification="Motivo 1.")

    now[0] = t_close
    PriceSurvey.close(proc)

    now[0] = t_later
    # Changing survey method when every item has an override does not change any effective method
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEDIAN.value,
        methodology_justification="Mediana.",
    )
    # Saving same item override with updated justification does not move
    ItemEstimation.record_method(
        item=item,
        estimation_method=EstimationMethod.MIN.value,
        method_justification="Menor valor atualizado.",
    )
    # Disregarding an already-disregarded candidate with new justification does not move
    ScreeningDecision.disregard(item=item, candidate_id=pi_out.id, justification="Motivo 2.")
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t_close

    # Survey with 0 items: changing survey method after closing does not move closed_at
    proc_empty, [temp_item] = _make_procurement_with_items(1)
    now[0] = t_start
    PriceSurvey.record_started(proc_empty)
    PriceSurvey.record(
        proc_empty,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    now[0] = t_close
    PriceSurvey.close(proc_empty)
    temp_item.delete()

    now[0] = t_later
    PriceSurvey.record(
        proc_empty,
        estimation_method=EstimationMethod.MEDIAN.value,
        methodology_justification="Mediana sem itens.",
    )
    assert PriceSurvey.objects.get(procurement=proc_empty).closed_at == t_close


def test_pre_closing_changes_keep_closed_at_none_and_closing_never_moves_backwards(monkeypatch):
    from pricing.models import ItemEstimation

    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_pre = datetime.datetime(2026, 12, 22, 12, 30, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 15, 0, tzinfo=datetime.UTC)
    t_earlier = datetime.datetime(2026, 12, 22, 14, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    proc, [item] = _make_procurement_with_items(1)
    PriceSurvey.record_started(proc)

    now[0] = t_pre
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    ItemEstimation.record_method(
        item=item,
        estimation_method=EstimationMethod.MEDIAN.value,
        method_justification="Mediana.",
    )
    pi1 = _make_public_item(9241, price="10.00")
    pi2 = _make_public_item(9242, price="20.00")
    ScreeningDecision.record(item=item, candidate_id=pi1.id, decision="accept")
    ScreeningDecision.disregard(item=item, candidate_id=pi1.id, justification="Teste.")
    ScreeningDecision.restore_disregarded(item=item, candidate_id=pi1.id)
    assert PriceSurvey.objects.get(procurement=proc).closed_at is None

    now[0] = t_close
    PriceSurvey.close(proc)
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t_close

    # Clock behind closed_at -> GREATEST preserves t_close
    now[0] = t_earlier
    ScreeningDecision.record(item=item, candidate_id=pi2.id, decision="accept")
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t_close


def _scan_codebase_orm_and_awarded_price_writes(
    code_dir: Path | None = None,
) -> tuple[
    list[tuple[str, str, int, str]],
    set[tuple[str, str]],
    dict[tuple[str, str], list[tuple[int, str]]],
]:
    """Static AST guard for survey/estimation/decision and awarded_unit_price writes.

    Tracks direct calls, aliased imports, type-annotated variables, assignments,
    annotated assignments (AnnAssign), tuple/list unpacking, walrus bindings
    (NamedExpr), with-statement targets, for/async-for/comprehension loop targets,
    setattr/getattr on protected attributes/methods, attribute/subscript stores,
    and SQL literals.

    Known limitations (intentionally outside static AST analysis):
    - Dynamic model resolution via apps.get_model(...) or importlib
    - Dynamically built SQL (f-strings / JoinedStr, .format(), %, string concat)
    - Dynamic **kwargs dictionaries passed to ORM methods or setattr
    - bulk_update / save(..., update_fields=...) where fields is a dynamic variable
    - Unannotated external helper functions returning ORM instances or querysets
    - save() on an unannotated parameter: only attribute stores on it are tracked
    - Writes to PublicItem fields other than awarded_unit_price (unit, secret_budget): they
      change the calculation but are not tracked
    """
    import ast

    target_models = {"PriceSurvey", "ItemEstimation", "ScreeningDecision"}
    pricing_model_classes = {
        "PriceSurvey",
        "ItemEstimation",
        "ScreeningQuery",
        "ScreeningDecision",
    }
    related_managers = {
        "price_survey",
        "item_estimation",
        "screening_decisions",
        "screeningdecision_set",
    }
    orm_write_methods = {
        "create",
        "get_or_create",
        "update_or_create",
        "update",
        "bulk_create",
        "bulk_update",
        "delete",
        "save",
        "save_base",
        "add",
        "remove",
        "clear",
        "set",
    }
    value_dataclasses = {
        "Candidate",
        "PublicItemSim",
        "PriceProvenance",
        "ResolvedGroundTruthItem",
    }
    sql_write_re = re.compile(r"\b(insert\s+into|update\s+\S+\s+set|delete\s+from)\b", re.I)
    target_tables_re = re.compile(
        r"\b(pricing_pricesurvey|pricing_itemestimation|pricing_screeningdecision)\b", re.I
    )
    protected_target_attrs = {
        "closed_at",
        "started_at",
        "estimation_method",
        "methodology_justification",
        "method_justification",
        "sample_justification",
        "decision",
        "manually_disregarded",
        "disregard_justification",
    }
    passthrough_iter_wrappers = {
        "enumerate",
        "list",
        "tuple",
        "set",
        "iter",
        "reversed",
        "sorted",
        "zip",
        "filter",
    }

    def _iter_scope_nodes(stmts):
        stack = [
            s
            for s in stmts
            if not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        ]
        while stack:
            node = stack.pop()
            yield node
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                stack.append(child)

    def _collect_scopes(tree):
        scopes = [("<module>", None, None, tree.body, False)]

        def visit_stmts(stmts, class_stack, fn_prefix):
            for stmt in stmts:
                if isinstance(stmt, ast.ClassDef):
                    cname = stmt.name
                    cqual = f"{fn_prefix}.{cname}" if fn_prefix else cname
                    scopes.append((cqual, cname, None, stmt.body, True))
                    visit_stmts(stmt.body, [*class_stack, cname], cqual)
                elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    fqual = f"{fn_prefix}.{stmt.name}" if fn_prefix else stmt.name
                    enclosing_cls = class_stack[-1] if class_stack else None
                    scopes.append((fqual, enclosing_cls, stmt.args, stmt.body, False))
                    visit_stmts(stmt.body, class_stack, fqual)
                elif isinstance(
                    stmt,
                    (ast.If, ast.With, ast.AsyncWith, ast.For, ast.AsyncFor, ast.While, ast.Try),
                ):
                    for attr in ("body", "orelse", "finalbody"):
                        sub = getattr(stmt, attr, None)
                        if isinstance(sub, list):
                            visit_stmts(sub, class_stack, fn_prefix)
                    if isinstance(stmt, ast.Try):
                        for handler in stmt.handlers:
                            visit_stmts(handler.body, class_stack, fn_prefix)

        visit_stmts(tree.body, [], "")
        return scopes

    def _parse_imports(tree):
        model_aliases = {}
        module_aliases = set()
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.ImportFrom)
                and node.module
                and node.module.endswith("pricing.models")
            ):
                for alias in node.names:
                    local = alias.asname or alias.name
                    if alias.name in pricing_model_classes:
                        model_aliases[local] = alias.name
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "pricing.models":
                        module_aliases.add(alias.asname or alias.name)
        return model_aliases, module_aliases

    def _extract_target_names(target) -> list[str]:
        if isinstance(target, ast.Name):
            return [target.id]
        if isinstance(target, (ast.Tuple, ast.List)):
            names: list[str] = []
            for elt in target.elts:
                names.extend(_extract_target_names(elt))
            return names
        if isinstance(target, ast.Starred):
            return _extract_target_names(target.value)
        return []

    def _annotation_refs(ann_node, targets) -> bool:
        if ann_node is None:
            return False
        ann_src = ast.unparse(ann_node)
        return any(re.search(rf"\b{re.escape(m)}\b", ann_src) for m in targets)

    def _expr_refs(expr, tainted_vars, model_aliases, module_aliases, enclosing_cls, targets):
        if expr is None:
            return False
        if isinstance(expr, ast.Name):
            if expr.id in tainted_vars:
                return True
            if expr.id in targets or model_aliases.get(expr.id) in targets:
                return True
            return bool(enclosing_cls in targets and expr.id in ("self", "cls"))
        if isinstance(expr, ast.Attribute):
            if expr.attr in targets or expr.attr in related_managers:
                return True
            return _expr_refs(
                expr.value, tainted_vars, model_aliases, module_aliases, enclosing_cls, targets
            )
        if isinstance(expr, ast.Call):
            if _expr_refs(
                expr.func, tainted_vars, model_aliases, module_aliases, enclosing_cls, targets
            ):
                return True
            if _call_name(expr.func) in passthrough_iter_wrappers:
                return any(
                    _expr_refs(
                        arg,
                        tainted_vars,
                        model_aliases,
                        module_aliases,
                        enclosing_cls,
                        targets,
                    )
                    for arg in expr.args
                )
            return False
        if isinstance(expr, ast.Subscript):
            return _expr_refs(
                expr.value, tainted_vars, model_aliases, module_aliases, enclosing_cls, targets
            )
        if isinstance(expr, (ast.Tuple, ast.List, ast.Set)):
            return any(
                _expr_refs(elt, tainted_vars, model_aliases, module_aliases, enclosing_cls, targets)
                for elt in expr.elts
            )
        if isinstance(expr, ast.IfExp):
            return _expr_refs(
                expr.body, tainted_vars, model_aliases, module_aliases, enclosing_cls, targets
            ) or _expr_refs(
                expr.orelse, tainted_vars, model_aliases, module_aliases, enclosing_cls, targets
            )
        if isinstance(expr, ast.BoolOp):
            return any(
                _expr_refs(val, tainted_vars, model_aliases, module_aliases, enclosing_cls, targets)
                for val in expr.values
            )
        if isinstance(expr, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
            return _expr_refs(
                expr.elt, tainted_vars, model_aliases, module_aliases, enclosing_cls, targets
            ) or any(
                _expr_refs(
                    gen.iter, tainted_vars, model_aliases, module_aliases, enclosing_cls, targets
                )
                for gen in expr.generators
            )
        return False

    def _call_name(func):
        if isinstance(func, ast.Name):
            return func.id
        if isinstance(func, ast.Attribute):
            return func.attr
        return None

    def _is_django_field_decl(stmt, is_class_body):
        if not is_class_body:
            return False
        if (
            isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
        ):
            val = stmt.value
            if isinstance(val, ast.Call) and isinstance(val.func, ast.Attribute):
                return val.func.attr.endswith("Field")
        return False

    if code_dir is None:
        code_dir = Path(__file__).resolve().parent.parent
    target_writes_outside: list[tuple[str, str, int, str]] = []
    model_writers: set[tuple[str, str]] = set()
    awarded_writes: dict[tuple[str, str], list[tuple[int, str]]] = {}

    for path in sorted(code_dir.rglob("*.py")):
        rel_path = path.relative_to(code_dir)
        if any(
            part in {".venv", "tests", "migrations", "__pycache__", ".git", ".pytest_cache"}
            or part.startswith(".")
            for part in rel_path.parts
        ):
            continue
        rel = rel_path.as_posix()
        tree = ast.parse(path.read_text(), filename=rel)
        model_aliases, module_aliases = _parse_imports(tree)

        for qualname, enclosing_cls, fn_args, stmts, is_class_body in _collect_scopes(tree):
            effective_stmts = [s for s in stmts if not _is_django_field_decl(s, is_class_body)]
            tainted_targets: set[str] = set()
            tainted_all_models: set[str] = set()
            if fn_args is not None:
                all_args = [
                    *fn_args.posonlyargs,
                    *fn_args.args,
                    *fn_args.kwonlyargs,
                ]
                for arg in all_args:
                    if arg.annotation is not None:
                        ann_src = ast.unparse(arg.annotation)
                        if any(m in ann_src for m in target_models):
                            tainted_targets.add(arg.arg)
                        if any(m in ann_src for m in pricing_model_classes):
                            tainted_all_models.add(arg.arg)

            def _taint_from_targets(target_node, bucket: set[str]) -> None:
                bucket.update(_extract_target_names(target_node))

            for _ in range(4):
                for node in _iter_scope_nodes(effective_stmts):
                    if isinstance(node, ast.Assign):
                        if _expr_refs(
                            node.value,
                            tainted_targets,
                            model_aliases,
                            module_aliases,
                            enclosing_cls,
                            target_models,
                        ):
                            for tgt in node.targets:
                                _taint_from_targets(tgt, tainted_targets)
                        if rel == "pricing/models.py" and _expr_refs(
                            node.value,
                            tainted_all_models,
                            model_aliases,
                            module_aliases,
                            enclosing_cls,
                            pricing_model_classes,
                        ):
                            for tgt in node.targets:
                                _taint_from_targets(tgt, tainted_all_models)
                    elif isinstance(node, ast.AnnAssign):
                        if _annotation_refs(node.annotation, target_models) or _expr_refs(
                            node.value,
                            tainted_targets,
                            model_aliases,
                            module_aliases,
                            enclosing_cls,
                            target_models,
                        ):
                            _taint_from_targets(node.target, tainted_targets)
                        if rel == "pricing/models.py" and (
                            _annotation_refs(node.annotation, pricing_model_classes)
                            or _expr_refs(
                                node.value,
                                tainted_all_models,
                                model_aliases,
                                module_aliases,
                                enclosing_cls,
                                pricing_model_classes,
                            )
                        ):
                            _taint_from_targets(node.target, tainted_all_models)
                    elif isinstance(node, ast.NamedExpr):
                        if _expr_refs(
                            node.value,
                            tainted_targets,
                            model_aliases,
                            module_aliases,
                            enclosing_cls,
                            target_models,
                        ):
                            _taint_from_targets(node.target, tainted_targets)
                        if rel == "pricing/models.py" and _expr_refs(
                            node.value,
                            tainted_all_models,
                            model_aliases,
                            module_aliases,
                            enclosing_cls,
                            pricing_model_classes,
                        ):
                            _taint_from_targets(node.target, tainted_all_models)
                    elif isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)):
                        if _expr_refs(
                            node.iter,
                            tainted_targets,
                            model_aliases,
                            module_aliases,
                            enclosing_cls,
                            target_models,
                        ):
                            _taint_from_targets(node.target, tainted_targets)
                        if rel == "pricing/models.py" and _expr_refs(
                            node.iter,
                            tainted_all_models,
                            model_aliases,
                            module_aliases,
                            enclosing_cls,
                            pricing_model_classes,
                        ):
                            _taint_from_targets(node.target, tainted_all_models)
                    elif isinstance(node, (ast.With, ast.AsyncWith)):
                        for item_ctx in node.items:
                            if item_ctx.optional_vars is None:
                                continue
                            if _expr_refs(
                                item_ctx.context_expr,
                                tainted_targets,
                                model_aliases,
                                module_aliases,
                                enclosing_cls,
                                target_models,
                            ):
                                _taint_from_targets(item_ctx.optional_vars, tainted_targets)
                            if rel == "pricing/models.py" and _expr_refs(
                                item_ctx.context_expr,
                                tainted_all_models,
                                model_aliases,
                                module_aliases,
                                enclosing_cls,
                                pricing_model_classes,
                            ):
                                _taint_from_targets(item_ctx.optional_vars, tainted_all_models)

            writer_cls = enclosing_cls or "<module>"
            writer_name = qualname.split(".")[-1]

            for node in _iter_scope_nodes(effective_stmts):
                if isinstance(node, ast.Call):
                    cname = _call_name(node.func)
                    if isinstance(node.func, ast.Attribute) and node.func.attr in orm_write_methods:
                        if rel != "pricing/models.py" and _expr_refs(
                            node.func.value,
                            tainted_targets,
                            model_aliases,
                            module_aliases,
                            enclosing_cls,
                            target_models,
                        ):
                            target_writes_outside.append(
                                (rel, qualname, node.lineno, node.func.attr)
                            )
                        if (
                            rel == "pricing/models.py"
                            and not is_class_body
                            and qualname != "<module>"
                            and (
                                _expr_refs(
                                    node.func.value,
                                    tainted_all_models,
                                    model_aliases,
                                    module_aliases,
                                    enclosing_cls,
                                    pricing_model_classes,
                                )
                                or (
                                    isinstance(node.func.value, ast.Name)
                                    and node.func.value.id in ("self", "cls")
                                )
                                or node.func.attr
                                in {
                                    "save",
                                    "save_base",
                                    "delete",
                                    "create",
                                    "get_or_create",
                                    "update_or_create",
                                    "bulk_create",
                                    "bulk_update",
                                }
                            )
                        ):
                            model_writers.add((writer_cls, writer_name))

                    if (
                        rel == "pricing/models.py"
                        and not is_class_body
                        and qualname != "<module>"
                        and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "advance_closing"
                    ):
                        model_writers.add((writer_cls, writer_name))

                    if cname == "setattr" and node.args:
                        attr_arg = (
                            node.args[1].value
                            if len(node.args) >= 2 and isinstance(node.args[1], ast.Constant)
                            else None
                        )
                        if attr_arg == "awarded_unit_price":
                            awarded_writes.setdefault((rel, qualname), []).append(
                                (node.lineno, "setattr")
                            )
                        if rel != "pricing/models.py" and (
                            attr_arg in protected_target_attrs
                            or _expr_refs(
                                node.args[0],
                                tainted_targets,
                                model_aliases,
                                module_aliases,
                                enclosing_cls,
                                target_models,
                            )
                        ):
                            target_writes_outside.append(
                                (rel, qualname, node.lineno, f"setattr:{attr_arg or '*'}")
                            )
                    elif (
                        cname == "getattr"
                        and len(node.args) >= 2
                        and isinstance(node.args[1], ast.Constant)
                        and node.args[1].value in orm_write_methods
                    ):
                        if rel != "pricing/models.py" and _expr_refs(
                            node.args[0],
                            tainted_targets,
                            model_aliases,
                            module_aliases,
                            enclosing_cls,
                            target_models,
                        ):
                            target_writes_outside.append(
                                (rel, qualname, node.lineno, f"getattr:{node.args[1].value}")
                            )
                        if (
                            rel == "pricing/models.py"
                            and not is_class_body
                            and qualname != "<module>"
                            and _expr_refs(
                                node.args[0],
                                tainted_all_models,
                                model_aliases,
                                module_aliases,
                                enclosing_cls,
                                pricing_model_classes,
                            )
                        ):
                            model_writers.add((writer_cls, writer_name))
                    elif cname not in value_dataclasses:
                        for kw in node.keywords:
                            if kw.arg == "awarded_unit_price":
                                awarded_writes.setdefault((rel, qualname), []).append(
                                    (node.lineno, f"kw:{cname}")
                                )
                            if kw.arg in {"update_fields", "fields"}:
                                for sub in ast.walk(kw.value):
                                    if (
                                        isinstance(sub, ast.Constant)
                                        and sub.value == "awarded_unit_price"
                                    ):
                                        awarded_writes.setdefault((rel, qualname), []).append(
                                            (node.lineno, f"{kw.arg}:{cname}")
                                        )
                    if isinstance(node.func, ast.Attribute) and node.func.attr in {
                        "append",
                        "insert",
                        "extend",
                    }:
                        for arg in node.args:
                            if isinstance(arg, ast.Constant) and arg.value == "awarded_unit_price":
                                awarded_writes.setdefault((rel, qualname), []).append(
                                    (node.lineno, f"list.{node.func.attr}")
                                )
                elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
                    if node.attr == "awarded_unit_price":
                        awarded_writes.setdefault((rel, qualname), []).append(
                            (node.lineno, "attr_store")
                        )
                    if rel != "pricing/models.py" and (
                        node.attr == "closed_at"
                        or _expr_refs(
                            node.value,
                            tainted_targets,
                            model_aliases,
                            module_aliases,
                            enclosing_cls,
                            target_models,
                        )
                    ):
                        target_writes_outside.append(
                            (rel, qualname, node.lineno, f"store:{node.attr}")
                        )
                elif (
                    isinstance(node, ast.Attribute)
                    and rel != "pricing/models.py"
                    and node.attr == "advance_closing"
                ):
                    target_writes_outside.append((rel, qualname, node.lineno, "advance_closing"))
                elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store):
                    if (
                        isinstance(node.slice, ast.Constant)
                        and node.slice.value == "awarded_unit_price"
                    ):
                        awarded_writes.setdefault((rel, qualname), []).append(
                            (node.lineno, "subscript_store")
                        )
                elif (
                    isinstance(node, ast.Constant)
                    and isinstance(node.value, str)
                    and sql_write_re.search(node.value)
                ):
                    if target_tables_re.search(node.value) and rel != "pricing/models.py":
                        target_writes_outside.append((rel, qualname, node.lineno, "raw_sql"))
                    if "awarded_unit_price" in node.value:
                        awarded_writes.setdefault((rel, qualname), []).append(
                            (node.lineno, "raw_sql")
                        )

    return target_writes_outside, model_writers, awarded_writes


def test_guard_every_price_or_method_write_path_advances_closed_at_from_model_layer(monkeypatch):
    from pricing.models import ItemEstimation, ScreeningQuery

    moving_write_paths = {
        ("PriceSurvey", "record"),
        ("PriceSurvey", "record_candidate_awarded_price"),
        ("ItemEstimation", "record_method"),
        ("ScreeningDecision", "record"),
        ("ScreeningDecision", "disregard"),
        ("ScreeningDecision", "restore_disregarded"),
        ("ScreeningDecision", "confirm_unit"),
        ("ScreeningDecision", "withdraw_unit"),
    }
    non_moving_write_paths = {
        ("PriceSurvey", "record_started"),
        ("PriceSurvey", "close"),
        ("PriceSurvey", "advance_closing"),
        ("ItemEstimation", "record_sample_justification"),
    }
    # Insert-only save of the issued quotation map and of its signed copies: it never touches
    # closed_at or the survey inputs, and any later save is refused before reaching the database.
    # The screening records are insert-only too: they never touch closed_at or the survey inputs.
    append_only_model_writers = {
        ("IssuedQuotationMap", "save"),
        ("SignedQuotationMap", "save"),
        ("ScreeningPresentation", "save"),
        ("ScreeningDecisionEvent", "save"),
    }
    declared_awarded_unit_price_writers = {
        (
            "pricing/models.py",
            "PriceSurvey.record_candidate_awarded_price",
        ): "On-demand PNCP awarded price persistence inside model lock hierarchy.",
        (
            "pricing/candidates.py",
            "apply_fetched_item_result_record",
        ): "On-demand PNCP fetch entrypoint delegating persisted PublicItems to PriceSurvey.",
        (
            "ingestion/builder.py",
            "build_public_items._process_single_purchase",
        ): "Declared exception (backlog D27): offline batch PublicItem build/backfill.",
    }

    target_writes_outside, discovered_model_writers, awarded_writes = (
        _scan_codebase_orm_and_awarded_price_writes()
    )
    assert target_writes_outside == []
    assert discovered_model_writers == (
        moving_write_paths | non_moving_write_paths | append_only_model_writers
    )
    assert set(awarded_writes.keys()) == set(declared_awarded_unit_price_writers.keys())

    discovered_classmethods = {
        (model.__name__, name)
        for model in (PriceSurvey, ItemEstimation, ScreeningDecision, ScreeningQuery)
        for name, member in model.__dict__.items()
        if isinstance(member, classmethod) and not name.startswith("_")
    }
    assert discovered_classmethods == moving_write_paths | non_moving_write_paths

    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    t_later = datetime.datetime(2026, 12, 22, 18, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    def setup_closed_case(base_pk: int):
        now[0] = t_start
        proc, [item] = _make_procurement_with_items(1)
        PriceSurvey.record_started(proc)
        PriceSurvey.record(
            proc,
            estimation_method=EstimationMethod.MEAN.value,
            methodology_justification="Média.",
        )
        p1 = _make_public_item(base_pk, price="10.00")
        p2 = _make_public_item(base_pk + 1, price="10.00")
        p_out = _make_public_item(base_pk + 2, price="50.00")
        p_extra = _make_public_item(base_pk + 3, price="15.00")
        for pi in (p1, p2, p_out):
            ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")
        now[0] = t_close
        PriceSurvey.close(proc)
        now[0] = t_later
        return proc, item, p_out, p_extra

    # Exercise every covered moving write path
    p, _, _, _ = setup_closed_case(9300)
    PriceSurvey.record(
        p,
        estimation_method=EstimationMethod.MEDIAN.value,
        methodology_justification="Mediana.",
    )
    assert PriceSurvey.objects.get(procurement=p).closed_at == t_later

    p, item, _, _ = setup_closed_case(9310)
    ItemEstimation.record_method(
        item=item,
        estimation_method=EstimationMethod.MIN.value,
        method_justification="Menor valor.",
    )
    assert PriceSurvey.objects.get(procurement=p).closed_at == t_later

    p, item, _, p_extra = setup_closed_case(9320)
    ScreeningDecision.record(item=item, candidate_id=p_extra.id, decision="accept")
    assert PriceSurvey.objects.get(procurement=p).closed_at == t_later

    p, item, p_out, _ = setup_closed_case(9330)
    ScreeningDecision.disregard(item=item, candidate_id=p_out.id, justification="Discrepante.")
    assert PriceSurvey.objects.get(procurement=p).closed_at == t_later

    now[0] = t_close
    p, item, p_out, _ = setup_closed_case(9340)
    now[0] = t_close
    ScreeningDecision.disregard(item=item, candidate_id=p_out.id, justification="Discrepante.")
    PriceSurvey.objects.filter(procurement=p).update(closed_at=t_close)
    now[0] = t_later
    ScreeningDecision.restore_disregarded(item=item, candidate_id=p_out.id)
    assert PriceSurvey.objects.get(procurement=p).closed_at == t_later

    now[0] = t_start
    p, item, _, _ = setup_closed_case(9350)
    pi_late = PublicItem.objects.create(
        id=9359,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=19359,
        item_number=1,
        description="Aguardando resultado",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("20.00"),
        awarded_unit_price=None,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name="Órgão 9359",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )
    now[0] = t_close
    ScreeningDecision.record(item=item, candidate_id=pi_late.id, decision="accept")
    PriceSurvey.objects.filter(procurement=p).update(closed_at=t_close)
    now[0] = t_later
    PriceSurvey.record_candidate_awarded_price(pi_late, awarded_unit_price=Decimal("17.50"))
    assert PriceSurvey.objects.get(procurement=p).closed_at == t_later


def test_calculation_price_predicate_requires_accept_not_disregarded_unit_and_usable_price():
    from pricing.candidates import Candidate
    from pricing.estimation import candidate_calculation_price, eligible_calculation_price

    c_ok = Candidate(
        id=1,
        description="Papel A4",
        unit="pacote",
        quantity=Decimal("10"),
        agency="Órgão",
        date=datetime.date(2026, 11, 1),
        awarded_unit_price=Decimal("25.50"),
    )
    c_diff_unit = Candidate(
        id=2,
        description="Papel A4",
        unit="unidade",
        quantity=Decimal("10"),
        agency="Órgão",
        date=datetime.date(2026, 11, 1),
        awarded_unit_price=Decimal("0.50"),
    )
    c_est = Candidate(
        id=3,
        description="Papel A4",
        unit="pacote",
        quantity=Decimal("10"),
        agency="Órgão",
        date=datetime.date(2026, 11, 1),
        awarded_unit_price=None,
        estimated_unit_price=Decimal("30.00"),
    )
    c_zero = Candidate(
        id=4,
        description="Papel A4",
        unit="pacote",
        quantity=Decimal("10"),
        agency="Órgão",
        date=datetime.date(2026, 11, 1),
        awarded_unit_price=Decimal("0.00"),
    )
    c_secret = Candidate(
        id=5,
        description="Papel A4",
        unit="pacote",
        quantity=Decimal("10"),
        agency="Órgão",
        date=datetime.date(2026, 11, 1),
        awarded_unit_price=Decimal("25.50"),
        secret_budget=True,
    )

    assert eligible_calculation_price(c_ok, "CAT:PCT") == Decimal("25.50")
    assert eligible_calculation_price(c_diff_unit, "CAT:PCT") is None
    assert eligible_calculation_price(c_est, "CAT:PCT") is None
    assert eligible_calculation_price(c_zero, "CAT:PCT") is None
    assert eligible_calculation_price(c_secret, "CAT:PCT") is None
    assert eligible_calculation_price(None, "CAT:PCT") is None

    assert candidate_calculation_price(
        c_ok, "CAT:PCT", decision="accept", manually_disregarded=False
    ) == Decimal("25.50")
    assert (
        candidate_calculation_price(c_ok, "CAT:PCT", decision="accept", manually_disregarded=True)
        is None
    )
    assert (
        candidate_calculation_price(c_ok, "CAT:PCT", decision="reject", manually_disregarded=False)
        is None
    )
    assert (
        candidate_calculation_price(c_ok, "CAT:PCT", decision=None, manually_disregarded=False)
        is None
    )
    assert (
        candidate_calculation_price(
            c_diff_unit, "CAT:PCT", decision="accept", manually_disregarded=False
        )
        is None
    )
    assert (
        candidate_calculation_price(c_est, "CAT:PCT", decision="accept", manually_disregarded=False)
        is None
    )


def test_post_closing_mismatched_unit_and_unpriced_candidates_do_not_move_closed_at(monkeypatch):
    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    t_later = datetime.datetime(2026, 12, 22, 16, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    proc, [item] = _make_procurement_with_items(1)
    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    for pk in (9401, 9402, 9403):
        pi = _make_public_item(pk, price="10.00")
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    pi_diff_unit = _make_public_item(9404, price="12.00", unit="unidade")
    pi_no_price = PublicItem.objects.create(
        id=9405,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=19405,
        item_number=1,
        description="Sem preço homologado",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("30.00"),
        awarded_unit_price=None,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name="Órgão 9405",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )
    pi_secret = PublicItem.objects.create(
        id=9406,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=19406,
        item_number=1,
        description="Orçamento sigiloso",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("0.00"),
        awarded_unit_price=Decimal("15.00"),
        has_result=True,
        secret_budget=True,
        published_on=datetime.date(2026, 11, 1),
        agency_name="Órgão 9406",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )

    now[0] = t_close
    PriceSurvey.close(proc)
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t_close

    now[0] = t_later
    for cand in (pi_diff_unit, pi_no_price, pi_secret):
        ScreeningDecision.record(item=item, candidate_id=cand.id, decision="accept")
        ScreeningDecision.disregard(item=item, candidate_id=cand.id, justification="Teste.")
        ScreeningDecision.restore_disregarded(item=item, candidate_id=cand.id)
        ScreeningDecision.record(item=item, candidate_id=cand.id, decision="reject")

    assert PriceSurvey.objects.get(procurement=proc).closed_at == t_close


def test_post_closing_auto_discarded_outlier_still_moves_closed_at(monkeypatch):
    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    t_later = datetime.datetime(2026, 12, 22, 16, 30, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    proc, [item] = _make_procurement_with_items(1)
    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    for pk in (9411, 9412, 9413, 9414, 9415):
        pi = _make_public_item(pk, price="10.00")
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")
    pi_outlier = _make_public_item(9416, price="500.00")

    now[0] = t_close
    PriceSurvey.close(proc)
    now[0] = t_later
    ScreeningDecision.record(item=item, candidate_id=pi_outlier.id, decision="accept")
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t_later


def test_open_survey_decision_does_not_query_public_item(monkeypatch):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    proc, [item] = _make_procurement_with_items(1)
    PriceSurvey.record_started(proc)
    pi = _make_public_item(9421, price="10.00")

    with CaptureQueriesContext(connection) as queries:
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    assert not any("ingestion_publicitem" in q["sql"] for q in queries)


def test_late_on_demand_awarded_price_advances_closed_at_and_repeat_same_price_does_not(
    monkeypatch,
):
    from ingestion.models import RawRecord
    from pricing.candidates import apply_fetched_item_result_record
    from pricing.views import summarize_procurement_estimation

    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    t_late = datetime.datetime(2026, 12, 22, 18, 0, tzinfo=datetime.UTC)
    t_repeat = datetime.datetime(2026, 12, 22, 19, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    proc, [item] = _make_procurement_with_items(1)
    PriceSurvey.record_started(proc)
    survey = PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média da série.",
    )
    for pk in (9431, 9432, 9433):
        pi = _make_public_item(pk, price="10.00")
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    pi_pending = PublicItem.objects.create(
        id=9434,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=19434,
        item_number=1,
        description="Candidato sem homologado ainda",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("15.00"),
        awarded_unit_price=None,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name="Órgão 9434",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )
    ScreeningDecision.record(item=item, candidate_id=pi_pending.id, decision="accept")

    now[0] = t_close
    PriceSurvey.close(proc)
    survey.refresh_from_db()
    assert survey.closed_at == t_close
    summary_before = summarize_procurement_estimation(proc, price_survey=survey)
    assert summary_before.item_summaries[item.id].estimated_value == Decimal("10.00")

    now[0] = t_late
    raw_result = RawRecord(
        endpoint="/api/pncp/v1/orgaos/00000000000007/compras/2026/19434/itens/1/resultados",
        fetched_at=t_late,
        status_code=200,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 17.50,
            }
        ],
    )
    apply_fetched_item_result_record(pi_pending, raw_result)

    pi_pending.refresh_from_db()
    assert pi_pending.awarded_unit_price == Decimal("17.50")
    survey.refresh_from_db()
    assert survey.closed_at == t_late
    summary_after = summarize_procurement_estimation(proc, price_survey=survey)
    assert summary_after.item_summaries[item.id].estimated_value == Decimal("11.875")

    # Repeat fetch with the same awarded price does not move closed_at
    now[0] = t_repeat
    raw_repeat = RawRecord(
        endpoint="/api/pncp/v1/orgaos/00000000000007/compras/2026/19434/itens/1/resultados",
        fetched_at=t_repeat,
        status_code=200,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": "17.5",
            }
        ],
    )
    apply_fetched_item_result_record(pi_pending, raw_repeat)
    survey.refresh_from_db()
    assert survey.closed_at == t_late


def test_failed_late_awarded_price_leaves_in_memory_item_without_the_rolled_back_price(
    monkeypatch,
):
    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    proc, [item] = _make_procurement_with_items(1)
    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média da série.",
    )
    for pk in (9441, 9442, 9443):
        pi = _make_public_item(pk, price="10.00")
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")
    pi_pending = PublicItem.objects.create(
        id=9444,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=19444,
        item_number=1,
        description="Candidato sem homologado ainda",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("15.00"),
        awarded_unit_price=None,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name="Órgão 9444",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )
    ScreeningDecision.record(item=item, candidate_id=pi_pending.id, decision="accept")
    now[0] = t_close
    PriceSurvey.close(proc)

    def _failing_advance(cls, *args, **kwargs):
        raise RuntimeError("falha ao avançar o encerramento")

    monkeypatch.setattr(PriceSurvey, "advance_closing", classmethod(_failing_advance))

    with pytest.raises(RuntimeError, match="falha ao avançar"):
        PriceSurvey.record_candidate_awarded_price(pi_pending, awarded_unit_price=Decimal("17.50"))

    assert pi_pending.awarded_unit_price is None
    pi_pending.refresh_from_db()
    assert pi_pending.awarded_unit_price is None


def test_late_on_demand_awarded_price_updates_only_affected_closed_surveys_in_same_tx(
    monkeypatch,
):
    from ingestion.models import RawRecord
    from pricing.candidates import apply_fetched_item_result_record

    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    t_late = datetime.datetime(2026, 12, 22, 18, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    pi_shared = PublicItem.objects.create(
        id=9441,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=19441,
        item_number=1,
        description="Candidato compartilhado",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("15.00"),
        awarded_unit_price=None,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name="Órgão 9441",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )

    # Survey A: closed, matching unit, accepted -> MUST move
    proc_a, [item_a] = _make_procurement_with_items(1)
    PriceSurvey.record_started(proc_a)
    PriceSurvey.record(
        proc_a, estimation_method=EstimationMethod.MEAN.value, methodology_justification="A."
    )
    ScreeningDecision.record(
        item=item_a, candidate_id=_make_public_item(9442, price="10.00").id, decision="accept"
    )
    ScreeningDecision.record(item=item_a, candidate_id=pi_shared.id, decision="accept")

    # Survey B: closed, mismatched unit ("CAT:UN" vs "pacote"), accepted -> MUST NOT move
    proc_b = Procurement.objects.create(title="Processo B unidade diferente")
    item_b = RequestedItem.objects.create(
        procurement=proc_b,
        short_description="Item B",
        description="Item em unidade",
        quantity=Decimal("5"),
        unit="CAT:UN",
    )
    PriceSurvey.record_started(proc_b)
    PriceSurvey.record(
        proc_b, estimation_method=EstimationMethod.MEAN.value, methodology_justification="B."
    )
    ScreeningDecision.record(
        item=item_b,
        candidate_id=_make_public_item(9443, price="10.00", unit="unidade").id,
        decision="accept",
    )
    ScreeningDecision.record(item=item_b, candidate_id=pi_shared.id, decision="accept")

    # Survey C: closed, matching unit, rejected -> MUST NOT move
    proc_c, [item_c] = _make_procurement_with_items(1)
    PriceSurvey.record_started(proc_c)
    PriceSurvey.record(
        proc_c, estimation_method=EstimationMethod.MEAN.value, methodology_justification="C."
    )
    ScreeningDecision.record(
        item=item_c, candidate_id=_make_public_item(9444, price="10.00").id, decision="accept"
    )
    ScreeningDecision.record(item=item_c, candidate_id=pi_shared.id, decision="reject")

    # Survey D: not closed yet, matching unit, accepted -> stays None
    proc_d, [item_d] = _make_procurement_with_items(1)
    PriceSurvey.record_started(proc_d)
    ScreeningDecision.record(item=item_d, candidate_id=pi_shared.id, decision="accept")

    now[0] = t_close
    PriceSurvey.close(proc_a)
    PriceSurvey.close(proc_b)
    PriceSurvey.close(proc_c)

    now[0] = t_late
    raw_result = RawRecord(
        endpoint="/api/pncp/v1/orgaos/00000000000007/compras/2026/19441/itens/1/resultados",
        fetched_at=t_late,
        status_code=200,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 18.00,
            }
        ],
    )
    apply_fetched_item_result_record(pi_shared, raw_result)

    assert PriceSurvey.objects.get(procurement=proc_a).closed_at == t_late
    assert PriceSurvey.objects.get(procurement=proc_b).closed_at == t_close
    assert PriceSurvey.objects.get(procurement=proc_c).closed_at == t_close
    assert PriceSurvey.objects.get(procurement=proc_d).closed_at is None


def test_survey_only_pending_requirement_hides_close_button_and_rejects_post_400(
    client, monkeypatch
):
    from pricing.estimation import PendingRequirement
    from pricing.views import summarize_procurement_estimation

    proc, [item] = _make_procurement_with_items(1)
    t_start = datetime.datetime(2026, 12, 22, 18, 42, tzinfo=datetime.UTC)
    monkeypatch.setattr(timezone, "now", lambda: t_start)
    _mock_empty_screening(monkeypatch)

    assert client.get(reverse("pricing:screening", args=[item.id])).status_code == 200
    survey = PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="",
    )
    for pk in (9451, 9452, 9453):
        pi = _make_public_item(pk, price="10.00")
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    summary = summarize_procurement_estimation(proc, price_survey=survey)
    assert summary.survey_pending == (PendingRequirement.METHODOLOGY_JUSTIFICATION_MISSING,)
    assert all(not item_summary.pending for item_summary in summary.item_summaries.values())

    html = client.get(reverse("procurement:detail", args=[proc.id])).content.decode()
    section = _survey_section(html)
    assert "Em andamento" in section
    assert "Encerrar" not in section

    close_resp = client.post(reverse("pricing:close_survey", args=[proc.id]))
    assert close_resp.status_code == 400
    assert PriceSurvey.objects.get(procurement=proc).closed_at is None


def test_item_only_pending_requirement_hides_close_button_and_rejects_post_400(client, monkeypatch):
    from pricing.estimation import PendingRequirement
    from pricing.views import summarize_procurement_estimation

    proc, [item] = _make_procurement_with_items(1)
    t_start = datetime.datetime(2026, 12, 22, 18, 42, tzinfo=datetime.UTC)
    monkeypatch.setattr(timezone, "now", lambda: t_start)
    _mock_empty_screening(monkeypatch)

    assert client.get(reverse("pricing:screening", args=[item.id])).status_code == 200
    survey = PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média para série homogênea.",
    )
    for pk in (9461, 9462):
        pi = _make_public_item(pk, price="10.00")
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    summary = summarize_procurement_estimation(proc, price_survey=survey)
    assert summary.survey_pending == ()
    assert summary.item_summaries[item.id].pending == (
        PendingRequirement.SAMPLE_JUSTIFICATION_MISSING,
    )

    html = client.get(reverse("procurement:detail", args=[proc.id])).content.decode()
    section = _survey_section(html)
    assert "Em andamento" in section
    assert "Encerrar" not in section

    close_resp = client.post(reverse("pricing:close_survey", args=[proc.id]))
    assert close_resp.status_code == 400
    assert PriceSurvey.objects.get(procurement=proc).closed_at is None


def test_price_survey_close_called_twice_at_model_layer_preserves_first_instant(monkeypatch):
    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    t_again = datetime.datetime(2026, 12, 22, 19, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    proc, _ = _make_procurement_with_items(1)
    PriceSurvey.record_started(proc)

    now[0] = t_close
    first = PriceSurvey.close(proc)
    assert first.closed_at == t_close

    now[0] = t_again
    second = PriceSurvey.close(proc)
    assert second.closed_at == t_close
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t_close


def test_model_record_candidate_awarded_price_for_manually_disregarded_does_not_move_closed_at(
    monkeypatch,
):
    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    t_later = datetime.datetime(2026, 12, 22, 18, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    proc, [item] = _make_procurement_with_items(1)
    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média da série.",
    )
    for pk in (9471, 9472):
        pi = _make_public_item(pk, price="10.00")
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    pi_disregarded = PublicItem.objects.create(
        id=9473,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=19473,
        item_number=1,
        description="Candidato desconsiderado aguardando resultado",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("15.00"),
        awarded_unit_price=None,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name="Órgão 9473",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )
    ScreeningDecision.record(item=item, candidate_id=pi_disregarded.id, decision="accept")
    ScreeningDecision.disregard(
        item=item, candidate_id=pi_disregarded.id, justification="Fora da faixa."
    )

    now[0] = t_close
    PriceSurvey.close(proc)
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t_close

    now[0] = t_later
    PriceSurvey.record_candidate_awarded_price(pi_disregarded, awarded_unit_price=Decimal("99.00"))

    pi_disregarded.refresh_from_db()
    assert pi_disregarded.awarded_unit_price == Decimal("99.00")
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t_close


def test_awarded_price_persistence_runtime_error_leaves_candidate_as_estimated_on_screening(
    client, monkeypatch
):
    from ingestion.models import RawRecord
    from pricing.candidates import fetch_awarded_price_on_demand

    proc, [item] = _make_procurement_with_items(1)
    pi_pending = PublicItem.objects.create(
        id=9481,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=19481,
        item_number=1,
        description="Item estimado com erro de persistência",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("22.00"),
        awarded_unit_price=None,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name="Órgão 9481",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )
    items_raw = RawRecord.objects.create(
        endpoint="/api/pncp/v1/orgaos/00000000000007/compras/2026/19481/itens",
        fetched_at=datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC),
        status_code=200,
        payload=[{"numeroItem": 1, "temResultado": True}],
    )
    pi_pending.raw_records.add(items_raw)

    raw_result = RawRecord(
        endpoint="/api/pncp/v1/orgaos/00000000000007/compras/2026/19481/itens/1/resultados",
        fetched_at=datetime.datetime(2026, 12, 22, 12, 5, tzinfo=datetime.UTC),
        status_code=200,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 40.00,
            }
        ],
    )

    monkeypatch.setattr(
        PriceSurvey,
        "record_candidate_awarded_price",
        classmethod(
            lambda cls, *args, **kwargs: (_ for _ in ()).throw(
                RuntimeError("Concurrent survey decision update")
            )
        ),
    )

    # Direct on-demand helper suppresses RuntimeError and leaves item estimated
    fetch_awarded_price_on_demand(pi_pending, fetch_fn=lambda **kwargs: raw_result)
    pi_pending.refresh_from_db()
    assert pi_pending.awarded_unit_price is None

    # Screening view: the search returns the pending candidate, so the screen must ask PNCP for
    # its price (the spy has to be called); the rolled-back write leaves it marked as estimado.
    network_calls = []

    def _network_spy(*args, **kwargs):
        network_calls.append(kwargs)
        return raw_result

    monkeypatch.setattr(
        views,
        "search_function",
        lambda **kwargs: [SimpleNamespace(item=pi_pending, score=0.9)],
    )
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(1, None, None, is_partial=False),
    )
    monkeypatch.setattr(views, "fetch_item_results_network", _network_spy)

    response = client.get(reverse("pricing:screening", args=[item.id]))
    assert response.status_code == 200
    assert len(network_calls) == 1
    html = response.content.decode()
    assert "estimado" in html


def test_late_on_demand_awarded_price_links_result_raw_record(monkeypatch):
    from ingestion.models import RawRecord
    from pricing.candidates import apply_fetched_item_result_record

    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    t_late = datetime.datetime(2026, 12, 22, 18, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    proc, [item] = _make_procurement_with_items(1)
    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    for pk in (9491, 9492, 9493):
        ScreeningDecision.record(
            item=item, candidate_id=_make_public_item(pk, price="10.00").id, decision="accept"
        )
    now[0] = t_close
    PriceSurvey.close(proc)

    pi_pending = PublicItem.objects.create(
        id=9494,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=19494,
        item_number=1,
        description="Pendente para vincular RawRecord",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("20.00"),
        awarded_unit_price=None,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name="Órgão 9494",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )
    ScreeningDecision.record(item=item, candidate_id=pi_pending.id, decision="accept")

    now[0] = t_late
    raw_result = RawRecord(
        endpoint="/api/pncp/v1/orgaos/00000000000007/compras/2026/19494/itens/1/resultados",
        fetched_at=t_late,
        status_code=200,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 40.00,
            }
        ],
    )
    apply_fetched_item_result_record(pi_pending, raw_result)
    assert pi_pending.raw_records.filter(endpoint__endswith="/resultados").count() == 1


def test_late_on_demand_awarded_price_rolls_back_when_advance_closing_fails(monkeypatch):
    from ingestion.models import RawRecord
    from pricing.candidates import apply_fetched_item_result_record

    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    t_late = datetime.datetime(2026, 12, 22, 18, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    proc, [item] = _make_procurement_with_items(1)
    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    for pk in (9501, 9502, 9503):
        ScreeningDecision.record(
            item=item, candidate_id=_make_public_item(pk, price="10.00").id, decision="accept"
        )
    now[0] = t_close
    PriceSurvey.close(proc)

    pi_pending = PublicItem.objects.create(
        id=9504,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=19504,
        item_number=1,
        description="Pendente rollback transacional",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("20.00"),
        awarded_unit_price=None,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name="Órgão 9504",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )
    ScreeningDecision.record(item=item, candidate_id=pi_pending.id, decision="accept")

    now[0] = t_late
    raw_result = RawRecord(
        endpoint="/api/pncp/v1/orgaos/00000000000007/compras/2026/19504/itens/1/resultados",
        fetched_at=t_late,
        status_code=200,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 40.00,
            }
        ],
    )

    def raise_boom(cls, *args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(PriceSurvey, "advance_closing", classmethod(raise_boom))
    with pytest.raises(RuntimeError, match="boom"):
        apply_fetched_item_result_record(pi_pending, raw_result)

    pi_pending.refresh_from_db()
    assert pi_pending.awarded_unit_price is None
    assert pi_pending.raw_records.count() == 0
    assert RawRecord.objects.filter(endpoint=raw_result.endpoint).count() == 0


def test_late_on_demand_awarded_price_advances_every_affected_closed_survey(monkeypatch):
    from ingestion.models import RawRecord
    from pricing.candidates import apply_fetched_item_result_record

    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    t_late = datetime.datetime(2026, 12, 22, 18, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    proc_a, [item_a] = _make_procurement_with_items(1)
    proc_b, [item_b] = _make_procurement_with_items(1)
    for idx, (proc, item) in enumerate(((proc_a, item_a), (proc_b, item_b))):
        PriceSurvey.record_started(proc)
        PriceSurvey.record(
            proc,
            estimation_method=EstimationMethod.MEAN.value,
            methodology_justification="Média.",
        )
        base = 9510 + idx * 10
        for pk in (base, base + 1, base + 2):
            ScreeningDecision.record(
                item=item, candidate_id=_make_public_item(pk, price="10.00").id, decision="accept"
            )

    pi_shared = PublicItem.objects.create(
        id=9530,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=19530,
        item_number=1,
        description="Pendente em duas pesquisas encerradas",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("20.00"),
        awarded_unit_price=None,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name="Órgão 9530",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )
    for item in (item_a, item_b):
        ScreeningDecision.record(item=item, candidate_id=pi_shared.id, decision="accept")

    now[0] = t_close
    PriceSurvey.close(proc_a)
    PriceSurvey.close(proc_b)

    now[0] = t_late
    raw_result = RawRecord(
        endpoint="/api/pncp/v1/orgaos/00000000000007/compras/2026/19530/itens/1/resultados",
        fetched_at=t_late,
        status_code=200,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 40.00,
            }
        ],
    )
    apply_fetched_item_result_record(pi_shared, raw_result)

    assert PriceSurvey.objects.get(procurement=proc_a).closed_at == t_late
    assert PriceSurvey.objects.get(procurement=proc_b).closed_at == t_late


def test_ast_guard_catches_loop_annotation_with_walrus_and_setattr_loopholes(tmp_path):
    sample = tmp_path / "pricing" / "sneaky.py"
    sample.parent.mkdir(parents=True)
    sample.write_text(
        """from pricing.models import PriceSurvey

def via_for_loop():
    for s in PriceSurvey.objects.all():
        s.save()

def via_enumerated_for_loop():
    for _, s in enumerate(PriceSurvey.objects.all()):
        s.delete()

def via_annotated_assign(helper):
    s: PriceSurvey = helper()
    s.save()

def via_annotated_value():
    s: object = PriceSurvey.objects.first()
    s.save()

def via_setattr_protected_attr(obj, val):
    setattr(obj, "closed_at", val)

def via_setattr_tainted_target(val):
    s = PriceSurvey.objects.first()
    setattr(s, "estimation_method", val)

def via_comprehension():
    return [s.save() for s in PriceSurvey.objects.all()]

def via_with_and_walrus():
    with PriceSurvey.objects.first() as s:
        s.save()
    if (w := PriceSurvey.objects.first()) is not None:
        w.delete()

def via_getattr():
    s = PriceSurvey.objects.first()
    getattr(s, "save")()
"""
    )

    outside_writes, _, _ = _scan_codebase_orm_and_awarded_price_writes(code_dir=tmp_path)
    flagged_fns = {qual for _, qual, _, _ in outside_writes}
    assert flagged_fns == {
        "via_for_loop",
        "via_enumerated_for_loop",
        "via_annotated_assign",
        "via_annotated_value",
        "via_setattr_protected_attr",
        "via_setattr_tainted_target",
        "via_comprehension",
        "via_with_and_walrus",
        "via_getattr",
    }


ITEM_FORM_DATA = {
    "short_description": "Caneta",
    "description": "Caneta esferográfica azul",
    "quantity": "10",
    "unit": "CAT:UN",
    "requesting_department": "Educação",
}


def _is_price_survey_lock(sql: str) -> bool:
    return 'FROM "pricing_pricesurvey"' in sql and "FOR UPDATE" in sql


def _is_requested_item_write(sql: str) -> bool:
    return sql.startswith(
        (
            'INSERT INTO "procurement_requesteditem"',
            'UPDATE "procurement_requesteditem"',
            'DELETE FROM "procurement_requesteditem"',
        )
    )


@pytest.mark.parametrize("action", ["create", "edit", "delete"])
def test_item_writes_lock_the_price_survey_before_touching_items(client, action):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    proc, [item] = _make_procurement_with_items(1)
    PriceSurvey.record_started(proc)
    if action == "create":
        url, data = reverse("procurement:detail", args=[proc.id]), ITEM_FORM_DATA
    elif action == "edit":
        url, data = reverse("procurement:item_edit", args=[item.id]), ITEM_FORM_DATA
    else:
        url, data = reverse("procurement:item_delete", args=[item.id]), {}

    with CaptureQueriesContext(connection) as context:
        response = client.post(url, data)

    assert response.status_code == 302
    sqls = [query["sql"] for query in context.captured_queries]
    lock_positions = [i for i, sql in enumerate(sqls) if _is_price_survey_lock(sql)]
    write_positions = [i for i, sql in enumerate(sqls) if _is_requested_item_write(sql)]
    assert lock_positions, "item write must lock the PriceSurvey row when it exists"
    assert write_positions, "item write must reach requested items"
    assert lock_positions[0] < write_positions[0]


def test_saving_the_survey_justification_locks_the_price_survey(client):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    proc, _items = _make_procurement_with_items(1)
    PriceSurvey.record_started(proc)

    with CaptureQueriesContext(connection) as context:
        response = client.post(
            reverse("pricing:survey", args=[proc.id]),
            {
                "estimation_method": EstimationMethod.MEAN.value,
                "methodology_justification": "Média.",
            },
        )

    assert response.status_code == 302
    sqls = [query["sql"] for query in context.captured_queries]
    assert any(_is_price_survey_lock(sql) for sql in sqls)


def _make_pending_public_item(pk: int) -> PublicItem:
    return PublicItem.objects.create(
        id=pk,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=100 + pk,
        item_number=1,
        description=f"Candidato pendente {pk}",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("15.00"),
        awarded_unit_price=None,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name=f"Órgão {pk}",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )


def test_record_candidate_awarded_price_locks_survey_then_decisions_then_public_item(
    monkeypatch,
):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    proc, [item] = _make_procurement_with_items(1)
    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média da série.",
    )
    for pk in (9471, 9472, 9473):
        ScreeningDecision.record(
            item=item, candidate_id=_make_public_item(pk).id, decision="accept"
        )
    pi_pending = _make_pending_public_item(9474)
    ScreeningDecision.record(item=item, candidate_id=pi_pending.id, decision="accept")
    now[0] = t_close
    PriceSurvey.close(proc)

    with CaptureQueriesContext(connection) as context:
        PriceSurvey.record_candidate_awarded_price(pi_pending, awarded_unit_price=Decimal("17.50"))

    sqls = [query["sql"] for query in context.captured_queries]

    def first_lock(table: str) -> int | None:
        # The locked table is the first FROM of a query; subqueries may name other tables.
        def locks(sql: str) -> bool:
            first_from = re.search(r'\bFROM "([^"]+)"', sql)
            return bool(
                first_from and first_from.group(1) == table and sql.rstrip().endswith("FOR UPDATE")
            )

        return next((i for i, sql in enumerate(sqls) if locks(sql)), None)

    survey_at = first_lock("pricing_pricesurvey")
    decision_at = first_lock("pricing_screeningdecision")
    public_item_at = first_lock("ingestion_publicitem")
    assert survey_at is not None, "closing-sensitive survey rows must be locked"
    assert decision_at is not None, "accepted decisions must be locked"
    assert public_item_at is not None, "the public item record must be locked"
    assert survey_at < decision_at < public_item_at


def test_guard_docstring_names_the_two_cases_it_does_not_catch(tmp_path):
    # Known misses, checked on fixtures: the guard passes both, and its docstring says so.
    # If the scanner ever starts catching one, this test fails and the docstring must change.
    (tmp_path / "pricing").mkdir()
    (tmp_path / "pricing" / "public_item_flip.py").write_text(
        "def flip(public_item):\n"
        "    public_item.unit = 'caixa'\n"
        "    public_item.secret_budget = True\n"
        "    public_item.save(update_fields=['unit', 'secret_budget'])\n",
        encoding="utf-8",
    )
    (tmp_path / "pricing" / "unannotated_save.py").write_text(
        "def close(survey):\n    survey.save()\n",
        encoding="utf-8",
    )

    outside, _writers, _awarded = _scan_codebase_orm_and_awarded_price_writes(code_dir=tmp_path)

    assert outside == []
    doc = _scan_codebase_orm_and_awarded_price_writes.__doc__ or ""
    assert "PublicItem" in doc and "secret_budget" in doc
    assert "save()" in doc and "unannotated parameter" in doc
