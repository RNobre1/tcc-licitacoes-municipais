"""Procurement item measurement unit normalization, canonicalization, and comparison.

All unit string normalization and equality checks must live in this module (enforced
by tests/test_units.py AST guard). PublicItem.unit_normalized retains strip+casefold
semantics (via normalize_unit) with no database migration; callers needing closed
supply-unit vocabulary matching use canonicalize_unit and units_equal.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from ingestion.unit_manifest import (
    AMBIGUOUS_SHORT_FORMS,
    CATALOG_KEY_SOURCE,
    CATALOG_UNITS,
    COLLIDING_CATALOG_ABBREVIATIONS,
    HAND_ADDED_SPELLINGS,
    PACKAGING_KEYS,
    PROJECT_KEY_SOURCE,
    PROJECT_UNITS,
    UNIT_MANIFEST,
)

UNRECOGNIZED_UNIT = "UNRECOGNIZED"

_PLURAL_INVARIANT_STEMS = frozenset(
    {
        "mes",
        "gas",
        "pires",
        "lapis",
        "onibus",
        "atlas",
        "virus",
        "cais",
        "doses",
    }
)

_EXACT_DIACRITIC_KEYS: dict[str, str] = {
    "sç": "PROJ:SERVICO",
    "mç": "CAT:MÇ",
    "mço": "CAT:MÇ",
    "pç": "CAT:PC",
    "pçs": "CAT:PC",
}

_MOJIBAKE_MAP: tuple[tuple[str, str], ...] = (
    ("â²", "2"),
    ("â³", "3"),
    ("ã§", "ç"),
    ("ã£", "ã"),
    ("ã¡", "á"),
    ("ã©", "é"),
    ("ã­", "í"),
    ("ã³", "ó"),
    ("ãº", "ú"),
    ("ã\x9a", "ú"),
    ("ãª", "ê"),
    ("ã´", "ô"),
    ("ãµ", "õ"),
)

_WHITESPACE_RE = re.compile(r"[\s\x00-\x1f\x7f]+")
_TRAILING_ZERO_RE = re.compile(r"\s+0+(?:[.,]0+)?$")
_LEADING_ONE_RE = re.compile(r"^1(?:[.,]0+)?(?:\s*-\s*|\s+)(?=\D)(.+)$")
_POWER_SPACE_RE = re.compile(r"\b(m|mt|cm|mm|dm|km)\s+([23])\b")
_PAREN_SPLIT_RE = re.compile(r"^(.+?)\s*\(([^()]+)\)$")
_DASH_SPLIT_RE = re.compile(r"^(.+?)\s+-\s+(.+)$")
_PACKAGING_HEAD_RE = re.compile(r"^([a-z0-9ç][a-z0-9ç.-]*)(?:\s+(.*)|(/.*))$")
_CONTENT_CONNECTOR_RE = re.compile(r"^(?:c/\s*|com\s+(?=\d)|de\s+(?=\d))(.+)$")


@dataclass(frozen=True, slots=True)
class UnitCanonicalization:
    """Immutable canonicalization result for a single raw unit spelling."""

    raw_spelling: str | None
    canonical_key: str | None
    classification: str
    key_source: str | None
    packaging_content: str | None = None
    matched_rule: str | None = None

    @property
    def is_recognized(self) -> bool:
        return self.canonical_key is not None


def normalize_unit(value: str | None) -> str:
    """Normalize procurement item measurement unit for indexing, search, and metrics.

    Applies strip and casefold to ensure consistent representation across all
    subsystems. If value is None, returns an empty string.
    """
    if value is None:
        return ""
    return str(value).strip().casefold()


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def unit_label_sort_key(label: str) -> tuple[str, str, str]:
    """Sort unit labels in Portuguese alphabetical order (accent-stripped, case-folded)."""
    folded = label.casefold()
    return (_strip_accents(folded), folded, label)


def _normalize_case_and_whitespace(raw: str) -> str:
    collapsed = _WHITESPACE_RE.sub(" ", raw.casefold()).strip()
    return collapsed


def _fix_mojibake_and_superscripts(text: str, raw: str) -> str:
    candidate = text
    if any(marker in raw for marker in ("Ã", "Â")):
        try:
            recovered = raw.encode("latin1").decode("utf-8")
            candidate = _normalize_case_and_whitespace(recovered)
        except UnicodeEncodeError, UnicodeDecodeError:
            pass

    for broken, fixed in _MOJIBAKE_MAP:
        if broken in candidate:
            candidate = candidate.replace(broken, fixed)

    candidate = candidate.replace("²", "2").replace("³", "3")
    candidate = _POWER_SPACE_RE.sub(r"\1\2", candidate)
    return _WHITESPACE_RE.sub(" ", candidate).strip()


def _clean_punctuation(text: str) -> str:
    cleaned = text.strip(" \"'´`")
    while cleaned.startswith("(") and cleaned.endswith(")") and cleaned.count("(") == 1:
        cleaned = cleaned[1:-1].strip()
    cleaned = cleaned.rstrip(".,;:")
    cleaned = re.sub(r"\s*/\s*", "/", cleaned)
    cleaned = re.sub(r"\s*-\s*", " - ", cleaned)
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


_AMBIGUOUS_SPELLINGS: frozenset[str] = frozenset(
    _strip_accents(_clean_punctuation(entry.spelling.casefold())) for entry in AMBIGUOUS_SHORT_FORMS
)
_BLOCKED_SPELLINGS: frozenset[str] = COLLIDING_CATALOG_ABBREVIATIONS | _AMBIGUOUS_SPELLINGS


def _build_lookup_tables() -> tuple[dict[str, str], dict[str, str]]:
    exact_diacritic = dict(_EXACT_DIACRITIC_KEYS)
    folded: dict[str, str] = {}

    def _register(spelling: str, key: str) -> None:
        token = _clean_punctuation(_fix_mojibake_and_superscripts(spelling.casefold(), spelling))
        folded_token = _strip_accents(token)
        if not folded_token or folded_token in _BLOCKED_SPELLINGS:
            return
        if folded_token in exact_diacritic:
            return
        folded.setdefault(folded_token, key)

    for key, spec in CATALOG_UNITS.items():
        for abbr in spec.abbreviations:
            if _strip_accents(abbr.casefold()) in _BLOCKED_SPELLINGS:
                continue
            _register(abbr, key)
        for cat_name in spec.catalog_names:
            cleaned_name = cat_name.strip("() ")
            _register(cleaned_name, key)

    for key, spec in PROJECT_UNITS.items():
        for abbr in spec.abbreviations:
            _register(abbr, key)
        _register(spec.display_name, key)

    for entry in HAND_ADDED_SPELLINGS:
        cleaned_raw = _clean_punctuation(entry.spelling.casefold())
        if cleaned_raw in _EXACT_DIACRITIC_KEYS:
            exact_diacritic[cleaned_raw] = entry.target_key
        else:
            _register(entry.spelling, entry.target_key)

    # Preserve catalog FR-AM without letting " - " spacing break dashed catalog keys
    for key, spec in UNIT_MANIFEST.items():
        for abbr in spec.abbreviations:
            if "-" in abbr:
                dashed = _strip_accents(abbr.casefold())
                if dashed not in _BLOCKED_SPELLINGS:
                    folded.setdefault(dashed, key)

    return exact_diacritic, folded


_EXACT_DIACRITIC_LOOKUP, _FOLDED_LOOKUP = _build_lookup_tables()


def _key_source_for(key: str | None) -> str | None:
    if key is None:
        return None
    spec = UNIT_MANIFEST.get(key)
    if spec is not None:
        return spec.source
    return PROJECT_KEY_SOURCE if key.startswith("PROJ:") else CATALOG_KEY_SOURCE


def _lookup_direct_or_plural(
    folded_text: str, diacritic_text: str
) -> tuple[str | None, str | None]:
    if folded_text in _BLOCKED_SPELLINGS or diacritic_text in _BLOCKED_SPELLINGS:
        return None, None

    if diacritic_text in _EXACT_DIACRITIC_LOOKUP:
        return _EXACT_DIACRITIC_LOOKUP[diacritic_text], "exact_diacritic"

    compact_folded = folded_text.replace(" - ", "-")
    if compact_folded not in _BLOCKED_SPELLINGS and compact_folded in _FOLDED_LOOKUP:
        return _FOLDED_LOOKUP[compact_folded], "direct"
    if folded_text in _FOLDED_LOOKUP:
        return _FOLDED_LOOKUP[folded_text], "direct"

    # Singularize Portuguese full-word plurals (length >= 4, never invariant stems)
    if (
        len(folded_text) >= 4
        and " " not in folded_text
        and folded_text not in _PLURAL_INVARIANT_STEMS
    ):
        if folded_text == "meses" and "mes" in _FOLDED_LOOKUP:
            return _FOLDED_LOOKUP["mes"], "plural"
        candidates: list[str] = []
        if folded_text.endswith("oes") or folded_text.endswith("aes"):
            candidates.append(folded_text[:-3] + "ao")
        elif folded_text.endswith("eis"):
            candidates.append(folded_text[:-3] + "el")
        elif folded_text.endswith("ns"):
            candidates.append(folded_text[:-2] + "m")
        elif folded_text.endswith(("res", "zes")):
            candidates.append(folded_text[:-2])
        if folded_text.endswith("s") and not folded_text.endswith(("ss", "us", "is")):
            stem = folded_text[:-1]
            if len(stem) >= 3:
                candidates.append(stem)

        for candidate in candidates:
            if candidate not in _BLOCKED_SPELLINGS and candidate in _FOLDED_LOOKUP:
                return _FOLDED_LOOKUP[candidate], "plural"

    return None, None


def _strip_trailing_zero_and_unit_one(text: str) -> tuple[str, bool]:
    stripped = _TRAILING_ZERO_RE.sub("", text).strip()
    changed = stripped != text
    m = _LEADING_ONE_RE.match(stripped)
    if m:
        stripped = m.group(1).strip()
        changed = True
    return stripped, changed


def _resolve_core(folded_text: str, diacritic_text: str) -> tuple[str | None, str | None]:
    key, rule = _lookup_direct_or_plural(folded_text, diacritic_text)
    if key is not None:
        return key, rule

    # Paired labels such as "unidade (un)", "un - unidade", "unidade 1.0 unidade"
    for regex in (_PAREN_SPLIT_RE, _DASH_SPLIT_RE):
        m = regex.match(folded_text)
        if m:
            left = _clean_punctuation(m.group(1))
            right_raw = _clean_punctuation(m.group(2))
            right, _ = _strip_trailing_zero_and_unit_one(right_raw)
            key_left, _ = _lookup_direct_or_plural(left, left)
            key_right, _ = _lookup_direct_or_plural(right, right)
            if key_left is not None and key_left == key_right:
                return key_left, "paired_label"

    tokens = folded_text.split()
    if len(tokens) == 2:
        k1, _ = _lookup_direct_or_plural(tokens[0], tokens[0])
        k2, _ = _lookup_direct_or_plural(tokens[1], tokens[1])
        if k1 is not None and k1 == k2:
            return k1, "paired_label"

    if len(tokens) >= 2:
        k_first, _ = _lookup_direct_or_plural(tokens[0], tokens[0])
        rest_clean, _ = _strip_trailing_zero_and_unit_one(" ".join(tokens[1:]))
        k_rest, _ = _lookup_direct_or_plural(rest_clean, rest_clean)
        if k_first is not None and k_first == k_rest:
            return k_first, "paired_label"

    return None, None


def _extract_packaging_content(folded_text: str) -> tuple[str | None, str | None]:
    m = _PACKAGING_HEAD_RE.match(folded_text)
    if not m:
        return None, None
    head = _clean_punctuation(m.group(1))
    remainder = (m.group(2) if m.group(2) is not None else m.group(3) or "").strip()
    if not head or not remainder:
        return None, None

    head_key, _ = _lookup_direct_or_plural(head, head)
    if head_key not in PACKAGING_KEYS:
        return None, None

    # Pattern 1: "cx c/12", "cx c/ 12 un", "caixa com 10", "caixa de 100 un"
    m_conn = _CONTENT_CONNECTOR_RE.match(remainder)
    if m_conn:
        content = m_conn.group(1).strip()
        if any(ch.isdigit() for ch in content):
            return head_key, content
        return None, None

    # Pattern 2: "caixa (100 un)", "frasco (500ml)" -> requires digit inside parens
    if remainder.startswith("(") and remainder.endswith(")"):
        inner = remainder[1:-1].strip()
        if inner and any(ch.isdigit() for ch in inner):
            return head_key, inner
        return None, None

    # Pattern 3: "cx/10", "cx/100un" -> requires digit right after slash
    if remainder.startswith("/"):
        after_slash = remainder[1:].strip()
        if after_slash and after_slash[0].isdigit():
            return head_key, after_slash
        return None, None

    # Pattern 4: "caixa 100 un", "frasco 100,00 ml", "embalagem 1.0 unidade"
    if remainder[0].isdigit():
        return head_key, remainder

    return None, None


@lru_cache(maxsize=65536)
def canonicalize_unit(raw_spelling: str | None) -> UnitCanonicalization:
    """Resolve a free-text supply unit spelling into an immutable canonical result."""
    if raw_spelling is None:
        return UnitCanonicalization(
            raw_spelling=None,
            canonical_key=None,
            classification=UNRECOGNIZED_UNIT,
            key_source=None,
        )

    raw_str = str(raw_spelling)
    ws_norm = _normalize_case_and_whitespace(raw_str)
    if not ws_norm:
        return UnitCanonicalization(
            raw_spelling=raw_spelling,
            canonical_key=None,
            classification=UNRECOGNIZED_UNIT,
            key_source=None,
        )

    repaired = _fix_mojibake_and_superscripts(ws_norm, raw_str)
    cleaned_diacritic = _clean_punctuation(repaired)
    cleaned_folded = _strip_accents(cleaned_diacritic)

    if not cleaned_folded:
        return UnitCanonicalization(
            raw_spelling=raw_spelling,
            canonical_key=None,
            classification=UNRECOGNIZED_UNIT,
            key_source=None,
        )

    key, rule = _resolve_core(cleaned_folded, cleaned_diacritic)
    if key is not None:
        return UnitCanonicalization(
            raw_spelling=raw_spelling,
            canonical_key=key,
            classification=key,
            key_source=_key_source_for(key),
            matched_rule=rule,
        )

    stripped_folded, changed = _strip_trailing_zero_and_unit_one(cleaned_folded)
    if changed and stripped_folded:
        stripped_diacritic, _ = _strip_trailing_zero_and_unit_one(cleaned_diacritic)
        stripped_folded = _clean_punctuation(stripped_folded)
        stripped_diacritic = _clean_punctuation(stripped_diacritic)
        key, rule = _resolve_core(stripped_folded, stripped_diacritic)
        if key is not None:
            return UnitCanonicalization(
                raw_spelling=raw_spelling,
                canonical_key=key,
                classification=key,
                key_source=_key_source_for(key),
                matched_rule="unit_one_or_zero_trim",
            )

    pkg_key, pkg_content = _extract_packaging_content(cleaned_folded)
    if pkg_key is not None:
        return UnitCanonicalization(
            raw_spelling=raw_spelling,
            canonical_key=pkg_key,
            classification=pkg_key,
            key_source=_key_source_for(pkg_key),
            packaging_content=pkg_content,
            matched_rule="packaging_content",
        )

    return UnitCanonicalization(
        raw_spelling=raw_spelling,
        canonical_key=None,
        classification=UNRECOGNIZED_UNIT,
        key_source=None,
    )


def units_equal(unit_a: str | None, unit_b: str | None) -> bool:
    """Return True iff unit_a and unit_b are the same closed supply unit.

    Monotonic with normalize_unit: any pair equal under normalize_unit stays equal,
    including identical unrecognized spellings.
    """
    if normalize_unit(unit_a) == normalize_unit(unit_b):
        return True
    res_a = canonicalize_unit(unit_a)
    res_b = canonicalize_unit(unit_b)
    return res_a.canonical_key is not None and res_a.canonical_key == res_b.canonical_key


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
