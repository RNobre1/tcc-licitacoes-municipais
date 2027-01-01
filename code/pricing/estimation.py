import math
import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from dataclasses import replace as _replace
from datetime import date
from decimal import (
    ROUND_CEILING,  # rounding-exempt: inward lower band bound
    ROUND_FLOOR,  # rounding-exempt: inward upper band bound
    Decimal,
    localcontext,
)
from enum import StrEnum
from fractions import Fraction
from typing import Any

from ingestion.units import pricing_units_match

from .candidates import Candidate

MAD_SCALE_CONSTANT = 1.4826
MAD_OUTLIER_THRESHOLD = 3
MAD_DISTANCE_TOLERANCE = 1e-9
MAD_FLOOR = math.log(1.25) / MAD_OUTLIER_THRESHOLD
MAD_MIN_AUTO_DISCARD_COUNT = 5
MAD_MIN_SCREENING_COUNT = 3
MAD_CRITERION_LABEL = "MAD sobre o logaritmo do preço"

# The sanitized mean of the commercial price database, rebuilt from its published reports in
# docs/pesquisas/media-saneada-no-banco-de-precos.md: above this coefficient of variation, the
# price farthest from the mean leaves when it is beyond this many sample standard deviations.
SANITIZED_MEAN_MAX_VARIATION = Decimal("0.25")
SANITIZED_MEAN_DEVIATIONS = 1
SANITIZED_MEAN_LABEL = "Média saneada"
_LIMIT_NOISE = Decimal("1e-15")


def decimal_places(value: Decimal) -> int:
    """Decimal places a value needs; trailing zeros do not count."""
    exponent = value.normalize().as_tuple().exponent
    return max(0, -exponent) if isinstance(exponent, int) else 0


def item_display_places(prices: Iterable[Decimal]) -> int:
    """Decimal places of an item's figures: at least centavos, and enough for each of its prices.

    Every price of the item then lies on the grid of these places, so the displayed band can round
    inward to it without dropping a price that was used or inverting its ends.
    """
    return max([2, *(decimal_places(price) for price in prices)])


def _grid(places: int) -> Decimal:
    return Decimal(1).scaleb(-places)


def _quantize_displayed_lower(bound: float | Decimal, places: int) -> Decimal:
    return Decimal(str(bound)).quantize(  # rounding-exempt: inward lower bound
        _grid(places),
        rounding=ROUND_CEILING,  # rounding-exempt: inward lower band bound
    )


def _quantize_displayed_upper(bound: float | Decimal, places: int) -> Decimal:
    return Decimal(str(bound)).quantize(  # rounding-exempt: inward upper bound
        _grid(places),
        rounding=ROUND_FLOOR,  # rounding-exempt: inward upper band bound
    )


class EstimationMethod(StrEnum):
    MEAN = "mean"
    MEDIAN = "median"
    MIN = "min"
    SANITIZED_MEAN = "sanitized_mean"


class EstimationMethodSource(StrEnum):
    SURVEY = "survey"
    ITEM = "item"


class PendingRequirement(StrEnum):
    METHOD_NOT_CHOSEN = "method_not_chosen"
    METHODOLOGY_JUSTIFICATION_MISSING = "methodology_justification_missing"
    METHOD_JUSTIFICATION_MISSING = "method_justification_missing"
    SAMPLE_JUSTIFICATION_MISSING = "sample_justification_missing"
    NO_PRICES_IN_CALCULATION = "no_prices_in_calculation"
    ESTIMATE_BELOW_CENTAVO = "estimate_below_centavo"


PENDING_REQUIREMENT_LABELS: dict[PendingRequirement, str] = {
    PendingRequirement.METHOD_NOT_CHOSEN: "Método não escolhido",
    PendingRequirement.METHODOLOGY_JUSTIFICATION_MISSING: ("Justificativa da metodologia ausente"),
    PendingRequirement.METHOD_JUSTIFICATION_MISSING: ("Justificativa da troca de método ausente"),
    PendingRequirement.SAMPLE_JUSTIFICATION_MISSING: "Justificativa do conjunto ausente",
    PendingRequirement.NO_PRICES_IN_CALCULATION: "Nenhum preço no cálculo",
    PendingRequirement.ESTIMATE_BELOW_CENTAVO: (
        "Valor estimado abaixo de um centavo: revise a unidade de fornecimento."
    ),
}


class CalculationPriceStatus(StrEnum):
    USED = "used"
    DISCARDED = "discarded"
    FLAGGED = "flagged"
    MANUALLY_DISREGARDED = "manually_disregarded"


class MadScaleSource(StrEnum):
    MAD = "mad"
    FLOOR = "floor"


@dataclass(frozen=True)
class CriterionRange:
    lower: float
    upper: float
    display_lower: Decimal
    display_upper: Decimal
    display_places: int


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
    disregard_justification: str | None = None
    # The unit of the item the operator confirmed this price in another unit as, and why.
    equivalent_unit: str | None = None
    unit_justification: str | None = None


@dataclass(frozen=True)
class SanitizationStep:
    """One pass of the sanitized mean over the prices that were still in the calculation."""

    count: int
    mean: Decimal
    deviation: Decimal
    variation: Decimal
    removed_candidate_id: int | None = None

    @property
    def lower(self) -> Decimal:
        return self.mean - SANITIZED_MEAN_DEVIATIONS * self.deviation

    @property
    def upper(self) -> Decimal:
        return self.mean + SANITIZED_MEAN_DEVIATIONS * self.deviation

    def display_limits(self, places: int) -> tuple[Decimal, Decimal]:
        """Limits rounded inward to the grid of the prices, so none that left seems to be inside.

        A price is never negative, and neither is the low limit shown. The last digits of the
        square root are noise, and must not push a limit that is on the grid to the next step.
        """
        with localcontext(prec=60):  # room for the largest price a record may have
            lower, upper = (
                bound.quantize(_LIMIT_NOISE)  # rounding-exempt: noise of the square root
                for bound in (max(self.lower, Decimal(0)), self.upper)
            )
            return (
                _quantize_displayed_lower(lower, places),
                _quantize_displayed_upper(upper, places),
            )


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
    estimation_method: EstimationMethod | None = None
    method_source: EstimationMethodSource | None = None
    estimated_value: Decimal | None = None
    # Steps of the sanitized mean; empty for the other methods and below two prices.
    sanitization: tuple[SanitizationStep, ...] = ()

    @property
    def remaining_entries(self) -> tuple[CalculationMemoEntry, ...]:
        return tuple(
            entry
            for entry in self.entries
            if entry.status
            not in (
                CalculationPriceStatus.DISCARDED,
                CalculationPriceStatus.MANUALLY_DISREGARDED,
            )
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
    def manually_disregarded_entries(self) -> tuple[CalculationMemoEntry, ...]:
        return tuple(
            entry
            for entry in self.entries
            if entry.status == CalculationPriceStatus.MANUALLY_DISREGARDED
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

    @property
    def manually_disregarded_candidate_ids(self) -> set[int]:
        return {entry.candidate_id for entry in self.manually_disregarded_entries}


def resolve_estimation_method(
    survey_method: EstimationMethod | str | None,
    item_method: EstimationMethod | str | None,
) -> tuple[EstimationMethod | None, EstimationMethodSource | None]:
    """Resolve effective estimation method with item override taking precedence over survey."""
    if item_method:
        return EstimationMethod(item_method), EstimationMethodSource.ITEM
    if survey_method:
        return EstimationMethod(survey_method), EstimationMethodSource.SURVEY
    return None, None


def unit_confirmation_applies(candidate: Any, item_unit: str, equivalent_to_unit: str) -> bool:
    """Whether a unit confirmation is the reason why a price counts.

    It applies when it was given for the unit the item has now (`equivalent_to_unit`) and the
    price's own unit differs from that unit. Otherwise the price counts, or not, by its own unit:
    the confirmation is no longer part of the calculation, nor of the quotation map.
    """
    if not equivalent_to_unit or not pricing_units_match(equivalent_to_unit, item_unit):
        return False
    return not pricing_units_match(candidate.unit, item_unit)


def eligible_calculation_price(
    candidate: Any | None, item_unit: str, *, equivalent_to_unit: str = ""
) -> Decimal | None:
    """Return candidate's usable awarded price when its unit matches item_unit, else None.

    A unit that differs is accepted only when the operator confirmed it as the same package and
    the confirmation applies (see `unit_confirmation_applies`).
    """
    if candidate is None:
        return None
    same_unit = pricing_units_match(candidate.unit, item_unit)
    if not (same_unit or unit_confirmation_applies(candidate, item_unit, equivalent_to_unit)):
        return None
    price = candidate.usable_calculation_price
    if price is not None and price > Decimal("0.00"):
        return price
    return None


def candidate_calculation_price(
    candidate: Any | None,
    item_unit: str,
    *,
    decision: str | None,
    manually_disregarded: bool,
    equivalent_to_unit: str = "",
) -> Decimal | None:
    """Return the price a candidate brings to an item's calculation, or None."""
    if decision != "accept" or manually_disregarded:
        return None
    return eligible_calculation_price(candidate, item_unit, equivalent_to_unit=equivalent_to_unit)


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


def _to_decimal(value: Fraction) -> Decimal:
    return Decimal(value.numerator) / Decimal(value.denominator)


def sanitize_prices(prices: Iterable[tuple[int, Decimal]]) -> tuple[SanitizationStep, ...]:
    """Steps of the sanitized mean over (candidate id, price) pairs; the last removes nothing.

    One price leaves at a time, because the mean and the deviation change without it. Of two
    prices equally far from the mean, the highest leaves. Every comparison is exact.
    """
    left = [(candidate_id, Fraction(price)) for candidate_id, price in prices]
    steps: list[SanitizationStep] = []
    while len(left) >= 2:
        mean = sum(price for _, price in left) / Fraction(len(left))
        variance = sum((price - mean) ** 2 for _, price in left) / (len(left) - 1)
        removed = None
        if variance > (Fraction(SANITIZED_MEAN_MAX_VARIATION) * mean) ** 2:
            candidate_id, price = max(left, key=lambda pair: (abs(pair[1] - mean), pair[1]))
            if (price - mean) ** 2 > SANITIZED_MEAN_DEVIATIONS**2 * variance:
                removed = candidate_id
        deviation = _to_decimal(variance).sqrt()
        steps.append(
            SanitizationStep(
                count=len(left),
                mean=_to_decimal(mean),
                deviation=deviation,
                variation=deviation / _to_decimal(mean),
                removed_candidate_id=removed,
            )
        )
        if removed is None:
            break
        left = [pair for pair in left if pair[0] != removed]
    return tuple(steps)


def requires_justification(prices: Sequence[Decimal]) -> bool:
    """Check whether estimation requires justification (IN 65/2021, Art. 6 § 5, RN06)."""
    return len(prices) < 3


def _select_estimated_value(
    method: EstimationMethod | None,
    *,
    mean: Decimal | None,
    median: Decimal | None,
    minimum: Decimal | None,
) -> Decimal | None:
    # The sanitized mean is the mean of what its own criterion left in the calculation.
    if method in (EstimationMethod.MEAN, EstimationMethod.SANITIZED_MEAN):
        return mean
    if method == EstimationMethod.MEDIAN:
        return median
    if method == EstimationMethod.MIN:
        return minimum
    return None


def _sanitized_entry(
    candidate: Candidate,
    price: Decimal,
    steps: Sequence[SanitizationStep],
    disregard_justification: str | None,
) -> CalculationMemoEntry:
    """Memo entry under the sanitized mean; only a removed price has a criterion to report."""
    step = next((step for step in steps if step.removed_candidate_id == candidate.id), None)
    if disregard_justification is not None:
        status = CalculationPriceStatus.MANUALLY_DISREGARDED
    elif step is not None:
        status = CalculationPriceStatus.DISCARDED
    else:
        status = CalculationPriceStatus.USED
    return CalculationMemoEntry(
        candidate_id=candidate.id,
        agency=candidate.agency,
        date=candidate.date,
        provenance=candidate.provenance,
        price=price,
        status=status,
        criterion=SANITIZED_MEAN_LABEL if step else None,
        threshold=SANITIZED_MEAN_DEVIATIONS if step else None,
        distance=float(abs(price - step.mean) / step.deviation) if step else None,
        disregard_justification=disregard_justification,
    )


def _with_unit_confirmations(
    entries: Sequence[CalculationMemoEntry], confirmations: Mapping[int, tuple[str, str]]
) -> list[CalculationMemoEntry]:
    """Attach the unit confirmation (unit and justification) of each price that has one."""
    return [
        _replace(
            entry,
            equivalent_unit=confirmations[entry.candidate_id][0],
            unit_justification=confirmations[entry.candidate_id][1],
        )
        if entry.candidate_id in confirmations
        else entry
        for entry in entries
    ]


def build_calculation_memo(
    candidates: Sequence[Candidate],
    *,
    estimation_method: EstimationMethod | None = None,
    method_source: EstimationMethodSource | None = None,
    manual_disregards: Mapping[int, str] | None = None,
    unit_confirmations: Mapping[int, tuple[str, str]] | None = None,
) -> CalculationMemo:
    """Screen usable awarded prices by the criterion of the method and apply manual disregards.

    The sanitized mean has its own criterion, applied to the prices that nobody disregarded. The
    other methods use the single-pass log-MAD, computed over every usable price.
    """
    cleaned_disregards: dict[int, str] = {}
    if manual_disregards:
        for cid, justification in manual_disregards.items():
            cleaned = (justification or "").strip()
            if cleaned:
                cleaned_disregards[cid] = cleaned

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
            estimation_method=estimation_method,
            method_source=method_source,
            estimated_value=None,
        )

    entries: list[CalculationMemoEntry] = []
    scale_source: MadScaleSource | None = None
    scale: float | None = None
    criterion_range: CriterionRange | None = None
    sanitization: tuple[SanitizationStep, ...] = ()
    if estimation_method == EstimationMethod.SANITIZED_MEAN:
        sanitization = sanitize_prices(
            (candidate.id, price)
            for candidate, price in usable
            if candidate.id not in cleaned_disregards
        )
        entries.extend(
            _sanitized_entry(candidate, price, sanitization, cleaned_disregards.get(candidate.id))
            for candidate, price in usable
        )
    elif initial_count < MAD_MIN_SCREENING_COUNT:
        for candidate, price in usable:
            justification = cleaned_disregards.get(candidate.id)
            status = (
                CalculationPriceStatus.MANUALLY_DISREGARDED
                if justification is not None
                else CalculationPriceStatus.USED
            )
            entries.append(
                CalculationMemoEntry(
                    candidate_id=candidate.id,
                    agency=candidate.agency,
                    date=candidate.date,
                    provenance=candidate.provenance,
                    price=price,
                    status=status,
                    disregard_justification=justification,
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
        places = item_display_places(price for _, price in usable)
        display_lower = _quantize_displayed_lower(
            math.exp(median_log - tolerance_threshold * scale), places
        )
        display_upper = _quantize_displayed_upper(
            math.exp(median_log + tolerance_threshold * scale), places
        )
        # Practically unreachable: ROUND_CEILING/ROUND_FLOOR keep quantized bounds inside the
        # tolerance interval except at sub-ULP float boundaries; kept as a defensive guard.
        grid = _grid(places)
        if (
            display_lower < display_upper
            and abs(math.log(float(display_lower)) - median_log) / scale > tolerance_threshold
        ):
            display_lower += grid
        if (
            display_upper > display_lower
            and abs(math.log(float(display_upper)) - median_log) / scale > tolerance_threshold
        ):
            display_upper -= grid

        criterion_range = CriterionRange(
            lower=median_price * math.exp(-MAD_OUTLIER_THRESHOLD * scale),
            upper=median_price * math.exp(MAD_OUTLIER_THRESHOLD * scale),
            display_lower=display_lower,
            display_upper=display_upper,
            display_places=places,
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
            justification = cleaned_disregards.get(candidate.id)
            if justification is not None:
                status = CalculationPriceStatus.MANUALLY_DISREGARDED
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
                    disregard_justification=justification,
                )
            )

    remaining_prices = [
        entry.price
        for entry in entries
        if entry.status
        not in (
            CalculationPriceStatus.DISCARDED,
            CalculationPriceStatus.MANUALLY_DISREGARDED,
        )
    ]
    if not remaining_prices:
        return CalculationMemo(
            entries=tuple(entries),
            initial_count=initial_count,
            remaining_count=0,
            mean=None,
            median=None,
            min=None,
            scale_source=scale_source,
            scale=scale,
            criterion_range=criterion_range,
            estimation_method=estimation_method,
            method_source=method_source,
            estimated_value=None,
            sanitization=sanitization,
        )

    mean_val = calculate_mean(remaining_prices)
    median_val = calculate_median(remaining_prices)
    min_val = calculate_min(remaining_prices)
    return CalculationMemo(
        entries=tuple(_with_unit_confirmations(entries, unit_confirmations or {})),
        initial_count=initial_count,
        remaining_count=len(remaining_prices),
        mean=mean_val,
        median=median_val,
        min=min_val,
        scale_source=scale_source,
        scale=scale,
        criterion_range=criterion_range,
        estimation_method=estimation_method,
        method_source=method_source,
        estimated_value=_select_estimated_value(
            estimation_method,
            mean=mean_val,
            median=median_val,
            minimum=min_val,
        ),
        sanitization=sanitization,
    )
