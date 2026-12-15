"""Single-source closed vocabulary manifest derived from Compras.gov.br catalogs.

Governing rule for PNCP / audit-court vocabulary expansion (audit court unit list
received 2026-12-08):
  (a) A spelling maps to a canonical unit key when the spelling itself unambiguously names
      that unit, even when product descriptions look mislabeled.
  (b) A short form or symbol with a measured collision (any material share of a competing
      meaning in PNCP items) goes into AMBIGUOUS_SHORT_FORMS with its measured shares.
  (c) Existing catalog and hand-added mappings never change (for example kl->CAT:KG,
      c->CAT:C, mg->CAT:MG, f->CAT:F).
  (d) Every unit from the audit court unit list received 2026-12-08 receives a canonical
      key using its full written name; symbols are added only when standard and
      collision-free.
"""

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
    "PROJ:PORCENTAGEM": CanonicalUnitSpec(
        key="PROJ:PORCENTAGEM",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="%",
        display_name="PORCENTAGEM",
        abbreviations=("%", "PORCENTAGEM"),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Generic percentage unit (audit court unit list received 2026-12-08); absent as a "
            "generic unit in Compras.gov.br and kept separate from CAT:DESC (PERC DESCONTO) "
            "because administration fees and rates are not always discounts."
        ),
    ),
    "PROJ:PESSOA": CanonicalUnitSpec(
        key="PROJ:PESSOA",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="PESSOA",
        display_name="PESSOA",
        abbreviations=("PESSOA",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Person/participant supply unit (audit court unit list received 2026-12-08); absent "
            "from Compras.gov.br catalog. Short form 'pes' is excluded as ambiguous."
        ),
    ),
    "PROJ:KM2": CanonicalUnitSpec(
        key="PROJ:KM2",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="KM2",
        display_name="QUILÔMETRO QUADRADO",
        abbreviations=("KM2", "KM²", "QUILOMETRO QUADRADO"),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Square kilometer area unit (audit court unit list received 2026-12-08); absent "
            "from Compras.gov.br catalog."
        ),
    ),
    "PROJ:HORA_MAQUINA": CanonicalUnitSpec(
        key="PROJ:HORA_MAQUINA",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="HORA-MAQUINA",
        display_name="HORA-MÁQUINA",
        abbreviations=("HORA-MAQUINA", "HORA MAQUINA", "HORA/MAQUINA"),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Machine-hour unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog and kept separate from CAT:H (HORA). Bare 'hm' and 'h/m' "
            "stay excluded as ambiguous."
        ),
    ),
    "PROJ:HECTARE": CanonicalUnitSpec(
        key="PROJ:HECTARE",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="HECTARE",
        display_name="HECTARE",
        abbreviations=("HECTARE",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Hectare area unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog. Bare 'ha' stays excluded due to measured collision."
        ),
    ),
    "PROJ:SEMANA": CanonicalUnitSpec(
        key="PROJ:SEMANA",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="SEMANA",
        display_name="SEMANA",
        abbreviations=("SEMANA",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Week duration unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog and kept separate from CAT:D and PROJ:DIARIA. Bare 'sem' "
            "stays excluded as ambiguous."
        ),
    ),
    "PROJ:KWH": CanonicalUnitSpec(
        key="PROJ:KWH",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="KWH",
        display_name="QUILOWATT-HORA",
        abbreviations=("KWH", "QUILOWATT-HORA", "QUILOWATT HORA"),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Kilowatt-hour energy unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog and distinct from CAT:W/H."
        ),
    ),
    "PROJ:DECILITRO": CanonicalUnitSpec(
        key="PROJ:DECILITRO",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="DECILITRO",
        display_name="DECILITRO",
        abbreviations=("DECILITRO",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Deciliter volume unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog. Bare 'dl' stays excluded due to measured collision."
        ),
    ),
    "PROJ:CUBA": CanonicalUnitSpec(
        key="PROJ:CUBA",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="CUBA",
        display_name="CUBA",
        abbreviations=("CUBA",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Vat/tub unit (audit court unit list received 2026-12-08); absent from Compras.gov.br "
            "catalog. Bare 'cub' stays excluded as cubic-meter shorthand."
        ),
    ),
    "PROJ:DIA_HOMEM": CanonicalUnitSpec(
        key="PROJ:DIA_HOMEM",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="DIA-HOMEM",
        display_name="DIA-HOMEM",
        abbreviations=("DIA-HOMEM", "DIA HOMEM", "DIA/HOMEM", "HOMEM/DIA"),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Person-day labor unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog. Short forms 'dh' and 'h/d' stay excluded as ambiguous."
        ),
    ),
    "PROJ:KILOLITRO": CanonicalUnitSpec(
        key="PROJ:KILOLITRO",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="KILOLITRO",
        display_name="KILOLITRO",
        abbreviations=("KILOLITRO", "QUILOLITRO"),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Kiloliter volume unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog. Bare 'kl' remains mapped to CAT:KG per rule (c)."
        ),
    ),
    "PROJ:CALORIA": CanonicalUnitSpec(
        key="PROJ:CALORIA",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="CALORIA",
        display_name="CALORIA",
        abbreviations=("CALORIA",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Calorie energy unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog and kept separate from CAT:KCAL."
        ),
    ),
    "PROJ:SEGUNDO": CanonicalUnitSpec(
        key="PROJ:SEGUNDO",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="SEGUNDO",
        display_name="SEGUNDO",
        abbreviations=("SEGUNDO",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Second time unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog. Bare 's' stays excluded due to leaked service flags and "
            "'seg' remains unmapped."
        ),
    ),
    "PROJ:DECIGRAMA": CanonicalUnitSpec(
        key="PROJ:DECIGRAMA",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="DECIGRAMA",
        display_name="DECIGRAMA",
        abbreviations=("DECIGRAMA",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Decigram mass unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog. Short form 'dg' is skipped."
        ),
    ),
    "PROJ:DECIBEL": CanonicalUnitSpec(
        key="PROJ:DECIBEL",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="DECIBEL",
        display_name="DECIBEL",
        abbreviations=("DECIBEL",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Decibel acoustic unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog. Short form 'db' is skipped."
        ),
    ),
    "PROJ:GRAU_FAHRENHEIT": CanonicalUnitSpec(
        key="PROJ:GRAU_FAHRENHEIT",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="GRAU FAHRENHEIT",
        display_name="GRAU FAHRENHEIT",
        abbreviations=("GRAU FAHRENHEIT", "FAHRENHEIT"),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Degree Fahrenheit temperature unit (audit court unit list received 2026-12-08); "
            "absent from Compras.gov.br catalog. Bare 'f' remains CAT:F per rule (c)."
        ),
    ),
    "PROJ:HORA_TRATOR": CanonicalUnitSpec(
        key="PROJ:HORA_TRATOR",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="HORA-TRATOR",
        display_name="HORA-TRATOR",
        abbreviations=("HORA-TRATOR", "HORA TRATOR"),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Tractor-hour unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog. Short forms 'ht' and 'h/t' are skipped."
        ),
    ),
    "PROJ:CENTIGRAMA": CanonicalUnitSpec(
        key="PROJ:CENTIGRAMA",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="CENTIGRAMA",
        display_name="CENTIGRAMA",
        abbreviations=("CENTIGRAMA",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Centigram mass unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog. Symbol 'cg' is skipped."
        ),
    ),
    "PROJ:DECIMETRO": CanonicalUnitSpec(
        key="PROJ:DECIMETRO",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="DECIMETRO",
        display_name="DECÍMETRO",
        abbreviations=("DECIMETRO",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Decimeter length unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog. Symbol 'dm' is skipped due to collision risk."
        ),
    ),
    "PROJ:HECTOMETRO": CanonicalUnitSpec(
        key="PROJ:HECTOMETRO",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="HECTOMETRO",
        display_name="HECTÔMETRO",
        abbreviations=("HECTOMETRO",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Hectometer length unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog. Bare 'hm' stays excluded as ambiguous."
        ),
    ),
    "PROJ:COULOMB": CanonicalUnitSpec(
        key="PROJ:COULOMB",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="COULOMB",
        display_name="COULOMB",
        abbreviations=("COULOMB",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Coulomb electric charge unit (audit court unit list received 2026-12-08); absent "
            "from Compras.gov.br catalog. Bare 'c' remains CAT:C per rule (c)."
        ),
    ),
    "PROJ:GRAU_CELSIUS": CanonicalUnitSpec(
        key="PROJ:GRAU_CELSIUS",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="GRAU CELSIUS",
        display_name="GRAU CELSIUS",
        abbreviations=("GRAU CELSIUS",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Degree Celsius temperature unit (audit court unit list received 2026-12-08); "
            "absent from Compras.gov.br catalog."
        ),
    ),
    "PROJ:MEGAGRAMA": CanonicalUnitSpec(
        key="PROJ:MEGAGRAMA",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="MEGAGRAMA",
        display_name="MEGAGRAMA",
        abbreviations=("MEGAGRAMA",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Megagram mass unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog and kept separate from CAT:T. Bare 'mg' remains CAT:MG "
            "per rule (c)."
        ),
    ),
    "PROJ:GIGAWATT_HORA": CanonicalUnitSpec(
        key="PROJ:GIGAWATT_HORA",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="GWH",
        display_name="GIGAWATT-HORA",
        abbreviations=("GWH", "GIGAWATT-HORA", "GIGAWATT HORA"),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Gigawatt-hour energy unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog. Standard collision-free symbol 'gwh' included per rule (d)."
        ),
    ),
    "PROJ:HECTOLITRO": CanonicalUnitSpec(
        key="PROJ:HECTOLITRO",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="HECTOLITRO",
        display_name="HECTOLITRO",
        abbreviations=("HECTOLITRO",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Hectoliter volume unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog. Symbol 'hl' is skipped."
        ),
    ),
    "PROJ:HERTZ": CanonicalUnitSpec(
        key="PROJ:HERTZ",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="HZ",
        display_name="HERTZ",
        abbreviations=("HZ", "HERTZ"),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Hertz frequency unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog. Standard collision-free symbol 'hz' included per rule (d)."
        ),
    ),
    "PROJ:MEGA_HERTZ": CanonicalUnitSpec(
        key="PROJ:MEGA_HERTZ",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="MHZ",
        display_name="MEGA-HERTZ",
        abbreviations=("MHZ", "MEGA-HERTZ", "MEGAHERTZ", "MEGA HERTZ"),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Megahertz frequency unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog. Standard collision-free symbol 'mhz' included per rule (d)."
        ),
    ),
    "PROJ:PARTE_POR_MILHAO": CanonicalUnitSpec(
        key="PROJ:PARTE_POR_MILHAO",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="PPM",
        display_name="PARTE POR MILHÃO",
        abbreviations=("PPM", "PARTE POR MILHAO"),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Parts-per-million concentration unit (audit court unit list received 2026-12-08); "
            "absent from Compras.gov.br catalog. Standard collision-free symbol 'ppm' included "
            "per rule (d)."
        ),
    ),
    "PROJ:QUILO_HERTZ": CanonicalUnitSpec(
        key="PROJ:QUILO_HERTZ",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="KHZ",
        display_name="QUILO-HERTZ",
        abbreviations=("KHZ", "QUILO-HERTZ", "QUILOHERTZ", "QUILO HERTZ"),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Kilohertz frequency unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog. Standard collision-free symbol 'khz' included per rule (d)."
        ),
    ),
    "PROJ:QUILOWATT": CanonicalUnitSpec(
        key="PROJ:QUILOWATT",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="QUILOWATT",
        display_name="QUILOWATT",
        abbreviations=("QUILOWATT",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Kilowatt power unit (audit court unit list received 2026-12-08); absent from "
            "Compras.gov.br catalog and distinct from CAT:W."
        ),
    ),
    "PROJ:ROTACAO_POR_MINUTO": CanonicalUnitSpec(
        key="PROJ:ROTACAO_POR_MINUTO",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="RPM",
        display_name="ROTAÇÃO POR MINUTO",
        abbreviations=("RPM", "ROTACAO POR MINUTO"),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Revolutions-per-minute rotational speed unit (audit court unit list received "
            "2026-12-08); absent from Compras.gov.br catalog. Standard collision-free symbol "
            "'rpm' included per rule (d)."
        ),
    ),
    "PROJ:ROTACAO_POR_SEGUNDO": CanonicalUnitSpec(
        key="PROJ:ROTACAO_POR_SEGUNDO",
        source=PROJECT_KEY_SOURCE,
        primary_abbr="ROTACAO POR SEGUNDO",
        display_name="ROTAÇÃO POR SEGUNDO",
        abbreviations=("ROTACAO POR SEGUNDO",),
        catalog_names=(),
        catalog_origins=(),
        reason=(
            "Revolutions-per-second rotational speed unit (audit court unit list received "
            "2026-12-08); absent from Compras.gov.br catalog. Short form 'rps' is skipped."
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
    AmbiguousSpelling(
        "ha",
        "Ambiguous short form in PNCP items: 131 items (127 'ha' + 4 'há', 56 purchases). "
        "Method: keyword rule on the accent-folded uppercase description; land, area, survey "
        "and mowing terms count as land. Land: 112 items (85.5%, 44 purchases). Non-land: 19 "
        "items (14.5%, 12 purchases), such as trucks, excavators, signage materials, workshops, "
        "sign-language interpretation and consulting. Keep PROJ:HECTARE for unambiguous "
        "spellings such as 'hectare (ha)'.",
    ),
    AmbiguousSpelling(
        "sem",
        "Ambiguous short form in PNCP items (2 of 24 items, 8.3%, are unrelated noise such as "
        "instruments/straps alongside 91.7% weekly rentals, and 'sem' is the common Portuguese "
        "word 'without'); keep PROJ:SEMANA for explicit spellings.",
    ),
    AmbiguousSpelling(
        "hm",
        "Ambiguous short form in PNCP items (5 of 6 items, 83.3%, are heavy machinery hours vs "
        "1 of 6, 16.7%, advisory consulting, plus symbol collision with hectômetro); keep "
        "PROJ:HORA_MAQUINA for 'hora maquina (hm)' and PROJ:HECTOMETRO for 'hectômetro'.",
    ),
    AmbiguousSpelling(
        "h/m",
        "Ambiguous short form in PNCP items: 14 of 17 items (82.4%, 3 purchases) are "
        "heavy-machinery hours by keyword (truck, excavator, motor grader, loader, roller, "
        "earthmoving) and 3 of 17 (17.6%, 2 purchases) are indeterminate; it could also read "
        "as hora/mês or homem/mês. Bare 'h/m' stays unrecognized per rule (b).",
    ),
    AmbiguousSpelling(
        "pes",
        "Ambiguous short form in PNCP items: 179 folded items (107 bare 'pes' + 72 'pés', 117 "
        "purchases) are 142 (79.3%) plants and leafy greens CAT:PE, 35 (19.6%) person, meal or "
        "staff PROJ:PESSOA, 2 (1.1%) unrelated. Among the 107 bare unaccented 'pes' items (66 "
        "purchases): 70 (65.4%) CAT:PE, 35 (32.7%) PROJ:PESSOA, 2 (1.9%) unrelated. Method: "
        "keyword rule on the accent-folded description.",
    ),
    AmbiguousSpelling(
        "dl",
        "Ambiguous short form in PNCP items across 6 items (33.3% motor oil decilitro vs 66.7% "
        "diária de locação event rentals); keep PROJ:DECILITRO for 'decilitro (dl)'.",
    ),
    AmbiguousSpelling(
        "cub",
        "Ambiguous short form in PNCP items: insufficient sample (n < 4), meaning not confirmed. "
        "Observed: 3 items (2 purchases) are metro cúbico CAT:M3 for washed sand and crushed "
        "stone, not PROJ:CUBA; bare 'cub' stays unrecognized per rule (b).",
    ),
    AmbiguousSpelling(
        "dh",
        "Ambiguous short form in PNCP items: insufficient sample (n < 4), meaning not confirmed. "
        "Observed: 2 items (2 purchases) are a microbus rental and a generator rental, without "
        "explicit day-person context; bare 'dh' stays unrecognized per rule (b).",
    ),
    AmbiguousSpelling(
        "h/d",
        "Ambiguous short form in PNCP items: insufficient sample (n < 4), meaning not confirmed. "
        "Observed: 1 item (1 purchase) is logistics support, ambiguous between hora/dia and "
        "dia-homem; bare 'h/d' stays unrecognized per rule (b).",
    ),
    AmbiguousSpelling(
        "s",
        "Ambiguous short form in PNCP items across 9,850 items (97.7% service records from the "
        "leaked materialOuServico='S' flag and 2.3% product records, not PROJ:SEGUNDO); "
        "bare 's' stays unrecognized per rule (b).",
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
    HandAddedSpelling(
        "hora-homem",
        "CAT:HOMEM/H",
        "Hyphenated full name for CAT:HOMEM/H (audit court unit list received 2026-12-08) "
        "per rule (a)/(d).",
    ),
    HandAddedSpelling(
        "hora homem",
        "CAT:HOMEM/H",
        "Space-separated variant of hora-homem for CAT:HOMEM/H per rule (a).",
    ),
    HandAddedSpelling(
        "homem-hora",
        "CAT:HOMEM/H",
        "Reversed hyphenated variant matching Compras.gov.br HOMEM/HORA per rule (a).",
    ),
    HandAddedSpelling(
        "homem hora",
        "CAT:HOMEM/H",
        "Reversed space-separated variant matching Compras.gov.br HOMEM/HORA per rule (a).",
    ),
    HandAddedSpelling(
        "hora/homem",
        "CAT:HOMEM/H",
        "Slash variant of hora-homem observed in PNCP items per rule (a).",
    ),
    HandAddedSpelling(
        "h/homem",
        "CAT:HOMEM/H",
        "Standard PNCP abbreviation for hora-homem per rule (a).",
    ),
    HandAddedSpelling(
        "hr/homem",
        "CAT:HOMEM/H",
        "Standard PNCP abbreviation for hora-homem per rule (a).",
    ),
    HandAddedSpelling(
        "horas/homem",
        "CAT:HOMEM/H",
        "Plural slash variant of hora-homem observed in PNCP items per rule (a).",
    ),
    HandAddedSpelling(
        "horas-homem",
        "CAT:HOMEM/H",
        "Plural hyphenated variant of hora-homem observed in PNCP items per rule (a).",
    ),
    HandAddedSpelling(
        "horas homem",
        "CAT:HOMEM/H",
        "Plural space-separated variant of hora-homem observed in PNCP items per rule (a).",
    ),
    HandAddedSpelling(
        "h/h",
        "CAT:HOMEM/H",
        "Slash abbreviation for hora-homem (audit court unit list received 2026-12-08) "
        "per rule (a).",
    ),
    HandAddedSpelling(
        "hh",
        "CAT:HOMEM/H",
        "Compact abbreviation for hora-homem observed in PNCP items per rule (a).",
    ),
    HandAddedSpelling(
        "hht",
        "CAT:HOMEM/H",
        "Standard labor-hour abbreviation (horas-homem trabalhadas) mapped to CAT:HOMEM/H "
        "per rule (a).",
    ),
    HandAddedSpelling(
        "horas homens trabalhadas (hht)",
        "CAT:HOMEM/H",
        "Explicit parenthetical label for horas-homem trabalhadas mapped to CAT:HOMEM/H "
        "per rule (a).",
    ),
    # PROJECT KEYS (outside Compras.gov.br catalog)
    HandAddedSpelling("svc", "PROJ:SERVICO", PROJECT_UNITS["PROJ:SERVICO"].reason),
    HandAddedSpelling("svs", "PROJ:SERVICO", PROJECT_UNITS["PROJ:SERVICO"].reason),
    HandAddedSpelling("sev", "PROJ:SERVICO", PROJECT_UNITS["PROJ:SERVICO"].reason),
    HandAddedSpelling("servi", "PROJ:SERVICO", PROJECT_UNITS["PROJ:SERVICO"].reason),
    HandAddedSpelling("servico (ser)", "PROJ:SERVICO", PROJECT_UNITS["PROJ:SERVICO"].reason),
    HandAddedSpelling("%", "PROJ:PORCENTAGEM", PROJECT_UNITS["PROJ:PORCENTAGEM"].reason),
    HandAddedSpelling(
        "percentual",
        "PROJ:PORCENTAGEM",
        "Unambiguous Portuguese spelling of generic percentage (PROJ:PORCENTAGEM) per rule (a).",
    ),
    HandAddedSpelling(
        "porcentage",
        "PROJ:PORCENTAGEM",
        "Truncated PNCP spelling of porcentagem mapped to PROJ:PORCENTAGEM per rule (a).",
    ),
    HandAddedSpelling(
        "perc",
        "PROJ:PORCENTAGEM",
        "Short PNCP spelling of percentual mapped to PROJ:PORCENTAGEM per rule (a): 24 items "
        "(5 purchases), percentage discounts on parts and services by context (vehicle-brand "
        "lines, tyres, maintenance).",
    ),
    HandAddedSpelling(
        "por cento",
        "PROJ:PORCENTAGEM",
        "Standard Portuguese phrase for percent mapped to PROJ:PORCENTAGEM per rule (a).",
    ),
    HandAddedSpelling(
        "porcento",
        "PROJ:PORCENTAGEM",
        "Solid PNCP spelling of por cento mapped to PROJ:PORCENTAGEM per rule (a).",
    ),
    HandAddedSpelling(
        "percentagem",
        "PROJ:PORCENTAGEM",
        "Unambiguous Portuguese synonym of porcentagem mapped to PROJ:PORCENTAGEM per rule (a).",
    ),
    HandAddedSpelling(
        "percent",
        "PROJ:PORCENTAGEM",
        "Truncated/loanword spelling of percent mapped to PROJ:PORCENTAGEM per rule (a).",
    ),
    HandAddedSpelling(
        "pess",
        "PROJ:PESSOA",
        "Truncation of pessoa mapped to PROJ:PESSOA per rule (a): 3 items (2 purchases) are "
        "travel or lodging services (excursions, lodging with meals); bare 'pes' stays excluded.",
    ),
    HandAddedSpelling(
        "quilometros quadrados",
        "PROJ:KM2",
        "Multi-word plural spelling of quilômetro quadrado mapped to PROJ:KM2 per rule (a).",
    ),
    HandAddedSpelling(
        "kilometro quadrado",
        "PROJ:KM2",
        "K-spelling variant of quilômetro quadrado mapped to PROJ:KM2 per rule (a).",
    ),
    HandAddedSpelling(
        "kilometros quadrados",
        "PROJ:KM2",
        "Multi-word K-spelling plural of quilômetro quadrado mapped to PROJ:KM2 per rule (a).",
    ),
    HandAddedSpelling(
        "horas maquina",
        "PROJ:HORA_MAQUINA",
        "Multi-word plural spelling of hora-máquina mapped to PROJ:HORA_MAQUINA per rule (a).",
    ),
    HandAddedSpelling(
        "horas-maquina",
        "PROJ:HORA_MAQUINA",
        "Hyphenated plural spelling of hora-máquina mapped to PROJ:HORA_MAQUINA per rule (a).",
    ),
    HandAddedSpelling(
        "horas/maquina",
        "PROJ:HORA_MAQUINA",
        "Slash plural spelling of hora-máquina mapped to PROJ:HORA_MAQUINA per rule (a).",
    ),
    HandAddedSpelling(
        "horas/maquinas",
        "PROJ:HORA_MAQUINA",
        "Double-plural slash spelling of hora-máquina mapped to PROJ:HORA_MAQUINA per rule (a).",
    ),
    HandAddedSpelling(
        "horamaquina",
        "PROJ:HORA_MAQUINA",
        "No-space spelling of hora-máquina observed in PNCP mapped to PROJ:HORA_MAQUINA "
        "per rule (a).",
    ),
    HandAddedSpelling(
        "hora maquina (hm)",
        "PROJ:HORA_MAQUINA",
        "Unambiguous paired label ('hora maquina (hm)'); bare 'hm' remains excluded.",
    ),
    HandAddedSpelling(
        "hectar",
        "PROJ:HECTARE",
        "Misspelling of hectare mapped to PROJ:HECTARE per rule (a): 1 item (1 purchase), an "
        "aerial-drone mapping service.",
    ),
    HandAddedSpelling(
        "hect",
        "PROJ:HECTARE",
        "Truncation of hectare mapped to PROJ:HECTARE per rule (a): 5 of 5 items (2 purchases) "
        "are rural-property or topography-survey descriptions.",
    ),
    HandAddedSpelling(
        "hectare (ha)",
        "PROJ:HECTARE",
        "Unambiguous paired label ('hectare (ha)'); bare 'ha' remains excluded.",
    ),
    HandAddedSpelling(
        "semanal",
        "PROJ:SEMANA",
        "Weekly billing unit: 41 items from 11 purchases, 20 of which say 'semana' in the "
        "description; the rest are weekly rentals or supervision by context.",
    ),
    HandAddedSpelling(
        "kilowatt-hora",
        "PROJ:KWH",
        "Hyphenated K-spelling variant of quilowatt-hora mapped to PROJ:KWH per rule (a).",
    ),
    HandAddedSpelling(
        "kilowatt hora",
        "PROJ:KWH",
        "Space-separated K-spelling variant of quilowatt-hora mapped to PROJ:KWH per rule (a).",
    ),
    HandAddedSpelling(
        "kilowatts hora",
        "PROJ:KWH",
        "Multi-word plural K-spelling variant of quilowatt-hora mapped to PROJ:KWH per rule (a).",
    ),
    HandAddedSpelling(
        "quilowatts hora",
        "PROJ:KWH",
        "Multi-word plural variant of quilowatt-hora mapped to PROJ:KWH per rule (a).",
    ),
    HandAddedSpelling(
        "kw/h",
        "PROJ:KWH",
        "Common PNCP slash variant of kwh mapped to PROJ:KWH per rule (a).",
    ),
    HandAddedSpelling(
        "decilitro (dl)",
        "PROJ:DECILITRO",
        "Unambiguous paired label ('decilitro (dl)'); bare 'dl' remains excluded.",
    ),
    HandAddedSpelling(
        "homem-dia",
        "PROJ:DIA_HOMEM",
        "Reversed hyphenated variant of dia-homem mapped to PROJ:DIA_HOMEM per rule (a).",
    ),
    HandAddedSpelling(
        "homem dia",
        "PROJ:DIA_HOMEM",
        "Reversed space-separated variant of dia-homem mapped to PROJ:DIA_HOMEM per rule (a).",
    ),
    HandAddedSpelling(
        "dia/homem",
        "PROJ:DIA_HOMEM",
        "Normalized slash form of homem/dia mapped to PROJ:DIA_HOMEM per rule (a).",
    ),
    HandAddedSpelling(
        "graus celsius",
        "PROJ:GRAU_CELSIUS",
        "Multi-word plural spelling of grau Celsius mapped to PROJ:GRAU_CELSIUS per rule (a).",
    ),
    HandAddedSpelling(
        "graus fahrenheit",
        "PROJ:GRAU_FAHRENHEIT",
        "Multi-word plural spelling of grau Fahrenheit mapped to PROJ:GRAU_FAHRENHEIT "
        "per rule (a).",
    ),
    HandAddedSpelling(
        "partes por milhao",
        "PROJ:PARTE_POR_MILHAO",
        "Multi-word plural spelling of parte por milhão mapped to PROJ:PARTE_POR_MILHAO "
        "per rule (a).",
    ),
    HandAddedSpelling(
        "kilo-hertz",
        "PROJ:QUILO_HERTZ",
        "Hyphenated K-spelling variant of quilo-hertz mapped to PROJ:QUILO_HERTZ per rule (a).",
    ),
    HandAddedSpelling(
        "kilohertz",
        "PROJ:QUILO_HERTZ",
        "Solid K-spelling variant of quilo-hertz mapped to PROJ:QUILO_HERTZ per rule (a).",
    ),
    HandAddedSpelling(
        "kilo hertz",
        "PROJ:QUILO_HERTZ",
        "Space-separated K-spelling variant of quilo-hertz mapped to PROJ:QUILO_HERTZ "
        "per rule (a).",
    ),
    HandAddedSpelling(
        "rotacoes por minuto",
        "PROJ:ROTACAO_POR_MINUTO",
        "Multi-word plural spelling of rotação por minuto mapped to PROJ:ROTACAO_POR_MINUTO "
        "per rule (a).",
    ),
    HandAddedSpelling(
        "rotacoes por segundo",
        "PROJ:ROTACAO_POR_SEGUNDO",
        "Multi-word plural spelling of rotação por segundo mapped to PROJ:ROTACAO_POR_SEGUNDO "
        "per rule (a).",
    ),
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

    blocked_folded = ambiguous_folded | COLLIDING_CATALOG_ABBREVIATIONS
    for key, spec in PROJECT_UNITS.items():
        for abbr in spec.abbreviations:
            if _fold_catalog_text(abbr) in blocked_folded:
                raise ManifestFreshnessError(
                    f"Project key {key} abbreviation {abbr!r} is blocked by ambiguity or collision"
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
