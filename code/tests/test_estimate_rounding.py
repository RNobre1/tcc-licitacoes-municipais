"""Tests for Part 1 (D14): centralized estimate rounding, RN05 sub-centavo guard, and guards."""

import ast
import datetime
import hashlib
import json
import re
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.template import Context, Template
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.urls import reverse

from pricing import issuance, quotation_map_pdf, views
from pricing.candidates import Candidate
from pricing.canonical_form import build_canonical_document, compute_calculation_fingerprint
from pricing.estimation import PENDING_REQUIREMENT_LABELS, EstimationMethod, PendingRequirement
from pricing.models import ItemEstimation, PriceSurvey, ScreeningDecision
from pricing.provenance import PriceProvenance
from pricing.quotation_map_pdf import render_quotation_map_pdf
from pricing.views import (
    _compute_item_estimate_panel,
    can_close_price_survey,
    summarize_procurement_estimation,
)
from procurement.models import Procurement, RequestedItem
from semantic_index.search import ScoredPublicItem

CODE_ROOT = Path(__file__).resolve().parents[1]
_CSRF_INPUT_RE = re.compile(r'name="csrfmiddlewaretoken" value="[^"]+"')


def _normalize_csrf(html: str) -> str:
    return _CSRF_INPUT_RE.sub('name="csrfmiddlewaretoken" value="CSRF"', html)


def _stub_screening_search(monkeypatch, public_items: list) -> None:
    monkeypatch.setattr(
        views,
        "search_function",
        lambda **kwargs: [ScoredPublicItem(item=pi, score=0.9) for pi in public_items],
    )
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(
            len(public_items),
            datetime.date.today(),
            datetime.date.today(),
            is_partial=False,
        ),
    )


# Baseline SHA-256 hashes (with CSRF token normalized) and totals captured on unmodified
# master (0bee89d) before D14.
BASELINE_0BEE89D = {
    "cases": {
        "half_centavo": {
            "estimated_value": "10.005",
            "panel_html_sha256": (
                "40c438bfdb0fe5fa23b23f4d5f8e48cd867a4b59d352f8105f3fad30f540e385"
            ),
        },
        "half_centavo_even": {
            "estimated_value": "27.825",
            "panel_html_sha256": (
                "6b61cd129c3c0a6ce7cb2bf4a4f39e97311df96f3042ae9a65cfcb3538549361"
            ),
        },
        "repeating_decimal": {
            "estimated_value": "10.33333333333333333333333333",
            "panel_html_sha256": (
                "c5057e42dfb33da7db3c36c09f4277f012323b82672aae97020ddb39c9ef854e"
            ),
        },
        "repeating_decimal_up": {
            "estimated_value": "10.00666666666666666666666667",
            "panel_html_sha256": (
                "8b5d64b244a7d244add29db62e0fde965437a8a7e198545f52e14ee5abf0e501"
            ),
        },
        "large_quantity": {
            "estimated_value": "10.005",
            "panel_html_sha256": (
                "d4ccd6f98df615cd419e9ef7e1575b69311563e734bd546280b1ba061ccc650b"
            ),
        },
        "large_quantity_thousands": {
            "estimated_value": "1234.565",
            "panel_html_sha256": (
                "e280d3ba99f61cfd380be75279db7ae480dfa0702945b3b1d84ba419f1a9cb54"
            ),
        },
    },
    "canonical_sha256": "2f08bb3e389e98cf4c70e04e969ece73342521bca46dd239cee46e08e96ddcfa",
    "calculation_fingerprint": "44d65812c693ae3e42286f84671ca98dba48f3ac3d8e55d445cd755c82aa00db",
    "map_total": Decimal("13347031.58"),
    "item_totals": {
        1: Decimal("30.03"),
        2: Decimal("139.15"),
        3: Decimal("72.31"),
        4: Decimal("90.09"),
        5: Decimal("1001000.00"),
        6: Decimal("12345700.00"),
    },
    "item_rounded_units": {
        1: Decimal("10.01"),
        2: Decimal("27.83"),
        3: Decimal("10.33"),
        4: Decimal("10.01"),
        5: Decimal("10.01"),
        6: Decimal("1234.57"),
    },
    "detail_html_sha256": "72fb0074b0beeb58c360ea47b85956cd5556c5475a8f447c49b92b360fd5472c",
}


def _make_candidate(cid: int, price_str: str) -> Candidate:
    return Candidate(
        id=cid,
        description=f"Item {cid}",
        unit="CAT:UN",
        quantity=Decimal("10"),
        agency=f"Orgao {cid}",
        date=datetime.date(2026, 10, 15),
        source="PNCP",
        provenance="https://pncp.gov.br/app/editais/00000000000000/2026/1",
        awarded_unit_price=Decimal(price_str),
        similarity=0.9,
    )


def _make_provenance(cid: int, price_str: str) -> PriceProvenance:
    return PriceProvenance(
        f"Orgao {cid}",
        "00000000000000",
        "Unidade",
        "Municipio",
        "PA",
        "00000000000000-1-000001/2026",
        1,
        cid,
        datetime.date(2026, 10, 20),
        "Pregao - Eletronico",
        datetime.date(2026, 10, 15),
        "Desc",
        "UNIDADE",
        Decimal("10"),
        Decimal(price_str),
        "https://pncp.gov.br/app/editais/00000000000000/2026/1",
        "https://pncp.gov.br/api/pncp/v1/x",
        datetime.datetime(2026, 11, 2, 13, 30, tzinfo=datetime.UTC),
    )


def test_money_module_exposes_single_rounding_rule_and_centavo_helpers():
    from pricing import money

    assert money.ESTIMATE_ROUNDING == ROUND_HALF_UP
    assert money.round_centavo(Decimal("10.005")) == Decimal("10.01")
    assert money.round_centavo(Decimal("27.825")) == Decimal("27.83")
    assert money.format_estimated_money(Decimal("1234.565")) == "1.234,57"
    assert money.format_estimated_money(Decimal("10")) == "10,00"
    assert money.format_estimated_money(None) == "—"
    assert money.is_estimate_below_centavo(Decimal("0.004")) is True
    assert money.is_estimate_below_centavo(Decimal("0.005")) is False
    assert money.is_estimate_below_centavo(Decimal("0")) is False
    assert money.is_estimate_below_centavo(None) is False

    tpl = Template("{% load pricing_extras %}{{ val|estimated_money }}")
    assert tpl.render(Context({"val": Decimal("1234.565")})) == "1.234,57"
    assert tpl.render(Context({"val": None})) == "—"


def test_equivalence_with_prior_code_for_synthetic_maps():
    from pricing import money

    assert money.ESTIMATE_ROUNDING == ROUND_HALF_UP

    cases = [
        ("half_centavo", [("1", "10.00"), ("2", "10.01")], Decimal("3")),
        ("half_centavo_even", [("3", "27.82"), ("4", "27.83")], Decimal("5")),
        ("repeating_decimal", [("5", "10.00"), ("6", "10.00"), ("7", "11.00")], Decimal("7")),
        ("repeating_decimal_up", [("8", "10.00"), ("9", "10.01"), ("10", "10.01")], Decimal("9")),
        ("large_quantity", [("11", "10.00"), ("12", "10.01")], Decimal("100000")),
        ("large_quantity_thousands", [("13", "1234.56"), ("14", "1234.57")], Decimal("10000")),
    ]

    items = []
    item_summaries = {}
    provenance_by_key = {}
    for idx, (name, pairs, qty) in enumerate(cases, start=1):
        cands = [_make_candidate(int(cid), p) for cid, p in pairs]
        decisions = {c.id: "accept" for c in cands}
        item = SimpleNamespace(
            id=idx,
            short_description=f"Item {name}",
            description=f"Desc {name}",
            quantity=qty,
            unit="CAT:UN",
            requesting_department="Educacao",
        )
        panel = _compute_item_estimate_panel(item, decisions, cands, survey_method="mean")
        summary = SimpleNamespace(
            estimated_value=panel["estimated_value"],
            pending=(),
            pending_labels=(),
            calculation_memo=panel["calculation_memo"],
            effective_method="mean",
            method_source="survey",
            method_justification="",
            sample_justification="Justificativa do conjunto.",
        )
        items.append(item)
        item_summaries[idx] = summary
        for cid, p in pairs:
            provenance_by_key[(int(cid), Decimal(p))] = _make_provenance(int(cid), p)

        panel_html = _normalize_csrf(
            render_to_string(
                "pricing/_estimate_panel.html",
                {"estimate": panel, "item_id": idx},
                request=RequestFactory().get("/"),
            )
        )
        assert str(panel["estimated_value"]) == BASELINE_0BEE89D["cases"][name]["estimated_value"]
        assert (
            hashlib.sha256(panel_html.encode()).hexdigest()
            == BASELINE_0BEE89D["cases"][name]["panel_html_sha256"]
        )

    proc = SimpleNamespace(id=42, title="Mapa Sintetico Equivalencia", items=items, is_demo=False)
    survey = SimpleNamespace(
        estimation_method="mean",
        methodology_justification="Media simples.",
        started_at=datetime.datetime(2026, 11, 1, 10, 0, tzinfo=datetime.UTC),
        closed_at=datetime.datetime(2026, 11, 1, 12, 0, tzinfo=datetime.UTC),
    )
    doc = build_canonical_document(
        procurement=proc,
        price_survey=survey,
        items=items,
        item_summaries=item_summaries,
        provenance_by_key=provenance_by_key,
        version=1,
        issued_at=datetime.datetime(2026, 11, 1, 13, 0, tzinfo=datetime.UTC),
        research_responsible="Servidora Teste",
        salt="0123456789abcdef" * 4,
    )
    fp = compute_calculation_fingerprint(
        procurement=proc, price_survey=survey, items=items, item_summaries=item_summaries
    )
    detail_html = _normalize_csrf(
        render_to_string(
            "procurement/procurement_detail.html",
            {
                "procurement": proc,
                "item_form": None,
                "price_survey": survey,
                "estimation_method_choices": (),
                "survey_pending_labels": (),
                "item_summaries": item_summaries,
                "can_close_survey": False,
                "quotation_map": {},
            },
            request=RequestFactory().get("/procurements/42/"),
        )
    )

    assert doc.canonical_sha256 == BASELINE_0BEE89D["canonical_sha256"]
    assert fp == BASELINE_0BEE89D["calculation_fingerprint"]
    assert doc.map_total == BASELINE_0BEE89D["map_total"]
    assert doc.item_totals == BASELINE_0BEE89D["item_totals"]
    assert doc.item_rounded_units == BASELINE_0BEE89D["item_rounded_units"]
    detail_sha256 = hashlib.sha256(detail_html.encode()).hexdigest()
    assert detail_sha256 == BASELINE_0BEE89D["detail_html_sha256"]


@pytest.mark.django_db
def test_estimate_below_centavo_creates_blocking_pending_requirement(
    client, django_user_model, monkeypatch
):
    from quotation_map_factories import create_public_item_with_records, results_payload

    expected_label = "Valor estimado abaixo de um centavo: revise a unidade de fornecimento."
    assert PENDING_REQUIREMENT_LABELS[PendingRequirement.ESTIMATE_BELOW_CENTAVO] == expected_label

    proc = Procurement.objects.create(title="Processo sub-centavo")
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Parafuso",
        description="Parafuso miúdo unidade",
        quantity=Decimal("1000"),
        unit="CAT:UN",
    )
    empty_summary = summarize_procurement_estimation(proc, price_survey=None)
    empty_pending = empty_summary.item_summaries[item.id].pending
    assert PendingRequirement.ESTIMATE_BELOW_CENTAVO not in empty_pending

    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média da série.",
    )
    created_items = []
    for idx in range(1, 4):
        cnpj = f"2000000000000{idx}"
        pi = create_public_item_with_records(
            cnpj=cnpj,
            purchase_sequence=idx,
            awarded_price=Decimal("0.0040"),
            results_payload=results_payload(cnpj, idx, "0.0040"),
        )
        created_items.append(pi)
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    _stub_screening_search(monkeypatch, created_items)

    summary = summarize_procurement_estimation(proc, price_survey=proc.price_survey)
    item_summary = summary.item_summaries[item.id]
    assert PendingRequirement.ESTIMATE_BELOW_CENTAVO in item_summary.pending
    assert expected_label in item_summary.pending_labels
    assert can_close_price_survey(proc.price_survey, summary) is False
    assert any(expected_label in b for b in issuance.issue_blockers(proc.price_survey, summary))

    detail_html = client.get(reverse("procurement:detail", args=[proc.id])).content.decode()
    assert expected_label in detail_html
    assert "Encerrar pesquisa" not in detail_html

    screening_html = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    assert expected_label in screening_html

    user = django_user_model.objects.create(username="emissor-subcentavo")
    with pytest.raises(issuance.QuotationMapIssuanceRefused) as refused:
        issuance.issue_quotation_map(
            proc.id,
            user=user,
            research_responsible="Servidora Teste",
            render_pdf=render_quotation_map_pdf,
        )
    assert any(expected_label in reason for reason in refused.value.reasons)

    # Under ROUND_FLOOR, 0.005 rounds to 0.00 and also triggers the RN05 pending requirement.
    from pricing import money

    proc_floor = Procurement.objects.create(title="Processo sub-centavo floor")
    item_floor = RequestedItem.objects.create(
        procurement=proc_floor,
        short_description="Arruela",
        description="Arruela fina",
        quantity=Decimal("1000"),
        unit="CAT:UN",
    )
    PriceSurvey.record_started(proc_floor)
    PriceSurvey.record(
        proc_floor,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    for idx in range(1, 4):
        cnpj = f"3000000000000{idx}"
        pi = create_public_item_with_records(
            cnpj=cnpj,
            purchase_sequence=10 + idx,
            awarded_price=Decimal("0.0050"),
            results_payload=results_payload(cnpj, 10 + idx, "0.0050"),
        )
        ScreeningDecision.record(item=item_floor, candidate_id=pi.id, decision="accept")

    PriceSurvey.close(proc_floor)
    issued = issuance.issue_quotation_map(
        proc_floor.id,
        user=user,
        research_responsible="Servidora Teste",
        render_pdf=render_quotation_map_pdf,
    )

    monkeypatch.setattr(money, "ESTIMATE_ROUNDING", ROUND_FLOOR)
    summary_floor = summarize_procurement_estimation(
        proc_floor, price_survey=proc_floor.price_survey
    )
    assert (
        PendingRequirement.ESTIMATE_BELOW_CENTAVO
        in summary_floor.item_summaries[item_floor.id].pending
    )
    assert can_close_price_survey(proc_floor.price_survey, summary_floor) is False
    notice = issuance.quotation_map_change_notice(
        procurement=proc_floor,
        price_survey=proc_floor.price_survey,
        summary=summary_floor,
        latest=issued,
    )
    assert notice is not None
    assert expected_label in notice


def test_no_floatformat_or_uncontrolled_estimate_rounding_in_pricing_and_procurement():
    """Guard by rule across pricing/ and procurement/ Python and template files."""
    # Non-estimate rounding allowlist: similarity scores, statistical criterion range bounds,
    # fixed-six canonical scalars, and item-grid PDF display stats (_money_at).
    allowed_quantize_scopes = {
        ("pricing/money.py", "round_centavo"),
        ("pricing/formatting.py", "format_similarity"),
        ("pricing/estimation.py", "_quantize_displayed_lower"),
        ("pricing/estimation.py", "_quantize_displayed_upper"),
        ("pricing/canonical_form.py", "_grid_str"),
        ("pricing/canonical_form.py", "fixed_six_text"),
        ("pricing/quotation_map_pdf.py", "_money_at"),
    }
    allowed_round_scopes = {
        ("pricing/formatting.py", "format_survey_instant"),
        ("pricing/ranking.py", "rank_candidates"),
    }
    rounding_names = {"ROUND_HALF_UP", "ROUND_FLOOR", "ROUND_CEILING", "ROUND_HALF_EVEN"}

    for area in ("pricing", "procurement"):
        base = CODE_ROOT / area
        for html_path in sorted(base.rglob("*.html")):
            text = html_path.read_text(encoding="utf-8")
            rel = html_path.relative_to(CODE_ROOT).as_posix()
            assert not re.search(r"\bfloatformat\b", text), f"floatformat forbidden in {rel}"
            for expr in re.findall(r"\{\{.*?\}\}", text, flags=re.DOTALL):
                if any(
                    tok in expr
                    for tok in (
                        "estimated_value",
                        "estimate.mean",
                        "estimate.median",
                        "estimate.min",
                    )
                ):
                    assert "estimated_money" in expr, (
                        f"Estimated value/stat in {rel} must use |estimated_money: {expr}"
                    )

        for py_path in sorted(base.rglob("*.py")):
            if "__pycache__" in py_path.parts or "migrations" in py_path.parts:
                continue
            rel = py_path.relative_to(CODE_ROOT).as_posix()
            text = py_path.read_text(encoding="utf-8")
            assert not re.search(r"\bfloatformat\b", text), f"floatformat forbidden in {rel}"
            tree = ast.parse(text, filename=rel)

            if rel != "pricing/money.py":
                for node in ast.walk(tree):
                    if isinstance(node, ast.FunctionDef) and node.name == "round_centavo":
                        raise AssertionError(
                            f"round_centavo must live only in pricing/money.py, found in {rel}"
                        )
                    if isinstance(node, ast.Assign):
                        for target in node.targets:
                            if isinstance(target, ast.Name) and target.id == "ESTIMATE_ROUNDING":
                                raise AssertionError(
                                    f"ESTIMATE_ROUNDING must live only in pricing/money.py: {rel}"
                                )

            # Check every .quantize(), round(), and ROUND_* constant by enclosing function scope.
            for node in tree.body:
                nodes_to_check = [node]
                scope_name = "<module>"
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    scope_name = node.name
                    nodes_to_check = list(ast.walk(node))
                elif isinstance(node, ast.ClassDef):
                    for item in node.body:
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            method_scope = (rel, f"{node.name}.{item.name}")
                            for sub in ast.walk(item):
                                if (
                                    isinstance(sub, ast.Call)
                                    and isinstance(sub.func, ast.Attribute)
                                    and sub.func.attr == "quantize"
                                ):
                                    assert method_scope in allowed_quantize_scopes, (
                                        f"Unexpected .quantize() in {method_scope}"
                                    )
                                if (
                                    isinstance(sub, ast.Call)
                                    and isinstance(sub.func, ast.Name)
                                    and sub.func.id == "round"
                                ):
                                    assert method_scope in allowed_round_scopes, (
                                        f"Unexpected round() in {method_scope}"
                                    )
                    continue

                for sub in nodes_to_check:
                    if (
                        isinstance(sub, ast.Call)
                        and isinstance(sub.func, ast.Attribute)
                        and sub.func.attr == "quantize"
                    ):
                        assert (rel, scope_name) in allowed_quantize_scopes, (
                            f"Unexpected .quantize() in {rel}:{scope_name}"
                        )
                    if (
                        isinstance(sub, ast.Call)
                        and isinstance(sub.func, ast.Name)
                        and sub.func.id == "round"
                    ):
                        assert (rel, scope_name) in allowed_round_scopes, (
                            f"Unexpected round() in {rel}:{scope_name}"
                        )
                    if (
                        isinstance(sub, ast.Name)
                        and sub.id in rounding_names
                        and scope_name != "<module>"
                    ):
                        assert (rel, scope_name) in allowed_quantize_scopes, (
                            f"Unexpected {sub.id} in {rel}:{scope_name}"
                        )


@pytest.mark.django_db
def test_switching_estimate_rounding_updates_screen_canonical_form_and_pdf_together(
    client, django_user_model, monkeypatch
):
    from quotation_map_factories import create_public_item_with_records, results_payload

    from pricing import money

    proc = Procurement.objects.create(title="Processo troca regra arredondamento")
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Resma A4",
        description="Resma de papel A4",
        quantity=Decimal("10"),
        unit="CAT:UN",
    )
    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média da série.",
    )
    ItemEstimation.record_sample_justification(
        item=item,
        sample_justification="Dois preços válidos disponíveis.",
    )
    created_items = []
    for idx, price in enumerate(("10.00", "10.01"), start=1):
        cnpj = f"4000000000000{idx}"
        pi = create_public_item_with_records(
            cnpj=cnpj,
            purchase_sequence=20 + idx,
            awarded_price=Decimal(price),
            results_payload=results_payload(cnpj, 20 + idx, price),
        )
        created_items.append(pi)
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")
    PriceSurvey.close(proc)
    _stub_screening_search(monkeypatch, created_items)

    user = django_user_model.objects.create(username="emissor-troca-regra")
    captured_html: list[str] = []
    real_render = quotation_map_pdf.render_to_string

    def spy_render(template_name, context=None, *args, **kwargs):
        html = real_render(template_name, context, *args, **kwargs)
        captured_html.append(html)
        return html

    monkeypatch.setattr(quotation_map_pdf, "render_to_string", spy_render)

    # Under default ROUND_HALF_UP: mean = 10.005 -> R$ 10,01; total = R$ 100,10.
    screening_half_up = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    detail_half_up = client.get(reverse("procurement:detail", args=[proc.id])).content.decode()
    issued_half_up = issuance.issue_quotation_map(
        proc.id,
        user=user,
        research_responsible="Servidora Teste",
        render_pdf=render_quotation_map_pdf,
    )
    payload_half_up = json.loads(issued_half_up.canonical_text)
    pdf_html_half_up = captured_html[-1]

    assert "R$ 10,01" in screening_half_up
    assert "R$ 10,01" in detail_half_up
    assert payload_half_up["itens"][0]["valor_unitario_estimado"] == "10.01"
    assert payload_half_up["itens"][0]["valor_total"] == "100.10"
    assert payload_half_up["valor_total_mapa"] == "100.10"
    assert "Valor unitário estimado R$ 10,01; valor total R$ 100,10." in pdf_html_half_up
    assert "Valor total do mapa</th><th class=\"num\">R$ 100,10</th>" in pdf_html_half_up

    # Switch single constant to ROUND_FLOOR: mean = 10.005 -> R$ 10,00; total = R$ 100,00.
    monkeypatch.setattr(money, "ESTIMATE_ROUNDING", ROUND_FLOOR)

    screening_floor = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    detail_floor = client.get(reverse("procurement:detail", args=[proc.id])).content.decode()
    issued_floor = issuance.issue_quotation_map(
        proc.id,
        user=user,
        research_responsible="Servidora Teste",
        render_pdf=render_quotation_map_pdf,
    )
    payload_floor = json.loads(issued_floor.canonical_text)
    pdf_html_floor = captured_html[-1]

    assert "R$ 10,00" in screening_floor
    assert "R$ 10,01" not in screening_floor
    assert "R$ 10,00" in detail_floor
    assert "R$ 10,01" not in detail_floor
    assert payload_floor["itens"][0]["valor_unitario_estimado"] == "10.00"
    assert payload_floor["itens"][0]["valor_total"] == "100.00"
    assert payload_floor["valor_total_mapa"] == "100.00"
    assert "Valor unitário estimado R$ 10,00; valor total R$ 100,00." in pdf_html_floor
    assert "Valor total do mapa</th><th class=\"num\">R$ 100,00</th>" in pdf_html_floor
    assert "Valor unitário estimado R$ 10,01" not in pdf_html_floor
    assert "R$ 100,10" not in pdf_html_floor
