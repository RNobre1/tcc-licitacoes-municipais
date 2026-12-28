import datetime
import re
from decimal import Decimal
from pathlib import Path

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from quotation_map_factories import create_public_item_with_records

from ingestion.models import PublicItem, RawRecord
from pricing import issuance, views
from pricing.estimation import EstimationMethod
from pricing.formatting import ORGANIZATION_TIMEZONE
from pricing.models import IssuedQuotationMap, PriceSurvey, ScreeningDecision
from procurement.models import Procurement, RequestedItem
from semantic_index.search import ScoredPublicItem
from tests.oob_test_helpers import assert_leading_td_oob_forms_wrapped_in_template

CODE_ROOT = Path(__file__).resolve().parents[1]


def _make_item_with_result(
    *,
    cnpj: str = "00000000000001",
    year: int = 2026,
    purchase_sequence: int = 1,
    item_number: int = 1,
    unit: str = "CAT:UN",
    awarded_price: Decimal = Decimal("20.00"),
    estimated_price: Decimal = Decimal("25.00"),
    secret_budget: bool = False,
    data_resultado: str | None = "2025-05-01",
    results_payload: list | None = None,
    include_results: bool = True,
    published_on: datetime.date = datetime.date(2026, 6, 1),
    agency_name: str = "Prefeitura Fictícia A",
) -> PublicItem:
    control = f"{cnpj}-1-{purchase_sequence:06d}/{year}"
    payload = results_payload
    if payload is None and include_results:
        payload = [
            {
                "numeroItem": item_number,
                "sequencialResultado": 1,
                "dataResultado": data_resultado,
                "numeroControlePNCPCompra": control,
                "valorUnitarioHomologado": float(awarded_price),
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
            }
        ]
    pi = create_public_item_with_records(
        cnpj=cnpj,
        year=year,
        purchase_sequence=purchase_sequence,
        item_number=item_number,
        awarded_price=awarded_price,
        results_payload=payload,
        include_results=include_results,
    )
    pi.unit = unit
    pi.estimated_unit_price = estimated_price
    pi.secret_budget = secret_budget
    pi.published_on = published_on
    pi.agency_name = agency_name
    pi.save()
    return pi


def _stub_screening(monkeypatch, items: list[PublicItem]) -> None:
    monkeypatch.setattr(
        views,
        "search_function",
        lambda **kwargs: [ScoredPublicItem(item=pi, score=0.9) for pi in items],
    )
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(
            len(items),
            datetime.date(2025, 1, 1),
            datetime.date(2026, 12, 1),
            is_partial=False,
        ),
    )


def test_one_year_cutoff_and_exact_boundary():
    from pricing.price_age import is_older_than_one_year, one_year_cutoff_date

    ref = datetime.date(2026, 6, 15)
    assert one_year_cutoff_date(ref) == datetime.date(2025, 6, 15)
    assert is_older_than_one_year(None, ref) is False
    # Exact same day and month in previous year is NOT "more than one year".
    assert is_older_than_one_year(datetime.date(2025, 6, 15), ref) is False
    # One day strictly before is "more than one year".
    assert is_older_than_one_year(datetime.date(2025, 6, 14), ref) is True


def test_feb_29_boundary_both_as_reference_and_as_result_date():
    from pricing.price_age import is_older_than_one_year, one_year_cutoff_date

    # Leap-day reference date (2024-02-29): 2023-02-28 completed 1 year on 2024-02-28,
    # while 2023-03-01 reaches 1 year on 2024-03-01.
    leap_ref = datetime.date(2024, 2, 29)
    assert one_year_cutoff_date(leap_ref) == datetime.date(2023, 3, 1)
    assert is_older_than_one_year(datetime.date(2023, 2, 28), leap_ref) is True
    assert is_older_than_one_year(datetime.date(2023, 3, 1), leap_ref) is False

    # Leap-day result date (2024-02-29): becomes >1 year only on 2025-03-01, not 2025-02-28.
    leap_result = datetime.date(2024, 2, 29)
    assert is_older_than_one_year(leap_result, datetime.date(2025, 2, 28)) is False
    assert is_older_than_one_year(leap_result, datetime.date(2025, 3, 1)) is True


def test_resolve_reference_date_uses_organization_timezone_and_single_anchor():
    from types import SimpleNamespace

    from pricing.price_age import (
        DEFAULT_PRICE_AGE_ANCHOR,
        PriceAgeAnchor,
        resolve_price_age_reference_date,
    )

    assert DEFAULT_PRICE_AGE_ANCHOR == PriceAgeAnchor.CLOSING_OR_TODAY
    assert ORGANIZATION_TIMEZONE.key == "America/Santarem"

    # 2026-06-16 01:30Z is still 2026-06-15 22:30 in America/Santarem (UTC-3).
    late_utc = datetime.datetime(2026, 6, 16, 1, 30, tzinfo=datetime.UTC)
    open_survey = SimpleNamespace(
        started_at=datetime.datetime(2026, 6, 10, 12, 0, tzinfo=datetime.UTC),
        closed_at=None,
    )
    assert resolve_price_age_reference_date(open_survey, now=late_utc) == datetime.date(2026, 6, 15)

    # Closed survey anchors at closed_at in America/Santarem regardless of current day.
    closed_survey = SimpleNamespace(
        started_at=datetime.datetime(2026, 6, 10, 12, 0, tzinfo=datetime.UTC),
        closed_at=datetime.datetime(2026, 6, 16, 1, 30, tzinfo=datetime.UTC),
    )
    later_now = datetime.datetime(2027, 2, 1, 12, 0, tzinfo=datetime.UTC)
    assert resolve_price_age_reference_date(closed_survey, now=later_now) == datetime.date(
        2026, 6, 15
    )

    # Anchor argument switches cleanly to started_at.
    assert resolve_price_age_reference_date(
        closed_survey, anchor=PriceAgeAnchor.STARTED_AT, now=later_now
    ) == datetime.date(2026, 6, 10)


@pytest.mark.django_db
def test_extract_result_date_uses_select_valid_result_and_ignores_impossible_or_missing():
    from pricing.price_age import extract_result_date_from_raw_records

    cnpj = "00000000000099"
    endpoint = f"/api/pncp/v1/orgaos/{cnpj}/compras/2026/10/itens/1/resultados"
    wrong_endpoint = f"/api/pncp/v1/orgaos/{cnpj}/compras/2026/10/itens"

    # Skips cancelled result (old date) and picks valid Informado result (newer date).
    rec = RawRecord.objects.create(
        fetched_at=timezone.now(),
        endpoint=endpoint,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": "2025-02-01",
                "valorUnitarioHomologado": 15.0,
                "dataResultado": "2022-01-10",
            },
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 20.0,
                "dataResultado": "2025-08-12",
            },
        ],
        status_code=200,
    )
    non_res = RawRecord.objects.create(
        fetched_at=timezone.now(),
        endpoint=wrong_endpoint,
        payload=[{"numeroItem": 1, "dataResultado": "2021-05-01"}],
        status_code=200,
    )
    assert extract_result_date_from_raw_records(
        cnpj=cnpj,
        year=2026,
        purchase_sequence=10,
        item_number=1,
        raw_records=[non_res, rec],
    ) == datetime.date(2025, 8, 12)

    # Impossible MJD zero date (1858-11-17) and pre-law date (2021-03-31) yield None.
    for bad_date in (None, "", "1858-11-17", "2021-03-31", "not-a-date"):
        bad_rec = RawRecord.objects.create(
            fetched_at=timezone.now(),
            endpoint=endpoint,
            payload=[
                {
                    "numeroItem": 1,
                    "situacaoCompraItemResultadoNome": "Informado",
                    "dataCancelamento": None,
                    "valorUnitarioHomologado": 20.0,
                    "dataResultado": bad_date,
                }
            ],
            status_code=200,
        )
        assert (
            extract_result_date_from_raw_records(
                cnpj=cnpj,
                year=2026,
                purchase_sequence=10,
                item_number=1,
                raw_records=[bad_rec],
            )
            is None
        )

    # Law 14.133/2021 effective date (2021-04-01) is accepted.
    law_day_rec = RawRecord.objects.create(
        fetched_at=timezone.now(),
        endpoint=endpoint,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 20.0,
                "dataResultado": "2021-04-01",
            }
        ],
        status_code=200,
    )
    assert extract_result_date_from_raw_records(
        cnpj=cnpj,
        year=2026,
        purchase_sequence=10,
        item_number=1,
        raw_records=[law_day_rec],
    ) == datetime.date(2021, 4, 1)


@pytest.mark.django_db
def test_extract_and_load_prefer_newest_result_record_over_older_ones():
    from pricing.price_age import (
        extract_result_date_from_raw_records,
        load_candidate_result_dates,
    )

    cnpj = "00000000000091"
    endpoint = f"/api/pncp/v1/orgaos/{cnpj}/compras/2026/91/itens/1/resultados"
    t_old = datetime.datetime(2026, 1, 10, 12, 0, tzinfo=datetime.UTC)
    t_new = datetime.datetime(2026, 5, 10, 12, 0, tzinfo=datetime.UTC)

    pi = _make_item_with_result(
        cnpj=cnpj,
        purchase_sequence=91,
        item_number=1,
        include_results=False,
    )
    rec_old = RawRecord.objects.create(
        fetched_at=t_old,
        endpoint=endpoint,
        payload=[
            {
                "numeroItem": 1,
                "sequencialResultado": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 20.0,
                "dataResultado": "2024-01-10",
            }
        ],
        status_code=200,
    )
    rec_new = RawRecord.objects.create(
        fetched_at=t_new,
        endpoint=endpoint,
        payload=[
            {
                "numeroItem": 1,
                "sequencialResultado": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 20.0,
                "dataResultado": "2026-03-15",
            }
        ],
        status_code=200,
    )
    pi.raw_records.add(rec_old, rec_new)

    assert extract_result_date_from_raw_records(
        cnpj=cnpj,
        year=2026,
        purchase_sequence=91,
        item_number=1,
        raw_records=[rec_old, rec_new],
    ) == datetime.date(2026, 3, 15)
    assert extract_result_date_from_raw_records(
        cnpj=cnpj,
        year=2026,
        purchase_sequence=91,
        item_number=1,
        raw_records=[rec_new, rec_old],
    ) == datetime.date(2026, 3, 15)
    assert load_candidate_result_dates([pi.id]) == {pi.id: datetime.date(2026, 3, 15)}

    # Equal fetched_at falls back to higher RawRecord pk (newer row).
    rec_same_time = RawRecord.objects.create(
        fetched_at=t_new,
        endpoint=endpoint,
        payload=[
            {
                "numeroItem": 1,
                "sequencialResultado": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 20.0,
                "dataResultado": "2026-04-20",
            }
        ],
        status_code=200,
    )
    pi.raw_records.add(rec_same_time)
    assert load_candidate_result_dates([pi.id]) == {pi.id: datetime.date(2026, 4, 20)}


@pytest.mark.django_db
def test_extract_and_load_ignore_resultados_for_other_item_numbers():
    from pricing.price_age import (
        extract_result_date_from_raw_records,
        load_candidate_result_dates,
    )

    cnpj = "00000000000092"
    ep_item1 = f"/api/pncp/v1/orgaos/{cnpj}/compras/2026/92/itens/1/resultados"
    ep_item2 = f"/api/pncp/v1/orgaos/{cnpj}/compras/2026/92/itens/2/resultados"
    t1 = datetime.datetime(2026, 2, 1, 12, 0, tzinfo=datetime.UTC)
    t2 = datetime.datetime(2026, 6, 1, 12, 0, tzinfo=datetime.UTC)

    pi = _make_item_with_result(
        cnpj=cnpj,
        purchase_sequence=92,
        item_number=1,
        include_results=False,
    )
    rec_other_item = RawRecord.objects.create(
        fetched_at=t2,
        endpoint=ep_item2,
        payload=[
            {
                "numeroItem": 2,
                "sequencialResultado": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 50.0,
                "dataResultado": "2023-02-01",
            }
        ],
        status_code=200,
    )
    pi.raw_records.add(rec_other_item)

    assert (
        extract_result_date_from_raw_records(
            cnpj=cnpj,
            year=2026,
            purchase_sequence=92,
            item_number=1,
            raw_records=[rec_other_item],
        )
        is None
    )
    assert load_candidate_result_dates([pi.id]) == {}

    # Even when the item-2 record is newer, item 1 must only read /itens/1/resultados.
    rec_item1 = RawRecord.objects.create(
        fetched_at=t1,
        endpoint=ep_item1,
        payload=[
            {
                "numeroItem": 1,
                "sequencialResultado": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 20.0,
                "dataResultado": "2025-08-01",
            }
        ],
        status_code=200,
    )
    pi.raw_records.add(rec_item1)
    assert extract_result_date_from_raw_records(
        cnpj=cnpj,
        year=2026,
        purchase_sequence=92,
        item_number=1,
        raw_records=[rec_other_item, rec_item1],
    ) == datetime.date(2025, 8, 1)
    assert load_candidate_result_dates([pi.id]) == {pi.id: datetime.date(2025, 8, 1)}


@pytest.mark.django_db
def test_screening_shows_old_contract_warning_in_cand_meta_without_network_calls(
    client, monkeypatch
):
    now_utc = datetime.datetime(2026, 6, 16, 1, 30, tzinfo=datetime.UTC)  # 2026-06-15 Santarem
    monkeypatch.setattr(timezone, "now", lambda: now_utc)

    proc = Procurement.objects.create(title="Processo triagem C46")
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel A4",
        description="Papel sulfite A4",
        quantity=Decimal("10"),
        unit="CAT:UN",
    )

    pi_old = _make_item_with_result(
        purchase_sequence=101,
        data_resultado="2025-06-14",
        published_on=datetime.date(2026, 6, 1),
        agency_name="Prefeitura Antiga",
    )
    pi_boundary = _make_item_with_result(
        purchase_sequence=102,
        data_resultado="2025-06-15",
        agency_name="Prefeitura Limite",
    )
    pi_impossible = _make_item_with_result(
        purchase_sequence=103,
        data_resultado="1858-11-17",
        agency_name="Prefeitura Sem Data",
    )
    pi_missing = _make_item_with_result(
        purchase_sequence=104,
        data_resultado=None,
        agency_name="Prefeitura Nula",
    )
    _stub_screening(monkeypatch, [pi_old, pi_boundary, pi_impossible, pi_missing])

    def _forbid_network(*args, **kwargs):
        raise AssertionError("No new network lookup allowed for stored results")

    monkeypatch.setattr("pricing.candidates.fetch_item_results_network", _forbid_network)

    html = client.get(reverse("pricing:screening", args=[item.id])).content.decode()

    row_old = re.search(rf'<tr id="candidate-{pi_old.id}">(.*?)</tr>', html, re.S).group(1)
    assert row_old.count("<td") == 6
    assert "hx-swap-oob" not in row_old
    assert f'<td id="candidate-{pi_old.id}-description" class="col-description">' in row_old
    assert "Contratação concluída em 14/06/2025, há mais de um ano" in row_old
    meta_old = re.search(r'<div class="cand-meta">(.*?)</div>', row_old, re.S).group(1)
    assert "Prefeitura Antiga" in meta_old
    assert "<span>Publicado em 01/06/2026</span>" in meta_old
    assert '<span class="cand-age-warning">' in meta_old
    assert "Contratação concluída em 14/06/2025, há mais de um ano" in meta_old
    # Full-width warning line goes after publication date and portal link inside cand-meta.
    assert meta_old.index("Publicado em 01/06/2026") < meta_old.index("Edital no PNCP")
    assert meta_old.index("Edital no PNCP") < meta_old.index('class="cand-age-warning"')

    for pi in (pi_boundary, pi_impossible, pi_missing):
        row = re.search(rf'<tr id="candidate-{pi.id}">(.*?)</tr>', html, re.S).group(1)
        assert "<span>Publicado em 01/06/2026</span>" in row
        assert "Contratação concluída em" not in row

    css_text = (CODE_ROOT / "static" / "css" / "app.css").read_text(encoding="utf-8")
    assert re.search(
        r"\.screening-sheet\s*>\s*table\s+\.col-description\s*\{[^}]*min-width:", css_text
    )
    assert re.search(r"\.cand-age-warning\s*\{[^}]*flex:\s*0\s+0\s+100%", css_text)


@pytest.mark.django_db
def test_procurement_detail_warns_only_for_prices_in_calculation_open_and_closed_without_blocking(
    client, django_user_model, monkeypatch
):
    now_utc = datetime.datetime(2026, 6, 15, 15, 0, tzinfo=datetime.UTC)
    monkeypatch.setattr(timezone, "now", lambda: now_utc)

    proc = Procurement.objects.create(title="Processo detalhado C46")
    item1 = RequestedItem.objects.create(
        procurement=proc,
        short_description="Item Um",
        description="Item Um completo",
        quantity=Decimal("10"),
        unit="CAT:UN",
    )
    item2 = RequestedItem.objects.create(
        procurement=proc,
        short_description="Item Dois",
        description="Item Dois completo",
        quantity=Decimal("10"),
        unit="CAT:UN",
    )
    item3 = RequestedItem.objects.create(
        procurement=proc,
        short_description="Item Três",
        description="Item Três completo",
        quantity=Decimal("10"),
        unit="CAT:UN",
    )

    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média dos preços aceitos.",
    )

    # Item 1: 1 old price in calculation, plus 1 rejected, 1 manually disregarded,
    # 1 unit-mismatch old price, 1 impossible-date price, and 1 recent price.
    p1_old_used = _make_item_with_result(
        purchase_sequence=201,
        awarded_price=Decimal("20.00"),
        data_resultado="2025-05-01",
        agency_name="Prefeitura Fictícia A",
    )
    p1_recent = _make_item_with_result(
        purchase_sequence=202,
        awarded_price=Decimal("22.00"),
        data_resultado="2026-01-10",
        agency_name="Órgão Recente 1",
    )
    p1_recent2 = _make_item_with_result(
        purchase_sequence=203,
        awarded_price=Decimal("21.00"),
        data_resultado="2026-02-10",
        agency_name="Órgão Recente 2",
    )
    p1_old_rejected = _make_item_with_result(
        purchase_sequence=204,
        awarded_price=Decimal("23.00"),
        data_resultado="2024-01-01",
        agency_name="Órgão Descartado",
    )
    p1_old_disregarded = _make_item_with_result(
        purchase_sequence=205,
        awarded_price=Decimal("200.00"),
        data_resultado="2024-01-01",
        agency_name="Órgão Desconsiderado",
    )
    p1_old_unit_mismatch = _make_item_with_result(
        purchase_sequence=206,
        unit="CAIXA",
        awarded_price=Decimal("24.00"),
        data_resultado="2024-01-01",
        agency_name="Órgão Unidade Diferente",
    )
    p1_impossible_date = _make_item_with_result(
        purchase_sequence=207,
        awarded_price=Decimal("21.50"),
        data_resultado="1858-11-17",
        agency_name="Órgão Data Impossível",
    )
    for pi in (
        p1_old_used,
        p1_recent,
        p1_recent2,
        p1_old_disregarded,
        p1_old_unit_mismatch,
        p1_impossible_date,
    ):
        ScreeningDecision.record(item=item1, candidate_id=pi.id, decision="accept")
    ScreeningDecision.disregard(
        item=item1, candidate_id=p1_old_disregarded.id, justification="Discrepante."
    )
    ScreeningDecision.record(item=item1, candidate_id=p1_old_rejected.id, decision="reject")

    # Item 2: 2 old prices in calculation (one USED, one FLAGGED outlier with n=3).
    p2_old_1 = _make_item_with_result(
        purchase_sequence=301,
        awarded_price=Decimal("10.00"),
        data_resultado="2025-01-10",
        agency_name="Prefeitura Fictícia A",
    )
    p2_recent = _make_item_with_result(
        purchase_sequence=302,
        awarded_price=Decimal("11.00"),
        data_resultado="2026-03-01",
        agency_name="Órgão Recente 3",
    )
    p2_old_flagged = _make_item_with_result(
        purchase_sequence=303,
        awarded_price=Decimal("90.00"),
        data_resultado="2024-12-01",
        agency_name="Câmara Fictícia B",
    )
    for pi in (p2_old_1, p2_recent, p2_old_flagged):
        ScreeningDecision.record(item=item2, candidate_id=pi.id, decision="accept")

    # Item 3: 5 accepted prices where the only old price is an auto-discarded MAD outlier.
    p3_normals = [
        _make_item_with_result(
            purchase_sequence=400 + i,
            awarded_price=Decimal("10.00"),
            data_resultado="2026-04-01",
        )
        for i in range(4)
    ]
    p3_old_auto_discarded = _make_item_with_result(
        purchase_sequence=410,
        awarded_price=Decimal("100.00"),
        data_resultado="2024-01-01",
        agency_name="Órgão Outlier Auto",
    )
    for pi in [*p3_normals, p3_old_auto_discarded]:
        ScreeningDecision.record(item=item3, candidate_id=pi.id, decision="accept")

    expected_item1_warning = (
        "Item 1: 1 preço de contratação concluída há mais de um ano — "
        "Prefeitura Fictícia A (R$ 20,00). Confira se o contrato ainda está em execução."
    )
    expected_item2_warning = (
        "Item 2: 2 preços de contratações concluídas há mais de um ano — "
        "Prefeitura Fictícia A (R$ 10,00); Câmara Fictícia B (R$ 90,00). "
        "Confira se os contratos ainda estão em execução."
    )

    detail_url = reverse("procurement:detail", args=[proc.id])
    html_open = client.get(detail_url).content.decode()
    survey_section = re.search(
        r'<section id="price-survey"[^>]*>(.*?)</section>', html_open, re.S
    ).group(1)
    warnings_block = re.search(
        r'<div class="survey-age-warnings">(.*?)</div>', survey_section, re.S
    ).group(1)
    assert expected_item1_warning in warnings_block
    assert expected_item2_warning in warnings_block
    for excluded in (
        "Item 3:",
        "Órgão Descartado",
        "Órgão Desconsiderado",
        "Órgão Unidade Diferente",
        "Órgão Data Impossível",
        "Órgão Outlier Auto",
        "R$ 23,00",
        "R$ 200,00",
        "R$ 24,00",
        "R$ 100,00",
    ):
        assert excluded not in warnings_block
    assert "Encerrar pesquisa</button>" in survey_section

    close_resp = client.post(reverse("pricing:close_survey", args=[proc.id]))
    assert close_resp.status_code == 302
    proc.price_survey.refresh_from_db()
    assert proc.price_survey.closed_at is not None

    html_closed = client.get(detail_url).content.decode()
    survey_closed = re.search(
        r'<section id="price-survey"[^>]*>(.*?)</section>', html_closed, re.S
    ).group(1)
    assert expected_item1_warning in survey_closed
    assert expected_item2_warning in survey_closed

    # Advancing today into the future must NOT trigger a new warning on closed survey,
    # because closed surveys compare against closed_at.
    monkeypatch.setattr(
        timezone, "now", lambda: datetime.datetime(2028, 1, 1, 12, 0, tzinfo=datetime.UTC)
    )
    html_future_closed = client.get(detail_url).content.decode()
    survey_future_closed = re.search(
        r'<section id="price-survey"[^>]*>(.*?)</section>', html_future_closed, re.S
    ).group(1)
    assert "Item 3:" not in survey_future_closed
    assert expected_item1_warning in survey_future_closed

    user = django_user_model.objects.create(username="emissor-c46")
    issued = issuance.issue_quotation_map(
        proc.id,
        user=user,
        research_responsible="Servidora Teste",
        render_pdf=lambda doc: b"%PDF-1.7 " + doc.canonical_sha256.encode("ascii"),
        now=datetime.datetime(2026, 6, 15, 16, 0, tzinfo=datetime.UTC),
    )
    assert IssuedQuotationMap.objects.filter(pk=issued.pk).exists()


@pytest.mark.django_db
def test_price_age_query_counts_stay_constant_as_candidates_grow(admin_client, monkeypatch):
    now_utc = datetime.datetime(2026, 6, 15, 15, 0, tzinfo=datetime.UTC)
    monkeypatch.setattr(timezone, "now", lambda: now_utc)
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(
            10, datetime.date(2025, 1, 1), datetime.date(2026, 12, 1), is_partial=False
        ),
    )

    counts: dict[str, tuple[int, int]] = {}
    for label, n_cands, seq_base in (("small", 1, 500), ("large", 10, 600)):
        proc = Procurement.objects.create(title=f"Proc {label}")
        item = RequestedItem.objects.create(
            procurement=proc,
            short_description="Papel",
            description="Papel sulfite A4",
            quantity=Decimal("10"),
            unit="CAT:UN",
        )
        pis = [
            _make_item_with_result(
                purchase_sequence=seq_base + i,
                data_resultado="2025-05-01",
            )
            for i in range(n_cands)
        ]
        monkeypatch.setattr(
            views,
            "search_function",
            lambda pis=pis, **kwargs: [ScoredPublicItem(item=pi, score=0.9) for pi in pis],
        )
        with CaptureQueriesContext(connection) as q_screen:
            screen_resp = admin_client.get(reverse("pricing:screening", args=[item.id]))
            assert screen_resp.status_code == 200
        assert (
            "Contratação concluída em 01/05/2025, há mais de um ano" in screen_resp.content.decode()
        )

        PriceSurvey.record(
            proc,
            estimation_method=EstimationMethod.MEAN.value,
            methodology_justification="Média.",
        )
        for pi in pis:
            ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

        with CaptureQueriesContext(connection) as q_detail:
            detail_resp = admin_client.get(reverse("procurement:detail", args=[proc.id]))
            assert detail_resp.status_code == 200
        assert "Item 1:" in detail_resp.content.decode()

        counts[label] = (len(q_screen), len(q_detail))

    assert counts["large"][0] == counts["small"][0]
    assert counts["large"][1] == counts["small"][1]


@pytest.mark.django_db
def test_price_age_anchor_is_controlled_in_one_place(client, monkeypatch):
    from pricing import price_age

    # Open survey started 2026-06-10, today is 2026-06-15.
    # Contract concluded 2025-06-12:
    # - against today (CLOSING_OR_TODAY): 2025-06-12 < 2025-06-15 -> OLD (True)
    # - against started_at (STARTED_AT):  2025-06-12 >= 2025-06-10 -> NOT OLD (False)
    monkeypatch.setattr(
        timezone, "now", lambda: datetime.datetime(2026, 6, 15, 15, 0, tzinfo=datetime.UTC)
    )
    proc = Procurement.objects.create(title="Processo âncora única")
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Item Âncora",
        description="Item Âncora completo",
        quantity=Decimal("10"),
        unit="CAT:UN",
    )
    PriceSurvey.objects.create(
        procurement=proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
        started_at=datetime.datetime(2026, 6, 10, 15, 0, tzinfo=datetime.UTC),
    )
    pi = _make_item_with_result(
        purchase_sequence=701,
        data_resultado="2025-06-12",
        awarded_price=Decimal("20.00"),
        agency_name="Prefeitura Âncora",
    )
    ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")
    _stub_screening(monkeypatch, [pi])

    expected_warning = (
        "Item 1: 1 preço de contratação concluída há mais de um ano — "
        "Prefeitura Âncora (R$ 20,00). Confira se o contrato ainda está em execução."
    )
    assert (
        "Contratação concluída em 12/06/2025, há mais de um ano"
        in client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    )
    assert (
        expected_warning
        in client.get(reverse("procurement:detail", args=[proc.id])).content.decode()
    )

    monkeypatch.setattr(price_age, "DEFAULT_PRICE_AGE_ANCHOR", price_age.PriceAgeAnchor.STARTED_AT)
    assert (
        "Contratação concluída em 12/06/2025, há mais de um ano"
        not in client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    )
    assert (
        expected_warning
        not in client.get(reverse("procurement:detail", args=[proc.id])).content.decode()
    )


@pytest.mark.django_db
def test_screening_shows_old_contract_warning_after_on_demand_fetch(client, monkeypatch):
    monkeypatch.setattr(
        timezone, "now", lambda: datetime.datetime(2026, 6, 15, 15, 0, tzinfo=datetime.UTC)
    )
    proc = Procurement.objects.create(title="Processo busca sob demanda C46")
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel",
        description="Papel sulfite A4",
        quantity=Decimal("10"),
        unit="CAT:UN",
    )
    cnpj = "00000000000088"
    seq = 880
    pi = PublicItem.objects.create(
        cnpj=cnpj,
        year=2025,
        purchase_sequence=seq,
        item_number=1,
        description="Papel sulfite A4 pendente",
        unit="UNIDADE",
        unit_normalized="UNIDADE",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("25.00"),
        awarded_unit_price=None,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2025, 10, 1),
        agency_name="Órgão Sob Demanda",
        agency_cnpj=cnpj,
        state="PA",
        modality=6,
        item_kind="product",
    )
    items_rec = RawRecord.objects.create(
        endpoint=f"/api/pncp/v1/orgaos/{cnpj}/compras/2025/{seq}/itens",
        fetched_at=timezone.now(),
        payload=[{"numeroItem": 1, "temResultado": True}],
        status_code=200,
    )
    pi.raw_records.add(items_rec)
    _stub_screening(monkeypatch, [pi])

    fetched_rec = RawRecord(
        endpoint=f"/api/pncp/v1/orgaos/{cnpj}/compras/2025/{seq}/itens/1/resultados",
        fetched_at=timezone.now(),
        payload=[
            {
                "numeroItem": 1,
                "sequencialResultado": 1,
                "dataResultado": "2025-05-01",
                "valorUnitarioHomologado": 19.50,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
            }
        ],
        status_code=200,
    )
    monkeypatch.setattr(views, "fetch_item_results_network", lambda *a, **kw: fetched_rec)

    html = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    assert "Contratação concluída em 01/05/2025, há mais de um ano" in html


@pytest.mark.django_db
def test_decide_returns_oob_description_cell_when_pending_price_lookup_finds_old_contract(
    client, monkeypatch
):
    monkeypatch.setattr(
        timezone, "now", lambda: datetime.datetime(2026, 6, 15, 15, 0, tzinfo=datetime.UTC)
    )
    proc = Procurement.objects.create(title="Processo decide OOB C46")
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel",
        description="Papel sulfite A4",
        quantity=Decimal("10"),
        unit="CAT:UN",
    )
    cnpj = "00000000000089"
    seq = 889
    pi = PublicItem.objects.create(
        cnpj=cnpj,
        year=2025,
        purchase_sequence=seq,
        item_number=1,
        description="Papel sulfite A4 pendente no decide",
        unit="UNIDADE",
        unit_normalized="UNIDADE",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("25.00"),
        awarded_unit_price=None,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2025, 10, 1),
        agency_name="Órgão Sob Demanda Decide",
        agency_cnpj=cnpj,
        state="PA",
        modality=6,
        item_kind="product",
    )
    items_rec = RawRecord.objects.create(
        endpoint=f"/api/pncp/v1/orgaos/{cnpj}/compras/2025/{seq}/itens",
        fetched_at=timezone.now(),
        payload=[{"numeroItem": 1, "temResultado": True}],
        status_code=200,
    )
    pi.raw_records.add(items_rec)

    fetched_rec = RawRecord(
        endpoint=f"/api/pncp/v1/orgaos/{cnpj}/compras/2025/{seq}/itens/1/resultados",
        fetched_at=timezone.now(),
        payload=[
            {
                "numeroItem": 1,
                "sequencialResultado": 1,
                "dataResultado": "2025-05-01",
                "valorUnitarioHomologado": 19.50,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
            }
        ],
        status_code=200,
    )
    monkeypatch.setattr(views, "fetch_item_results_network", lambda *a, **kw: fetched_rec)

    response = client.post(
        reverse("pricing:decide", args=[pi.id]),
        {"decision": "accept", "item_id": item.id},
    )
    assert response.status_code == 200
    html = response.content.decode()
    assert_leading_td_oob_forms_wrapped_in_template(html)
    assert (
        f'<td id="candidate-{pi.id}-description" class="col-description" hx-swap-oob="true">'
        in html
    )
    desc_cell = re.search(
        rf'<td id="candidate-{pi.id}-description"[^>]*>(.*?)</td>',
        html,
        re.S,
    ).group(1)
    assert "Publicado em 01/10/2025" in desc_cell
    assert "Contratação concluída em 01/05/2025, há mais de um ano" in desc_cell


@pytest.mark.django_db
def test_out_of_list_accepted_block_shows_old_contract_warning_and_reuses_description_snippet(
    client, monkeypatch
):
    now_utc = datetime.datetime(2026, 6, 16, 1, 30, tzinfo=datetime.UTC)  # 2026-06-15 Santarem
    monkeypatch.setattr(timezone, "now", lambda: now_utc)

    proc = Procurement.objects.create(title="Processo fora da lista C46")
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel A4",
        description="Papel sulfite A4",
        quantity=Decimal("10"),
        unit="CAT:UN",
    )

    pi_in = _make_item_with_result(
        purchase_sequence=901,
        data_resultado="2026-02-01",
        published_on=datetime.date(2026, 6, 1),
        agency_name="Prefeitura Na Lista",
    )
    pi_out_old = _make_item_with_result(
        purchase_sequence=902,
        data_resultado="2025-06-14",
        published_on=datetime.date(2026, 6, 1),
        agency_name="Prefeitura Fora Antiga",
    )
    pi_out_recent = _make_item_with_result(
        purchase_sequence=903,
        data_resultado="2025-06-15",
        published_on=datetime.date(2026, 6, 1),
        agency_name="Prefeitura Fora Recente",
    )
    ScreeningDecision.record(item=item, candidate_id=pi_out_old.id, decision="accept")
    ScreeningDecision.record(item=item, candidate_id=pi_out_recent.id, decision="accept")

    _stub_screening(monkeypatch, [pi_in])

    html = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    out_section = re.search(
        r'<section id="out-of-list-accepted"[^>]*>(.*?)</section>', html, re.S
    ).group(1)

    out_old_li = re.search(
        rf'<li id="out-of-list-candidate-{pi_out_old.id}"[^>]*>(.*?)</li>',
        out_section,
        re.S,
    ).group(1)
    assert f'id="out-of-list-candidate-{pi_out_old.id}-description"' in out_old_li
    assert "hx-swap-oob" not in out_old_li
    assert "Prefeitura Fora Antiga" in out_old_li
    assert "<span>Publicado em 01/06/2026</span>" in out_old_li
    assert '<span class="cand-age-warning">' in out_old_li
    assert "Contratação concluída em 14/06/2025, há mais de um ano" in out_old_li

    out_recent_li = re.search(
        rf'<li id="out-of-list-candidate-{pi_out_recent.id}"[^>]*>(.*?)</li>',
        out_section,
        re.S,
    ).group(1)
    assert "<span>Publicado em 01/06/2026</span>" in out_recent_li
    assert "Contratação concluída em" not in out_recent_li

    templates_dir = CODE_ROOT / "pricing" / "templates" / "pricing"
    screening_tpl = (templates_dir / "screening.html").read_text(encoding="utf-8")
    desc_tpl = (templates_dir / "_candidate_description.html").read_text(encoding="utf-8")
    assert "pricing/_candidate_description.html" in screening_tpl
    assert "cand-age-warning" not in screening_tpl
    assert "pricing/_candidate_description_content.html" in desc_tpl
    assert (templates_dir / "_candidate_description_content.html").exists()


@pytest.mark.django_db
def test_decide_from_out_of_list_returns_oob_div_description_when_pending_lookup_finds_old_contract(
    client, monkeypatch
):
    monkeypatch.setattr(
        timezone, "now", lambda: datetime.datetime(2026, 6, 15, 15, 0, tzinfo=datetime.UTC)
    )
    proc = Procurement.objects.create(title="Processo decide fora da lista OOB C46")
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel",
        description="Papel sulfite A4",
        quantity=Decimal("10"),
        unit="CAT:UN",
    )
    cnpj = "00000000000090"
    seq = 890
    pi = PublicItem.objects.create(
        cnpj=cnpj,
        year=2025,
        purchase_sequence=seq,
        item_number=1,
        description="Papel sulfite A4 fora da lista pendente",
        unit="UNIDADE",
        unit_normalized="UNIDADE",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("25.00"),
        awarded_unit_price=None,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2025, 10, 1),
        agency_name="Órgão Fora Sob Demanda",
        agency_cnpj=cnpj,
        state="PA",
        modality=6,
        item_kind="product",
    )
    items_rec = RawRecord.objects.create(
        endpoint=f"/api/pncp/v1/orgaos/{cnpj}/compras/2025/{seq}/itens",
        fetched_at=timezone.now(),
        payload=[{"numeroItem": 1, "temResultado": True}],
        status_code=200,
    )
    pi.raw_records.add(items_rec)
    ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    fetched_rec = RawRecord(
        endpoint=f"/api/pncp/v1/orgaos/{cnpj}/compras/2025/{seq}/itens/1/resultados",
        fetched_at=timezone.now(),
        payload=[
            {
                "numeroItem": 1,
                "sequencialResultado": 1,
                "dataResultado": "2025-05-01",
                "valorUnitarioHomologado": 19.50,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
            }
        ],
        status_code=200,
    )
    monkeypatch.setattr(views, "fetch_item_results_network", lambda *a, **kw: fetched_rec)

    response = client.post(
        reverse("pricing:decide", args=[pi.id]),
        {"decision": "accept", "item_id": item.id, "out_of_list": "1"},
    )
    assert response.status_code == 200
    html = response.content.decode()
    assert "<tr" not in html
    assert f'<td id="candidate-{pi.id}-description"' not in html
    assert f'<div id="out-of-list-candidate-{pi.id}-description" hx-swap-oob="true">' in html
    desc_div = re.search(
        rf'<div id="out-of-list-candidate-{pi.id}-description"[^>]*>(.*?)</div>\s*<template>',
        html,
        re.S,
    ).group(1)
    assert "Publicado em 01/10/2025" in desc_div
    assert "Contratação concluída em 01/05/2025, há mais de um ano" in desc_div
