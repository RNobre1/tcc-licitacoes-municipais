from ingestion.unit_manifest import UNIT_MANIFEST
from ingestion.units import canonicalize_unit, units_equal


def pricing_units_match(unit_a: str | None, unit_b: str | None) -> bool:
    """Compare two unit values where either may be a canonical key or a spelling."""
    key_a = unit_a if isinstance(unit_a, str) and unit_a in UNIT_MANIFEST else None
    key_b = unit_b if isinstance(unit_b, str) and unit_b in UNIT_MANIFEST else None

    if key_a is not None and key_b is not None:
        return key_a == key_b
    if key_a is not None:
        return canonicalize_unit(unit_b).canonical_key == key_a
    if key_b is not None:
        return canonicalize_unit(unit_a).canonical_key == key_b
    return units_equal(unit_a, unit_b)
