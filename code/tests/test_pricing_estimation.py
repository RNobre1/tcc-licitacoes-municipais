import math
import statistics
from collections.abc import Sequence  # noqa: F401
from datetime import date
from decimal import Decimal

import pytest

from pricing.candidates import Candidate
from pricing.estimation import (
    MAD_CRITERION_LABEL,
    MAD_FLOOR,
    MAD_OUTLIER_THRESHOLD,
    CalculationMemo,
    CalculationMemoEntry,
    CalculationPriceStatus,
    MadScaleSource,
    build_calculation_memo,
    calculate_mean,
    calculate_median,
    calculate_min,
    get_calculation_prices,
    requires_justification,
)


def _CandidateStub(
    awarded_unit_price: Decimal | None = None,
    estimated_unit_price: Decimal | None = None,
    secret_budget: bool = False,
    *,
    id: int = 1,
    agency: str = "Órgão fictício",
    published_date: date = date(2026, 1, 1),
    provenance: str = "https://pncp.gov.br/app/editais/00000000000001/2026/1",
) -> Candidate:
    return Candidate(
        id=id,
        description="Candidato sintético",
        unit="unidade",
        quantity=Decimal("1"),
        agency=agency,
        date=published_date,
        provenance=provenance,
        awarded_unit_price=awarded_unit_price,
        estimated_unit_price=estimated_unit_price,
        secret_budget=secret_budget,
    )


class TestCalculationFunctionsCaput:
    """Tests for estimation methods under Art. 6 caput of IN 65/2021."""

    def test_art6_caput_mean_computes_arithmetic_mean(self):
        """Art. 6 caput: mean method computes arithmetic mean of prices."""
        prices = [Decimal("10.00"), Decimal("20.00"), Decimal("30.00")]
        result = calculate_mean(prices)
        assert result == Decimal("20.00")
        assert isinstance(result, Decimal)

    def test_art6_caput_mean_handles_unsorted_input(self):
        """Art. 6 caput: mean does not depend on input ordering."""
        prices_asc = [Decimal("10.50"), Decimal("20.00"), Decimal("35.50")]
        prices_scrambled = [Decimal("35.50"), Decimal("10.50"), Decimal("20.00")]
        assert calculate_mean(prices_asc) == calculate_mean(prices_scrambled)

    def test_art6_caput_median_odd_count(self):
        """Art. 6 caput: median of odd count is the middle value."""
        prices = [Decimal("10.00"), Decimal("25.00"), Decimal("50.00")]
        result = calculate_median(prices)
        assert result == Decimal("25.00")
        assert isinstance(result, Decimal)

    def test_art6_caput_median_odd_count_unsorted(self):
        """Art. 6 caput: median of unsorted input finds middle value correctly."""
        prices = [Decimal("50.00"), Decimal("10.00"), Decimal("25.00")]
        result = calculate_median(prices)
        assert result == Decimal("25.00")

    def test_median_even_count_is_mean_of_two_middle_values(self):
        """Statistical convention: median of even count is the mean of two middle values."""
        prices = [
            Decimal("10.00"),
            Decimal("20.00"),
            Decimal("30.00"),
            Decimal("40.00"),
        ]
        result = calculate_median(prices)
        assert result == Decimal("25.00")
        assert isinstance(result, Decimal)

    def test_median_even_count_unsorted_exact_decimal(self):
        """Contract (D14): median of even count unsorted without rounding."""
        prices = [
            Decimal("0.40"),
            Decimal("0.10"),
            Decimal("0.30"),
            Decimal("0.20"),
        ]
        result = calculate_median(prices)
        assert result == Decimal("0.25")
        assert isinstance(result, Decimal)

    def test_median_exact_unrounded_cents(self):
        """Contract (D14): median of two adjacent cent values produces exact half-cent."""
        prices = [Decimal("10.00"), Decimal("10.01")]
        result = calculate_median(prices)
        assert result == Decimal("10.005")
        assert isinstance(result, Decimal)

    def test_median_even_count_does_not_leak_through_float(self):
        """Contract (D14): median of 0.10 and 0.20 produces exact 0.15 without float leak."""
        prices = [Decimal("0.10"), Decimal("0.20")]
        result = calculate_median(prices)
        assert result == Decimal("0.15")
        assert isinstance(result, Decimal)

    def test_median_exact_fractional_scale_without_four_decimal_rounding(self):
        """Contract (D14): median at 4-decimal minimum scale produces exact 5-decimal result."""
        prices = [Decimal("0.0001"), Decimal("0.0002")]
        result = calculate_median(prices)
        assert result == Decimal("0.00015")
        assert isinstance(result, Decimal)

    def test_art6_caput_min_computes_lowest_value(self):
        """Art. 6 caput: lowest value method returns the minimum price."""
        prices = [Decimal("30.00"), Decimal("12.50"), Decimal("45.00")]
        result = calculate_min(prices)
        assert result == Decimal("12.50")
        assert isinstance(result, Decimal)

    def test_art6_caput_min_unsorted_input(self):
        """Art. 6 caput: lowest value correctly finds minimum regardless of position."""
        prices = [Decimal("99.90"), Decimal("15.00"), Decimal("25.00")]
        assert calculate_min(prices) == Decimal("15.00")

    def test_art6_caput_min_below_one_centavo(self):
        """Contract (D14): lowest value below one centavo preserves fractional scale."""
        prices = [Decimal("0.0004"), Decimal("0.0009")]
        result = calculate_min(prices)
        assert result == Decimal("0.0004")
        assert isinstance(result, Decimal)


class TestEstimatedValueEdgeCases:
    """Tests for boundary conditions: single price, two prices, empty list."""

    def test_single_price_mean_returns_same_price(self):
        """Single price: mean returns the price itself as Decimal."""
        prices = [Decimal("42.50")]
        result = calculate_mean(prices)
        assert result == Decimal("42.50")
        assert isinstance(result, Decimal)

    def test_single_price_median_returns_same_price(self):
        """Single price: median returns the price itself as Decimal."""
        prices = [Decimal("42.50")]
        result = calculate_median(prices)
        assert result == Decimal("42.50")
        assert isinstance(result, Decimal)

    def test_single_price_min_returns_same_price(self):
        """Single price: lowest value returns the price itself as Decimal."""
        prices = [Decimal("42.50")]
        result = calculate_min(prices)
        assert result == Decimal("42.50")
        assert isinstance(result, Decimal)

    def test_two_prices_mean_returns_exact_midpoint(self):
        """Two prices: mean returns exact midpoint."""
        prices = [Decimal("10.00"), Decimal("25.00")]
        assert calculate_mean(prices) == Decimal("17.50")

    def test_two_prices_median_returns_exact_midpoint(self):
        """Two prices: median is mean of the two middle values."""
        prices = [Decimal("10.00"), Decimal("25.00")]
        assert calculate_median(prices) == Decimal("17.50")

    def test_two_prices_min_returns_lowest(self):
        """Two prices: lowest value returns minimum."""
        prices = [Decimal("25.00"), Decimal("10.00")]
        assert calculate_min(prices) == Decimal("10.00")

    def test_empty_prices_mean_raises_value_error(self):
        """Empty list: mean raises ValueError; estimated value is never zero."""
        with pytest.raises(ValueError, match="At least one price is required"):
            calculate_mean([])

    def test_empty_prices_median_raises_value_error(self):
        """Empty list: median raises ValueError; estimated value is never zero."""
        with pytest.raises(ValueError, match="At least one price is required"):
            calculate_median([])

    def test_empty_prices_min_raises_value_error(self):
        """Empty list: lowest value raises ValueError; estimated value is never zero."""
        with pytest.raises(ValueError, match="At least one price is required"):
            calculate_min([])


class TestRequiresJustificationParagraph5:
    """Tests for justification predicate under Art. 6, § 5 of IN 65/2021 (RN06)."""

    def test_art6_paragraph5_requires_justification_with_zero_prices(self):
        """Art. 6 § 5 (RN06): 0 prices is fewer than 3, requires justification."""
        assert requires_justification([]) is True

    def test_art6_paragraph5_requires_justification_with_one_price(self):
        """Art. 6 § 5 (RN06): 1 price is fewer than 3, requires justification."""
        prices = [Decimal("100.00")]
        assert requires_justification(prices) is True

    def test_art6_paragraph5_requires_justification_with_two_prices(self):
        """Art. 6 § 5 (RN06): 2 prices is fewer than 3, requires justification."""
        prices = [Decimal("100.00"), Decimal("105.00")]
        assert requires_justification(prices) is True

    def test_art6_caput_does_not_require_justification_with_three_prices(self):
        """Art. 6 caput: 3 prices meets the regulatory minimum; no justification required."""
        prices = [Decimal("98.00"), Decimal("100.00"), Decimal("102.00")]
        assert requires_justification(prices) is False

    def test_art6_caput_does_not_require_justification_with_more_than_three_prices(self):
        """Art. 6 caput: more than 3 prices; no justification required."""
        prices = [
            Decimal("95.00"),
            Decimal("98.00"),
            Decimal("100.00"),
            Decimal("102.00"),
        ]
        assert requires_justification(prices) is False


class TestGetCalculationPrices:
    """Tests for get_calculation_prices query method under Rafael's decision 1."""

    def test_get_calculation_prices_returns_awarded_prices_only(self):
        c1 = _CandidateStub(awarded_unit_price=Decimal("15.50"))
        c2 = _CandidateStub(awarded_unit_price=Decimal("20.00"))
        assert get_calculation_prices([c1, c2]) == [Decimal("15.50"), Decimal("20.00")]

    def test_get_calculation_prices_excludes_estimated_prices(self):
        c_awarded = _CandidateStub(awarded_unit_price=Decimal("15.50"))
        c_estimated = _CandidateStub(awarded_unit_price=None, estimated_unit_price=Decimal("18.00"))
        assert get_calculation_prices([c_awarded, c_estimated]) == [Decimal("15.50")]

    def test_get_calculation_prices_excludes_secret_budget(self):
        c_secret = _CandidateStub(
            awarded_unit_price=None,
            estimated_unit_price=Decimal("0.00"),
            secret_budget=True,
        )
        assert get_calculation_prices([c_secret]) == []

    def test_get_calculation_prices_excludes_zero_or_negative_prices(self):
        c_zero = _CandidateStub(awarded_unit_price=Decimal("0.00"))
        c_neg = _CandidateStub(awarded_unit_price=Decimal("-5.00"))
        assert get_calculation_prices([c_zero, c_neg]) == []

    def test_zero_or_estimated_prices_never_reach_calculation_functions(self):
        candidates = [
            _CandidateStub(awarded_unit_price=Decimal("10.00")),
            _CandidateStub(awarded_unit_price=Decimal("20.00")),
            _CandidateStub(awarded_unit_price=Decimal("30.00")),
            _CandidateStub(awarded_unit_price=None, estimated_unit_price=Decimal("999.00")),
            _CandidateStub(
                awarded_unit_price=None,
                estimated_unit_price=Decimal("0.00"),
                secret_budget=True,
            ),
            _CandidateStub(awarded_unit_price=Decimal("0.00")),
        ]
        prices = get_calculation_prices(candidates)
        assert prices == [Decimal("10.00"), Decimal("20.00"), Decimal("30.00")]
        assert calculate_mean(prices) == Decimal("20.00")
        assert calculate_median(prices) == Decimal("20.00")
        assert calculate_min(prices) == Decimal("10.00")

    def test_get_calculation_prices_rejects_non_candidate_objects(self):
        """N2: Only Candidate instances may contribute a calculation price."""

        class DuckCandidate:
            price = Decimal("99.00")

        class DuckCandidateWithPriceContract:
            usable_calculation_price = Decimal("88.00")

        with pytest.raises(TypeError, match="Candidate"):
            get_calculation_prices([DuckCandidate()])

        with pytest.raises(TypeError, match="Candidate"):
            get_calculation_prices([DuckCandidateWithPriceContract()])

        with pytest.raises(TypeError, match="Candidate"):
            get_calculation_prices([Decimal("50.00")])


class TestCalculationMemoAndMadScreening:
    """Tests for MAD outlier screening over ln(price) and pure CalculationMemo."""

    def _candidates_from_prices(self, prices: Sequence[Decimal]) -> list[Candidate]:
        return [
            _CandidateStub(
                id=idx + 1,
                agency=f"Órgão {idx + 1}",
                published_date=date(2026, 2, idx + 1),
                provenance=f"https://pncp.gov.br/app/editais/00000000000001/2026/{idx + 1}",
                awarded_unit_price=price,
            )
            for idx, price in enumerate(prices)
        ]

    def test_zero_one_two_prices_apply_no_outlier_criterion(self):
        memo_zero = build_calculation_memo([])
        assert isinstance(memo_zero, CalculationMemo)
        assert memo_zero.entries == ()
        assert memo_zero.initial_count == 0
        assert memo_zero.remaining_count == 0
        assert memo_zero.mean is None
        assert memo_zero.median is None
        assert memo_zero.min is None

        memo_one = build_calculation_memo(self._candidates_from_prices([Decimal("15.00")]))
        assert memo_one.initial_count == 1
        assert memo_one.remaining_count == 1
        assert memo_one.mean == Decimal("15.00")
        assert memo_one.median == Decimal("15.00")
        assert memo_one.min == Decimal("15.00")
        assert memo_one.entries[0].status == CalculationPriceStatus.USED
        assert memo_one.entries[0].criterion is None
        assert memo_one.entries[0].threshold is None
        assert memo_one.entries[0].distance is None

        # Even with a huge gap, n=2 applies no criterion
        memo_two = build_calculation_memo(
            self._candidates_from_prices([Decimal("10.00"), Decimal("1000.00")])
        )
        assert memo_two.initial_count == 2
        assert memo_two.remaining_count == 2
        assert memo_two.mean == Decimal("505.00")
        assert memo_two.median == Decimal("505.00")
        assert memo_two.min == Decimal("10.00")
        assert all(e.status == CalculationPriceStatus.USED for e in memo_two.entries)
        assert all(e.distance is None for e in memo_two.entries)

    def test_n_3_flags_outlier_without_discarding(self):
        """Hand-calculated n=3: 10, 11, 100 -> 100 at ~15.62 MAD is flagged and kept."""
        cands = self._candidates_from_prices(
            [Decimal("10.00"), Decimal("11.00"), Decimal("100.00")]
        )
        memo = build_calculation_memo(cands)

        assert memo.initial_count == 3
        assert memo.remaining_count == 3
        assert memo.mean == Decimal("121.00") / Decimal("3")
        assert memo.median == Decimal("11.00")
        assert memo.min == Decimal("10.00")
        assert requires_justification([e.price for e in memo.remaining_entries]) is False

        assert [e.status for e in memo.entries] == [
            CalculationPriceStatus.USED,
            CalculationPriceStatus.USED,
            CalculationPriceStatus.FLAGGED,
        ]
        flagged = memo.entries[2]
        assert flagged.criterion == MAD_CRITERION_LABEL
        assert flagged.threshold == MAD_OUTLIER_THRESHOLD == 3
        assert flagged.distance == pytest.approx(15.6204, rel=1e-3)
        assert memo.flagged_entries == (flagged,)
        assert memo.discarded_entries == ()

    def test_n_4_flags_outlier_without_discarding(self):
        """Hand-calculated n=4: 4.50, 4.80, 5.20, 49.00 -> 49.00 (~21.30 MAD) is flagged."""
        cands = self._candidates_from_prices(
            [Decimal("4.50"), Decimal("4.80"), Decimal("5.20"), Decimal("49.00")]
        )
        memo = build_calculation_memo(cands)

        assert memo.initial_count == 4
        assert memo.remaining_count == 4
        assert memo.mean == Decimal("15.875")
        assert memo.median == Decimal("5.00")
        assert memo.min == Decimal("4.50")

        assert [e.status for e in memo.entries] == [
            CalculationPriceStatus.USED,
            CalculationPriceStatus.USED,
            CalculationPriceStatus.USED,
            CalculationPriceStatus.FLAGGED,
        ]
        flagged = memo.entries[3]
        assert flagged.criterion == MAD_CRITERION_LABEL
        assert flagged.threshold == 3
        assert flagged.distance == pytest.approx(21.3027, rel=1e-3)

    def test_n_5_auto_discards_high_outlier_and_changes_mean_and_median(self):
        """Hand-calculated n=5: 10, 11, 12, 13, 100 -> 100 at ~16.44 MAD discarded."""
        cands = self._candidates_from_prices(
            [
                Decimal("10.00"),
                Decimal("11.00"),
                Decimal("12.00"),
                Decimal("13.00"),
                Decimal("100.00"),
            ]
        )
        memo = build_calculation_memo(cands)

        assert memo.initial_count == 5
        assert memo.remaining_count == 4
        assert memo.mean == Decimal("11.50")  # without discard: 29.20
        assert memo.median == Decimal("11.50")  # without discard: 12.00
        assert memo.min == Decimal("10.00")
        assert [e.status for e in memo.entries] == [
            CalculationPriceStatus.USED,
            CalculationPriceStatus.USED,
            CalculationPriceStatus.USED,
            CalculationPriceStatus.USED,
            CalculationPriceStatus.DISCARDED,
        ]
        discarded = memo.entries[4]
        assert discarded.criterion == MAD_CRITERION_LABEL
        assert discarded.threshold == 3
        assert discarded.distance == pytest.approx(16.4358, rel=1e-3)
        assert memo.discarded_entries == (discarded,)
        assert memo.flagged_entries == ()

    def test_n_5_low_outlier_is_discarded_and_changes_mean_median_and_min(self):
        """Hand-calculated n=5 with low outlier: 1, 10, 11, 13, 14 -> 1 discarded."""
        cands = self._candidates_from_prices(
            [
                Decimal("1.00"),
                Decimal("10.00"),
                Decimal("11.00"),
                Decimal("13.00"),
                Decimal("14.00"),
            ]
        )
        memo = build_calculation_memo(cands)

        assert memo.initial_count == 5
        assert memo.remaining_count == 4
        # Without discard: mean=9.80, median=11.00, min=1.00
        assert memo.mean == Decimal("12.00")
        assert memo.median == Decimal("12.00")
        assert memo.min == Decimal("10.00")
        assert memo.entries[0].status == CalculationPriceStatus.DISCARDED
        assert memo.entries[0].distance is not None and memo.entries[0].distance > 3

    def test_criterion_is_symmetric_under_logarithm(self):
        """Reciprocal ratios around median (1/10x vs 10x) yield equal MAD distance."""
        low_memo = build_calculation_memo(
            self._candidates_from_prices(
                [
                    Decimal("0.80"),
                    Decimal("10.00"),
                    Decimal("20.00"),
                    Decimal("40.00"),
                    Decimal("40.00"),
                ]
            )
        )
        high_memo = build_calculation_memo(
            self._candidates_from_prices(
                [
                    Decimal("10.00"),
                    Decimal("10.00"),
                    Decimal("20.00"),
                    Decimal("40.00"),
                    Decimal("500.00"),
                ]
            )
        )
        assert low_memo.entries[0].status == CalculationPriceStatus.DISCARDED
        assert high_memo.entries[4].status == CalculationPriceStatus.DISCARDED
        assert low_memo.entries[0].distance == pytest.approx(high_memo.entries[4].distance)

    def test_price_exactly_at_threshold_3_stays_used(self):
        """Boundary: distance == 3.0 stays; strictly greater than 3 is discarded."""
        at_threshold = self._candidates_from_prices(
            [
                Decimal("8.00"),
                Decimal("8.00"),
                Decimal("16.00"),
                Decimal("32.00"),
                Decimal("349.17343665710183"),
            ]
        )
        memo_at = build_calculation_memo(at_threshold)
        assert memo_at.initial_count == 5
        assert memo_at.remaining_count == 5
        assert all(e.status == CalculationPriceStatus.USED for e in memo_at.entries)

        above_threshold = self._candidates_from_prices(
            [
                Decimal("8.00"),
                Decimal("8.00"),
                Decimal("16.00"),
                Decimal("32.00"),
                Decimal("349.18"),
            ]
        )
        memo_above = build_calculation_memo(above_threshold)
        assert memo_above.initial_count == 5
        assert memo_above.remaining_count == 4
        assert memo_above.entries[4].status == CalculationPriceStatus.DISCARDED

    def test_single_pass_does_not_recalculate_median_and_mad_after_discard(self):
        """Single pass: [10, 11, 12, 24, 200] discards only 200; 24 (~2.56 MAD) stays."""
        cands = self._candidates_from_prices(
            [
                Decimal("10.00"),
                Decimal("11.00"),
                Decimal("12.00"),
                Decimal("24.00"),
                Decimal("200.00"),
            ]
        )
        memo = build_calculation_memo(cands)
        assert memo.initial_count == 5
        assert memo.remaining_count == 4
        assert [e.status for e in memo.entries] == [
            CalculationPriceStatus.USED,
            CalculationPriceStatus.USED,
            CalculationPriceStatus.USED,
            CalculationPriceStatus.USED,
            CalculationPriceStatus.DISCARDED,
        ]
        assert memo.mean == Decimal("14.25")
        assert memo.median == Decimal("11.50")

    def test_n_8_hand_calculated_discards_outliers_and_updates_estimates(self):
        """Hand-calculated n=8: [10, 10.5, 11, 11.5, 12, 12.5, 13, 200] discards 200."""
        cands = self._candidates_from_prices(
            [
                Decimal("10.00"),
                Decimal("10.50"),
                Decimal("11.00"),
                Decimal("11.50"),
                Decimal("12.00"),
                Decimal("12.50"),
                Decimal("13.00"),
                Decimal("200.00"),
            ]
        )
        memo = build_calculation_memo(cands)
        assert memo.initial_count == 8
        assert memo.remaining_count == 7
        # Without discard: mean=35.0625, median=11.75
        assert memo.mean == Decimal("11.50")
        assert memo.median == Decimal("11.50")
        assert memo.min == Decimal("10.00")
        assert memo.entries[-1].status == CalculationPriceStatus.DISCARDED
        assert memo.entries[-1].distance == pytest.approx(22.8905, rel=1e-3)

    def test_memo_records_candidate_provenance_fields(self):
        cands = [
            _CandidateStub(
                id=101,
                agency="Prefeitura de Santarém",
                published_date=date(2026, 4, 10),
                provenance="https://pncp.gov.br/app/editais/11111111000100/2026/12",
                awarded_unit_price=Decimal("10.00"),
            ),
            _CandidateStub(
                id=102,
                agency="Prefeitura de Belém",
                published_date=date(2026, 4, 11),
                provenance="https://pncp.gov.br/app/editais/22222222000100/2026/13",
                awarded_unit_price=Decimal("11.00"),
            ),
            _CandidateStub(
                id=103,
                agency="Câmara de Marabá",
                published_date=date(2026, 4, 12),
                provenance="https://pncp.gov.br/app/editais/33333333000100/2026/14",
                awarded_unit_price=Decimal("100.00"),
            ),
        ]
        memo = build_calculation_memo(cands)
        assert len(memo.entries) == 3
        first = memo.entries[0]
        assert isinstance(first, CalculationMemoEntry)
        assert first.candidate_id == 101
        assert first.agency == "Prefeitura de Santarém"
        assert first.date == date(2026, 4, 10)
        assert first.provenance == "https://pncp.gov.br/app/editais/11111111000100/2026/12"
        assert first.price == Decimal("10.00")
        assert first.status == CalculationPriceStatus.USED
        assert first.criterion is None
        assert first.threshold is None
        assert first.distance is None

        flagged = memo.entries[2]
        assert flagged.candidate_id == 103
        assert flagged.agency == "Câmara de Marabá"
        assert flagged.date == date(2026, 4, 12)
        assert flagged.provenance == "https://pncp.gov.br/app/editais/33333333000100/2026/14"
        assert flagged.price == Decimal("100.00")
        assert flagged.status == CalculationPriceStatus.FLAGGED
        assert flagged.criterion == "MAD sobre o logaritmo do preço"
        assert flagged.threshold == 3
        assert flagged.distance is not None

    def test_estimated_secret_and_zero_prices_excluded_before_mad(self):
        """Estimated/secret/zero prices do not raise n from 4 to 5 or affect MAD."""
        cands = self._candidates_from_prices(
            [Decimal("4.50"), Decimal("4.80"), Decimal("5.20"), Decimal("49.00")]
        ) + [
            _CandidateStub(id=90, awarded_unit_price=None, estimated_unit_price=Decimal("9999.00")),
            _CandidateStub(id=91, awarded_unit_price=None, secret_budget=True),
            _CandidateStub(id=92, awarded_unit_price=Decimal("0.00")),
        ]
        memo = build_calculation_memo(cands)
        assert memo.initial_count == 4
        assert memo.remaining_count == 4
        assert [e.candidate_id for e in memo.entries] == [1, 2, 3, 4]
        assert memo.entries[3].status == CalculationPriceStatus.FLAGGED

    def test_build_calculation_memo_rejects_non_candidate_objects(self):
        class DuckCandidate:
            usable_calculation_price = Decimal("10.00")

        with pytest.raises(TypeError, match="Candidate"):
            build_calculation_memo([DuckCandidate()])  # type: ignore[list-item]

    def test_mad_floor_constant_equals_ln_1_25_over_3(self):
        assert math.isclose(MAD_FLOOR, math.log(1.25) / 3.0, rel_tol=1e-12)

    def test_scale_source_is_none_for_fewer_than_three_prices(self):
        assert build_calculation_memo([]).scale_source is None
        memo_one = build_calculation_memo(self._candidates_from_prices([Decimal("10.00")]))
        assert memo_one.scale_source is None
        memo_two = build_calculation_memo(
            self._candidates_from_prices([Decimal("10.00"), Decimal("100.00")])
        )
        assert memo_two.scale_source is None

    def test_scale_source_is_mad_when_mad_exceeds_floor(self):
        cands = self._candidates_from_prices(
            [
                Decimal("10.00"),
                Decimal("11.00"),
                Decimal("12.00"),
                Decimal("13.00"),
                Decimal("100.00"),
            ]
        )
        memo = build_calculation_memo(cands)
        assert memo.scale_source == MadScaleSource.MAD

    def test_floor_case_10_10_10_12_15_keeps_12_and_discards_15(self):
        """Hand-checked [10, 10, 10, 12, 15]: MAD=0 -> floor; 12 at 2.45 stays, 15 at 5.45 out."""
        cands = self._candidates_from_prices(
            [
                Decimal("10.00"),
                Decimal("10.00"),
                Decimal("10.00"),
                Decimal("12.00"),
                Decimal("15.00"),
            ]
        )
        memo = build_calculation_memo(cands)

        assert memo.scale_source == MadScaleSource.FLOOR
        assert memo.scale == pytest.approx(MAD_FLOOR)
        assert memo.initial_count == 5
        assert memo.remaining_count == 4
        assert [e.status for e in memo.entries] == [
            CalculationPriceStatus.USED,
            CalculationPriceStatus.USED,
            CalculationPriceStatus.USED,
            CalculationPriceStatus.USED,
            CalculationPriceStatus.DISCARDED,
        ]
        dist_12 = abs(math.log(12.0) - math.log(10.0)) / memo.scale
        assert dist_12 == pytest.approx(2.45, abs=0.01)
        assert memo.entries[4].distance == pytest.approx(5.45, abs=0.01)
        assert memo.mean == Decimal("10.50")
        assert memo.median == Decimal("10.00")
        assert memo.min == Decimal("10.00")

    def test_floor_case_10_10_10_10_30_discards_30(self):
        """Hand-checked [10, 10, 10, 10, 30]: MAD=0 -> floor; 30 at 14.77 discarded."""
        cands = self._candidates_from_prices(
            [
                Decimal("10.00"),
                Decimal("10.00"),
                Decimal("10.00"),
                Decimal("10.00"),
                Decimal("30.00"),
            ]
        )
        memo = build_calculation_memo(cands)

        assert memo.scale_source == MadScaleSource.FLOOR
        assert memo.initial_count == 5
        assert memo.remaining_count == 4
        assert memo.entries[4].status == CalculationPriceStatus.DISCARDED
        assert memo.entries[4].distance == pytest.approx(14.77, abs=0.01)
        assert memo.mean == Decimal("10.00")
        assert memo.median == Decimal("10.00")
        assert memo.min == Decimal("10.00")

    def test_floor_case_10_10_10_10_10_10_50_discards_nothing(self):
        """Hand-checked [10, 10, 10, 10, 10, 10.5]: MAD=0 -> floor; 10.5 at 0.66 stays."""
        cands = self._candidates_from_prices(
            [
                Decimal("10.00"),
                Decimal("10.00"),
                Decimal("10.00"),
                Decimal("10.00"),
                Decimal("10.00"),
                Decimal("10.50"),
            ]
        )
        memo = build_calculation_memo(cands)

        assert memo.scale_source == MadScaleSource.FLOOR
        assert memo.scale == pytest.approx(MAD_FLOOR)
        assert memo.initial_count == 6
        assert memo.remaining_count == 6
        assert all(e.status == CalculationPriceStatus.USED for e in memo.entries)
        dist_10_5 = abs(math.log(10.5) - math.log(10.0)) / memo.scale
        assert dist_10_5 == pytest.approx(0.66, abs=0.01)

    def test_floor_case_near_zero_mad_10_10_10_10_1_10_2_12_discards_nothing(self):
        """Hand-checked [10, 10, 10, 10.1, 10.2, 12]: small nonzero MAD < floor; 12 at 2.38."""
        prices = [
            Decimal("10.00"),
            Decimal("10.00"),
            Decimal("10.00"),
            Decimal("10.10"),
            Decimal("10.20"),
            Decimal("12.00"),
        ]
        memo = build_calculation_memo(self._candidates_from_prices(prices))

        assert memo.scale_source == MadScaleSource.FLOOR
        assert memo.scale == pytest.approx(MAD_FLOOR)
        assert memo.initial_count == 6
        assert memo.remaining_count == 6
        assert all(e.status == CalculationPriceStatus.USED for e in memo.entries)
        med_log = statistics.median(math.log(float(p)) for p in prices)
        dist_12 = abs(math.log(12.0) - med_log) / memo.scale
        assert dist_12 == pytest.approx(2.38, abs=0.01)

    def test_floor_applies_for_n_3_with_mad_zero(self):
        """With n=3 and MAD=0: [10, 10, 10.5] stays USED; [10, 10, 30] flags 30 using floor."""
        memo_clean = build_calculation_memo(
            self._candidates_from_prices([Decimal("10.00"), Decimal("10.00"), Decimal("10.50")])
        )
        assert memo_clean.scale_source == MadScaleSource.FLOOR
        assert all(e.status == CalculationPriceStatus.USED for e in memo_clean.entries)

        memo_flagged = build_calculation_memo(
            self._candidates_from_prices([Decimal("10.00"), Decimal("10.00"), Decimal("30.00")])
        )
        assert memo_flagged.scale_source == MadScaleSource.FLOOR
        assert memo_flagged.entries[2].status == CalculationPriceStatus.FLAGGED
        assert memo_flagged.entries[2].distance == pytest.approx(14.77, abs=0.01)
