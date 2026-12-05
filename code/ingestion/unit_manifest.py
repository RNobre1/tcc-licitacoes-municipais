"""Single-source closed vocabulary manifest derived from Compras.gov.br catalogs."""

from __future__ import annotations

import hashlib
import json
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_SNAPSHOT_PATH = Path(__file__).resolve().parent / "unit_catalog_snapshot.json"
PINNED_CATALOG_SHA256 = "bc11327b1fc54dbbc7633521a39b06e280d8b6f3a2bc891b0194d7680c188f42"

CATALOG_KEY_SOURCE = "catalog"
PROJECT_KEY_SOURCE = "project"


class ManifestFreshnessError(RuntimeError):
    """Raised when the catalog snapshot on disk disagrees with the pinned manifest."""


@dataclass(frozen=True, slots=True)
class CanonicalUnitSpec:
    """Definition of one canonical supply unit in the closed vocabulary."""

    key: str
    source: str
    primary_abbr: str
    display_name: str
    abbreviations: tuple[str, ...]
    catalog_names: tuple[str, ...]
    catalog_origins: tuple[str, ...]
    reason: str


@dataclass(frozen=True, slots=True)
class HandAddedSpelling:
    """A free-text PNCP spelling explicitly mapped to a manifest key with a reason."""

    spelling: str
    target_key: str
    reason: str


@dataclass(frozen=True, slots=True)
class AmbiguousSpelling:
    """An ambiguous short spelling explicitly excluded from closed-vocabulary mapping."""

    spelling: str
    reason: str


def compute_payload_sha256(payload: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hex digest of the catalog payload."""
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _fold_catalog_text(raw_text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", str(raw_text).strip().casefold())
    without_accents = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(without_accents.split())


def _canonical_catalog_name_group(raw_name: str) -> str:
    folded = _fold_catalog_text(raw_name).strip("()")
    aliases = {
        "dose": "doses",
        "doses": "doses",
        "kilograma": "quilograma",
        "metro linear": "metro",
        "mes / meses": "mes",
        "minuto": "minutos",
        "mililit": "mililitro",
    }
    return aliases.get(folded, folded)


def load_catalog_snapshot(snapshot_path: Path | None = None) -> dict[str, Any]:
    """Read and validate JSON structure and payload digest of a catalog snapshot file."""
    target_path = Path(snapshot_path) if snapshot_path is not None else DEFAULT_SNAPSHOT_PATH
    if not target_path.is_file():
        raise ManifestFreshnessError(f"Catalog snapshot file is missing: {target_path}")
    try:
        data = json.loads(target_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ManifestFreshnessError(
            f"Catalog snapshot file is unreadable JSON: {target_path}"
        ) from exc

    if not isinstance(data, dict):
        raise ManifestFreshnessError(f"Catalog snapshot root must be a JSON object: {target_path}")
    payload = data.get("payload")
    digest = data.get("payload_sha256")
    if (
        not isinstance(payload, dict)
        or not isinstance(payload.get("material"), list)
        or not isinstance(payload.get("service"), list)
        or not isinstance(digest, str)
    ):
        raise ManifestFreshnessError(f"Catalog snapshot has invalid schema: {target_path}")

    actual_digest = compute_payload_sha256(payload)
    if actual_digest != digest:
        raise ManifestFreshnessError(
            f"Catalog snapshot payload_sha256 mismatch in {target_path}: "
            f"header={digest} actual={actual_digest}"
        )
    return data


def derive_catalog_keys(
    snapshot: dict[str, Any],
) -> tuple[dict[str, CanonicalUnitSpec], frozenset[str]]:
    """Derive canonical catalog keys, synonym unifications, and colliding abbreviations."""
    payload = snapshot["payload"]
    entries: list[tuple[str, str, str, bool]] = []
    for origin in ("material", "service"):
        for row in payload[origin]:
            abbr = " ".join(str(row["abbreviation"]).split())
            name = " ".join(str(row["name"]).split())
            active = bool(row["active"])
            entries.append((origin, abbr, name, active))

    groups: dict[str, list[tuple[str, str, str, bool]]] = {}
    for entry in entries:
        _, _, name, _ = entry
        group_name = _canonical_catalog_name_group(name)
        groups.setdefault(group_name, []).append(entry)

    groups_by_folded_abbr: dict[str, set[str]] = {}
    for group_name, group_entries in groups.items():
        for _, abbr, _, _ in group_entries:
            groups_by_folded_abbr.setdefault(_fold_catalog_text(abbr), set()).add(group_name)

    colliding_abbrs = frozenset(
        folded_abbr
        for folded_abbr, group_names in groups_by_folded_abbr.items()
        if len(group_names) > 1
    )

    specs: dict[str, CanonicalUnitSpec] = {}
    for group_name in sorted(groups):
        group_entries = groups[group_name]
        sorted_entries = sorted(
            group_entries,
            key=lambda item: (
                not item[3],
                len(item[1]) == 1 and any(len(other[1]) > 1 for other in group_entries),
                item[1],
                item[0],
            ),
        )
        primary_origin, primary_abbr, primary_name, _ = sorted_entries[0]
        folded_primary_abbr = _fold_catalog_text(primary_abbr)
        if folded_primary_abbr in colliding_abbrs:
            origin_code = "MAT" if primary_origin == "material" else "SRV"
            key = f"CAT:{origin_code}:{primary_abbr}"
        else:
            key = f"CAT:{primary_abbr}"

        if key in specs:
            raise ManifestFreshnessError(f"Duplicate derived catalog key: {key}")

        abbrs = tuple(sorted({item[1] for item in group_entries}))
        names = tuple(sorted({item[2] for item in group_entries}))
        origins = tuple(sorted({item[0] for item in group_entries}))
        reason = (
            f"Derived from Compras.gov.br snapshot ({', '.join(origins)}): "
            f"abbreviations={list(abbrs)} names={list(names)}"
        )
        specs[key] = CanonicalUnitSpec(
            key=key,
            source=CATALOG_KEY_SOURCE,
            primary_abbr=primary_abbr,
            display_name=primary_name,
            abbreviations=abbrs,
            catalog_names=names,
            catalog_origins=origins,
            reason=reason,
        )

    return specs, colliding_abbrs


_CATALOG_SNAPSHOT = load_catalog_snapshot(DEFAULT_SNAPSHOT_PATH)
CATALOG_UNITS, COLLIDING_CATALOG_ABBREVIATIONS = derive_catalog_keys(_CATALOG_SNAPSHOT)
CATALOG_SNAPSHOT_SHA256: str = _CATALOG_SNAPSHOT["payload_sha256"]

PROJECT_UNITS: dict[str, CanonicalUnitSpec] = {
    "PROJ:SERVICO": CanonicalUnitSpec(
        key="PROJ:SERVICO",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="SERVICO",
        display_name="SERVIÇO",
        abbreviations=("SERVICO", "SV", "SERV", "SRV"),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Spellings of service-as-unit (serviço); Compras.gov.br CATSER has no SERVIÇO key "
            "(only UN and OUTRAS), so it stays a separate project key pending expert review."
        ),
    ),
    "PROJ:KIT": CanonicalUnitSpec(
        key="PROJ:KIT",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="KIT",
        display_name="KIT",
        abbreviations=("KIT", "KT"),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Spellings of kit; absent from Compras.gov.br catalog and kept separate from "
            "CAT:CJ (CONJUNTO) pending expert review."
        ),
    ),
    "PROJ:DIARIA": CanonicalUnitSpec(
        key="PROJ:DIARIA",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="DIARIA",
        display_name="DIÁRIA",
        abbreviations=("DIARIA",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Spellings of diária (per-diem allowance); absent from Compras.gov.br catalog and "
            "kept separate from CAT:D (DIA) pending expert review."
        ),
    ),
}

UNIT_MANIFEST: dict[str, CanonicalUnitSpec] = {**CATALOG_UNITS, **PROJECT_UNITS}

AMBIGUOUS_SHORT_FORMS: tuple[AmbiguousSpelling, ...] = (
    AmbiguousSpelling(
        "tb",
        "Catalog abbreviation collision between TAMBOR (CAT:MAT:TB) and TERABYTE (CAT:SRV:TB); "
        "bare 'tb' is unrecognized.",
    ),
    AmbiguousSpelling(
        "ser",
        "Ambiguous short form in PNCP items (48.0% serviço vs 2.3% seringa across 15,926 items); "
        "keep CAT:SER for unambiguous spellings ('seringa', 'ser-o') and PROJ:SERVICO for "
        "'servico (ser)'.",
    ),
    AmbiguousSpelling(
        "lt",
        "Ambiguous short form in PNCP items (25.0% explicit litro and 65.2% liquid/fuel vs "
        "10.0% lata across 23,066 items); keep CAT:LT for 'lata', 'lta', 'lat' and CAT:L for "
        "'lts' (83.8% liquid/litro vs 0.4% lata-only).",
    ),
    AmbiguousSpelling(
        "pte",
        "Ambiguous short form in PNCP items (31.7% pote vs 13.5% pacote); removed from "
        "HAND_ADDED_SPELLINGS so bare 'pte' is unrecognized.",
    ),
)

HAND_ADDED_SPELLINGS: tuple[HandAddedSpelling, ...] = (
    # UNIDADE (CAT:UN)
    HandAddedSpelling("und", "CAT:UN", "Standard Brazilian PNCP abbreviation for UNIDADE."),
    HandAddedSpelling("unid", "CAT:UN", "Standard Brazilian PNCP abbreviation for UNIDADE."),
    HandAddedSpelling("uni", "CAT:UN", "Common PNCP abbreviation/truncation for UNIDADE."),
    HandAddedSpelling("ud", "CAT:UN", "Common PNCP abbreviation for UNIDADE."),
    HandAddedSpelling("unit", "CAT:UN", "Abbreviation of unitário/unidade observed in PNCP."),
    HandAddedSpelling("unitario", "CAT:UN", "Portuguese adjective form used for UNIDADE in PNCP."),
    HandAddedSpelling(
        "unidad", "CAT:UN", "30-char/truncated spelling of UNIDADE observed in PNCP."
    ),
    HandAddedSpelling("unida", "CAT:UN", "Truncated spelling of UNIDADE observed in PNCP."),
    HandAddedSpelling(
        "unidade (um)",
        "CAT:UN",
        "Unambiguous PNCP variant of UNIDADE ('unidade (um)'); bare 'u'/'um' stay excluded.",
    ),
    HandAddedSpelling(
        "unidade (u)",
        "CAT:UN",
        "Unambiguous PNCP variant of UNIDADE ('unidade (u)'); bare 'u' stays unrecognized.",
    ),
    # CAIXA (CAT:CX)
    HandAddedSpelling("cxa", "CAT:CX", "Common PNCP abbreviation for CAIXA."),
    HandAddedSpelling("cai", "CAT:CX", "Common PNCP truncation for CAIXA."),
    HandAddedSpelling("cax", "CAT:CX", "Variant PNCP abbreviation for CAIXA."),
    HandAddedSpelling("cxs", "CAT:CX", "Plural PNCP abbreviation for CAIXAS."),
    # QUILOGRAMA (CAT:KG)
    HandAddedSpelling("quilo", "CAT:KG", "Everyday Portuguese short form of QUILOGRAMA."),
    HandAddedSpelling("kilo", "CAT:KG", "Common PNCP short form of KILOGRAMA/QUILOGRAMA."),
    HandAddedSpelling("klg", "CAT:KG", "PNCP abbreviation for QUILOGRAMA."),
    HandAddedSpelling("kl", "CAT:KG", "PNCP abbreviation for KILO/QUILOGRAMA (not kilolitro)."),
    HandAddedSpelling("kgs", "CAT:KG", "Plural PNCP abbreviation for QUILOGRAMAS."),
    # PEÇA (CAT:PC)
    HandAddedSpelling("pca", "CAT:PC", "ASCII abbreviation of PEÇA without cedilla."),
    HandAddedSpelling("pec", "CAT:PC", "Common PNCP truncation for PEÇA."),
    HandAddedSpelling("pcs", "CAT:PC", "Plural PNCP abbreviation for PEÇAS."),
    # PACOTE (CAT:PCT)
    HandAddedSpelling("pac", "CAT:PCT", "Common PNCP abbreviation for PACOTE."),
    HandAddedSpelling("pacot", "CAT:PCT", "Truncated spelling of PACOTE observed in PNCP."),
    HandAddedSpelling("pcte", "CAT:PCT", "Variant PNCP abbreviation for PACOTE."),
    # FRASCO (CAT:FR)
    HandAddedSpelling("frs", "CAT:FR", "Common PNCP abbreviation for FRASCO."),
    HandAddedSpelling("fra", "CAT:FR", "Common PNCP abbreviation for FRASCO."),
    HandAddedSpelling("frc", "CAT:FR", "Common PNCP abbreviation for FRASCO."),
    HandAddedSpelling("frasc", "CAT:FR", "Truncated spelling of FRASCO observed in PNCP."),
    HandAddedSpelling("fco", "CAT:FR", "Common PNCP abbreviation for FRASCO."),
    # AMPOLA (CAT:AM)
    HandAddedSpelling("amp", "CAT:AM", "Standard PNCP abbreviation for AMPOLA (catalog uses AM)."),
    HandAddedSpelling("ampol", "CAT:AM", "Truncated PNCP spelling for AMPOLA."),
    # LITRO (CAT:L)
    HandAddedSpelling("ltr", "CAT:L", "Common PNCP abbreviation for LITRO."),
    HandAddedSpelling("lit", "CAT:L", "Common PNCP abbreviation for LITRO."),
    HandAddedSpelling(
        "lts",
        "CAT:L",
        "Plural abbreviation of LITROS; overwhelmingly liter in PNCP (83.8% liquid/litro vs "
        "0.4% lata-only), declared explicitly so -s is not stripped to unrecognized 'lt'.",
    ),
    # METRO (CAT:M) and area/volume
    HandAddedSpelling("mt", "CAT:M", "Standard Brazilian PNCP abbreviation for METRO."),
    HandAddedSpelling("mtr", "CAT:M", "Common PNCP abbreviation for METRO."),
    HandAddedSpelling("mts", "CAT:M", "Plural PNCP abbreviation for METROS."),
    HandAddedSpelling("mt2", "CAT:M2", "Variant abbreviation for METRO QUADRADO (mt²)."),
    HandAddedSpelling("metroquadrado", "CAT:M2", "Missing-space PNCP spelling for METRO QUADRADO."),
    HandAddedSpelling("metros quadrados", "CAT:M2", "Plural phrase for METRO QUADRADO."),
    HandAddedSpelling("mq", "CAT:M2", "PNCP abbreviation for METRO QUADRADO."),
    HandAddedSpelling("mt3", "CAT:M3", "Variant abbreviation for METRO CÚBICO (mt³)."),
    HandAddedSpelling("metros cubicos", "CAT:M3", "Plural phrase for METRO CÚBICO."),
    # COMPRIMIDO (CAT:COMPR) and CÁPSULA (CAT:CAPS)
    HandAddedSpelling("comp", "CAT:COMPR", "Common PNCP abbreviation for COMPRIMIDO."),
    HandAddedSpelling("cmp", "CAT:COMPR", "Common PNCP abbreviation for COMPRIMIDO."),
    HandAddedSpelling("comprimi", "CAT:COMPR", "Truncated spelling of COMPRIMIDO in PNCP."),
    HandAddedSpelling("cpr", "CAT:COMPR", "Common pharma PNCP abbreviation for COMPRIMIDO."),
    HandAddedSpelling("cap", "CAT:CAPS", "Common PNCP truncation for CÁPSULA."),
    # TEMPO: HORA (CAT:H)
    HandAddedSpelling("hr", "CAT:H", "Standard PNCP abbreviation for HORA."),
    HandAddedSpelling("hrs", "CAT:H", "Plural PNCP abbreviation for HORAS."),
    HandAddedSpelling("hs", "CAT:H", "Common PNCP abbreviation for HORAS."),
    HandAddedSpelling("hor", "CAT:H", "Common PNCP truncation for HORA."),
    # EMBALAGENS & OUTRAS CATALOGADAS
    HandAddedSpelling("rl", "CAT:RO", "Common PNCP abbreviation for ROLO."),
    HandAddedSpelling("rol", "CAT:RO", "Common PNCP truncation for ROLO."),
    HandAddedSpelling("rlo", "CAT:RO", "Variant PNCP abbreviation for ROLO."),
    HandAddedSpelling("lta", "CAT:LT", "Common PNCP abbreviation for LATA."),
    HandAddedSpelling("lat", "CAT:LT", "Common PNCP truncation for LATA."),
    HandAddedSpelling("blc", "CAT:BL", "Common PNCP abbreviation for BLOCO."),
    HandAddedSpelling("blo", "CAT:BL", "Common PNCP truncation for BLOCO."),
    HandAddedSpelling("frd", "CAT:FD", "Common PNCP abbreviation for FARDO."),
    HandAddedSpelling("fdo", "CAT:FD", "Common PNCP abbreviation for FARDO."),
    HandAddedSpelling("gal", "CAT:GL", "Common PNCP abbreviation for GALÃO."),
    HandAddedSpelling("duz", "CAT:DZ", "Common PNCP abbreviation for DÚZIA."),
    HandAddedSpelling("mls", "CAT:ML", "Plural PNCP abbreviation for MILILITROS."),
    HandAddedSpelling("pr", "CAT:PAR", "PNCP abbreviation for PAR."),
    HandAddedSpelling("cnj", "CAT:CJ", "Common PNCP abbreviation for CONJUNTO."),
    HandAddedSpelling("cjt", "CAT:CJ", "Common PNCP abbreviation for CONJUNTO."),
    HandAddedSpelling("conj", "CAT:CJ", "Standard Portuguese abbreviation for CONJUNTO."),
    HandAddedSpelling("jgo", "CAT:JG", "Common PNCP abbreviation for JOGO."),
    HandAddedSpelling("fls", "CAT:FL", "Plural PNCP abbreviation for FOLHAS."),
    HandAddedSpelling("fol", "CAT:FL", "Common PNCP truncation for FOLHA."),
    HandAddedSpelling("saca", "CAT:SC", "Catalog SACO description explicitly includes 'SACA'."),
    HandAddedSpelling("sco", "CAT:SC", "Common PNCP abbreviation for SACO."),
    HandAddedSpelling("scs", "CAT:SC", "Plural PNCP abbreviation for SACOS."),
    HandAddedSpelling("f/a", "CAT:FR-AM", "PNCP slash abbreviation for FRASCO-AMPOLA."),
    HandAddedSpelling("fa", "CAT:FR-AM", "PNCP compact abbreviation for FRASCO-AMPOLA."),
    HandAddedSpelling("frasco/ampola", "CAT:FR-AM", "PNCP slash variant of FRASCO-AMPOLA."),
    HandAddedSpelling("frasco ampola", "CAT:FR-AM", "PNCP space variant of FRASCO-AMPOLA."),
    HandAddedSpelling("bld", "CAT:BD", "Common PNCP abbreviation for BALDE."),
    HandAddedSpelling("bal", "CAT:BD", "Common PNCP truncation for BALDE."),
    HandAddedSpelling("bsn", "CAT:BIS", "Common PNCP abbreviation for BISNAGA."),
    HandAddedSpelling("bng", "CAT:BIS", "Common PNCP abbreviation for BISNAGA."),
    HandAddedSpelling("cento", "CAT:C", "Everyday Portuguese synonym for CENTENA (100 units)."),
    HandAddedSpelling("cen", "CAT:C", "Truncation for CENTENA/CENTO."),
    HandAddedSpelling("rsm", "CAT:RES", "Common PNCP abbreviation for RESMA."),
    HandAddedSpelling("pot", "CAT:POTE", "Common PNCP truncation for POTE."),
    HandAddedSpelling("mco", "CAT:MÇ", "ASCII PNCP abbreviation for MAÇO (mço)."),
    HandAddedSpelling("dra", "CAT:DRAG", "Common PNCP truncation for DRÁGEA."),
    HandAddedSpelling("drg", "CAT:DRAG", "Common PNCP abbreviation for DRÁGEA."),
    HandAddedSpelling("ban", "CAT:BJ", "PNCP truncation for BANDEJA."),
    HandAddedSpelling("bdj", "CAT:BJ", "Common PNCP abbreviation for BANDEJA."),
    HandAddedSpelling("bli", "CAT:BLIS", "Common PNCP truncation for BLISTER."),
    HandAddedSpelling("tub", "CAT:TBO", "Common PNCP truncation for TUBO."),
    HandAddedSpelling("gar", "CAT:GRF", "Common PNCP truncation for GARRAFA."),
    HandAddedSpelling("gf", "CAT:GRF", "Common PNCP abbreviation for GARRAFA."),
    HandAddedSpelling("vdr", "CAT:VID", "PNCP abbreviation for VIDRO."),
    HandAddedSpelling("vd", "CAT:VID", "PNCP abbreviation for VIDRO."),
    HandAddedSpelling("tn", "CAT:T", "Common PNCP abbreviation for TONELADA."),
    HandAddedSpelling("kilometro", "CAT:KM", "K-spelling variant of QUILÔMETRO."),
    HandAddedSpelling("unidade servico tecnico", "CAT:UST", "Expanded spelling for UST."),
    HandAddedSpelling("unidade de servico tecnico", "CAT:UST", "Expanded spelling for UST."),
    # PROJECT KEYS (outside Compras.gov.br catalog)
    HandAddedSpelling("svc", "PROJ:SERVICO", PROJECT_UNITS["PROJ:SERVICO"].reason),
    HandAddedSpelling("svs", "PROJ:SERVICO", PROJECT_UNITS["PROJ:SERVICO"].reason),
    HandAddedSpelling("sev", "PROJ:SERVICO", PROJECT_UNITS["PROJ:SERVICO"].reason),
    HandAddedSpelling("servi", "PROJ:SERVICO", PROJECT_UNITS["PROJ:SERVICO"].reason),
    HandAddedSpelling("servico (ser)", "PROJ:SERVICO", PROJECT_UNITS["PROJ:SERVICO"].reason),
)

PACKAGING_KEYS: frozenset[str] = frozenset(
    {
        "CAT:AM",
        "CAT:BAR",
        "CAT:BD",
        "CAT:BIS",
        "CAT:BJ",
        "CAT:BL",
        "CAT:BLIS",
        "CAT:BOB",
        "CAT:BOL",
        "CAT:BOM",
        "CAT:BR",
        "CAT:BRI",
        "CAT:BTJ",
        "CAT:CA",
        "CAT:CAD",
        "CAT:CIL",
        "CAT:CJ",
        "CAT:CNT",
        "CAT:COPO",
        "CAT:CRT",
        "CAT:CTE",
        "CAT:CX",
        "CAT:EMB",
        "CAT:ENV",
        "CAT:FD",
        "CAT:FLAC",
        "CAT:FR",
        "CAT:FR-AM",
        "CAT:GL",
        "CAT:GRF",
        "CAT:GRR",
        "CAT:JG",
        "CAT:LT",
        "CAT:MAT:TB",
        "CAT:MO",
        "CAT:MÇ",
        "CAT:PAL",
        "CAT:PCT",
        "CAT:POTE",
        "CAT:RES",
        "CAT:RO",
        "CAT:SAC",
        "CAT:SC",
        "CAT:SER",
        "CAT:TBO",
        "CAT:TBTE",
        "CAT:VID",
    }
)


def _validate_manifest_integrity() -> None:
    ambiguous_folded = {_fold_catalog_text(entry.spelling) for entry in AMBIGUOUS_SHORT_FORMS}
    for entry in AMBIGUOUS_SHORT_FORMS:
        if not entry.spelling.strip():
            raise ManifestFreshnessError("Ambiguous short form must have a non-empty spelling")
        if not entry.reason.strip():
            raise ManifestFreshnessError(
                f"Ambiguous short form {entry.spelling!r} must have a non-empty reason"
            )

    for entry in HAND_ADDED_SPELLINGS:
        if entry.target_key not in UNIT_MANIFEST:
            raise ManifestFreshnessError(
                f"Hand-added spelling {entry.spelling!r} points to unknown key {entry.target_key!r}"
            )
        if _fold_catalog_text(entry.spelling) in ambiguous_folded:
            raise ManifestFreshnessError(
                f"Hand-added spelling {entry.spelling!r} conflicts with AMBIGUOUS_SHORT_FORMS"
            )
        if not entry.reason.strip():
            raise ManifestFreshnessError(
                f"Hand-added spelling {entry.spelling!r} must have a non-empty reason"
            )

    for key in PACKAGING_KEYS:
        if key not in CATALOG_UNITS:
            raise ManifestFreshnessError(
                f"Packaging key {key!r} does not exist among derived catalog keys"
            )

    if CATALOG_SNAPSHOT_SHA256 != PINNED_CATALOG_SHA256:
        raise ManifestFreshnessError(
            f"Pinned catalog SHA-256 ({PINNED_CATALOG_SHA256}) disagrees with snapshot "
            f"on disk ({CATALOG_SNAPSHOT_SHA256}). Update unit_manifest.py after refreshing."
        )


_validate_manifest_integrity()


def validate_manifest_freshness(snapshot_path: Path | None = None) -> set[str]:
    """Compare catalog-derived keys and digest on disk against the module manifest."""
    disk_snapshot = load_catalog_snapshot(snapshot_path)
    disk_sha256 = disk_snapshot["payload_sha256"]
    if disk_sha256 != PINNED_CATALOG_SHA256:
        raise ManifestFreshnessError(
            f"Catalog snapshot digest mismatch: disk={disk_sha256} "
            f"vs module={PINNED_CATALOG_SHA256}"
        )

    derived_catalog_specs, _ = derive_catalog_keys(disk_snapshot)
    module_keys = set(CATALOG_UNITS)
    disk_keys = set(derived_catalog_specs)
    if module_keys != disk_keys:
        raise ManifestFreshnessError(
            f"Catalog keys mismatch between disk snapshot and manifest module: "
            f"missing={sorted(module_keys - disk_keys)}, extra={sorted(disk_keys - module_keys)}"
        )

    for key in module_keys:
        if derived_catalog_specs[key] != CATALOG_UNITS[key]:
            raise ManifestFreshnessError(
                f"Catalog specification changed on disk for key {key}: "
                f"disk={derived_catalog_specs[key]} vs module={CATALOG_UNITS[key]}"
            )

    return disk_keys
