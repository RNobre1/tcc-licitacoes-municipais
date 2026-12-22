import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from enum import StrEnum

from .candidates import Candidate

MAD_SCALE_CONSTANT = 1.4826
MAD_OUTLIER_THRESHOLD = 3
MAD_DISTANCE_TOLERANCE = 1e-9
MAD_FLOOR = math.log(1.25) / MAD_OUTLIER_THRESHOLD
MAD_MIN_AUTO_DISCARD_COUNT = 5
MAD_MIN_SCREENING_COUNT = 3
MAD_CRITERION_LABEL = "MAD sobre o logaritmo do preço"
_CENTAVO = Decimal("0.01")


def _quantize_displayed_lower(bound: float) -> Decimal:
    return Decimal(str(bound)).quantize(_CENTAVO, rounding=ROUND_CEILING)


def _quantize_displayed_upper(bound: float) -> Decimal:
    return Decimal(str(bound)).quantize(_CENTAVO, rounding=ROUND_FLOOR)


class EstimationMethod(StrEnum):
    MEAN = "mean"
    MEDIAN = "median"
    MIN = "min"


class EstimationMethodSource(StrEnum):
    SURVEY = "survey"
    ITEM = "item"


class CalculationPriceStatus(StrEnum):
    USED = "used"
    DISCARDED = "discarded"
    FLAGGED = "flagged"


class MadScaleSource(StrEnum):
    MAD = "mad"
    FLOOR = "floor"


@dataclass(frozen=True)
class CriterionRange:
    lower: float
    upper: float
    display_lower: Decimal
    display_upper: Decimal


@dataclass(frozen=True)
class CalculationMemoEntry:
    candidate_id: int
    agency: str
    date: date
    provenance: str
    price: Decimal
    status: CalculationPriceStatus
    criterion: str | None = None
    threshold: int | None = None
    distance: float | None = None


@dataclass(frozen=True)
class CalculationMemo:
    entries: tuple[CalculationMemoEntry, ...]
    initial_count: int
    remaining_count: int
    mean: Decimal | None
    median: Decimal | None
    min: Decimal | None
    scale_source: MadScaleSource | None = None
    scale: float | None = None
    criterion_range: CriterionRange | None = None

    @property
    def remaining_entries(self) -> tuple[CalculationMemoEntry, ...]:
        return tuple(
            entry for entry in self.entries if entry.status != CalculationPriceStatus.DISCARDED
        )

    @property
    def discarded_entries(self) -> tuple[CalculationMemoEntry, ...]:
        return tuple(
            entry for entry in self.entries if entry.status == CalculationPriceStatus.DISCARDED
        )

    @property
    def flagged_entries(self) -> tuple[CalculationMemoEntry, ...]:
        return tuple(
            entry for entry in self.entries if entry.status == CalculationPriceStatus.FLAGGED
        )

    @property
    def counted_candidate_ids(self) -> set[int]:
        return {entry.candidate_id for entry in self.remaining_entries}

    @property
    def discarded_candidate_ids(self) -> set[int]:
        return {entry.candidate_id for entry in self.discarded_entries}

    @property
    def flagged_candidate_ids(self) -> set[int]:
        return {entry.candidate_id for entry in self.flagged_entries}


def calculate_mean(prices: Sequence[Decimal]) -> Decimal:
    """Compute the arithmetic mean of a sequence of prices (IN 65/2021, Art. 6 caput)."""
    if not prices:
        raise ValueError("At least one price is required")
    return statistics.mean(prices)


def calculate_median(prices: Sequence[Decimal]) -> Decimal:
    """Compute the median of a sequence of prices (IN 65/2021, Art. 6 caput)."""
    if not prices:
        raise ValueError("At least one price is required")
    return statistics.median(prices)


def calculate_min(prices: Sequence[Decimal]) -> Decimal:
    """Compute the lowest price in a sequence (IN 65/2021, Art. 6 caput)."""
    if not prices:
        raise ValueError("At least one price is required")
    return min(prices)


def requires_justification(prices: Sequence[Decimal]) -> bool:
    """Check whether estimation requires justification (IN 65/2021, Art. 6 § 5, RN06)."""
    return len(prices) < 3


def build_calculation_memo(candidates: Sequence[Candidate]) -> CalculationMemo:
    """Screen usable awarded prices with single-pass log-MAD and build the calculation memo."""
    usable: list[tuple[Candidate, Decimal]] = []
    for candidate in candidates:
        if not isinstance(candidate, Candidate):
            raise TypeError(f"Expected Candidate, got {type(candidate).__name__}")
        price = candidate.usable_calculation_price
        if price is not None and price > Decimal("0.00"):
            usable.append((candidate, price))

    initial_count = len(usable)
    if initial_count == 0:
        return CalculationMemo(
            entries=(),
            initial_count=0,
            remaining_count=0,
            mean=None,
            median=None,
            min=None,
            scale_source=None,
            scale=None,
            criterion_range=None,
        )

    entries: list[CalculationMemoEntry] = []
    scale_source: MadScaleSource | None = None
    scale: float | None = None
    criterion_range: CriterionRange | None = None
    if initial_count < MAD_MIN_SCREENING_COUNT:
        for candidate, price in usable:
            entries.append(
                CalculationMemoEntry(
                    candidate_id=candidate.id,
                    agency=candidate.agency,
                    date=candidate.date,
                    provenance=candidate.provenance,
                    price=price,
                    status=CalculationPriceStatus.USED,
                )
            )
    else:
        log_prices = [math.log(float(price)) for _, price in usable]
        median_log = statistics.median(log_prices)
        mad = MAD_SCALE_CONSTANT * statistics.median(abs(x - median_log) for x in log_prices)
        if mad < MAD_FLOOR:
            scale = MAD_FLOOR
            scale_source = MadScaleSource.FLOOR
        else:
            scale = mad
            scale_source = MadScaleSource.MAD

        median_price = math.exp(median_log)
        tolerance_threshold = MAD_OUTLIER_THRESHOLD + MAD_DISTANCE_TOLERANCE
        display_lower = _quantize_displayed_lower(
            math.exp(median_log - tolerance_threshold * scale)
        )
        display_upper = _quantize_displayed_upper(
            math.exp(median_log + tolerance_threshold * scale)
        )
        # Practically unreachable: ROUND_CEILING/ROUND_FLOOR keep quantized bounds inside the
        # tolerance interval except at sub-ULP float boundaries; kept as a defensive guard.
        if (
            display_lower < display_upper
            and abs(math.log(float(display_lower)) - median_log) / scale > tolerance_threshold
        ):
            display_lower += _CENTAVO
        if (
            display_upper > display_lower
            and abs(math.log(float(display_upper)) - median_log) / scale > tolerance_threshold
        ):
            display_upper -= _CENTAVO

        criterion_range = CriterionRange(
            lower=median_price * math.exp(-MAD_OUTLIER_THRESHOLD * scale),
            upper=median_price * math.exp(MAD_OUTLIER_THRESHOLD * scale),
            display_lower=display_lower,
            display_upper=display_upper,
        )

        for (candidate, price), log_price in zip(usable, log_prices, strict=True):
            distance = abs(log_price - median_log) / scale
            if distance > tolerance_threshold:
                status = (
                    CalculationPriceStatus.DISCARDED
                    if initial_count >= MAD_MIN_AUTO_DISCARD_COUNT
                    else CalculationPriceStatus.FLAGGED
                )
            else:
                status = CalculationPriceStatus.USED
            entries.append(
                CalculationMemoEntry(
                    candidate_id=candidate.id,
                    agency=candidate.agency,
                    date=candidate.date,
                    provenance=candidate.provenance,
                    price=price,
                    status=status,
                    criterion=MAD_CRITERION_LABEL,
                    threshold=MAD_OUTLIER_THRESHOLD,
                    distance=distance,
                )
            )

    remaining_prices = [
        entry.price for entry in entries if entry.status != CalculationPriceStatus.DISCARDED
    ]
    return CalculationMemo(
        entries=tuple(entries),
        initial_count=initial_count,
        remaining_count=len(remaining_prices),
        mean=calculate_mean(remaining_prices),
        median=calculate_median(remaining_prices),
        min=calculate_min(remaining_prices),
        scale_source=scale_source,
        scale=scale,
        criterion_range=criterion_range,
    )
