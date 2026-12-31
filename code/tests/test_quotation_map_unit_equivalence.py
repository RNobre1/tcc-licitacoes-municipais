import datetime
import json
from dataclasses import replace
from decimal import Decimal
from types import SimpleNamespace

from pricing.canonical_form import (
    CANONICAL_FORM_VERSION,
    build_canonical_document,
    compute_calculation_fingerprint,
)
from tests.test_quotation_map_canonical import _make_provenance, _scalar_inputs

UNIT_KEYS = ("unidade_equivalente", "justificativa_unidade")
JUSTIFICATION = "Mesma embalagem, segundo a descrição do PNCP."


def _with_confirmation(inputs: dict) -> dict:
    """The same survey, with its one price confirmed as the same package in another unit."""
    summary = inputs["item_summaries"][1]
    entry = replace(
        summary.calculation_memo.entries[0],
        equivalent_unit="CAT:UN",
        unit_justification=JUSTIFICATION,
    )
    memo = replace(summary.calculation_memo, entries=(entry,))
    confirmed = SimpleNamespace(**{**vars(summary), "calculation_memo": memo})
    return {**inputs, "item_summaries": {1: confirmed}}


def _build(inputs: dict):
    return build_canonical_document(
        **inputs,
        provenance_by_key={
            (1, Decimal("10.5000")): _make_provenance(awarded_price=Decimal("10.5000"))
        },
        version=1,
        issued_at=datetime.datetime(2026, 11, 1, 13, 0, tzinfo=datetime.UTC),
        research_responsible="Servidor Fictício — Chefe de Compras",
        salt="0123456789abcdef" * 4,
    )


def test_form_five_is_the_current_form():
    assert CANONICAL_FORM_VERSION == 5


def test_a_confirmed_price_carries_its_unit_and_its_justification():
    doc = _build(
        _with_confirmation(_scalar_inputs(scale=0.0745, distance=0.0, lower=9.1, upper=12.0))
    )

    price = json.loads(doc.canonical_text)["itens"][0]["precos"][0]

    assert price["unidade_equivalente"] == "UNIDADE"
    assert price["justificativa_unidade"] == JUSTIFICATION


def test_an_unconfirmed_price_has_no_unit_keys():
    doc = _build(_scalar_inputs(scale=0.0745, distance=0.0, lower=9.1, upper=12.0))

    price = json.loads(doc.canonical_text)["itens"][0]["precos"][0]

    assert not set(UNIT_KEYS) & set(price)


def test_the_fingerprint_of_a_confirmed_survey_differs_under_the_old_form_too():
    # An issued map in form 4 is checked with the fingerprint of form 4: the confirmation is a
    # change of the survey, so it must show there as well.
    plain = _scalar_inputs(scale=0.0745, distance=0.0, lower=9.1, upper=12.0)
    confirmed = _with_confirmation(plain)

    def fingerprint(inputs, form_version):
        return compute_calculation_fingerprint(
            procurement=inputs["procurement"],
            price_survey=inputs["price_survey"],
            items=inputs["items"],
            item_summaries=inputs["item_summaries"],
            form_version=form_version,
        )

    assert fingerprint(plain, 4) != fingerprint(confirmed, 4)
    assert fingerprint(plain, 5) != fingerprint(confirmed, 5)
