import ast
import json
import random
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from ingestion.models import PublicItem
from ingestion.units import normalize_unit


def test_normalize_unit_strips_and_casefolds():
    assert normalize_unit("  UNIDADE  ") == "unidade"
    assert normalize_unit("Caixa com 10") == "caixa com 10"
    assert normalize_unit("MÊS") == "mês"
    assert normalize_unit("KG") == "kg"


def test_normalize_unit_handles_none_and_empty():
    assert normalize_unit(None) == ""
    assert normalize_unit("") == ""
    assert normalize_unit("   ") == ""


def test_public_item_has_a_persisted_normalized_unit_column():
    field = PublicItem._meta.get_field("unit_normalized")

    assert field.max_length == 50
    assert field.default == ""


# --- Closed Supply-Unit Vocabulary, Manifest, Canonicalization, and Comparison ---


def test_manifest_freshness_matches_disk_snapshot():
    from ingestion.unit_manifest import (
        CATALOG_UNITS,
        DEFAULT_SNAPSHOT_PATH,
        PINNED_CATALOG_SHA256,
        validate_manifest_freshness,
    )

    assert DEFAULT_SNAPSHOT_PATH.is_file()
    snapshot = json.loads(DEFAULT_SNAPSHOT_PATH.read_text(encoding="utf-8"))
    assert snapshot["payload_sha256"] == PINNED_CATALOG_SHA256
    assert validate_manifest_freshness(DEFAULT_SNAPSHOT_PATH) == set(CATALOG_UNITS)


def test_manifest_freshness_fails_when_snapshot_tampered(tmp_path: Path):
    from ingestion.management.commands.fetch_unit_catalog import compute_payload_sha256
    from ingestion.unit_manifest import (
        DEFAULT_SNAPSHOT_PATH,
        ManifestFreshnessError,
        validate_manifest_freshness,
    )

    original = json.loads(DEFAULT_SNAPSHOT_PATH.read_text(encoding="utf-8"))

    # 1. Payload mutated without updating payload_sha256
    bad_digest_snap = json.loads(json.dumps(original))
    bad_digest_snap["payload"]["service"].append(
        {"abbreviation": "NOVA", "name": "UNIDADE NOVA", "active": True}
    )
    bad_digest_path = tmp_path / "bad_digest.json"
    bad_digest_path.write_text(json.dumps(bad_digest_snap), encoding="utf-8")
    with pytest.raises(ManifestFreshnessError):
        validate_manifest_freshness(bad_digest_path)

    # 2. Payload mutated AND payload_sha256 recomputed -> still disagrees with pinned manifest
    rehashed_snap = json.loads(json.dumps(bad_digest_snap))
    rehashed_snap["payload_sha256"] = compute_payload_sha256(rehashed_snap["payload"])
    rehashed_path = tmp_path / "rehashed.json"
    rehashed_path.write_text(json.dumps(rehashed_snap), encoding="utf-8")
    with pytest.raises(ManifestFreshnessError):
        validate_manifest_freshness(rehashed_path)


def test_manifest_unifies_catalog_synonyms_and_handles_inactive_and_colliding_entries():
    from ingestion.unit_manifest import CATALOG_UNITS
    from ingestion.units import canonicalize_unit

    def _k(s):
        return canonicalize_unit(s).canonical_key

    # Six duplicate material names share canonical keys
    assert _k("MCL") == _k("MICROL") == "CAT:MCL"
    assert _k("MCI") == _k("MCU") == "CAT:MCI"
    assert _k("P") == _k("PAR") == "CAT:PAR"
    assert _k("SER") == _k("SER-O") == "CAT:SER"
    assert _k("TAB") == _k("TABLE") == "CAT:TAB"
    assert _k("T") == _k("TON") == "CAT:T"

    # Inactive DOSE / DOSE(S) merge with active DOSES; inactive VIDRO remains a catalog key
    dose_key = _k("DOSES")
    assert dose_key == "CAT:DOSES"
    assert _k("DOSE") == dose_key
    assert _k("DOSE(S)") == dose_key
    assert _k("VID") == _k("VIDRO") == "CAT:VID"

    # Material TB (TAMBOR) and Service TB (TERABYTE) stay distinct; bare "TB" is unrecognized
    assert "CAT:MAT:TB" in CATALOG_UNITS
    assert "CAT:SRV:TB" in CATALOG_UNITS
    assert canonicalize_unit("TAMBOR").canonical_key == "CAT:MAT:TB"
    assert canonicalize_unit("TERABYTE").canonical_key == "CAT:SRV:TB"
    assert canonicalize_unit("TB").canonical_key is None


def test_manifest_hand_added_spellings_and_project_keys_have_reasons_and_isolation():
    from ingestion.unit_manifest import (
        CATALOG_KEY_SOURCE,
        CATALOG_UNITS,
        HAND_ADDED_SPELLINGS,
        PROJECT_KEY_SOURCE,
        PROJECT_UNITS,
        UNIT_MANIFEST,
    )
    from ingestion.units import canonicalize_unit, units_equal

    assert set(CATALOG_UNITS).isdisjoint(PROJECT_UNITS)
    for key, spec in CATALOG_UNITS.items():
        assert key.startswith("CAT:")
        assert spec.source == CATALOG_KEY_SOURCE
    for key, spec in PROJECT_UNITS.items():
        assert key.startswith("PROJ:")
        assert spec.source == PROJECT_KEY_SOURCE
        assert spec.reason.strip()

    for entry in HAND_ADDED_SPELLINGS:
        assert entry.target_key in UNIT_MANIFEST
        assert isinstance(entry.reason, str) and entry.reason.strip()

    # Project keys never silently equate with catalog units without evidence
    assert canonicalize_unit("serviço").key_source == PROJECT_KEY_SOURCE
    assert canonicalize_unit("kit").key_source == PROJECT_KEY_SOURCE
    assert canonicalize_unit("diária").key_source == PROJECT_KEY_SOURCE
    assert not units_equal("serviço", "unidade")
    assert not units_equal("serviço", "outras unidades")
    assert not units_equal("kit", "conjunto")
    assert not units_equal("diária", "dia")
    assert units_equal("serviço", "sv")
    assert units_equal("kit", "kt")
    assert units_equal("diária", "diaria")


def test_canonicalize_result_is_immutable_and_explicit_on_unrecognized():
    from ingestion.units import UNRECOGNIZED_UNIT, canonicalize_unit

    res = canonicalize_unit("CAIXA 100 UN")
    with pytest.raises(FrozenInstanceError):
        res.canonical_key = "CAT:UN"  # type: ignore[misc]

    for raw in [None, "", "   ", "-", "%", "sem unidade de fornecimento", "desconhecida xyz"]:
        unrec = canonicalize_unit(raw)
        assert unrec.canonical_key is None
        assert unrec.classification == UNRECOGNIZED_UNIT
        assert unrec.key_source is None


@pytest.mark.parametrize(
    ("raw_a", "raw_b", "should_match"),
    [
        # Case & whitespace
        ("  CaIxA  ", "caixa", True),
        ("un\t\n", "UN", True),
        # Accents, superscripts, mojibake
        ("MÊS", "mes", True),
        ("cápsula", "CAPS", True),
        ("galão", "galao", True),
        ("m²", "M2", True),
        ("m³", "M3", True),
        ("cmâ²", "CM2", True),
        ("mâ³", "M3", True),
        ("cã¡psula", "CAPS", True),
        ("dãºzia", "DZ", True),
        ("galã£o", "GL", True),
        ("mão", "M", False),
        # Punctuation, parentheses, dashes
        ("un.", "UN", True),
        ("(cx)", "CX", True),
        ("unidade (un)", "UNIDADE", True),
        ("unidade(un)", "UN", True),
        ("un - unidade", "UN", True),
        ("quilo - kg", "KG", True),
        ("frasco/ampola", "FR-AM", True),
        ("serviço (ser)", "SERVICO", True),
        ("serviço (ser)", "SERINGA", False),
        ("caixa (un)", "UN", False),
        ("caixa (un)", "CX", False),
        # Trailing zero capacity and leading exact unit-1
        ("unidade 0,00", "UN", True),
        ("quilograma 0,00", "KG", True),
        ("1 un", "UN", True),
        ("1,00 unidade", "UN", True),
        ("1 - un.", "UN", True),
        ("10 un", "UN", False),
        ("2 kg", "KG", False),
        # Plurals (positive & negative invariants)
        ("unidades", "UN", True),
        ("caixas", "CX", True),
        ("embalagens", "EMB", True),
        ("galões", "GL", True),
        ("pares", "PAR", True),
        ("meses", "MÊS", True),
        ("kgs", "KG", True),
        ("lts", "L", True),
        ("lts", "LT", False),
        ("mês", "ME", False),
        ("gás", "GA", False),
        ("pires", "PIRE", False),
    ],
)
def test_canonicalization_rules_positive_and_negative(raw_a, raw_b, should_match):
    from ingestion.units import canonicalize_unit, units_equal

    assert units_equal(raw_a, raw_b) is should_match
    if should_match:
        k_a = canonicalize_unit(raw_a).canonical_key
        k_b = canonicalize_unit(raw_b).canonical_key
        assert k_a == k_b


def test_packaging_content_extracted_and_never_merged_with_content_or_measure():
    from ingestion.units import canonicalize_unit, units_equal

    cx12 = canonicalize_unit("CX C/12")
    assert cx12.canonical_key == "CAT:CX"
    assert cx12.packaging_content == "12"

    cx100 = canonicalize_unit("CAIXA 100 UN")
    assert cx100.canonical_key == "CAT:CX"
    assert cx100.packaging_content == "100 un"

    fr100 = canonicalize_unit("frasco 100,00 ml")
    assert fr100.canonical_key == "CAT:FR"
    assert fr100.packaging_content == "100,00 ml"

    assert units_equal("CX C/12", "caixa")
    assert units_equal("CAIXA 100 UN", "CX")
    assert not units_equal("CX C/12", "UN")
    assert not units_equal("FRASCO 100 ML", "ML")
    assert not units_equal("CAIXA 100 UN", "PACOTE 100 UN")

    # Slash in rate/ratio units (M3/H, G/KG, W/H) is NOT packaging content
    rate = canonicalize_unit("M3/H")
    assert rate.canonical_key == "CAT:M3/H"
    assert rate.packaging_content is None


def test_canonicalize_idempotent_with_normalize_unit():
    from ingestion.units import canonicalize_unit

    samples = [
        "  CX C/12  ",
        "CAIXA 100 UN",
        "Unidade (UN)",
        "CÃ¡psula",
        "MÂ²",
        "FRASCO/AMPOLA",
        "Serviço",
        "Desconhecida XYZ",
    ]
    for s in samples:
        direct = canonicalize_unit(s)
        via_norm = canonicalize_unit(normalize_unit(s))
        assert direct.canonical_key == via_norm.canonical_key
        assert direct.classification == via_norm.classification
        assert direct.key_source == via_norm.key_source


def test_sweep_guard_partitions_synthetic_vocabulary():
    from ingestion.unit_manifest import UNIT_MANIFEST
    from ingestion.units import UNRECOGNIZED_UNIT, canonicalize_unit

    synthetic_vocab = [
        "",
        "un",
        "und",
        "unidade",
        "unidades",
        "cx",
        "caixa",
        "cx c/12",
        "caixa 100,00 un",
        "pacote 500 g",
        "kg",
        "quilograma",
        "lts",
        "lt",
        "serviço",
        "sv",
        "kit",
        "diária",
        "tambor",
        "terabyte",
        "tb",
        "mês",
        "meses",
        "gás",
        "pires",
        "m²",
        "mâ³",
        "sem unidade de fornecimento",
        "garbled ### ???",
    ]

    recognized = 0
    unrecognized = 0
    for spelling in synthetic_vocab:
        res = canonicalize_unit(spelling)
        if res.canonical_key is not None:
            assert res.classification in UNIT_MANIFEST
            recognized += 1
        else:
            assert res.classification == UNRECOGNIZED_UNIT
            unrecognized += 1

    assert recognized + unrecognized == len(synthetic_vocab)
    assert recognized > 0 and unrecognized > 0


def test_units_equal_monotonicity_and_fuzz_property():
    from ingestion.units import canonicalize_unit, units_equal

    rng = random.Random(20261205)
    seed_pool = [
        None,
        "",
        "   ",
        "UN",
        "un",
        "  Unidade  ",
        "UND",
        "CX",
        "caixa",
        "CAIXA 100 UN",
        "CX C/12",
        "TB",
        "tb",
        "Tambor",
        "Terabyte",
        "MÊS",
        "mes",
        "gás",
        "pires",
        "M²",
        "mâ²",
        "serviço",
        "sv",
        "kit",
        "diária",
        "sem unidade de fornecimento",
        "objeto-xpto-42",
        "  OBJETO-XPTO-42 ",
        "\x00\t\nweird\ufffdunit",
        "🎉caixa",
    ]
    # Add 150 synthetic random strings with arbitrary Unicode/punctuation
    alphabet = list("abcdeéfçã²³01239 /-().\t\n\x00🎉")
    for _ in range(150):
        length = rng.randint(0, 18)
        seed_pool.append("".join(rng.choice(alphabet) for _ in range(length)))

    for raw in seed_pool:
        res = canonicalize_unit(raw)
        assert res.classification == (res.canonical_key or "UNRECOGNIZED")
        assert units_equal(raw, raw) is True

    # Check all pairs against normalize_unit monotonicity and symmetry
    for _ in range(600):
        a = rng.choice(seed_pool)
        b = rng.choice(seed_pool)
        eq_ab = units_equal(a, b)
        eq_ba = units_equal(b, a)
        assert eq_ab is eq_ba
        if normalize_unit(a) == normalize_unit(b):
            assert eq_ab is True


_CASE_OR_SPACE_METHODS = {
    "strip",
    "lstrip",
    "rstrip",
    "lower",
    "upper",
    "casefold",
    "capitalize",
    "title",
    "swapcase",
}


def _has_measurement_name(expression):
    for node in ast.walk(expression):
        names = []
        if isinstance(node, ast.Name):
            names.append(node.id)
        elif isinstance(node, ast.Attribute):
            names.append(node.attr)
        elif (
            isinstance(node, ast.Subscript)
            and isinstance(node.slice, ast.Constant)
            and node.slice.value == "unidadeMedida"
        ) or (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and (
                (
                    node.args
                    and isinstance(node.args[0], ast.Constant)
                    and node.args[0].value == "unidadeMedida"
                )
                or any(
                    kw.arg == "key"
                    and isinstance(kw.value, ast.Constant)
                    and kw.value.value == "unidadeMedida"
                    for kw in node.keywords
                )
            )
        ):
            return True

        for name in names:
            if name.casefold().split("_")[-1] in {"unit", "uom"}:
                return True
    return False


def _is_canonical_measurement(expression):
    if isinstance(expression, ast.Attribute) and expression.attr.casefold() == "unit_normalized":
        return True
    if isinstance(expression, ast.Name) and expression.id.casefold().endswith("unit_normalized"):
        return True
    if isinstance(expression, ast.Call):
        function = expression.func
        if isinstance(function, ast.Name) and function.id == "normalize_unit":
            return True
        if isinstance(function, ast.Attribute) and function.attr == "normalize_unit":
            return True
    return False


def _source_violations(source, filename):
    tree = ast.parse(source, filename=filename)
    violations = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            function = node.func
            method_name = None
            expressions = list(node.args) + [keyword.value for keyword in node.keywords]
            if isinstance(function, ast.Attribute):
                method_name = function.attr
                expressions.append(function.value)
            elif isinstance(function, ast.Name):
                method_name = function.id

            if method_name in _CASE_OR_SPACE_METHODS and any(
                _has_measurement_name(expression) for expression in expressions
            ):
                violations.append(
                    f"{filename}:{node.lineno}: inline {method_name} on unit expression"
                )

        if isinstance(node, ast.Compare):
            compared = [node.left, *node.comparators]
            for operator, left, right in zip(node.ops, compared[:-1], compared[1:], strict=True):
                if not isinstance(operator, (ast.Eq, ast.NotEq)):
                    continue
                left_is_unit = _has_measurement_name(left) or _is_canonical_measurement(left)
                right_is_unit = _has_measurement_name(right) or _is_canonical_measurement(right)
                if not (left_is_unit and right_is_unit):
                    continue
                if _is_canonical_measurement(left) and _is_canonical_measurement(right):
                    continue
                violations.append(f"{filename}:{node.lineno}: raw unit equality comparison")

    return violations


def test_ast_guard_detects_inline_normalization_and_raw_comparisons():
    source = """
def compare_items(item, candidate, unit_name):
    key = item.unit.strip().casefold()
    return candidate_unit != item_unit and key
"""

    violations = _source_violations(source, "example.py")

    assert len(violations) == 3
    assert any("strip" in violation for violation in violations)
    assert any("casefold" in violation for violation in violations)
    assert any("equality comparison" in violation for violation in violations)


def test_ast_guard_allows_collection_names_headers_and_environment():
    source = """
def normalize_configuration(collection_name, headers, environment):
    name = collection_name.strip("_").lower()
    header = headers["X-Unit"].strip().lower()
    return name, header, environment.strip()
"""

    assert _source_violations(source, "example.py") == []


def test_ast_guard_allows_canonical_measurement_comparisons():
    source = """
def same_measurement(item, candidate):
    return (
        item.unit_normalized == candidate.unit_normalized
        and normalize_unit(item.unit) == normalize_unit(candidate.unit)
    )
"""

    assert _source_violations(source, "example.py") == []


def test_ast_guard_rejects_noncanonical_comparisons():
    source = """
def same_measurement(item, candidate):
    return item.unit == candidate.unit_normalized
"""

    violations = _source_violations(source, "example.py")

    assert len(violations) == 1
    assert "equality comparison" in violations[0]


def test_ast_guard_ignores_false_positive_substrings():
    """Avoid tripping on prices, domain words, or org units like unidadeOrgao."""
    source = """
def format_prices(estimated_unit_price, awarded_unit_price, community, unity, unidade):
    state = str(unidade.get("ufSigla") or "").strip()
    label = f"{community.strip()} {unity.lower()}"
    same_price = str(estimated_unit_price).strip() == str(awarded_unit_price).strip()
    return state, label, same_price and estimated_unit_price == awarded_unit_price
"""

    assert _source_violations(source, "example.py") == []


def test_ast_guard_catches_uom_tokens_and_raw_unidade_medida_key():
    """Match last _-separated token ('unit'/'uom') and raw key 'unidadeMedida'.

    Known hole: aliases such as `u = item.unit` are not resolved across
    assignments, so operations on `u` alone are not flagged by AST inspection.
    """
    source = """
def bad_unit_handling(item, candidate, uom, candidate_uom, item_uom):
    a = uom.strip()
    b = candidate_uom.lower()
    c = candidate_uom == item_uom
    d = item["unidadeMedida"].strip()
    e = str(candidate.get("unidadeMedida") or "").casefold()
    f = item["unidadeMedida"] == candidate.get("unidadeMedida")
    g = item.get("unidadeMedida") != candidate.unit_normalized
    return (a, b, c, d, e, f, g)
"""

    violations = _source_violations(source, "example.py")

    assert len(violations) == 7
    assert any("strip" in v and ":3:" in v for v in violations)
    assert any("lower" in v and ":4:" in v for v in violations)
    assert any("equality comparison" in v and ":5:" in v for v in violations)
    assert any("strip" in v and ":6:" in v for v in violations)
    assert any("casefold" in v and ":7:" in v for v in violations)
    assert any("equality comparison" in v and ":8:" in v for v in violations)
    assert any("equality comparison" in v and ":9:" in v for v in violations)


def test_ast_guard_rejects_duplicate_normalization_in_codebase():
    code_dir = Path(__file__).resolve().parent.parent
    violations = []

    for py_file in code_dir.rglob("*.py"):
        rel_path = py_file.relative_to(code_dir).as_posix()
        if rel_path == "ingestion/units.py":
            continue
        if ".venv" in rel_path:
            continue

        violations.extend(_source_violations(py_file.read_text(encoding="utf-8"), rel_path))

    assert not violations, (
        "Found noncanonical unit normalization or comparisons outside ingestion/units.py:\n"
        + "\n".join(violations)
    )
