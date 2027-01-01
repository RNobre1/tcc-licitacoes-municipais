"""Tests for Part 1 (D14): centralized estimate rounding, RN05 sub-centavo guard, and guards."""

import ast
import datetime
import hashlib
import json
import re
from decimal import ROUND_DOWN, ROUND_FLOOR, ROUND_HALF_UP, Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.template import Context, Template
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.urls import reverse

from pricing import estimation, issuance, quotation_map_pdf, views
from pricing.candidates import Candidate
from pricing.canonical_form import build_canonical_document, compute_calculation_fingerprint
from pricing.estimation import PENDING_REQUIREMENT_LABELS, EstimationMethod, PendingRequirement
from pricing.models import ItemEstimation, PriceSurvey, ScreeningDecision
from pricing.provenance import PriceProvenance, Supplier, SupplierKind
from pricing.quotation_map_pdf import render_quotation_map_pdf
from pricing.views import (
    _compute_item_estimate_panel,
    can_close_price_survey,
    summarize_procurement_estimation,
)
from procurement.models import Procurement, RequestedItem
from semantic_index.search import ScoredPublicItem

CODE_ROOT = Path(__file__).resolve().parents[1]

_ROUNDING_EXEMPT_PY_RE = re.compile(r"#\s*rounding-exempt:\s*(\S.+)$")
_ROUNDING_EXEMPT_HTML_RE = re.compile(r"\{#\s*rounding-exempt:\s*(\S[^#]*?)\s*#\}")
_ROUNDING_MODE_NAMES = frozenset(
    {
        "ROUND_HALF_UP",
        "ROUND_HALF_DOWN",
        "ROUND_HALF_EVEN",
        "ROUND_FLOOR",
        "ROUND_CEILING",
        "ROUND_DOWN",
        "ROUND_UP",
        "ROUND_05UP",
    }
)
_DECIMAL_PRECISION_SPEC_RE = re.compile(r"\.(?:\d+|\{)[fFeEgG%]?")
_PRINTF_DECIMAL_RE = re.compile(r"%(?:\([^)]+\))?[+\- #0]*(?:\d+|\*)?\.(?:\d+|\*)[fFeEgG]")
_STR_FORMAT_DECIMAL_RE = re.compile(r"\{[^{}]*:[^}]*\.(?:\d+|\{)[fFeEgG%]?\}")
_TEMPLATE_STRINGFORMAT_DECIMAL_RE = re.compile(
    r'\bstringformat\s*:\s*(?:["\'][^"\']*\.(?:\d+|\*)[fFeEgG]?[^"\']*["\']|[^|\s}%]*\.(?:\d+|\*)[fFeEgG]?)'
)


_INTEGER_CUT_NAMES = frozenset({"int", "floor", "trunc", "ceil"})
_TO_INTEGRAL_NAMES = frozenset({"to_integral", "to_integral_value", "to_integral_exact"})


def _is_scaled_integer_cut(node: ast.AST) -> bool:
    """Return True for int/floor/trunc/ceil over a product, as in int(value * 100) / 100."""
    if not isinstance(node, ast.Call):
        return False
    name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
    return name in _INTEGER_CUT_NAMES and any(
        isinstance(inner, ast.BinOp) and isinstance(inner.op, ast.Mult)
        for arg in node.args
        for inner in ast.walk(arg)
    )


def _is_quantize_by_name(node: ast.AST) -> bool:
    """Return True for getattr(value, "quantize")."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "getattr"
        and any(isinstance(arg, ast.Constant) and arg.value == "quantize" for arg in node.args)
    )


def find_python_rounding_violations(source: str, rel: str = "<snippet>") -> list[str]:
    """Return unexempted rounding/decimal-truncation AST violations across an entire module."""
    tree = ast.parse(source, filename=rel)
    lines = source.splitlines()
    violations: list[str] = []

    def is_exempt(node: ast.AST) -> bool:
        start = getattr(node, "lineno", 0)
        end = getattr(node, "end_lineno", start) or start
        if start <= 0:
            return False
        for line_no in range(start, min(end, len(lines)) + 1):
            if _ROUNDING_EXEMPT_PY_RE.search(lines[line_no - 1]):
                return True
        return False

    def flag(node: ast.AST, message: str) -> None:
        if not is_exempt(node):
            lineno = getattr(node, "lineno", "?")
            violations.append(f"{rel}:{lineno}: {message}")

    for node in ast.walk(tree):
        if rel != "pricing/money.py":
            if isinstance(node, ast.FunctionDef) and node.name == "round_centavo":
                flag(node, "round_centavo must live only in pricing/money.py")
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "ESTIMATE_ROUNDING":
                        flag(node, "ESTIMATE_ROUNDING must live only in pricing/money.py")

        if isinstance(node, ast.Attribute) and node.attr == "quantize":
            flag(node, "unexempted .quantize")
        elif _is_quantize_by_name(node):
            flag(node, "unexempted getattr quantize")
        elif _is_scaled_integer_cut(node):
            flag(node, "unexempted integer cut of a scaled value")
        elif isinstance(node, ast.Attribute) and node.attr in _TO_INTEGRAL_NAMES:
            flag(node, f"unexempted .{node.attr}")
        elif isinstance(node, ast.Call) and (
            (isinstance(node.func, ast.Name) and node.func.id == "round")
            or (isinstance(node.func, ast.Attribute) and node.func.attr == "round")
        ):
            flag(node, "unexempted round()")
        elif isinstance(node, ast.Name) and node.id in _ROUNDING_MODE_NAMES:
            flag(node, f"unexempted {node.id}")
        elif isinstance(node, ast.Attribute) and node.attr in _ROUNDING_MODE_NAMES:
            flag(node, f"unexempted {node.attr}")
        elif isinstance(node, ast.alias) and node.name in _ROUNDING_MODE_NAMES:
            flag(node, f"unexempted {node.name}")
        elif (
            isinstance(node, ast.Name)
            and node.id in {"create_decimal", "create_decimal_from_float"}
        ) or (
            isinstance(node, ast.Attribute)
            and node.attr in {"create_decimal", "create_decimal_from_float"}
        ):
            flag(node, "unexempted create_decimal")
        elif (isinstance(node, ast.Name) and node.id == "number_format") or (
            isinstance(node, ast.Attribute) and node.attr == "number_format"
        ):
            flag(node, "unexempted number_format")
        elif isinstance(node, ast.FormattedValue) and isinstance(node.format_spec, ast.JoinedStr):
            spec_text = "".join(
                part.value
                if isinstance(part, ast.Constant) and isinstance(part.value, str)
                else "{}"
                for part in node.format_spec.values
            )
            if _DECIMAL_PRECISION_SPEC_RE.search(spec_text):
                flag(node, f"unexempted f-string precision spec {spec_text!r}")
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "format"
        ):
            spec_arg = None
            if len(node.args) >= 2:
                spec_arg = node.args[1]
            else:
                for kw in node.keywords:
                    if kw.arg == "format_spec":
                        spec_arg = kw.value
                        break
            if spec_arg is not None:
                if isinstance(spec_arg, ast.Constant) and isinstance(spec_arg.value, str):
                    if spec_arg.value != "f" and _DECIMAL_PRECISION_SPEC_RE.search(spec_arg.value):
                        flag(node, f"unexempted format() precision spec {spec_arg.value!r}")
                elif not (isinstance(spec_arg, ast.Constant) and spec_arg.value == "f"):
                    flag(node, "unexempted dynamic format() spec")
        elif (
            isinstance(node, ast.BinOp)
            and isinstance(node.op, ast.Mod)
            and isinstance(node.left, ast.Constant)
            and isinstance(node.left.value, str)
            and _PRINTF_DECIMAL_RE.search(node.left.value)
        ):
            flag(node, f"unexempted printf % decimal spec {node.left.value!r}")
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "format"
            and isinstance(node.func.value, ast.Constant)
            and isinstance(node.func.value.value, str)
            and _STR_FORMAT_DECIMAL_RE.search(node.func.value.value)
        ):
            flag(node, f"unexempted str.format() decimal spec {node.func.value.value!r}")

    return violations


def find_template_rounding_violations(source: str, rel: str = "<template>") -> list[str]:
    """Return unexempted rounding/formatting violations in a Django HTML template."""
    violations: list[str] = []
    for lineno, line in enumerate(source.splitlines(), start=1):
        if _ROUNDING_EXEMPT_HTML_RE.search(line):
            continue
        if re.search(r"\bfloatformat\b", line):
            violations.append(f"{rel}:{lineno}: floatformat is forbidden")
        if _TEMPLATE_STRINGFORMAT_DECIMAL_RE.search(line):
            violations.append(f"{rel}:{lineno}: stringformat with decimal places is forbidden")
        if re.search(r"\bwidthratio\b", line):
            violations.append(f"{rel}:{lineno}: widthratio is forbidden")
        for expr in re.findall(r"\{\{.*?\}\}", line):
            if (
                any(
                    tok in expr
                    for tok in (
                        "estimated_value",
                        "estimate.mean",
                        "estimate.median",
                        "estimate.min",
                    )
                )
                and "estimated_money" not in expr
            ):
                violations.append(
                    f"{rel}:{lineno}: estimated value/stat must use |estimated_money: {expr}"
                )
    return violations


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


# Exact calculation baselines captured on unmodified master (0bee89d) before D14.
BASELINE_0BEE89D = {
    "cases": {
        "half_centavo": {
            "estimated_value": "10.005",
            "rounded_br": "10,01",
            "count": 2,
        },
        "half_centavo_even": {
            "estimated_value": "27.825",
            "rounded_br": "27,83",
            "count": 2,
        },
        "repeating_decimal": {
            "estimated_value": "10.33333333333333333333333333",
            "rounded_br": "10,33",
            "count": 3,
        },
        "repeating_decimal_up": {
            "estimated_value": "10.00666666666666666666666667",
            "rounded_br": "10,01",
            "count": 3,
        },
        "large_quantity": {
            "estimated_value": "10.005",
            "rounded_br": "10,01",
            "count": 2,
        },
        "large_quantity_thousands": {
            "estimated_value": "1234.565",
            "rounded_br": "1.234,57",
            "count": 2,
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
        Supplier(SupplierKind.NOT_INFORMED),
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


def test_equivalence_with_prior_code_for_synthetic_maps(monkeypatch):
    from pricing import canonical_form, money

    assert money.ESTIMATE_ROUNDING == ROUND_HALF_UP
    # Form 2 only added the supplier: without it, the document is the one of the prior code.
    monkeypatch.setattr(canonical_form, "CANONICAL_FORM_VERSION", 1)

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
        panel = _compute_item_estimate_panel(
            item, decisions, cands, survey_method="mean", unit_confirmations={}
        )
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

        panel_html = render_to_string(
            "pricing/_estimate_panel.html",
            {"estimate": panel, "item_id": idx},
            request=RequestFactory().get("/"),
        )
        baseline_case = BASELINE_0BEE89D["cases"][name]
        assert str(panel["estimated_value"]) == baseline_case["estimated_value"]
        assert f"R$ {baseline_case['rounded_br']}" in panel_html
        assert re.search(
            rf"Preços no cálculo:</strong>\s*{baseline_case['count']}\s*</p>",
            panel_html,
        )
        if baseline_case["count"] < 3:
            assert "Menos de três preços" in panel_html
        else:
            assert "Menos de três preços" not in panel_html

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
    detail_html = render_to_string(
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

    prices = [price for item in doc.payload["itens"] for price in item["precos"]]
    assert all(price["procedencia"].pop("fornecedor") for price in prices)
    # Form 4 says what the page shows, which the prior code did not choose.
    assert doc.payload.pop("apresentacao")
    without_supplier = canonical_form.serialize_canonical_json(doc.payload)
    assert hashlib.sha256(without_supplier).hexdigest() == BASELINE_0BEE89D["canonical_sha256"]
    assert fp == BASELINE_0BEE89D["calculation_fingerprint"]
    assert doc.map_total == BASELINE_0BEE89D["map_total"]
    assert doc.item_totals == BASELINE_0BEE89D["item_totals"]
    assert doc.item_rounded_units == BASELINE_0BEE89D["item_rounded_units"]

    item_positions = [detail_html.index(f'id="item-{idx}"') for idx in range(1, 7)]
    assert item_positions == sorted(item_positions)
    for case_info in BASELINE_0BEE89D["cases"].values():
        assert f"R$ {case_info['rounded_br']}" in detail_html
    assert "01/11/2026, às 07h00" in detail_html
    assert "01/11/2026, às 09h00" in detail_html
    assert "Encerrada" in detail_html
    assert detail_html.count('<span class="stamp stamp-accepted">Pronto</span>') == 6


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
    assert notice == issuance.LOST_CONDITION


@pytest.mark.django_db
def test_estimate_below_centavo_pending_applies_even_when_sample_justification_is_missing(client):
    """Kill mutant gating ESTIMATE_BELOW_CENTAVO on sample_justification existing (n < 3)."""
    from quotation_map_factories import create_public_item_with_records, results_payload

    proc = Procurement.objects.create(title="Processo sub-centavo n<3")
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Rebite",
        description="Rebite miúdo unidade",
        quantity=Decimal("100"),
        unit="CAT:UN",
    )
    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média da série.",
    )
    for idx in range(1, 3):
        cnpj = f"2100000000000{idx}"
        pi = create_public_item_with_records(
            cnpj=cnpj,
            purchase_sequence=150 + idx,
            awarded_price=Decimal("0.0040"),
            results_payload=results_payload(cnpj, 150 + idx, "0.0040"),
        )
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    summary_missing = summarize_procurement_estimation(proc, price_survey=proc.price_survey)
    pending_missing = summary_missing.item_summaries[item.id].pending
    assert PendingRequirement.SAMPLE_JUSTIFICATION_MISSING in pending_missing
    assert PendingRequirement.ESTIMATE_BELOW_CENTAVO in pending_missing

    detail_html = client.get(reverse("procurement:detail", args=[proc.id])).content.decode()
    assert (
        PENDING_REQUIREMENT_LABELS[PendingRequirement.SAMPLE_JUSTIFICATION_MISSING] in detail_html
    )
    assert PENDING_REQUIREMENT_LABELS[PendingRequirement.ESTIMATE_BELOW_CENTAVO] in detail_html

    ItemEstimation.record_sample_justification(item=item, sample_justification="Dois preços.")
    summary_with_just = summarize_procurement_estimation(proc, price_survey=proc.price_survey)
    pending_with_just = summary_with_just.item_summaries[item.id].pending
    assert PendingRequirement.SAMPLE_JUSTIFICATION_MISSING not in pending_with_just
    assert PendingRequirement.ESTIMATE_BELOW_CENTAVO in pending_with_just
    assert can_close_price_survey(proc.price_survey, summary_with_just) is False


def test_estimate_panel_uses_pending_requirement_label_constant_not_hardcoded_text(monkeypatch):
    sentinel = "Rótulo sentinela abaixo de um centavo"
    monkeypatch.setitem(
        estimation.PENDING_REQUIREMENT_LABELS,
        PendingRequirement.ESTIMATE_BELOW_CENTAVO,
        sentinel,
    )
    rendered = render_to_string(
        "pricing/_estimate_panel.html",
        {
            "estimate": {
                "mean": Decimal("0.004"),
                "median": Decimal("0.004"),
                "min": Decimal("0.004"),
                "count": 3,
                "requires_justification": False,
                "estimate_below_centavo": True,
            }
        },
    )
    assert sentinel in rendered


def test_no_floatformat_or_uncontrolled_estimate_rounding_in_pricing_and_procurement():
    """Guard entire pricing/ and procurement/ AST and templates via inline comments only."""
    violations: list[str] = []
    for area in ("pricing", "procurement"):
        base = CODE_ROOT / area
        for html_path in sorted(base.rglob("*.html")):
            rel = html_path.relative_to(CODE_ROOT).as_posix()
            violations.extend(
                find_template_rounding_violations(html_path.read_text(encoding="utf-8"), rel)
            )
        for py_path in sorted(base.rglob("*.py")):
            if "__pycache__" in py_path.parts or "migrations" in py_path.parts:
                continue
            rel = py_path.relative_to(CODE_ROOT).as_posix()
            violations.extend(
                find_python_rounding_violations(py_path.read_text(encoding="utf-8"), rel)
            )
    assert not violations, "\n".join(violations)


def test_rounding_guard_catches_synthetic_violations_and_requires_exempt_reason():
    bad_python_cases = [
        "x = val.quantize(Decimal('0.01'))",
        "x = round(val, 2)",
        "if True:\n    def helper(v):\n        return round(v, 2)",
        "if True:\n    from decimal import ROUND_HALF_UP\n    mode = ROUND_HALF_UP",
        's = f"{val:.2f}"',
        's = f"{val:.{places}f}"',
        's = format(val, ".2f")',
        's = "%.2f" % val',
        's = "{:.2f}".format(val)',
        "d = ctx.create_decimal('10.005')",
        "s = number_format(val, 2)",
        "x = int(val * 100) / 100",
        "x = Decimal(int(Decimal(100) * val)) / 100",
        "x = math.floor(val * 100) / 100",
        "x = trunc(val * 100) / 100",
        "x = math.ceil(val * 100) / 100",
        "x = val.to_integral_value()",
        "x = (val * 100).to_integral_exact()",
        'x = getattr(val, "quantize")(CENTAVO)',
        "x = round(val, 2)  # rounding-exempt:",
        "x = round(val, 2)  # rounding-exempt:   ",
    ]
    for snippet in bad_python_cases:
        assert find_python_rounding_violations(snippet, "pricing/synthetic.py"), snippet

    good_python = "\n".join(
        [
            "x = round(val, 2)  # rounding-exempt: display-only ratio",
            's = format(val, "f")',
            's = f"{minutes:02d}"',
            "n = int(raw_count)",
        ]
    )
    assert find_python_rounding_violations(good_python, "pricing/synthetic.py") == []

    bad_template_cases = [
        "{{ val|floatformat:2 }}",
        '{{ val|stringformat:".2f" }}',
        '{% with x=val|stringformat:".2f" %}{{ x }}{% endwith %}',
        "{% widthratio a b 100 %}",
        "{{ val|floatformat:2 }} {# rounding-exempt: #}",
        "{{ estimate.mean }}",
    ]
    for snippet in bad_template_cases:
        assert find_template_rounding_violations(snippet, "pricing/synthetic.html"), snippet

    good_template = "\n".join(
        [
            "{{ estimate.mean|estimated_money }}",
            "{{ val|floatformat:2 }} {# rounding-exempt: non-monetary percentage #}",
        ]
    )
    assert find_template_rounding_violations(good_template, "pricing/synthetic.html") == []


@pytest.mark.django_db
def test_switching_estimate_rounding_to_round_down_updates_every_surface(
    client, django_user_model, monkeypatch
):
    from quotation_map_factories import create_public_item_with_records, results_payload

    from pricing import money

    proc = Procurement.objects.create(title="Processo troca regra ROUND_DOWN")
    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média da série.",
    )

    # Item 1 (MEAN, qty 2.5): 10.00 & 10.03 -> unit 10.015->10.01; total 25.025->25.02
    item1 = RequestedItem.objects.create(
        procurement=proc,
        short_description="Item Media",
        description="Item Media meio centavo",
        quantity=Decimal("2.5"),
        unit="CAT:UN",
    )
    # Item 2 (MEDIAN override, qty 2.5): 20.00 & 20.03 -> unit 20.015->20.01; total 50.025->50.02
    item2 = RequestedItem.objects.create(
        procurement=proc,
        short_description="Item Mediana",
        description="Item Mediana meio centavo",
        quantity=Decimal("2.5"),
        unit="CAT:UN",
    )
    ItemEstimation.record_method(
        item=item2,
        estimation_method=EstimationMethod.MEDIAN.value,
        method_justification="Mediana para item 2.",
    )
    ItemEstimation.record_sample_justification(
        item=item2,
        sample_justification="Dois preços válidos.",
    )
    # Item 3 (MIN override, qty 2.5): 30.0150 & 30.0550 -> unit 30.0150->30.01; total 75.025->75.02
    item3 = RequestedItem.objects.create(
        procurement=proc,
        short_description="Item Menor",
        description="Item Menor Valor meio centavo",
        quantity=Decimal("2.5"),
        unit="CAT:UN",
    )
    ItemEstimation.record_method(
        item=item3,
        estimation_method=EstimationMethod.MIN.value,
        method_justification="Menor valor para item 3.",
    )
    ItemEstimation.record_sample_justification(
        item=item3,
        sample_justification="Dois preços válidos.",
    )
    ItemEstimation.record_sample_justification(
        item=item1,
        sample_justification="Dois preços válidos.",
    )

    items_and_prices = [
        (item1, ("10.00", "10.03"), 20),
        (item2, ("20.00", "20.03"), 30),
        (item3, ("30.0150", "30.0550"), 40),
    ]
    public_items_by_item = {}
    for req_item, prices, seq_base in items_and_prices:
        pis = []
        for idx, price in enumerate(prices, start=1):
            cnpj = f"400000000000{seq_base + idx:02d}"
            pi = create_public_item_with_records(
                cnpj=cnpj,
                purchase_sequence=seq_base + idx,
                awarded_price=Decimal(price),
                results_payload=results_payload(cnpj, seq_base + idx, price),
            )
            pis.append(pi)
            ScreeningDecision.record(item=req_item, candidate_id=pi.id, decision="accept")
        public_items_by_item[req_item.id] = pis

    PriceSurvey.close(proc)

    user = django_user_model.objects.create(username="emissor-troca-round-down")
    captured_html: list[str] = []
    real_render = quotation_map_pdf.render_to_string

    def spy_render(template_name, context=None, *args, **kwargs):
        html = real_render(template_name, context, *args, **kwargs)
        captured_html.append(html)
        return html

    monkeypatch.setattr(quotation_map_pdf, "render_to_string", spy_render)
    monkeypatch.setattr(money, "ESTIMATE_ROUNDING", ROUND_DOWN)

    # 1. Estimate panel (via HTMX decide OOB response) & 2. Screening page for all 3 items
    for req_item, expected_unit_br, forbidden_unit_br in (
        (item1, "10,01", "10,02"),
        (item2, "20,01", "20,02"),
        (item3, "30,01", "30,02"),
    ):
        pis = public_items_by_item[req_item.id]
        _stub_screening_search(monkeypatch, pis)

        decide_html = client.post(
            reverse("pricing:decide", args=[pis[0].id]),
            {"decision": "accept", "item_id": req_item.id},
        ).content.decode()
        assert f"R$ {expected_unit_br}" in decide_html
        assert f"R$ {forbidden_unit_br}" not in decide_html

        screening_html = client.get(
            reverse("pricing:screening", args=[req_item.id])
        ).content.decode()
        panel_section = re.search(
            r'<section id="estimate-panel"[^>]*>.*?</section>',
            screening_html,
            re.S,
        ).group(0)
        assert f"R$ {expected_unit_br}" in panel_section
        assert f"R$ {forbidden_unit_br}" not in panel_section
        assert f"R$ {forbidden_unit_br}" not in screening_html
        if req_item.id == item3.id:
            assert "R$ 30,03" in panel_section
            assert "R$ 30,04" not in panel_section

    # 3. Procurement detail page
    detail_html = client.get(reverse("procurement:detail", args=[proc.id])).content.decode()
    items_table = detail_html.split('<table id="items">', 1)[1].split("</table>", 1)[0]
    for expected_br, forbidden_br in (("10,01", "10,02"), ("20,01", "20,02"), ("30,01", "30,02")):
        assert f"R$ {expected_br}" in items_table
        assert f"R$ {forbidden_br}" not in items_table

    # 4. PDF HTML & 5. Canonical JSON
    issued = issuance.issue_quotation_map(
        proc.id,
        user=user,
        research_responsible="Servidora Teste",
        render_pdf=render_quotation_map_pdf,
    )
    payload = json.loads(issued.canonical_text)
    pdf_html = captured_html[-1]

    assert payload["itens"][0]["valor_unitario_estimado"] == "10.01"
    assert payload["itens"][0]["valor_total"] == "25.02"
    assert payload["itens"][1]["valor_unitario_estimado"] == "20.01"
    assert payload["itens"][1]["valor_total"] == "50.02"
    assert payload["itens"][2]["valor_unitario_estimado"] == "30.01"
    assert payload["itens"][2]["valor_total"] == "75.02"
    assert payload["valor_total_mapa"] == "150.06"

    assert "O valor unitário estimado é truncado no centavo" in pdf_html
    assert "arredondadas" not in pdf_html
    for expected_fragment in (
        "Valor unitário estimado R$ 10,01; valor total R$ 25,02.",
        "Valor unitário estimado R$ 20,01; valor total R$ 50,02.",
        "Valor unitário estimado R$ 30,01; valor total R$ 75,02.",
        'Valor total do mapa</th><th class="num nowrap">R$ 150,06</th>',
        "<dt>Média</dt><dd>R$ 10,01</dd>",
        "<dt>Mediana</dt><dd>R$ 10,01</dd>",
        "<dt>Média</dt><dd>R$ 20,01</dd>",
        "<dt>Mediana</dt><dd>R$ 20,01</dd>",
    ):
        assert expected_fragment in pdf_html
    for forbidden_value in (
        "R$ 10,02",
        "R$ 20,02",
        "R$ 30,02",
        "R$ 25,03",
        "R$ 25,05",
        "R$ 50,03",
        "R$ 50,05",
        "R$ 75,03",
        "R$ 75,05",
        "R$ 150,15",
    ):
        assert forbidden_value not in pdf_html
