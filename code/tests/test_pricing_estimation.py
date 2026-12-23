import math
import random
from collections.abc import Sequence  # noqa: F401
from datetime import date
from decimal import Decimal

import pytest

from pricing import estimation
from pricing.candidates import Candidate
from pricing.estimation import (
    MAD_CRITERION_LABEL,
    MAD_FLOOR,
    MAD_OUTLIER_THRESHOLD,
    CalculationMemo,
    CalculationMemoEntry,
    CalculationPriceStatus,
    EstimationMethod,
    EstimationMethodSource,
    MadScaleSource,
    build_calculation_memo,
    calculate_mean,
    calculate_median,
    calculate_min,
    requires_justification,
    resolve_estimation_method,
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


class TestCalculationPriceExclusions:
    """Tests for price usability filtering through build_calculation_memo (D1)."""

    def test_build_calculation_memo_keeps_awarded_prices_only(self):
        c1 = _CandidateStub(id=1, awarded_unit_price=Decimal("15.50"))
        c2 = _CandidateStub(id=2, awarded_unit_price=Decimal("20.00"))
        memo = build_calculation_memo([c1, c2])
        assert [entry.price for entry in memo.entries] == [Decimal("15.50"), Decimal("20.00")]

    def test_build_calculation_memo_excludes_estimated_prices(self):
        c_awarded = _CandidateStub(id=1, awarded_unit_price=Decimal("15.50"))
        c_estimated = _CandidateStub(
            id=2, awarded_unit_price=None, estimated_unit_price=Decimal("18.00")
        )
        memo = build_calculation_memo([c_awarded, c_estimated])
        assert [entry.price for entry in memo.entries] == [Decimal("15.50")]

    def test_build_calculation_memo_excludes_secret_budget(self):
        c_secret = _CandidateStub(
            awarded_unit_price=None,
            estimated_unit_price=Decimal("0.00"),
            secret_budget=True,
        )
        memo = build_calculation_memo([c_secret])
        assert memo.entries == ()
        assert memo.mean is None

    def test_build_calculation_memo_excludes_zero_or_negative_prices(self):
        c_zero = _CandidateStub(id=1, awarded_unit_price=Decimal("0.00"))
        c_neg = _CandidateStub(id=2, awarded_unit_price=Decimal("-5.00"))
        memo = build_calculation_memo([c_zero, c_neg])
        assert memo.entries == ()
        assert memo.mean is None

    def test_zero_or_estimated_prices_never_reach_estimate_calculations(self):
        candidates = [
            _CandidateStub(id=1, awarded_unit_price=Decimal("10.00")),
            _CandidateStub(id=2, awarded_unit_price=Decimal("20.00")),
            _CandidateStub(id=3, awarded_unit_price=Decimal("30.00")),
            _CandidateStub(id=4, awarded_unit_price=None, estimated_unit_price=Decimal("999.00")),
            _CandidateStub(
                id=5,
                awarded_unit_price=None,
                estimated_unit_price=Decimal("0.00"),
                secret_budget=True,
            ),
            _CandidateStub(id=6, awarded_unit_price=Decimal("0.00")),
        ]
        memo = build_calculation_memo(candidates)
        assert [entry.price for entry in memo.entries] == [
            Decimal("10.00"),
            Decimal("20.00"),
            Decimal("30.00"),
        ]
        assert memo.mean == Decimal("20.00")
        assert memo.median == Decimal("20.00")
        assert memo.min == Decimal("10.00")

    def test_build_calculation_memo_rejects_non_candidate_objects(self):
        """N2: Only Candidate instances may contribute a calculation price."""

        class DuckCandidate:
            price = Decimal("99.00")

        class DuckCandidateWithPriceContract:
            usable_calculation_price = Decimal("88.00")

        with pytest.raises(TypeError, match="Candidate"):
            build_calculation_memo([DuckCandidate()])  # type: ignore[list-item]

        with pytest.raises(TypeError, match="Candidate"):
            build_calculation_memo([DuckCandidateWithPriceContract()])  # type: ignore[list-item]

        with pytest.raises(TypeError, match="Candidate"):
            build_calculation_memo([Decimal("50.00")])  # type: ignore[list-item]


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

    @pytest.mark.parametrize(
        "prices",
        [
            [
                Decimal("10.00"),
                Decimal("10.00"),
                Decimal("10.00"),
                Decimal("10.00"),
                Decimal("8.00"),
            ],
            [
                Decimal("100.00"),
                Decimal("100.00"),
                Decimal("100.00"),
                Decimal("100.00"),
                Decimal("80.00"),
            ],
            [Decimal("8.00"), Decimal("8.00"), Decimal("8.00"), Decimal("8.00"), Decimal("10.00")],
            [
                Decimal("80.00"),
                Decimal("80.00"),
                Decimal("80.00"),
                Decimal("80.00"),
                Decimal("100.00"),
            ],
        ],
    )
    def test_exact_80_and_125_percent_boundaries_with_n_5_stay_used(self, prices):
        """Float boundary: 80%-125% of median hits ~3.0000000000000115 and must stay USED."""
        assert estimation.MAD_DISTANCE_TOLERANCE == 1e-9
        memo = build_calculation_memo(self._candidates_from_prices(prices))

        assert memo.initial_count == 5
        assert memo.remaining_count == 5
        assert memo.discarded_entries == ()
        assert all(e.status == CalculationPriceStatus.USED for e in memo.entries)
        assert memo.entries[4].distance == pytest.approx(3.0, abs=1e-9)

    @pytest.mark.parametrize(
        "prices",
        [
            [Decimal("10.00"), Decimal("10.00"), Decimal("10.00"), Decimal("8.00")],
            [Decimal("80.00"), Decimal("80.00"), Decimal("80.00"), Decimal("100.00")],
        ],
    )
    def test_exact_80_and_125_percent_boundaries_with_n_4_are_not_flagged(self, prices):
        """Float boundary: with n=4, 80%-125% of median must not be flagged."""
        memo = build_calculation_memo(self._candidates_from_prices(prices))

        assert memo.initial_count == 4
        assert memo.remaining_count == 4
        assert memo.flagged_entries == ()
        assert all(e.status == CalculationPriceStatus.USED for e in memo.entries)
        assert memo.entries[3].distance == pytest.approx(3.0, abs=1e-9)

    def test_prices_strictly_outside_boundary_are_discarded_for_n_5_and_flagged_for_n_4(self):
        memo_low = build_calculation_memo(
            self._candidates_from_prices(
                [
                    Decimal("10.00"),
                    Decimal("10.00"),
                    Decimal("10.00"),
                    Decimal("10.00"),
                    Decimal("7.99"),
                ]
            )
        )
        assert memo_low.remaining_count == 4
        assert memo_low.entries[4].status == CalculationPriceStatus.DISCARDED

        memo_high = build_calculation_memo(
            self._candidates_from_prices(
                [
                    Decimal("80.00"),
                    Decimal("80.00"),
                    Decimal("80.00"),
                    Decimal("80.00"),
                    Decimal("100.01"),
                ]
            )
        )
        assert memo_high.remaining_count == 4
        assert memo_high.entries[4].status == CalculationPriceStatus.DISCARDED

        memo_n4 = build_calculation_memo(
            self._candidates_from_prices(
                [Decimal("10.00"), Decimal("10.00"), Decimal("10.00"), Decimal("7.99")]
            )
        )
        assert memo_n4.remaining_count == 4
        assert memo_n4.entries[3].status == CalculationPriceStatus.FLAGGED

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
        assert first.criterion == MAD_CRITERION_LABEL
        assert first.threshold == 3
        assert first.distance is not None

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
        assert memo.entries[3].distance == pytest.approx(2.45, abs=0.01)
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
        assert memo.entries[5].distance == pytest.approx(0.66, abs=0.01)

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
        assert memo.entries[5].distance == pytest.approx(2.38, abs=0.01)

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

    def test_memo_records_distance_for_every_evaluated_entry_including_used(self):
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
        assert all(entry.distance is not None for entry in memo.entries)
        assert [entry.distance for entry in memo.entries[:3]] == [0.0, 0.0, 0.0]
        assert memo.entries[3].status == CalculationPriceStatus.USED
        assert memo.entries[3].distance == pytest.approx(2.45, abs=0.01)
        assert memo.entries[4].status == CalculationPriceStatus.DISCARDED
        assert memo.entries[4].distance == pytest.approx(5.45, abs=0.01)

    def test_criterion_range_is_none_below_three_and_computed_from_median_and_scale_from_three(
        self,
    ):
        assert build_calculation_memo([]).criterion_range is None
        assert (
            build_calculation_memo(
                self._candidates_from_prices([Decimal("10.00"), Decimal("100.00")])
            ).criterion_range
            is None
        )

        # Floor case: median = 10, 3 * scale = ln(1.25) -> [8.00, 12.50]
        memo_floor = build_calculation_memo(
            self._candidates_from_prices(
                [
                    Decimal("10.00"),
                    Decimal("10.00"),
                    Decimal("10.00"),
                    Decimal("12.00"),
                    Decimal("15.00"),
                ]
            )
        )
        assert isinstance(memo_floor.criterion_range, estimation.CriterionRange)
        assert memo_floor.criterion_range.lower == pytest.approx(8.00, rel=1e-9)
        assert memo_floor.criterion_range.upper == pytest.approx(12.50, rel=1e-9)

        # MAD case: [10, 11, 12, 13, 100] -> median=12, scale=MAD > floor
        memo_mad = build_calculation_memo(
            self._candidates_from_prices(
                [
                    Decimal("10.00"),
                    Decimal("11.00"),
                    Decimal("12.00"),
                    Decimal("13.00"),
                    Decimal("100.00"),
                ]
            )
        )
        assert memo_mad.scale_source == MadScaleSource.MAD
        assert memo_mad.criterion_range is not None
        assert memo_mad.criterion_range.lower == pytest.approx(12.0 * math.exp(-3 * memo_mad.scale))
        assert memo_mad.criterion_range.upper == pytest.approx(12.0 * math.exp(3 * memo_mad.scale))

    def test_criterion_range_exposes_inward_centavo_display_bounds_for_real_case(self):
        cands_out = self._candidates_from_prices(
            [
                Decimal("16.17"),
                Decimal("23.26"),
                Decimal("26.17"),
                Decimal("48.82"),
                Decimal("222.75"),
            ]
        )
        memo_out = build_calculation_memo(cands_out)
        assert memo_out.criterion_range is not None
        assert memo_out.criterion_range.display_lower == Decimal("3.08")
        assert memo_out.criterion_range.display_upper == Decimal("222.74")
        assert memo_out.entries[4].status == CalculationPriceStatus.DISCARDED
        assert memo_out.remaining_count == 4

        cands_in = self._candidates_from_prices(
            [
                Decimal("16.17"),
                Decimal("23.26"),
                Decimal("26.17"),
                Decimal("48.82"),
                Decimal("222.74"),
            ]
        )
        memo_in = build_calculation_memo(cands_in)
        assert memo_in.criterion_range is not None
        assert memo_in.criterion_range.display_lower == Decimal("3.08")
        assert memo_in.criterion_range.display_upper == Decimal("222.74")
        assert memo_in.entries[4].status == CalculationPriceStatus.USED
        assert memo_in.remaining_count == 5

    def test_criterion_range_inward_lower_display_bound_matches_inclusion_rule(self):
        cands_in = self._candidates_from_prices(
            [
                Decimal("5.34"),
                Decimal("10.00"),
                Decimal("12.00"),
                Decimal("14.00"),
                Decimal("16.00"),
            ]
        )
        memo_in = build_calculation_memo(cands_in)
        assert memo_in.criterion_range is not None
        assert memo_in.criterion_range.display_lower == Decimal("5.34")
        assert memo_in.criterion_range.display_upper == Decimal("26.99")
        assert memo_in.entries[0].status == CalculationPriceStatus.USED
        assert memo_in.remaining_count == 5

        cands_out = self._candidates_from_prices(
            [
                Decimal("5.33"),
                Decimal("10.00"),
                Decimal("12.00"),
                Decimal("14.00"),
                Decimal("16.00"),
            ]
        )
        memo_out = build_calculation_memo(cands_out)
        assert memo_out.criterion_range is not None
        assert memo_out.criterion_range.display_lower == Decimal("5.34")
        assert memo_out.criterion_range.display_upper == Decimal("26.99")
        assert memo_out.entries[0].status == CalculationPriceStatus.DISCARDED
        assert memo_out.remaining_count == 4

    def test_criterion_range_display_bounds_preserve_exact_floor_regime_bounds(self):
        memo_12_15 = build_calculation_memo(
            self._candidates_from_prices(
                [
                    Decimal("10.00"),
                    Decimal("10.00"),
                    Decimal("10.00"),
                    Decimal("12.00"),
                    Decimal("15.00"),
                ]
            )
        )
        assert memo_12_15.scale_source == MadScaleSource.FLOOR
        assert memo_12_15.criterion_range is not None
        assert memo_12_15.criterion_range.display_lower == Decimal("8.00")
        assert memo_12_15.criterion_range.display_upper == Decimal("12.50")

        memo_floor_low = build_calculation_memo(
            self._candidates_from_prices(
                [
                    Decimal("10.00"),
                    Decimal("10.00"),
                    Decimal("10.00"),
                    Decimal("10.00"),
                    Decimal("8.00"),
                ]
            )
        )
        assert memo_floor_low.scale_source == MadScaleSource.FLOOR
        assert memo_floor_low.criterion_range is not None
        assert memo_floor_low.criterion_range.display_lower == Decimal("8.00")
        assert memo_floor_low.criterion_range.display_upper == Decimal("12.50")
        assert all(e.status == CalculationPriceStatus.USED for e in memo_floor_low.entries)

        memo_floor_high = build_calculation_memo(
            self._candidates_from_prices(
                [
                    Decimal("8.00"),
                    Decimal("8.00"),
                    Decimal("8.00"),
                    Decimal("8.00"),
                    Decimal("10.00"),
                ]
            )
        )
        assert memo_floor_high.scale_source == MadScaleSource.FLOOR
        assert memo_floor_high.criterion_range is not None
        assert memo_floor_high.criterion_range.display_lower == Decimal("6.40")
        assert memo_floor_high.criterion_range.display_upper == Decimal("10.00")
        assert all(e.status == CalculationPriceStatus.USED for e in memo_floor_high.entries)

    def test_criterion_range_requires_display_bounds_with_no_post_init_fallback(self):
        assert not hasattr(estimation.CriterionRange, "__post_init__")
        with pytest.raises(TypeError):
            estimation.CriterionRange(lower=8.00, upper=12.50)  # type: ignore[call-arg]

    @pytest.mark.parametrize(
        "median_price",
        [Decimal("0.001"), Decimal("0.002"), Decimal("0.003"), Decimal("0.004")],
    )
    def test_criterion_range_with_sub_centavo_median_is_on_the_item_grid_and_keeps_the_price(
        self, median_price
    ):
        memo = build_calculation_memo(self._candidates_from_prices([median_price] * 3))
        assert memo.criterion_range is not None
        assert memo.criterion_range.display_places == 3
        assert memo.criterion_range.display_lower <= memo.criterion_range.display_upper
        assert (
            memo.criterion_range.display_lower <= median_price <= memo.criterion_range.display_upper
        )
        assert all(entry.status == CalculationPriceStatus.USED for entry in memo.entries)

    @pytest.mark.parametrize(
        ("prices", "expected_lower", "expected_upper", "places"),
        [
            # Reviewer case: a centavo grid inverted the band (lower 0.02, upper 0.01).
            (["0.015", "0.015", "0.0151"], "0.0120", "0.0187", 4),
            # Reviewer case: a centavo grid dropped the used price 0.043.
            (["0.035", "0.035", "0.043"], "0.028", "0.043", 3),
        ],
    )
    def test_display_band_rounds_inward_to_the_decimal_places_of_the_item(
        self, prices, expected_lower, expected_upper, places
    ):
        memo = build_calculation_memo(self._candidates_from_prices([Decimal(p) for p in prices]))
        criterion = memo.criterion_range
        assert criterion is not None
        assert criterion.display_places == places
        assert criterion.display_lower == Decimal(expected_lower)
        assert criterion.display_upper == Decimal(expected_upper)
        assert all(entry.status == CalculationPriceStatus.USED for entry in memo.entries)

    def test_display_band_has_at_least_centavos_and_every_item_price_on_its_grid(self):
        memo = build_calculation_memo(
            self._candidates_from_prices([Decimal("10.00"), Decimal("10.50"), Decimal("11.00")])
        )
        assert memo.criterion_range is not None
        assert memo.criterion_range.display_places == 2

    def test_display_band_keeps_used_prices_inside_and_discarded_or_flagged_outside(self):
        rng = random.Random(20261222)
        checked = 0
        for _ in range(3000):
            places = rng.choice([2, 3, 4])
            unit = Decimal(1).scaleb(-places)
            centre = Decimal(rng.randint(10, 5000)) * unit
            spread = rng.choice([0.001, 0.02, 0.1, 0.5])
            prices = []
            for _ in range(rng.randint(3, 12)):
                if rng.random() < 0.15:
                    raw = float(centre) * rng.uniform(0.2, 5.0)
                else:
                    raw = float(centre) * (1 + rng.uniform(-spread, spread))
                price = Decimal(str(round(raw, places + 2))).quantize(unit)
                prices.append(price if price > 0 else unit)
            memo = build_calculation_memo(self._candidates_from_prices(prices))
            criterion = memo.criterion_range
            if criterion is None:
                continue
            checked += 1
            assert criterion.display_lower <= criterion.display_upper, prices
            for entry in memo.entries:
                if entry.status == CalculationPriceStatus.USED:
                    assert criterion.display_lower <= entry.price <= criterion.display_upper, (
                        prices,
                        entry.price,
                    )
                elif entry.status in (
                    CalculationPriceStatus.DISCARDED,
                    CalculationPriceStatus.FLAGGED,
                ):
                    assert (
                        entry.price < criterion.display_lower
                        or entry.price > criterion.display_upper
                    ), (prices, entry.price)
        assert checked > 2000


class TestEstimationMethodAndManualDisregard:
    """Tests for C37b estimation method resolution, estimated_value, and manual disregard."""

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

    def test_resolve_estimation_method_precedence_and_unset_default(self):
        assert resolve_estimation_method(None, None) == (None, None)
        assert resolve_estimation_method("", "") == (None, None)
        assert resolve_estimation_method(EstimationMethod.MEAN, "") == (
            EstimationMethod.MEAN,
            EstimationMethodSource.SURVEY,
        )
        assert resolve_estimation_method(EstimationMethod.MEAN, EstimationMethod.MIN) == (
            EstimationMethod.MIN,
            EstimationMethodSource.ITEM,
        )
        assert resolve_estimation_method(None, EstimationMethod.MEDIAN) == (
            EstimationMethod.MEDIAN,
            EstimationMethodSource.ITEM,
        )

    @pytest.mark.parametrize(
        ("method", "expected"),
        [
            (None, None),
            (EstimationMethod.MEAN, Decimal("32.00") / Decimal("3")),
            (EstimationMethod.MEDIAN, Decimal("11.00")),
            (EstimationMethod.MIN, Decimal("10.00")),
        ],
    )
    def test_build_calculation_memo_records_method_source_and_exact_decimal_estimated_value(
        self, method, expected
    ):
        cands = self._candidates_from_prices([Decimal("10.00"), Decimal("11.00"), Decimal("11.00")])
        source = EstimationMethodSource.SURVEY if method is not None else None
        memo = build_calculation_memo(
            cands,
            estimation_method=method,
            method_source=source,
        )

        assert memo.estimation_method == method
        assert memo.method_source == source
        assert memo.estimated_value == expected
        if expected is not None:
            assert isinstance(memo.estimated_value, Decimal)

    def test_manual_disregard_excludes_flagged_price_without_recalculating_mad(self):
        # n=4: [4.50, 4.80, 5.20, 49.00] -> 49.00 (id=4) flagged; manual disregard excludes it
        cands = self._candidates_from_prices(
            [Decimal("4.50"), Decimal("4.80"), Decimal("5.20"), Decimal("49.00")]
        )
        baseline_memo = build_calculation_memo(cands)
        memo = build_calculation_memo(
            cands,
            estimation_method=EstimationMethod.MEAN,
            method_source=EstimationMethodSource.ITEM,
            manual_disregards={4: "  Fornecedor em outra região com frete incluso.  "},
        )

        assert memo.initial_count == 4
        assert memo.remaining_count == 3
        assert memo.scale_source == baseline_memo.scale_source
        assert memo.scale == baseline_memo.scale
        assert memo.criterion_range == baseline_memo.criterion_range
        assert [e.distance for e in memo.entries] == [e.distance for e in baseline_memo.entries]

        disregarded = memo.entries[3]
        assert disregarded.status == CalculationPriceStatus.MANUALLY_DISREGARDED
        assert (
            disregarded.disregard_justification == "Fornecedor em outra região com frete incluso."
        )
        assert memo.manually_disregarded_entries == (disregarded,)
        assert memo.manually_disregarded_candidate_ids == {4}
        assert memo.flagged_entries == ()
        assert memo.counted_candidate_ids == {1, 2, 3}
        assert memo.mean == Decimal("14.50") / Decimal("3")
        assert memo.median == Decimal("4.80")
        assert memo.min == Decimal("4.50")
        assert memo.estimated_value == memo.mean
        assert memo.method_source == EstimationMethodSource.ITEM

    def test_manual_disregard_reduces_three_prices_to_two_requiring_sample_justification(self):
        cands = self._candidates_from_prices(
            [Decimal("10.00"), Decimal("11.00"), Decimal("100.00")]
        )
        memo = build_calculation_memo(
            cands,
            estimation_method=EstimationMethod.MEDIAN,
            method_source=EstimationMethodSource.SURVEY,
            manual_disregards={3: "Preço atípico de urgência."},
        )

        assert memo.remaining_count == 2
        assert requires_justification([e.price for e in memo.remaining_entries]) is True
        assert memo.estimated_value == Decimal("10.50")

    def test_manual_disregard_persists_when_candidate_set_changes_and_price_is_no_longer_flagged(
        self,
    ):
        # Candidate 3 is now close to median when the set changes (or n=2 with no MAD)
        cands_shifted = self._candidates_from_prices(
            [Decimal("10.00"), Decimal("95.00"), Decimal("100.00"), Decimal("105.00")]
        )
        memo_shifted = build_calculation_memo(
            cands_shifted,
            estimation_method=EstimationMethod.MIN,
            method_source=EstimationMethodSource.SURVEY,
            manual_disregards={3: "Desconsiderado anteriormente na triagem."},
        )

        assert memo_shifted.entries[2].status == CalculationPriceStatus.MANUALLY_DISREGARDED
        assert (
            memo_shifted.entries[2].disregard_justification
            == "Desconsiderado anteriormente na triagem."
        )
        assert memo_shifted.counted_candidate_ids == {1, 2, 4}
        assert memo_shifted.estimated_value == Decimal("10.00")

        # Even below n=3 (where MAD does not run), persisted manual disregard still applies
        cands_two = self._candidates_from_prices(
            [Decimal("10.00"), Decimal("11.00"), Decimal("100.00")]
        )[1:]
        memo_two = build_calculation_memo(
            cands_two,
            estimation_method=EstimationMethod.MEAN,
            method_source=EstimationMethodSource.SURVEY,
            manual_disregards={3: "Mantido mesmo com apenas dois preços restantes."},
        )
        assert memo_two.entries[1].status == CalculationPriceStatus.MANUALLY_DISREGARDED
        assert memo_two.remaining_count == 1
        assert memo_two.estimated_value == Decimal("11.00")

    def test_all_prices_manually_disregarded_yields_none_statistics_and_estimated_value(self):
        cands = self._candidates_from_prices([Decimal("10.00")])
        memo = build_calculation_memo(
            cands,
            estimation_method=EstimationMethod.MEAN,
            method_source=EstimationMethodSource.SURVEY,
            manual_disregards={1: "Único preço não representa o mercado."},
        )

        assert memo.initial_count == 1
        assert memo.remaining_count == 0
        assert memo.mean is None
        assert memo.median is None
        assert memo.min is None
        assert memo.estimated_value is None
        assert memo.estimation_method == EstimationMethod.MEAN
        assert memo.method_source == EstimationMethodSource.SURVEY
