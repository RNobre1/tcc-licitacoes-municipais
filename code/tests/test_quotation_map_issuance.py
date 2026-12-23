import datetime
import hashlib
import json
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from quotation_map_factories import closed_procurement

from ingestion.models import PublicItem
from pricing import issuance
from pricing.canonical_form import CANONICAL_KEYS
from pricing.estimation import PENDING_REQUIREMENT_LABELS, EstimationMethod, PendingRequirement
from pricing.issuance import QuotationMapIssuanceRefused
from pricing.models import IssuedQuotationMap, ItemEstimation, PriceSurvey, ScreeningDecision
from pricing.views import summarize_procurement_estimation
from procurement.models import Procurement, RequestedItem

pytestmark = pytest.mark.django_db

T_ISSUE = datetime.datetime(2026, 12, 22, 21, 0, tzinfo=datetime.UTC)
RESPONSIBLE = "Responsável Fictício"
ACTION_HINT = "Ação: descartar o candidato na triagem."


@pytest.fixture
def issuer(django_user_model):
    return django_user_model.objects.create(username="pregoeiro-ficticio")


def _fake_pdf(document):
    return b"%PDF-1.7 documento ficticio " + document.canonical_sha256.encode("ascii")


def _issue(proc, user, *, render=_fake_pdf, now=T_ISSUE, responsible=RESPONSIBLE):
    return issuance.issue_quotation_map(
        proc.id,
        user=user,
        research_responsible=responsible,
        render_pdf=render,
        now=now,
    )


def test_issue_refuses_survey_that_is_not_closed(issuer):
    proc = closed_procurement()
    PriceSurvey.objects.filter(procurement=proc).update(closed_at=None)

    with pytest.raises(QuotationMapIssuanceRefused) as refused:
        _issue(proc, issuer)

    assert "Só emite pesquisa encerrada." in refused.value.reasons
    assert IssuedQuotationMap.objects.count() == 0


def test_issue_without_survey_row_refuses_before_locking_the_items(issuer, monkeypatch):
    proc = Procurement.objects.create(title="Processo sem pesquisa")
    RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel sulfite",
        description="A4 branco",
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )
    lock_requests: list[bool] = []
    load_rows = issuance.load_estimation_rows

    def spy(*args, **kwargs):
        lock_requests.append(kwargs.get("lock", False))
        return load_rows(*args, **kwargs)

    monkeypatch.setattr(issuance, "load_estimation_rows", spy)

    with pytest.raises(QuotationMapIssuanceRefused) as refused:
        _issue(proc, issuer)

    assert refused.value.reasons == (issuance.NOT_STARTED,)
    assert lock_requests == [], "without a survey row the items must not be locked"
    assert IssuedQuotationMap.objects.count() == 0


def test_issue_refuses_pending_survey_requirement_and_names_it_in_portuguese(issuer):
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


def test_issue_refuses_survey_without_items(issuer):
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


def test_issue_refuses_blank_research_responsible(issuer):
    proc = closed_procurement()

    with pytest.raises(QuotationMapIssuanceRefused) as refused:
        _issue(proc, issuer, responsible="   ")

    assert "Informe o responsável pela pesquisa." in refused.value.reasons
    assert IssuedQuotationMap.objects.count() == 0


def test_issue_refuses_research_responsible_longer_than_the_column_and_accepts_the_limit(issuer):
    proc = closed_procurement()
    limit = IssuedQuotationMap._meta.get_field("research_responsible").max_length

    with pytest.raises(QuotationMapIssuanceRefused) as refused:
        _issue(proc, issuer, responsible="R" * (limit + 1))

    assert refused.value.reasons == (
        f"O responsável pela pesquisa tem no máximo {limit} caracteres.",
    )
    assert IssuedQuotationMap.objects.count() == 0

    record = _issue(proc, issuer, responsible="R" * limit)

    assert record.research_responsible == "R" * limit


def test_issue_accepts_demonstration_procurement_whose_candidates_are_public_items(issuer):
    proc = closed_procurement(demonstration=True)

    record = _issue(proc, issuer)

    payload = json.loads(record.canonical_text)
    assert payload[CANONICAL_KEYS.PROCESSO][CANONICAL_KEYS.DEMONSTRACAO] is True
    assert record.version == 1


def test_issue_refuses_demonstration_candidate_that_exists_only_in_demo_data_and_lists_it(issuer):
    # Candidate 4 (unit unidade, price 0.25) exists only in the demonstration data
    # (pricing/demo_data.py); item 1 is its demonstration item. The calculation resolves a
    # candidate id to a PublicItem first, so an id without a PublicItem row is a demonstration
    # candidate with no PNCP record.
    proc = Procurement.objects.create(title="Processo de demonstração fictício", is_demo=True)
    item = RequestedItem.objects.create(
        id=1,
        procurement=proc,
        short_description="Item de demonstração",
        description="Descrição fictícia de demonstração",
        quantity=Decimal("10"),
        unit="CAT:UN",
    )
    candidate_id = 4
    assert not PublicItem.objects.filter(pk=candidate_id).exists()
    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média da série fictícia.",
    )
    ScreeningDecision.record(item=item, candidate_id=candidate_id, decision="accept")
    ItemEstimation.record_sample_justification(
        item, sample_justification="Amostra única da demonstração."
    )
    PriceSurvey.close(proc)

    with pytest.raises(QuotationMapIssuanceRefused) as refused:
        _issue(proc, issuer)

    assert [gap.candidate_id for gap in refused.value.gaps] == [candidate_id]
    assert refused.value.gaps[0].reason_code == "demo_candidate"
    assert IssuedQuotationMap.objects.count() == 0


def test_issue_refuses_whole_document_when_one_price_lacks_provenance_and_lists_the_gap(issuer):
    proc = closed_procurement(incomplete_candidate=2)

    with pytest.raises(QuotationMapIssuanceRefused) as refused:
        _issue(proc, issuer)

    assert len(refused.value.gaps) == 1
    gap = refused.value.gaps[0]
    assert gap.price == Decimal("27.90")
    assert gap.agency_name == "Prefeitura Fictícia A"
    assert gap.reason_code == "missing_publication_record"
    assert gap.action_hint == ACTION_HINT
    assert IssuedQuotationMap.objects.count() == 0


ESTIMATION_TABLES = (
    "procurement_requesteditem",
    "pricing_itemestimation",
    "pricing_screeningdecision",
    "ingestion_publicitem",
)


def test_issue_reads_each_estimation_table_once_so_the_locked_rows_are_the_summarized_rows(issuer):
    proc = closed_procurement()

    with CaptureQueriesContext(connection) as captured:
        _issue(proc, issuer)

    selects = [
        query["sql"]
        for query in captured.captured_queries
        if query["sql"].lstrip().upper().startswith("SELECT")
    ]
    reads = {table: sum(f'"{table}"' in sql for sql in selects) for table in ESTIMATION_TABLES}
    assert reads == dict.fromkeys(ESTIMATION_TABLES, 1)


def test_renderer_failure_saves_nothing(issuer):
    proc = closed_procurement()

    def broken_renderer(document):
        raise RuntimeError("renderizador indisponível")

    with pytest.raises(RuntimeError, match="renderizador indisponível"):
        _issue(proc, issuer, render=broken_renderer)

    assert IssuedQuotationMap.objects.count() == 0


def test_first_issue_stores_version_one_with_matching_digests_and_fields(issuer):
    proc = closed_procurement()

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


def test_second_issue_without_change_is_allowed_and_keeps_version_one_bytes(issuer):
    proc = closed_procurement()
    first = _issue(proc, issuer)
    first_text = first.canonical_text

    second = _issue(proc, issuer, now=T_ISSUE + datetime.timedelta(minutes=5))

    first.refresh_from_db()
    assert first.canonical_text == first_text
    assert second.version == 2
    assert second.calculation_fingerprint == first.calculation_fingerprint
    assert second.canonical_sha256 != first.canonical_sha256


def test_change_after_issue_leaves_version_one_and_notice_asks_for_new_version(issuer):
    proc = closed_procurement()
    first = _issue(proc, issuer)
    first_text = first.canonical_text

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


def test_later_price_unit_and_method_changes_never_alter_version_one(issuer):
    proc = closed_procurement()
    first = _issue(proc, issuer)
    stored = (first.canonical_text, first.pdf_sha256)

    PublicItem.objects.update(awarded_unit_price=Decimal("29.00"))
    RequestedItem.objects.filter(procurement=proc).update(quantity=Decimal("12"))
    PriceSurvey.objects.filter(procurement=proc).update(
        estimation_method=EstimationMethod.MEDIAN.value
    )

    first.refresh_from_db()
    assert (first.canonical_text, first.pdf_sha256) == stored
    survey = PriceSurvey.objects.get(procurement=proc)
    summary = summarize_procurement_estimation(proc, price_survey=survey)
    notice = issuance.quotation_map_change_notice(
        procurement=proc, price_survey=survey, summary=summary, latest=first
    )
    assert notice == "A pesquisa mudou depois da versão 1. Emita uma nova versão."


def test_change_notice_is_absent_without_a_version_and_when_nothing_changed(issuer):
    proc = closed_procurement()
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
    issuer, monkeypatch
):
    proc = closed_procurement()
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
