import datetime
import importlib.util
from decimal import Decimal

import pytest

from ingestion.unit_manifest import UNIT_MANIFEST
from ingestion.units import canonicalize_unit, pricing_units_match
from pricing.candidates import Candidate
from pricing.ranking import compute_proximity, format_proximity, rank_candidates
from pricing.templatetags.pricing_extras import units_match
from pricing.views import build_estimate_panel
from procurement.models import Procurement, RequestedItem


def _representative_spelling(key: str) -> str:
    spec = UNIT_MANIFEST[key]
    if canonicalize_unit(spec.display_name).canonical_key == key:
        return spec.display_name
    for abbr in (spec.primary_abbr, *spec.abbreviations):
        if abbr and canonicalize_unit(abbr).canonical_key == key:
            return abbr
    raise AssertionError(f"No representative spelling in UNIT_MANIFEST resolves back to {key!r}")


def _make_candidate(*, cand_id: int, unit: str, price: Decimal) -> Candidate:
    return Candidate(
        id=cand_id,
        description=f"Candidato sintético {cand_id}",
        unit=unit,
        quantity=Decimal("10"),
        agency="Prefeitura Fictícia",
        date=datetime.date(2026, 11, 1),
        source="PNCP",
        provenance="DEMO-1",
        similarity=0.85,
        awarded_unit_price=price,
        estimated_unit_price=None,
        secret_budget=False,
        item_id=1,
    )


def test_pricing_units_module_is_removed_and_function_lives_in_ingestion_units():
    assert importlib.util.find_spec("pricing.units") is None


def test_every_unit_manifest_key_has_a_round_tripping_representative():
    assert len(UNIT_MANIFEST) == 208
    for key in UNIT_MANIFEST:
        rep = _representative_spelling(key)
        assert canonicalize_unit(rep).canonical_key == key


@pytest.mark.django_db
def test_pricing_comparison_matches_canonical_keys_across_all_unit_manifest_keys():
    keys = sorted(UNIT_MANIFEST)
    representatives = {key: _representative_spelling(key) for key in keys}
    proc = Procurement.objects.create(title="Processo de verificação de unidades")

    for idx, key in enumerate(keys):
        other_key = keys[(idx + 1) % len(keys)]
        rep_same = representatives[key]
        rep_other = representatives[other_key]

        assert pricing_units_match(rep_same, key) is True
        assert pricing_units_match(key, rep_same) is True
        assert pricing_units_match(rep_other, key) is False

        item = RequestedItem(
            procurement=proc,
            description=f"Item sintético {key}",
            quantity=Decimal("10"),
            unit=key,
        )

        # 1. compute_proximity & format_proximity
        prox_same = compute_proximity(Decimal("20.00"), Decimal("10.00"), rep_same, key)
        prox_other = compute_proximity(Decimal("10.00"), Decimal("10.00"), rep_other, key)
        assert prox_same is not None, f"compute_proximity rejected {rep_same!r} for {key!r}"
        assert prox_other is None, f"compute_proximity matched {rep_other!r} for {key!r}"
        assert (
            format_proximity(Decimal("20.00"), Decimal("10.00"), prox_same, rep_same, key)
            == "2,00× acima"
        )
        assert (
            format_proximity(Decimal("10.00"), Decimal("10.00"), None, rep_other, key)
            == "unidade diferente"
        )

        # 2. rank_candidates: cand_other has closer price (10 == 10) but mismatched unit,
        # so cand_same must rank first within the same similarity band.
        cand_same = _make_candidate(cand_id=1, unit=rep_same, price=Decimal("20.00"))
        cand_other = _make_candidate(cand_id=2, unit=rep_other, price=Decimal("10.00"))
        ranked = rank_candidates(
            [cand_other, cand_same],
            expected_price=Decimal("10.00"),
            item_unit=key,
        )
        assert [c.id for c in ranked] == [1, 2], f"rank_candidates failed for {key!r}"

        # 3. Filter / calculation: build_estimate_panel & units_match
        assert units_match(rep_same, key) is True, f"units_match rejected {rep_same!r} for {key!r}"
        assert units_match(rep_other, key) is False, (
            f"units_match matched {rep_other!r} for {key!r}"
        )
        panel = build_estimate_panel(
            item,
            {1: "accept", 2: "accept"},
            candidates=[cand_same, cand_other],
        )
        assert panel["count"] == 1, f"build_estimate_panel failed for {key!r}"
        assert panel["counted_candidate_ids"] == {1}
        assert panel["mean"] == Decimal("20.00")
