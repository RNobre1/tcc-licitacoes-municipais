"""Reproducible stratified draw for the R3 price guess step (C33)."""

from __future__ import annotations

from collections.abc import Mapping

PRICE_GUESS_SEED = 263795206
PRICE_GUESS_SAMPLE_SIZE = 20
PRICE_GUESS_EXPECTED_EXCLUSION_COUNT = 7
HAMILTON_TIE_BREAK_RULE = "ascending_report_id"


def apportion_hamilton(
    stratum_counts: Mapping[str, int],
    total_size: int,
) -> dict[str, int]:
    """Apportion `total_size` across strata by largest remainders (Hamilton method).

    Ties in remainder are broken deterministically by ascending `report_id`.
    """
    if isinstance(total_size, bool) or not isinstance(total_size, int) or total_size < 0:
        raise ValueError(f"total_size must be a non-negative integer, got {total_size!r}")
    if not stratum_counts:
        if total_size > 0:
            raise ValueError("stratum_counts must be non-empty when total_size > 0")
        return {}

    validated_counts: dict[str, int] = {}
    for report_id, count in sorted(stratum_counts.items()):
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError(
                f"Stratum {report_id!r} count must be a non-negative integer, got {count!r}"
            )
        validated_counts[str(report_id)] = count

    total_eligible = sum(validated_counts.values())
    if total_size > total_eligible:
        raise ValueError(
            f"Requested total_size ({total_size}) exceeds total eligible items ({total_eligible})"
        )
    if total_size == 0:
        return {report_id: 0 for report_id in validated_counts}

    allocations: dict[str, int] = {}
    remainders: list[tuple[int, str]] = []
    for report_id, count in validated_counts.items():
        numerator = total_size * count
        allocations[report_id] = numerator // total_eligible
        remainders.append((numerator % total_eligible, report_id))

    remaining = total_size - sum(allocations.values())
    remainders.sort(key=lambda entry: (-entry[0], entry[1]))
    for _rem, report_id in remainders[:remaining]:
        allocations[report_id] += 1

    return allocations
