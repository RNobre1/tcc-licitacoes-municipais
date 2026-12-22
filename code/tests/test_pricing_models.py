import datetime
from decimal import Decimal

import pytest
from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from pricing.estimation import EstimationMethod
from pricing.models import ItemEstimation, PriceSurvey, ScreeningDecision
from procurement.models import Procurement, RequestedItem

pytestmark = pytest.mark.django_db


def _make_item(
    *,
    short_description: str = "Papel sulfite",
    description: str = "A4 branco, resma com 500 folhas",
) -> RequestedItem:
    proc = Procurement.objects.create(title="Processo de aquisição sintética")
    return RequestedItem.objects.create(
        procurement=proc,
        short_description=short_description,
        description=description,
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )


def test_price_survey_defaults_and_one_to_one_constraint():
    proc = Procurement.objects.create(title="Aquisição de material de escritório")
    survey = PriceSurvey.objects.create(procurement=proc)

    assert survey.estimation_method == ""
    assert survey.methodology_justification == ""
    assert survey.created_at is not None
    assert survey.updated_at is not None

    with pytest.raises(IntegrityError), transaction.atomic():
        PriceSurvey.objects.create(procurement=proc, estimation_method=EstimationMethod.MEAN)


@pytest.mark.parametrize("invalid_method", ["average", "MEAN", "mode", "banana"])
def test_price_survey_method_check_constraint_rejects_invalid_values(invalid_method):
    proc = Procurement.objects.create(title="Processo com método inválido")
    with pytest.raises(IntegrityError), transaction.atomic():
        PriceSurvey.objects.create(procurement=proc, estimation_method=invalid_method)


def test_price_survey_record_atomic_upsert_and_timestamps(monkeypatch):
    proc = Procurement.objects.create(title="Processo com pesquisa")
    t0 = datetime.datetime(2026, 12, 21, 9, 0, 0, tzinfo=datetime.UTC)
    t1 = datetime.datetime(2026, 12, 21, 10, 15, 0, tzinfo=datetime.UTC)
    now = [t0]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    s1 = PriceSurvey.record(
        procurement=proc,
        estimation_method=EstimationMethod.MEDIAN,
        methodology_justification="Série com dispersão moderada.",
    )
    assert s1.created_at == t0
    assert s1.updated_at == t0

    now[0] = t1
    with CaptureQueriesContext(connection) as queries:
        s2 = PriceSurvey.record(
            procurement=proc,
            estimation_method=EstimationMethod.MEAN,
            methodology_justification="Atualizado após revisão.",
        )

    write_queries = [
        q["sql"]
        for q in queries
        if "pricing_pricesurvey" in q["sql"] and not q["sql"].lstrip().startswith("SELECT")
    ]
    assert len(write_queries) == 1
    assert "ON CONFLICT" in write_queries[0]

    refreshed = PriceSurvey.objects.get(procurement=proc)
    assert refreshed.id == s2.id
    assert refreshed.estimation_method == EstimationMethod.MEAN
    assert refreshed.methodology_justification == "Atualizado após revisão."
    assert refreshed.created_at == t0
    assert refreshed.updated_at == t1


def test_item_estimation_defaults_and_one_to_one_constraint():
    item = _make_item()
    est = ItemEstimation.objects.create(
        item=item,
        recorded_item_id=item.id,
        item_short_description=item.short_description,
        item_description=item.description,
    )

    assert est.estimation_method == ""
    assert est.method_justification == ""
    assert est.sample_justification == ""
    assert est.created_at is not None
    assert est.updated_at is not None

    with pytest.raises(IntegrityError), transaction.atomic():
        ItemEstimation.objects.create(
            item=item,
            recorded_item_id=item.id,
            estimation_method=EstimationMethod.MIN,
        )


@pytest.mark.parametrize("invalid_method", ["average", "MIN", "mode", "banana"])
def test_item_estimation_method_check_constraint_rejects_invalid_values(invalid_method):
    item = _make_item()
    with pytest.raises(IntegrityError), transaction.atomic():
        ItemEstimation.objects.create(
            item=item,
            recorded_item_id=item.id,
            estimation_method=invalid_method,
        )


def test_item_estimation_record_methods_do_not_clobber_each_other(monkeypatch):
    item = _make_item()
    t0 = datetime.datetime(2026, 12, 21, 9, 0, 0, tzinfo=datetime.UTC)
    t1 = datetime.datetime(2026, 12, 21, 9, 30, 0, tzinfo=datetime.UTC)
    t2 = datetime.datetime(2026, 12, 21, 10, 0, 0, tzinfo=datetime.UTC)
    now = [t0]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    ItemEstimation.record_method(
        item=item,
        estimation_method=EstimationMethod.MIN,
        method_justification="Menor valor pelo risco de sobrepreço.",
    )
    now[0] = t1
    ItemEstimation.record_sample_justification(
        item=item,
        sample_justification="Apenas dois fornecedores comparáveis no PNCP.",
    )

    est = ItemEstimation.objects.get(item=item)
    assert est.estimation_method == EstimationMethod.MIN
    assert est.method_justification == "Menor valor pelo risco de sobrepreço."
    assert est.sample_justification == "Apenas dois fornecedores comparáveis no PNCP."
    assert est.created_at == t0
    assert est.updated_at == t1

    now[0] = t2
    ItemEstimation.record_method(
        item=item,
        estimation_method="",
        method_justification="",
    )
    est.refresh_from_db()
    assert est.estimation_method == ""
    assert est.method_justification == ""
    assert est.sample_justification == "Apenas dois fornecedores comparáveis no PNCP."
    assert est.created_at == t0
    assert est.updated_at == t2


def test_deleting_item_keeps_item_estimation_with_snapshot_copies():
    item = _make_item(
        short_description="Caneta azul",
        description="Caneta esferográfica ponta média 1,0 mm",
    )
    item_id = item.id
    ItemEstimation.record_method(
        item=item,
        estimation_method=EstimationMethod.MEDIAN,
        method_justification="Preços assimétricos.",
    )
    ItemEstimation.record_sample_justification(
        item=item,
        sample_justification="Amostra reduzida.",
    )

    item.delete()

    kept = ItemEstimation.objects.get(recorded_item_id=item_id)
    assert kept.item is None
    assert kept.recorded_item_id == item_id
    assert kept.item_short_description == "Caneta azul"
    assert kept.item_description == "Caneta esferográfica ponta média 1,0 mm"
    assert kept.estimation_method == EstimationMethod.MEDIAN
    assert kept.method_justification == "Preços assimétricos."
    assert kept.sample_justification == "Amostra reduzida."


def test_screening_decision_disregard_constraints_and_lifecycle(monkeypatch):
    item = _make_item()
    t0 = datetime.datetime(2026, 12, 21, 8, 0, 0, tzinfo=datetime.UTC)
    t1 = datetime.datetime(2026, 12, 21, 8, 10, 0, tzinfo=datetime.UTC)
    t2 = datetime.datetime(2026, 12, 21, 8, 20, 0, tzinfo=datetime.UTC)
    now = [t0]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    # DB constraint forbids manual disregard on rejected or without non-blank justification
    with pytest.raises(IntegrityError), transaction.atomic():
        ScreeningDecision.objects.create(
            item=item,
            recorded_item_id=item.id,
            candidate_id=501,
            decision=ScreeningDecision.Decision.REJECT,
            manually_disregarded=True,
            disregard_justification="Motivo",
        )

    for blank in ("", "   \t\n "):
        with pytest.raises(IntegrityError), transaction.atomic():
            ScreeningDecision.objects.create(
                item=item,
                recorded_item_id=item.id,
                candidate_id=502,
                decision=ScreeningDecision.Decision.ACCEPT,
                manually_disregarded=True,
                disregard_justification=blank,
            )

    dec = ScreeningDecision.record(
        item=item,
        candidate_id=503,
        decision=ScreeningDecision.Decision.ACCEPT,
    )
    assert dec.manually_disregarded is False
    assert dec.disregard_justification == ""

    with pytest.raises(ValueError):
        ScreeningDecision.disregard(item=item, candidate_id=503, justification="   ")

    now[0] = t1
    disregarded = ScreeningDecision.disregard(
        item=item,
        candidate_id=503,
        justification="  Frete distorceu o valor unitário.  ",
    )
    assert disregarded.manually_disregarded is True
    assert disregarded.disregard_justification == "Frete distorceu o valor unitário."
    assert disregarded.created_at == t0
    assert disregarded.updated_at == t1

    now[0] = t2
    restored = ScreeningDecision.restore_disregarded(item=item, candidate_id=503)
    assert restored.decision == ScreeningDecision.Decision.ACCEPT
    assert restored.manually_disregarded is False
    assert restored.disregard_justification == ""
    assert restored.created_at == t0
    assert restored.updated_at == t2

    # Disregarding then rejecting via record() clears manual disregard in one query
    ScreeningDecision.disregard(item=item, candidate_id=503, justification="Preço atípico")
    redecided = ScreeningDecision.record(
        item=item,
        candidate_id=503,
        decision=ScreeningDecision.Decision.REJECT,
    )
    assert redecided.decision == ScreeningDecision.Decision.REJECT
    assert redecided.manually_disregarded is False
    assert redecided.disregard_justification == ""


def test_screening_decision_reaccept_preserves_disregard_and_reject_clears_it():
    item = _make_item()
    ScreeningDecision.record(
        item=item,
        candidate_id=504,
        decision=ScreeningDecision.Decision.ACCEPT,
    )
    ScreeningDecision.disregard(
        item=item,
        candidate_id=504,
        justification="Frete incompatível.",
    )

    reaccepted = ScreeningDecision.record(
        item=item,
        candidate_id=504,
        decision=ScreeningDecision.Decision.ACCEPT,
    )
    assert reaccepted.decision == ScreeningDecision.Decision.ACCEPT
    assert reaccepted.manually_disregarded is True
    assert reaccepted.disregard_justification == "Frete incompatível."
    persisted = ScreeningDecision.objects.get(item=item, candidate_id=504)
    assert persisted.manually_disregarded is True
    assert persisted.disregard_justification == "Frete incompatível."

    rejected = ScreeningDecision.record(
        item=item,
        candidate_id=504,
        decision=ScreeningDecision.Decision.REJECT,
    )
    assert rejected.decision == ScreeningDecision.Decision.REJECT
    assert rejected.manually_disregarded is False
    assert rejected.disregard_justification == ""
    persisted.refresh_from_db()
    assert persisted.decision == ScreeningDecision.Decision.REJECT
    assert persisted.manually_disregarded is False
    assert persisted.disregard_justification == ""


def test_restore_disregarded_only_updates_the_given_item():
    item_a = _make_item(short_description="Item A", description="Papel A")
    item_b = _make_item(short_description="Item B", description="Papel B")
    shared_candidate_id = 505

    ScreeningDecision.record(
        item=item_a,
        candidate_id=shared_candidate_id,
        decision=ScreeningDecision.Decision.ACCEPT,
    )
    ScreeningDecision.record(
        item=item_b,
        candidate_id=shared_candidate_id,
        decision=ScreeningDecision.Decision.ACCEPT,
    )
    ScreeningDecision.disregard(
        item=item_a,
        candidate_id=shared_candidate_id,
        justification="Justificativa A",
    )
    ScreeningDecision.disregard(
        item=item_b,
        candidate_id=shared_candidate_id,
        justification="Justificativa B",
    )

    ScreeningDecision.restore_disregarded(item=item_a, candidate_id=shared_candidate_id)

    dec_a = ScreeningDecision.objects.get(item=item_a, candidate_id=shared_candidate_id)
    dec_b = ScreeningDecision.objects.get(item=item_b, candidate_id=shared_candidate_id)
    assert dec_a.manually_disregarded is False
    assert dec_a.disregard_justification == ""
    assert dec_b.manually_disregarded is True
    assert dec_b.disregard_justification == "Justificativa B"


def test_screening_decision_disregard_rejects_rejected_decision():
    item = _make_item()
    ScreeningDecision.record(
        item=item,
        candidate_id=506,
        decision=ScreeningDecision.Decision.REJECT,
    )

    with pytest.raises(ValueError, match="Only accepted candidates"):
        ScreeningDecision.disregard(
            item=item,
            candidate_id=506,
            justification="Valor incompatível.",
        )

    dec = ScreeningDecision.objects.get(item=item, candidate_id=506)
    assert dec.decision == ScreeningDecision.Decision.REJECT
    assert dec.manually_disregarded is False
    assert dec.disregard_justification == ""
