import datetime
import hashlib
import json
from decimal import Decimal

import pytest
from django.utils import timezone
from quotation_map_factories import create_public_item_with_records

from pricing import issuance
from pricing.estimation import PENDING_REQUIREMENT_LABELS, EstimationMethod, PendingRequirement
from pricing.issuance import QuotationMapIssuanceRefused
from pricing.models import IssuedQuotationMap, PriceSurvey, ScreeningDecision
from pricing.views import summarize_procurement_estimation
from procurement.models import Procurement, RequestedItem

pytestmark = pytest.mark.django_db

T_START = datetime.datetime(2026, 12, 22, 18, 42, tzinfo=datetime.UTC)
T_CLOSE = datetime.datetime(2026, 12, 22, 20, 15, tzinfo=datetime.UTC)
T_ISSUE = datetime.datetime(2026, 12, 22, 21, 0, tzinfo=datetime.UTC)
RESPONSIBLE = "Responsável Fictício"
PRICES = ("27.80", "27.90", "28.00")
ACTION_HINT = "Ação: descartar o candidato na triagem."


@pytest.fixture
def clock(monkeypatch):
    now = [T_START]
    monkeypatch.setattr(timezone, "now", lambda: now[0])
    return now


@pytest.fixture
def issuer(django_user_model):
    return django_user_model.objects.create(username="pregoeiro-ficticio")


def _fake_pdf(document):
    return b"%PDF-1.7 documento ficticio " + document.canonical_sha256.encode("ascii")


def _results(cnpj: str, seq: int, price: str) -> list[dict]:
    return [
        {
            "numeroItem": 1,
            "sequencialResultado": 2,
            "dataResultado": "2026-10-28",
            "numeroControlePNCPCompra": f"{cnpj}-1-{seq:06d}/2026",
            "valorUnitarioHomologado": float(price),
            "situacaoCompraItemResultadoNome": "Informado",
            "dataCancelamento": None,
            "niFornecedor": "99999999999",
            "nomeRazaoSocialFornecedor": "DEMO-Pessoa Física Sigilosa",
        }
    ]


def _closed_procurement(clock, *, prices=PRICES, incomplete_candidate: int | None = None):
    """Closed synthetic survey: one item, accepted candidates with PNCP records."""
    proc = Procurement.objects.create(title="Processo fictício de emissão")
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Item fictício 1",
        description="Descrição fictícia do item 1",
        quantity=Decimal("10"),
        unit="CAT:UN",
    )
    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média da série fictícia.",
    )
    for index, price in enumerate(prices, start=1):
        cnpj = f"1000000000000{index}"
        pi = create_public_item_with_records(
            cnpj=cnpj,
            purchase_sequence=index,
            awarded_price=Decimal(price),
            results_payload=_results(cnpj, index, price),
            include_pub=index != incomplete_candidate,
        )
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")
    clock[0] = T_CLOSE
    PriceSurvey.close(proc)
    return proc


def _issue(proc, user, *, render=_fake_pdf, now=T_ISSUE, responsible=RESPONSIBLE):
    return issuance.issue_quotation_map(
        proc.id,
        user=user,
        research_responsible=responsible,
        render_pdf=render,
        now=now,
    )


def test_issue_refuses_survey_that_is_not_closed(clock, issuer):
    proc = _closed_procurement(clock)
    PriceSurvey.objects.filter(procurement=proc).update(closed_at=None)

    with pytest.raises(QuotationMapIssuanceRefused) as refused:
        _issue(proc, issuer)

    assert "Só emite pesquisa encerrada." in refused.value.reasons
    assert IssuedQuotationMap.objects.count() == 0


def test_issue_refuses_pending_survey_requirement_and_names_it_in_portuguese(clock, issuer):
    proc = Procurement.objects.create(title="Processo sem justificativa")
    RequestedItem.objects.create(
        procurement=proc,
        short_description="Item fictício",
        description="Descrição fictícia",
        quantity=Decimal("1"),
        unit="CAT:UN",
    )
    PriceSurvey.record_started(proc)
    PriceSurvey.close(proc)

    with pytest.raises(QuotationMapIssuanceRefused) as refused:
        _issue(proc, issuer)

    label = PENDING_REQUIREMENT_LABELS[PendingRequirement.METHODOLOGY_JUSTIFICATION_MISSING]
    assert label in refused.value.reasons
    assert IssuedQuotationMap.objects.count() == 0


def test_issue_refuses_survey_without_items(clock, issuer):
    proc = Procurement.objects.create(title="Processo sem itens")
    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média da série fictícia.",
    )
    PriceSurvey.close(proc)

    with pytest.raises(QuotationMapIssuanceRefused) as refused:
        _issue(proc, issuer)

    assert "Nenhum item cadastrado." in refused.value.reasons
    assert IssuedQuotationMap.objects.count() == 0


def test_issue_refuses_blank_research_responsible(clock, issuer):
    proc = _closed_procurement(clock)

    with pytest.raises(QuotationMapIssuanceRefused) as refused:
        _issue(proc, issuer, responsible="   ")

    assert "Informe o responsável pela pesquisa." in refused.value.reasons
    assert IssuedQuotationMap.objects.count() == 0


def test_issue_refuses_demonstration_procurement_because_it_has_no_pncp_record(issuer):
    proc = Procurement.objects.create(title="Processo de demonstração", is_demo=True)

    with pytest.raises(QuotationMapIssuanceRefused) as refused:
        _issue(proc, issuer)

    assert any("demonstração" in reason for reason in refused.value.reasons)
    assert IssuedQuotationMap.objects.count() == 0


def test_issue_refuses_whole_document_when_one_price_lacks_provenance_and_lists_the_gap(
    clock, issuer
):
    proc = _closed_procurement(clock, incomplete_candidate=2)

    with pytest.raises(QuotationMapIssuanceRefused) as refused:
        _issue(proc, issuer)

    assert len(refused.value.gaps) == 1
    gap = refused.value.gaps[0]
    assert gap.price == Decimal("27.90")
    assert gap.agency_name == "Prefeitura Fictícia A"
    assert gap.reason_code == "missing_publication_record"
    assert gap.action_hint == ACTION_HINT
    assert IssuedQuotationMap.objects.count() == 0


def test_renderer_failure_saves_nothing(clock, issuer):
    proc = _closed_procurement(clock)

    def broken_renderer(document):
        raise RuntimeError("renderizador indisponível")

    with pytest.raises(RuntimeError, match="renderizador indisponível"):
        _issue(proc, issuer, render=broken_renderer)

    assert IssuedQuotationMap.objects.count() == 0


def test_first_issue_stores_version_one_with_matching_digests_and_fields(clock, issuer):
    proc = _closed_procurement(clock)

    record = _issue(proc, issuer)

    assert record.version == 1
    assert record.issued_at == T_ISSUE
    assert record.issued_by == issuer
    assert record.research_responsible == RESPONSIBLE
    assert record.canonical_form_name == "mapa-de-cotacao"
    assert record.canonical_form_version == 1
    assert record.canonical_sha256 == hashlib.sha256(record.canonical_text.encode()).hexdigest()
    assert record.pdf_sha256 == hashlib.sha256(record.pdf_bytes).hexdigest()
    assert record.pdf_bytes.startswith(b"%PDF-1.7")
    assert len(record.calculation_fingerprint) == 64
    payload = json.loads(record.canonical_text)
    assert payload["versao"] == 1
    assert payload["responsavel"] == RESPONSIBLE


def test_second_issue_without_change_is_allowed_and_keeps_version_one_bytes(clock, issuer):
    proc = _closed_procurement(clock)
    first = _issue(proc, issuer)
    first_text = first.canonical_text

    second = _issue(proc, issuer, now=T_ISSUE + datetime.timedelta(minutes=5))

    first.refresh_from_db()
    assert first.canonical_text == first_text
    assert second.version == 2
    assert second.calculation_fingerprint == first.calculation_fingerprint
    assert second.canonical_sha256 != first.canonical_sha256


def test_change_after_issue_leaves_version_one_and_notice_asks_for_new_version(clock, issuer):
    proc = _closed_procurement(clock)
    first = _issue(proc, issuer)
    first_text = first.canonical_text

    clock[0] = T_ISSUE + datetime.timedelta(hours=1)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Outra justificativa fictícia.",
    )

    first.refresh_from_db()
    assert first.canonical_text == first_text
    survey = PriceSurvey.objects.get(procurement=proc)
    summary = summarize_procurement_estimation(proc, price_survey=survey)
    notice = issuance.quotation_map_change_notice(
        procurement=proc,
        price_survey=survey,
        summary=summary,
        latest=first,
    )
    assert notice == "A pesquisa mudou depois da versão 1. Emita uma nova versão."


def test_change_notice_is_absent_without_a_version_and_when_nothing_changed(clock, issuer):
    proc = _closed_procurement(clock)
    survey = PriceSurvey.objects.get(procurement=proc)
    summary = summarize_procurement_estimation(proc, price_survey=survey)
    assert (
        issuance.quotation_map_change_notice(
            procurement=proc, price_survey=survey, summary=summary, latest=None
        )
        is None
    )

    latest = _issue(proc, issuer)
    assert (
        issuance.quotation_map_change_notice(
            procurement=proc, price_survey=survey, summary=summary, latest=latest
        )
        is None
    )


def test_change_notice_says_when_survey_lost_condition_without_computing_fingerprint(
    clock, issuer, monkeypatch
):
    proc = _closed_procurement(clock)
    latest = _issue(proc, issuer)
    RequestedItem.objects.create(
        procurement=proc,
        short_description="Item sem preço",
        description="Descrição fictícia sem preço",
        quantity=Decimal("1"),
        unit="CAT:UN",
    )
    survey = PriceSurvey.objects.get(procurement=proc)
    summary = summarize_procurement_estimation(proc, price_survey=survey)

    def must_not_run(**kwargs):
        raise AssertionError("fingerprint não deve ser calculado sem condição de emitir")

    monkeypatch.setattr(issuance, "compute_calculation_fingerprint", must_not_run)

    notice = issuance.quotation_map_change_notice(
        procurement=proc,
        price_survey=survey,
        summary=summary,
        latest=latest,
    )

    assert notice.startswith("A pesquisa deixou de ter condição de emitir:")
    assert PENDING_REQUIREMENT_LABELS[PendingRequirement.NO_PRICES_IN_CALCULATION] in notice
