import ast
import json
import random
import unicodedata
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

import ingestion.unit_manifest as unit_manifest
from ingestion.models import PublicItem
from ingestion.unit_manifest import HAND_ADDED_SPELLINGS
from ingestion.units import normalize_unit

_DECLARED_AMBIGUOUS_SHORT_FORMS = getattr(unit_manifest, "AMBIGUOUS_SHORT_FORMS", ())

# Deterministic seeds for the stdlib-only property tests (sweep guard & monotonicity/symmetry).
# We build the test pool explicitly from (1) every manifest, snapshot, hand-added, ambiguous,
# and packaging spelling under systematic surface perturbations, plus (2) multi-seed random
# strings over an accent/digit/punctuation/emoji alphabet so parser invariants are thoroughly
# exercised without adding external test dependencies.
_PROPERTY_TEST_SEEDS: tuple[int, ...] = (20261205, 20261206, 20261207, 42, 1337, 99991)
_PROPERTY_FUZZ_ALPHABET: tuple[str, ...] = tuple(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "áéíóúâêôãõçÁÉÍÓÚÂÊÔÃÕÇ²³"
    "0123456789"
    " \t\n\r.,;:/()-_?!#%'\"+"
) + ("Ã¡", "Â²", "Â³", "\x00", "\ufffd", "🎉")

_EXPECTED_HAND_ADDED_SPELLINGS: tuple[tuple[str, str], ...] = (
    ("und", "CAT:UN"),
    ("unid", "CAT:UN"),
    ("uni", "CAT:UN"),
    ("ud", "CAT:UN"),
    ("unit", "CAT:UN"),
    ("unitario", "CAT:UN"),
    ("unidad", "CAT:UN"),
    ("unida", "CAT:UN"),
    ("unidade (um)", "CAT:UN"),
    ("unidade (u)", "CAT:UN"),
    ("cxa", "CAT:CX"),
    ("cai", "CAT:CX"),
    ("cax", "CAT:CX"),
    ("cxs", "CAT:CX"),
    ("quilo", "CAT:KG"),
    ("kilo", "CAT:KG"),
    ("klg", "CAT:KG"),
    ("kl", "CAT:KG"),
    ("kgs", "CAT:KG"),
    ("pca", "CAT:PC"),
    ("pec", "CAT:PC"),
    ("pcs", "CAT:PC"),
    ("pac", "CAT:PCT"),
    ("pacot", "CAT:PCT"),
    ("pcte", "CAT:PCT"),
    ("frs", "CAT:FR"),
    ("fra", "CAT:FR"),
    ("frc", "CAT:FR"),
    ("frasc", "CAT:FR"),
    ("fco", "CAT:FR"),
    ("amp", "CAT:AM"),
    ("ampol", "CAT:AM"),
    ("ltr", "CAT:L"),
    ("lit", "CAT:L"),
    ("lts", "CAT:L"),
    ("mt", "CAT:M"),
    ("mtr", "CAT:M"),
    ("mts", "CAT:M"),
    ("mt2", "CAT:M2"),
    ("metroquadrado", "CAT:M2"),
    ("metros quadrados", "CAT:M2"),
    ("mq", "CAT:M2"),
    ("mt3", "CAT:M3"),
    ("metros cubicos", "CAT:M3"),
    ("comp", "CAT:COMPR"),
    ("cmp", "CAT:COMPR"),
    ("comprimi", "CAT:COMPR"),
    ("cpr", "CAT:COMPR"),
    ("cap", "CAT:CAPS"),
    ("hr", "CAT:H"),
    ("hrs", "CAT:H"),
    ("hs", "CAT:H"),
    ("hor", "CAT:H"),
    ("rl", "CAT:RO"),
    ("rol", "CAT:RO"),
    ("rlo", "CAT:RO"),
    ("lta", "CAT:LT"),
    ("lat", "CAT:LT"),
    ("blc", "CAT:BL"),
    ("blo", "CAT:BL"),
    ("frd", "CAT:FD"),
    ("fdo", "CAT:FD"),
    ("gal", "CAT:GL"),
    ("duz", "CAT:DZ"),
    ("mls", "CAT:ML"),
    ("pr", "CAT:PAR"),
    ("cnj", "CAT:CJ"),
    ("cjt", "CAT:CJ"),
    ("conj", "CAT:CJ"),
    ("jgo", "CAT:JG"),
    ("fls", "CAT:FL"),
    ("fol", "CAT:FL"),
    ("saca", "CAT:SC"),
    ("sco", "CAT:SC"),
    ("scs", "CAT:SC"),
    ("f/a", "CAT:FR-AM"),
    ("fa", "CAT:FR-AM"),
    ("frasco/ampola", "CAT:FR-AM"),
    ("frasco ampola", "CAT:FR-AM"),
    ("bld", "CAT:BD"),
    ("bal", "CAT:BD"),
    ("bsn", "CAT:BIS"),
    ("bng", "CAT:BIS"),
    ("cento", "CAT:C"),
    ("cen", "CAT:C"),
    ("rsm", "CAT:RES"),
    ("pot", "CAT:POTE"),
    ("mco", "CAT:MÇ"),
    ("dra", "CAT:DRAG"),
    ("drg", "CAT:DRAG"),
    ("ban", "CAT:BJ"),
    ("bdj", "CAT:BJ"),
    ("bli", "CAT:BLIS"),
    ("tub", "CAT:TBO"),
    ("gar", "CAT:GRF"),
    ("gf", "CAT:GRF"),
    ("vdr", "CAT:VID"),
    ("vd", "CAT:VID"),
    ("tn", "CAT:T"),
    ("kilometro", "CAT:KM"),
    ("unidade servico tecnico", "CAT:UST"),
    ("unidade de servico tecnico", "CAT:UST"),
    ("hora-homem", "CAT:HOMEM/H"),
    ("hora homem", "CAT:HOMEM/H"),
    ("homem-hora", "CAT:HOMEM/H"),
    ("homem hora", "CAT:HOMEM/H"),
    ("hora/homem", "CAT:HOMEM/H"),
    ("h/homem", "CAT:HOMEM/H"),
    ("hr/homem", "CAT:HOMEM/H"),
    ("horas/homem", "CAT:HOMEM/H"),
    ("horas-homem", "CAT:HOMEM/H"),
    ("horas homem", "CAT:HOMEM/H"),
    ("h/h", "CAT:HOMEM/H"),
    ("hh", "CAT:HOMEM/H"),
    ("hht", "CAT:HOMEM/H"),
    ("horas homens trabalhadas (hht)", "CAT:HOMEM/H"),
    ("svc", "PROJ:SERVICO"),
    ("svs", "PROJ:SERVICO"),
    ("sev", "PROJ:SERVICO"),
    ("servi", "PROJ:SERVICO"),
    ("servico (ser)", "PROJ:SERVICO"),
    ("%", "PROJ:PORCENTAGEM"),
    ("percentual", "PROJ:PORCENTAGEM"),
    ("porcentage", "PROJ:PORCENTAGEM"),
    ("perc", "PROJ:PORCENTAGEM"),
    ("por cento", "PROJ:PORCENTAGEM"),
    ("porcento", "PROJ:PORCENTAGEM"),
    ("percentagem", "PROJ:PORCENTAGEM"),
    ("percent", "PROJ:PORCENTAGEM"),
    ("pess", "PROJ:PESSOA"),
    ("quilometros quadrados", "PROJ:KM2"),
    ("kilometro quadrado", "PROJ:KM2"),
    ("kilometros quadrados", "PROJ:KM2"),
    ("horas maquina", "PROJ:HORA_MAQUINA"),
    ("horas-maquina", "PROJ:HORA_MAQUINA"),
    ("horas/maquina", "PROJ:HORA_MAQUINA"),
    ("horas/maquinas", "PROJ:HORA_MAQUINA"),
    ("horamaquina", "PROJ:HORA_MAQUINA"),
    ("hora maquina (hm)", "PROJ:HORA_MAQUINA"),
    ("hectar", "PROJ:HECTARE"),
    ("hect", "PROJ:HECTARE"),
    ("hec", "PROJ:HECTARE"),
    ("hectare (ha)", "PROJ:HECTARE"),
    ("semanal", "PROJ:SEMANA"),
    ("kilowatt-hora", "PROJ:KWH"),
    ("kilowatt hora", "PROJ:KWH"),
    ("kilowatts hora", "PROJ:KWH"),
    ("quilowatts hora", "PROJ:KWH"),
    ("kw/h", "PROJ:KWH"),
    ("decilitro (dl)", "PROJ:DECILITRO"),
    ("homem-dia", "PROJ:DIA_HOMEM"),
    ("homem dia", "PROJ:DIA_HOMEM"),
    ("dia/homem", "PROJ:DIA_HOMEM"),
    ("graus celsius", "PROJ:GRAU_CELSIUS"),
    ("graus fahrenheit", "PROJ:GRAU_FAHRENHEIT"),
    ("partes por milhao", "PROJ:PARTE_POR_MILHAO"),
    ("kilo-hertz", "PROJ:QUILO_HERTZ"),
    ("kilohertz", "PROJ:QUILO_HERTZ"),
    ("kilo hertz", "PROJ:QUILO_HERTZ"),
    ("rotacoes por minuto", "PROJ:ROTACAO_POR_MINUTO"),
    ("rotacoes por segundo", "PROJ:ROTACAO_POR_SEGUNDO"),
)


def _strip_accents_local(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text) if unicodedata.category(ch) != "Mn"
    )


def _build_property_test_pool() -> tuple[list[str | None], list[str]]:
    snapshot = json.loads(unit_manifest.DEFAULT_SNAPSHOT_PATH.read_text(encoding="utf-8"))
    base_strings: list[str] = []
    seen_base: set[str] = set()

    def _add_base(value: str) -> None:
        if value not in seen_base:
            seen_base.add(value)
            base_strings.append(value)

    for key, spec in unit_manifest.UNIT_MANIFEST.items():
        _add_base(key)
        _add_base(spec.primary_abbr)
        _add_base(spec.display_name)
        for abbr in spec.abbreviations:
            _add_base(abbr)
        for name in spec.catalog_names:
            _add_base(name)

    for origin in ("material", "service"):
        for row in snapshot["payload"][origin]:
            _add_base(str(row["abbreviation"]))
            _add_base(str(row["name"]))

    for entry in unit_manifest.HAND_ADDED_SPELLINGS:
        _add_base(entry.spelling)

    for entry in _DECLARED_AMBIGUOUS_SHORT_FORMS:
        _add_base(entry.spelling)

    for pkg_key in sorted(unit_manifest.PACKAGING_KEYS):
        spec = unit_manifest.UNIT_MANIFEST[pkg_key]
        _add_base(spec.primary_abbr)
        _add_base(spec.display_name)
        for abbr in spec.abbreviations:
            _add_base(abbr)

    perturbed: list[str] = ["", "   ", "\t\n"]
    seen_perturbed: set[str] = set(perturbed)

    def _add_perturbed(value: str) -> None:
        if value not in seen_perturbed:
            seen_perturbed.add(value)
            perturbed.append(value)

    for base in base_strings:
        for variant in (
            base,
            base.lower(),
            base.upper(),
            base.title(),
            _strip_accents_local(base),
            unicodedata.normalize("NFD", base),
            f"  {base}  ",
            f"\t{base}\n",
            f"{base}.",
            f"{base},",
            f"({base})",
            f"{base};",
            f"{base}s",
            f"{base}es",
            f"{base} 10",
            f"{base} 1",
            f"{base} 0,00",
            f"{base} azul",
            f"{base} unidade",
            f"{base} ml",
        ):
            _add_perturbed(variant)

    for seed in _PROPERTY_TEST_SEEDS:
        rng = random.Random(seed)
        for _ in range(500):
            length = rng.randint(0, 22)
            raw = "".join(rng.choice(_PROPERTY_FUZZ_ALPHABET) for _ in range(length))
            _add_perturbed(raw)

    all_inputs: list[str | None] = [None, *perturbed]
    return all_inputs, base_strings


_PROPERTY_ALL_INPUTS, _PROPERTY_BASE_STRINGS = _build_property_test_pool()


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


def test_snapshot_path_and_sha256_have_single_source_of_truth():
    import ingestion.management.commands.fetch_unit_catalog as fetch_cmd

    assert fetch_cmd.DEFAULT_SNAPSHOT_PATH is unit_manifest.DEFAULT_SNAPSHOT_PATH
    assert hasattr(unit_manifest, "compute_payload_sha256")
    assert fetch_cmd.compute_payload_sha256 is unit_manifest.compute_payload_sha256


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


def _write_snap(path: Path, snap: dict) -> Path:
    path.write_text(json.dumps(snap), encoding="utf-8")
    return path


def test_manifest_freshness_fails_when_snapshot_tampered(tmp_path: Path, monkeypatch):
    from ingestion.unit_manifest import (
        DEFAULT_SNAPSHOT_PATH,
        ManifestFreshnessError,
        compute_payload_sha256,
        validate_manifest_freshness,
    )

    original = json.loads(DEFAULT_SNAPSHOT_PATH.read_text(encoding="utf-8"))

    # 1. Description mutated WITHOUT updating payload_sha256 (same header digest & keys & specs):
    #    only load_catalog_snapshot's actual_digest != digest check can catch this.
    bad_desc_snap = json.loads(json.dumps(original))
    bad_desc_snap["payload"]["material"][0]["description"] = "TAMPERED DESCRIPTION"
    bad_desc_path = _write_snap(tmp_path / "bad_desc.json", bad_desc_snap)
    with pytest.raises(ManifestFreshnessError):
        validate_manifest_freshness(bad_desc_path)

    # 2. Description mutated AND payload_sha256 recomputed (same keys & specs):
    #    only validate_manifest_freshness's disk_sha256 != PINNED_CATALOG_SHA256 can catch this.
    rehashed_desc_snap = json.loads(json.dumps(bad_desc_snap))
    rehashed_desc_snap["payload_sha256"] = compute_payload_sha256(rehashed_desc_snap["payload"])
    rehashed_desc_path = _write_snap(tmp_path / "rehashed_desc.json", rehashed_desc_snap)
    with pytest.raises(ManifestFreshnessError):
        validate_manifest_freshness(rehashed_desc_path)

    # 3. Existing row's `name` mutated without adding a key (DOSE(S) -> DOSES keeps same keys,
    #    alters catalog_names & reason on CAT:DOSES), both with and without digest recomputed.
    name_snap = json.loads(json.dumps(original))
    for row in name_snap["payload"]["material"]:
        if row["abbreviation"] == "DOSE(S)":
            row["name"] = "DOSES"
            break
    name_no_rehash = _write_snap(tmp_path / "name_no_rehash.json", name_snap)
    with pytest.raises(ManifestFreshnessError):
        validate_manifest_freshness(name_no_rehash)

    name_rehash = json.loads(json.dumps(name_snap))
    name_rehash["payload_sha256"] = compute_payload_sha256(name_rehash["payload"])
    name_rehash_path = _write_snap(tmp_path / "name_rehash.json", name_rehash)
    with pytest.raises(ManifestFreshnessError):
        validate_manifest_freshness(name_rehash_path)

    # Even if PINNED_CATALOG_SHA256 agreed with disk, spec comparison must still reject name drift.
    with monkeypatch.context() as mp:
        mp.setattr(unit_manifest, "PINNED_CATALOG_SHA256", name_rehash["payload_sha256"])
        with pytest.raises(ManifestFreshnessError):
            validate_manifest_freshness(name_rehash_path)

    # 4. Existing row's `active` mutated without adding a key (SER active -> False flips primary
    #    key CAT:SER -> CAT:SER-O), both with and without digest recomputed.
    active_snap = json.loads(json.dumps(original))
    for row in active_snap["payload"]["material"]:
        if row["abbreviation"] == "SER" and row["active"]:
            row["active"] = False
            break
    active_no_rehash = _write_snap(tmp_path / "active_no_rehash.json", active_snap)
    with pytest.raises(ManifestFreshnessError):
        validate_manifest_freshness(active_no_rehash)

    active_rehash = json.loads(json.dumps(active_snap))
    active_rehash["payload_sha256"] = compute_payload_sha256(active_rehash["payload"])
    active_rehash_path = _write_snap(tmp_path / "active_rehash.json", active_rehash)
    with pytest.raises(ManifestFreshnessError):
        validate_manifest_freshness(active_rehash_path)

    # 5. Extra key added AND digest recomputed AND PINNED_CATALOG_SHA256 matched:
    #    only module_keys != disk_keys catches extra keys absent from module_keys.
    extra_key_snap = json.loads(json.dumps(original))
    extra_key_snap["payload"]["service"].append(
        {"abbreviation": "NOVA", "name": "UNIDADE NOVA", "active": True}
    )
    extra_key_snap["payload_sha256"] = compute_payload_sha256(extra_key_snap["payload"])
    extra_key_path = _write_snap(tmp_path / "extra_key.json", extra_key_snap)
    with pytest.raises(ManifestFreshnessError):
        validate_manifest_freshness(extra_key_path)
    with monkeypatch.context() as mp:
        mp.setattr(unit_manifest, "PINNED_CATALOG_SHA256", extra_key_snap["payload_sha256"])
        with pytest.raises(ManifestFreshnessError):
            validate_manifest_freshness(extra_key_path)


def test_manifest_unifies_catalog_synonyms_and_handles_inactive_and_colliding_entries():
    from ingestion.unit_manifest import CATALOG_UNITS
    from ingestion.units import canonicalize_unit

    def _k(s):
        return canonicalize_unit(s).canonical_key

    # Six duplicate material names share canonical keys (bare SER is excluded as ambiguous)
    assert _k("MCL") == _k("MICROL") == "CAT:MCL"
    assert _k("MCI") == _k("MCU") == "CAT:MCI"
    assert _k("P") == _k("PAR") == "CAT:PAR"
    assert _k("SERINGA") == _k("SER-O") == "CAT:SER"
    assert _k("TAB") == _k("TABLE") == "CAT:TAB"
    assert _k("T") == _k("TON") == "CAT:T"

    # Ambiguous short forms map to unrecognized while unambiguous siblings keep their keys
    assert _k("SER") is None
    assert _k("ser.") is None
    assert _k("LT") is None
    assert _k("lt.") is None
    assert _k("PTE") is None
    assert _k("u") is None
    assert _k("unidade (um)") == "CAT:UN"
    assert _k("unidade (u)") == "CAT:UN"
    assert _k("LATA") == _k("LTA") == _k("LAT") == "CAT:LT"
    assert _k("LTS") == "CAT:L"
    assert _k("POTE") == "CAT:POTE"
    assert _k("PACOTE") == "CAT:PCT"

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


# Catalog abbreviations blocked by measured PNCP ambiguity before this expansion
# (AMBIGUOUS_SHORT_FORMS held 'ser' and 'lt' already). Rule (c) keeps them unrecognized;
# every other non-colliding catalog abbreviation and name must resolve to its catalog key.
_PRE_EXPANSION_BLOCKED_CATALOG_ABBREVIATIONS = frozenset({"ser", "lt"})


def test_golden_catalog_abbreviations_and_names_resolve_to_their_catalog_key():
    from ingestion.units import canonicalize_unit

    snapshot = unit_manifest.load_catalog_snapshot(unit_manifest.DEFAULT_SNAPSHOT_PATH)
    specs, colliding = unit_manifest.derive_catalog_keys(snapshot)

    checked_abbreviations = 0
    checked_names = 0
    for key, spec in specs.items():
        for abbr in spec.abbreviations:
            folded = unit_manifest._fold_catalog_text(abbr)
            if folded in colliding or folded in _PRE_EXPANSION_BLOCKED_CATALOG_ABBREVIATIONS:
                continue
            assert canonicalize_unit(abbr).canonical_key == key, abbr
            checked_abbreviations += 1
        for name in spec.catalog_names:
            assert canonicalize_unit(name).canonical_key == key, name
            checked_names += 1

    assert checked_abbreviations > 0
    assert checked_names > 0
    for spelling in _PRE_EXPANSION_BLOCKED_CATALOG_ABBREVIATIONS:
        assert canonicalize_unit(spelling).canonical_key is None, spelling


_PRE_EXPANSION_PROJECT_KEYS = frozenset({"PROJ:SERVICO", "PROJ:KIT", "PROJ:DIARIA"})
_EXPANSION_PROJECT_KEYS = frozenset(
    {
        "PROJ:PORCENTAGEM",
        "PROJ:PESSOA",
        "PROJ:KM2",
        "PROJ:HORA_MAQUINA",
        "PROJ:HECTARE",
        "PROJ:SEMANA",
        "PROJ:KWH",
        "PROJ:DECILITRO",
        "PROJ:CUBA",
        "PROJ:DIA_HOMEM",
        "PROJ:KILOLITRO",
        "PROJ:CALORIA",
        "PROJ:SEGUNDO",
        "PROJ:DECIGRAMA",
        "PROJ:DECIBEL",
        "PROJ:GRAU_FAHRENHEIT",
        "PROJ:HORA_TRATOR",
        "PROJ:CENTIGRAMA",
        "PROJ:DECIMETRO",
        "PROJ:HECTOMETRO",
        "PROJ:COULOMB",
        "PROJ:GRAU_CELSIUS",
        "PROJ:MEGAGRAMA",
        "PROJ:GIGAWATT_HORA",
        "PROJ:HECTOLITRO",
        "PROJ:HERTZ",
        "PROJ:MEGA_HERTZ",
        "PROJ:PARTE_POR_MILHAO",
        "PROJ:QUILO_HERTZ",
        "PROJ:QUILOWATT",
        "PROJ:ROTACAO_POR_MINUTO",
        "PROJ:ROTACAO_POR_SEGUNDO",
    }
)


def test_expansion_project_keys_are_in_manifest_and_display_names_resolve_to_them():
    from ingestion.units import canonicalize_unit

    # Pins the expansion's project keys: an unlisted new key or a missing one fails here.
    assert set(unit_manifest.PROJECT_UNITS) - _PRE_EXPANSION_PROJECT_KEYS == _EXPANSION_PROJECT_KEYS
    assert set(unit_manifest.UNIT_MANIFEST) >= _EXPANSION_PROJECT_KEYS
    for key in sorted(_EXPANSION_PROJECT_KEYS):
        display_name = unit_manifest.UNIT_MANIFEST[key].display_name
        assert canonicalize_unit(display_name).canonical_key == key, display_name


def test_manifest_hand_added_spellings_and_project_keys_have_reasons_and_isolation():
    from ingestion.unit_manifest import (
        CATALOG_KEY_SOURCE,
        CATALOG_UNITS,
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

    assert len(HAND_ADDED_SPELLINGS) == len(_EXPECTED_HAND_ADDED_SPELLINGS)
    assert {(e.spelling, e.target_key) for e in HAND_ADDED_SPELLINGS} == set(
        _EXPECTED_HAND_ADDED_SPELLINGS
    )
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
    assert not units_equal("%", "perc desconto")
    assert not units_equal("caloria", "kcal")
    assert not units_equal("semana", "diária")
    assert not units_equal("semana", "dia")
    assert not units_equal("hora-máquina", "hora")
    assert not units_equal("kilolitro", "quilograma")
    assert not units_equal("quilowatt", "watt")
    assert not units_equal("quilowatt-hora", "watt por hora")
    assert units_equal("serviço", "sv")
    assert units_equal("kit", "kt")
    assert units_equal("diária", "diaria")


@pytest.mark.parametrize(
    ("spelling", "target_key"),
    _EXPECTED_HAND_ADDED_SPELLINGS,
    ids=lambda val: val if isinstance(val, str) else "",
)
def test_every_hand_added_spelling_resolves_to_declared_key(spelling, target_key):
    from ingestion.units import canonicalize_unit

    declared = {entry.spelling: entry for entry in HAND_ADDED_SPELLINGS}
    assert spelling in declared
    assert declared[spelling].target_key == target_key
    assert declared[spelling].reason.strip()

    res = canonicalize_unit(spelling)
    assert res.canonical_key == target_key
    assert res.classification == target_key


def test_ambiguous_short_forms_declaration_includes_required_entries():
    declared = getattr(unit_manifest, "AMBIGUOUS_SHORT_FORMS", ())
    assert declared, "AMBIGUOUS_SHORT_FORMS must be declared in ingestion.unit_manifest"
    spellings = {entry.spelling for entry in declared}
    assert {
        "tb",
        "ser",
        "lt",
        "pte",
        "ha",
        "sem",
        "hm",
        "h/m",
        "pes",
        "dl",
        "cub",
        "dh",
        "h/d",
        "s",
    } <= spellings
    for entry in declared:
        assert entry.reason.strip()


@pytest.mark.parametrize(
    "entry",
    _DECLARED_AMBIGUOUS_SHORT_FORMS,
    ids=lambda entry: entry.spelling,
)
def test_every_declared_ambiguous_short_form_is_unrecognized(entry):
    from ingestion.units import UNRECOGNIZED_UNIT, canonicalize_unit

    assert entry.reason.strip()
    for variant in (
        entry.spelling,
        entry.spelling.upper(),
        f"{entry.spelling}.",
        f"({entry.spelling})",
        f"{entry.spelling} 10",
    ):
        res = canonicalize_unit(variant)
        assert res.canonical_key is None
        assert res.classification == UNRECOGNIZED_UNIT
        assert res.key_source is None


@pytest.mark.parametrize(
    ("raw_spelling", "expected_key"),
    [
        # Catalog HOMEM/HORA expansions
        ("hora-homem", "CAT:HOMEM/H"),
        ("HORA HOMEM", "CAT:HOMEM/H"),
        ("homem-hora", "CAT:HOMEM/H"),
        ("homem hora", "CAT:HOMEM/H"),
        ("hora/homem", "CAT:HOMEM/H"),
        ("h/homem", "CAT:HOMEM/H"),
        ("hr/homem", "CAT:HOMEM/H"),
        ("(hr/homem)", "CAT:HOMEM/H"),
        ("hora/homem (hr/homem)", "CAT:HOMEM/H"),
        ("horas/homem", "CAT:HOMEM/H"),
        ("H/H", "CAT:HOMEM/H"),
        ("hh", "CAT:HOMEM/H"),
        ("1 HH", "CAT:HOMEM/H"),
        ("hora/homem (h/h)", "CAT:HOMEM/H"),
        ("HHT", "CAT:HOMEM/H"),
        ("HORAS HOMENS TRABALHADAS (HHT)", "CAT:HOMEM/H"),
        # Porcentagem
        ("%", "PROJ:PORCENTAGEM"),
        ("(%)", "PROJ:PORCENTAGEM"),
        ("Percentual", "PROJ:PORCENTAGEM"),
        ("porcentagem", "PROJ:PORCENTAGEM"),
        ("porcentagens", "PROJ:PORCENTAGEM"),
        ("porcentage", "PROJ:PORCENTAGEM"),
        ("perc", "PROJ:PORCENTAGEM"),
        ("por cento", "PROJ:PORCENTAGEM"),
        ("porcento", "PROJ:PORCENTAGEM"),
        ("percentagem", "PROJ:PORCENTAGEM"),
        ("percent", "PROJ:PORCENTAGEM"),
        # Pessoa
        ("pessoa", "PROJ:PESSOA"),
        ("pessoas", "PROJ:PESSOA"),
        ("pess", "PROJ:PESSOA"),
        # Quilômetro quadrado
        ("quilômetro quadrado", "PROJ:KM2"),
        ("quilometros quadrados", "PROJ:KM2"),
        ("kilometro quadrado", "PROJ:KM2"),
        ("km²", "PROJ:KM2"),
        ("km2", "PROJ:KM2"),
        ("KM² (KM²)", "PROJ:KM2"),
        ("QUILÔMETRO QUADRADO (KM2)", "PROJ:KM2"),
        # Hora-máquina
        ("hora-máquina", "PROJ:HORA_MAQUINA"),
        ("hora máquina", "PROJ:HORA_MAQUINA"),
        ("horas maquina", "PROJ:HORA_MAQUINA"),
        ("hora/máquina", "PROJ:HORA_MAQUINA"),
        ("horas/máquina", "PROJ:HORA_MAQUINA"),
        ("horas/maquinas", "PROJ:HORA_MAQUINA"),
        ("horamaquina", "PROJ:HORA_MAQUINA"),
        ("HORA MÁQUINA (HM)", "PROJ:HORA_MAQUINA"),
        # Hectare
        ("hectare", "PROJ:HECTARE"),
        ("hectares", "PROJ:HECTARE"),
        ("hectar", "PROJ:HECTARE"),
        ("hect", "PROJ:HECTARE"),
        ("hec", "PROJ:HECTARE"),
        ("hectare (ha)", "PROJ:HECTARE"),
        ("hectare (há)", "PROJ:HECTARE"),
        ("hectares (hect)", "PROJ:HECTARE"),
        # Semana
        ("semana", "PROJ:SEMANA"),
        ("semanas", "PROJ:SEMANA"),
        ("semana (semana)", "PROJ:SEMANA"),
        ("SEMANAL", "PROJ:SEMANA"),
        # Quilowatt-hora
        ("quilowatt-hora", "PROJ:KWH"),
        ("quilowatt hora", "PROJ:KWH"),
        ("kilowatt-hora", "PROJ:KWH"),
        ("kilowatts hora", "PROJ:KWH"),
        ("kwh", "PROJ:KWH"),
        ("kw/h", "PROJ:KWH"),
        # Decilitro, cuba, dia-homem
        ("decilitro", "PROJ:DECILITRO"),
        ("decilitros", "PROJ:DECILITRO"),
        ("DECILITRO (DL)", "PROJ:DECILITRO"),
        ("cuba", "PROJ:CUBA"),
        ("cubas", "PROJ:CUBA"),
        ("dia-homem", "PROJ:DIA_HOMEM"),
        ("homem/dia", "PROJ:DIA_HOMEM"),
        ("homem-dia", "PROJ:DIA_HOMEM"),
        # Low-count units added by explicit spelling rule
        ("kilolitro", "PROJ:KILOLITRO"),
        ("quilolitro", "PROJ:KILOLITRO"),
        ("caloria", "PROJ:CALORIA"),
        ("calorias", "PROJ:CALORIA"),
        ("segundo", "PROJ:SEGUNDO"),
        ("segundos", "PROJ:SEGUNDO"),
        ("decigrama", "PROJ:DECIGRAMA"),
        ("decigramas", "PROJ:DECIGRAMA"),
        ("decibel", "PROJ:DECIBEL"),
        ("decibéis", "PROJ:DECIBEL"),
        ("grau Fahrenheit", "PROJ:GRAU_FAHRENHEIT"),
        ("graus fahrenheit", "PROJ:GRAU_FAHRENHEIT"),
        ("fahrenheit", "PROJ:GRAU_FAHRENHEIT"),
        # Zero-count and collision-only units
        ("hora-trator", "PROJ:HORA_TRATOR"),
        ("centigrama", "PROJ:CENTIGRAMA"),
        ("centigramas", "PROJ:CENTIGRAMA"),
        ("decímetro", "PROJ:DECIMETRO"),
        ("decimetros", "PROJ:DECIMETRO"),
        ("hectômetro", "PROJ:HECTOMETRO"),
        ("hectometros", "PROJ:HECTOMETRO"),
        ("coulomb", "PROJ:COULOMB"),
        ("coulombs", "PROJ:COULOMB"),
        ("grau Celsius", "PROJ:GRAU_CELSIUS"),
        ("graus celsius", "PROJ:GRAU_CELSIUS"),
        ("megagrama", "PROJ:MEGAGRAMA"),
        ("megagramas", "PROJ:MEGAGRAMA"),
        ("gigawatt-hora", "PROJ:GIGAWATT_HORA"),
        ("gwh", "PROJ:GIGAWATT_HORA"),
        ("hectolitro", "PROJ:HECTOLITRO"),
        ("hectolitros", "PROJ:HECTOLITRO"),
        ("hertz", "PROJ:HERTZ"),
        ("hz", "PROJ:HERTZ"),
        ("mega-hertz", "PROJ:MEGA_HERTZ"),
        ("megahertz", "PROJ:MEGA_HERTZ"),
        ("mhz", "PROJ:MEGA_HERTZ"),
        ("parte por milhão", "PROJ:PARTE_POR_MILHAO"),
        ("partes por milhão", "PROJ:PARTE_POR_MILHAO"),
        ("ppm", "PROJ:PARTE_POR_MILHAO"),
        ("quilo-hertz", "PROJ:QUILO_HERTZ"),
        ("quilohertz", "PROJ:QUILO_HERTZ"),
        ("kilohertz", "PROJ:QUILO_HERTZ"),
        ("khz", "PROJ:QUILO_HERTZ"),
        ("quilowatt", "PROJ:QUILOWATT"),
        ("quilowatts", "PROJ:QUILOWATT"),
        ("rotação por minuto", "PROJ:ROTACAO_POR_MINUTO"),
        ("rotações por minuto", "PROJ:ROTACAO_POR_MINUTO"),
        ("rpm", "PROJ:ROTACAO_POR_MINUTO"),
        ("rotação por segundo", "PROJ:ROTACAO_POR_SEGUNDO"),
        ("rotações por segundo", "PROJ:ROTACAO_POR_SEGUNDO"),
    ],
)
def test_expanded_unit_vocabulary_spellings_resolve_to_intended_key(raw_spelling, expected_key):
    from ingestion.units import canonicalize_unit

    res = canonicalize_unit(raw_spelling)
    assert res.canonical_key == expected_key
    assert res.classification == expected_key


def test_expanded_vocabulary_preserves_collisions_and_skips_ambiguous_forms():
    from ingestion.units import canonicalize_unit, units_equal

    # Existing catalog mappings remain unchanged
    assert canonicalize_unit("kl").canonical_key == "CAT:KG"
    assert canonicalize_unit("c").canonical_key == "CAT:C"
    assert canonicalize_unit("mg").canonical_key == "CAT:MG"
    assert canonicalize_unit("f").canonical_key == "CAT:F"

    # Unmapped / excluded short forms and colliding abbreviations stay unrecognized
    for unmapped in (
        "ha",
        "sem",
        "hm",
        "hm (hm)",
        "pes",
        "pés",
        "dl",
        "cub",
        "dh",
        "h/d",
        "s",
        "s.",
        "seg",
        "h/horas",
        "ht",
        "h/t",
        "cg",
        "dm",
        "dg",
        "db",
        "hl",
        "kwp",
        "rps",
        "cal",
        "seman",
        "SEMAN",
        "h/m",
        "H/M",
    ):
        assert canonicalize_unit(unmapped).canonical_key is None, unmapped

    # Equivalence within expanded units and non-equivalence across boundaries
    assert units_equal("hora-homem", "homem/hora")
    assert units_equal("h/h", "hh")
    assert units_equal("hht", "homem/h")
    assert units_equal("%", "percentual")
    assert units_equal("porcentagem", "por cento")
    assert units_equal("km²", "quilômetro quadrado")
    assert units_equal("semana", "semanal")
    assert not units_equal("seman", "semana")
    assert units_equal("hora-máquina", "hora máquina (hm)")
    assert units_equal("hectare", "hectare (ha)")
    assert units_equal("rpm", "rotação por minuto")
    assert units_equal("hz", "hertz")

    assert not units_equal("pes", "pé")
    assert not units_equal("pes", "pessoa")
    assert not units_equal("ha", "hectare")
    assert not units_equal("sem", "semana")
    assert not units_equal("hm", "hora-máquina")
    assert not units_equal("h/m", "hora-máquina")
    assert not units_equal("hm", "hectômetro")
    assert not units_equal("dl", "decilitro")
    assert not units_equal("cub", "cuba")
    assert not units_equal("cub", "m³")
    assert not units_equal("dh", "dia-homem")
    assert not units_equal("h/d", "dia-homem")
    assert not units_equal("s", "segundo")
    assert not units_equal("kl", "kilolitro")


def test_packaging_keys_audit_and_manifest_integrity_validation(monkeypatch):
    from ingestion.unit_manifest import (
        CATALOG_UNITS,
        PACKAGING_KEYS,
        ManifestFreshnessError,
    )
    from ingestion.units import canonicalize_unit, units_equal

    # Every packaging key must be a derived catalog key
    assert set(PACKAGING_KEYS) <= set(CATALOG_UNITS)
    for non_packaging in (
        "CAT:LOTE",
        "PROJ:KIT",
        "PROJ:CUBA",
        "CAT:FL",
        "CAT:CH",
        "CAT:CT",
        "CAT:COL",
    ):
        assert non_packaging not in PACKAGING_KEYS

    # Lot identifiers are not packaging content
    assert canonicalize_unit("LOTE 01").canonical_key is None
    assert canonicalize_unit("LOTE 02").canonical_key is None
    assert not units_equal("LOTE 01", "LOTE 02")
    assert units_equal("LOTE 01", "lote 01")
    assert canonicalize_unit("lote").canonical_key == "CAT:LOTE"

    # Packaging content requires numeric quantity (pattern 4 requires remainder[0].isdigit())
    for non_numeric_packaging in ("frasco azul", "caixa grande", "embalagem pequena", "saco verde"):
        res = canonicalize_unit(non_numeric_packaging)
        assert res.canonical_key is None
        assert res.packaging_content is None

    # fl. 5 ml (flaconete shorthand) must not falsely resolve to CAT:FL (FOLHA)
    assert canonicalize_unit("fl. 5 ml.").canonical_key is None

    # Integrity validation rejects non-catalog keys in PACKAGING_KEYS
    monkeypatch.setattr(unit_manifest, "PACKAGING_KEYS", frozenset({"PROJ:KIT"}))
    with pytest.raises(ManifestFreshnessError):
        unit_manifest._validate_manifest_integrity()

    monkeypatch.setattr(unit_manifest, "PACKAGING_KEYS", frozenset({"CAT:DOES_NOT_EXIST"}))
    with pytest.raises(ManifestFreshnessError):
        unit_manifest._validate_manifest_integrity()


def test_manifest_integrity_rejects_blocked_spellings_in_project_abbreviations(monkeypatch):
    from dataclasses import replace

    from ingestion.unit_manifest import ManifestFreshnessError

    spec = unit_manifest.PROJECT_UNITS["PROJ:KWH"]
    # 'sem' and 'h/m' are declared ambiguous; 'tb' is a colliding catalog abbreviation.
    # Each would be silently dropped by _register, so the manifest must refuse it.
    for blocked in ("sem", "h/m", "tb"):
        monkeypatch.setitem(
            unit_manifest.PROJECT_UNITS,
            "PROJ:KWH",
            replace(spec, abbreviations=(*spec.abbreviations, blocked)),
        )
        with pytest.raises(ManifestFreshnessError, match=blocked):
            unit_manifest._validate_manifest_integrity()

    monkeypatch.setitem(unit_manifest.PROJECT_UNITS, "PROJ:KWH", spec)
    unit_manifest._validate_manifest_integrity()


def test_canonicalize_unit_uses_lru_cache():
    from ingestion.units import canonicalize_unit

    assert hasattr(canonicalize_unit, "cache_info")
    assert hasattr(canonicalize_unit, "cache_clear")
    canonicalize_unit.cache_clear()

    first = canonicalize_unit("  CAIXA 100 UN  ")
    second = canonicalize_unit("  CAIXA 100 UN  ")
    assert first is second
    info = canonicalize_unit.cache_info()
    assert info.hits >= 1


def test_canonicalize_result_is_immutable_and_explicit_on_unrecognized():
    from ingestion.units import UNRECOGNIZED_UNIT, canonicalize_unit

    res = canonicalize_unit("CAIXA 100 UN")
    with pytest.raises(FrozenInstanceError):
        res.canonical_key = "CAT:UN"  # type: ignore[misc]

    assert canonicalize_unit("%").canonical_key == "PROJ:PORCENTAGEM"

    for raw in [None, "", "   ", "-", "sem unidade de fornecimento", "desconhecida xyz"]:
        unrec = canonicalize_unit(raw)
        assert unrec.canonical_key is None
        assert unrec.classification == UNRECOGNIZED_UNIT
        assert unrec.key_source is None


def test_unrecognized_spellings_equal_only_when_normalized_identical():
    from ingestion.units import canonicalize_unit, units_equal

    # Different unrecognized spellings never compare equal
    for a, b in [
        ("cp", "pt"),
        ("tb", "lt"),
        ("ser", "pte"),
        ("ser", "SER."),
        ("lt", "lt."),
        ("lote 01", "lote 02"),
        ("desconhecida alpha", "desconhecida beta"),
    ]:
        assert canonicalize_unit(a).canonical_key is None
        assert canonicalize_unit(b).canonical_key is None
        assert not units_equal(a, b)

    # Identical unrecognized spellings (under normalize_unit) stay equal by monotonicity
    for a, b in [
        ("cp", "CP"),
        ("  pt  ", "pt"),
        ("TB", "tb"),
        ("ser", "  SER  "),
        ("lt.", "  LT. "),
        ("pte", "PTE"),
        ("lote 01", "LOTE 01"),
        (None, ""),
    ]:
        assert canonicalize_unit(a).canonical_key is None
        assert canonicalize_unit(b).canonical_key is None
        assert units_equal(a, b)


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
        ("unidade (um)", "UN", True),
        ("unidade (u)", "UN", True),
        ("u", "UN", False),
        ("serviço (ser)", "SERVICO", True),
        ("serviço (ser)", "SERINGA", False),
        ("caixa (un)", "UN", False),
        ("caixa (un)", "CX", False),
        # Ambiguous short forms isolated from unrelated targets
        ("ser", "seringa", False),
        ("ser.", "seringa", False),
        ("ser", "serviço", False),
        ("ser 10", "seringa", False),
        ("lt", "lata", False),
        ("lt.", "lata", False),
        ("lt", "litro", False),
        ("lt.", "lts", False),
        ("lt 900", "lata", False),
        ("lta", "lata", True),
        ("lat", "lata", True),
        ("pte", "pacote", False),
        ("pte", "pote", False),
        ("LOTE 01", "LOTE 02", False),
        ("LOTE 01", "lote 01", True),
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
        # Packaging content extraction
        ("seringa 10 ml", "seringa", True),
        ("lata 18,00 l", "lata", True),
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


def test_sweep_guard_property_every_string_maps_to_manifest_or_unrecognized():
    from ingestion.unit_manifest import UNIT_MANIFEST
    from ingestion.units import UNRECOGNIZED_UNIT, canonicalize_unit

    assert len(_PROPERTY_ALL_INPUTS) > 5000
    recognized = 0
    unrecognized = 0
    for raw in _PROPERTY_ALL_INPUTS:
        res = canonicalize_unit(raw)
        if res.canonical_key is not None:
            assert res.canonical_key in UNIT_MANIFEST
            assert res.classification == res.canonical_key
            assert res.key_source == UNIT_MANIFEST[res.canonical_key].source
            recognized += 1
        else:
            assert res.classification == UNRECOGNIZED_UNIT
            assert res.key_source is None
            unrecognized += 1

    assert recognized > 0 and unrecognized > 0


def test_units_equal_monotonicity_and_symmetry_property():
    from ingestion.units import canonicalize_unit, units_equal

    pairs: list[tuple[str | None, str | None]] = []
    for seed in _PROPERTY_TEST_SEEDS:
        rng = random.Random(seed)
        for _ in range(1500):
            pairs.append((rng.choice(_PROPERTY_ALL_INPUTS), rng.choice(_PROPERTY_ALL_INPUTS)))

    for idx in range(0, min(len(_PROPERTY_ALL_INPUTS) - 1, 1500), 3):
        pairs.append((_PROPERTY_ALL_INPUTS[idx], _PROPERTY_ALL_INPUTS[idx + 1]))

    for unit_a, unit_b in pairs:
        assert units_equal(unit_a, unit_a) is True
        assert units_equal(unit_a, unit_b) is units_equal(unit_b, unit_a)

        if normalize_unit(unit_a) == normalize_unit(unit_b):
            assert units_equal(unit_a, unit_b) is True

        res_a = canonicalize_unit(unit_a)
        res_b = canonicalize_unit(unit_b)
        if res_a.canonical_key is None and res_b.canonical_key is None:
            assert units_equal(unit_a, unit_b) is (normalize_unit(unit_a) == normalize_unit(unit_b))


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
