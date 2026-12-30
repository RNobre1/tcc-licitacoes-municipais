"""Reproducible draw and day planning for the January controlled weekends (C52)."""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path
from typing import Any

from evaluation.battery.timing_session_page import (
    MAX_BLOCK_ITEMS,
    OPTIONAL_ITEM_FIELDS,
    compute_plan_sha256,
    split_into_balanced_blocks,
    validate_repo_output_privacy,
)
from evaluation.files import file_sha256

WEEKEND_TARGET_SIZE = 20
WEEKEND_GROUPS: tuple[str, str] = ("A", "B")
WEEKEND_DAYS: tuple[str, str] = ("saturday", "sunday")
SATURDAY_PLAN_FILENAME = "plano-sabado.json"
SUNDAY_PLAN_FILENAME = "plano-domingo.json"
WEEKEND_SUMMARY_FILENAME = "plano-fim-de-semana.json"


def normalize_procurement_name(name: str) -> str:
    """Normalize outer/inner whitespace and case for procurement identity comparisons."""
    return " ".join(name.split()).casefold()


def _validate_draw_output_privacy(output_dir: Path) -> None:
    try:
        validate_repo_output_privacy(output_dir, label="weekend timing draw output")
    except ValueError as exc:
        raise ValueError(
            f"Recusado gravar a saída do sorteio dentro do repositório git "
            f"({output_dir.resolve()}); grave fora do repositório ou dentro de dados-dominio/."
        ) from exc


def _present_item_fields(entry: Mapping[str, Any]) -> dict[str, Any]:
    return {field: entry[field] for field in OPTIONAL_ITEM_FIELDS if field in entry}


def _validate_optional_field(entry: Mapping[str, Any], field: str, idx: int) -> Any:
    value = entry[field]
    if field == "unit":
        valid = isinstance(value, str) and value != "" and not value.isspace()
    else:
        valid = (isinstance(value, str) and value.strip() != "") or (
            isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)
        )
    if not valid:
        raise ValueError(f"A entrada {idx} tem valor inválido para o campo {field!r}.")
    return value


def _extract_item(entry: Mapping[str, Any], *, proc: str, idx: int) -> dict[str, Any]:
    extracted: dict[str, Any] = {"procurement": proc}
    for field in ("item", "description"):
        val = entry.get(field)
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"A entrada {idx} deve ter texto não vazio para o campo {field!r}.")
        extracted[field] = val
    for field in OPTIONAL_ITEM_FIELDS:
        if field in entry:
            extracted[field] = _validate_optional_field(entry, field, idx)
    return extracted


def validate_weekend_draw_input(raw_data: Any) -> list[tuple[str, list[dict[str, Any]]]]:
    """Validate queue-ordered weekend input (flat item list or list of procurement objects)."""
    if not isinstance(raw_data, list) or not raw_data:
        raise ValueError("A entrada do sorteio deve ser uma lista JSON não vazia.")

    first = raw_data[0]
    if not isinstance(first, Mapping):
        raise ValueError("A entrada 0 deve ser um objeto JSON.")

    seen_keys: set[tuple[str, str]] = set()
    queue: list[tuple[str, list[dict[str, Any]]]] = []

    if "items" in first:
        seen_procs: dict[str, str] = {}
        item_counter = 0
        for p_idx, proc_entry in enumerate(raw_data):
            if not isinstance(proc_entry, Mapping):
                raise ValueError(f"A contratação na posição {p_idx} deve ser um objeto JSON.")
            proc = proc_entry.get("procurement")
            if not isinstance(proc, str) or not proc.strip():
                raise ValueError(
                    f"A contratação na posição {p_idx} deve ter 'procurement' não vazio."
                )
            norm_proc = normalize_procurement_name(proc)
            if norm_proc in seen_procs:
                prev_proc = seen_procs[norm_proc]
                if prev_proc == proc:
                    raise ValueError(f"Contratação duplicada na fila de entrada: {proc!r}.")
                raise ValueError(
                    f"Contratação duplicada na fila de entrada: {proc!r} "
                    f"(mesma contratação que {prev_proc!r})."
                )
            seen_procs[norm_proc] = proc

            raw_subitems = proc_entry.get("items")
            if not isinstance(raw_subitems, list) or not raw_subitems:
                raise ValueError(f"A contratação {proc!r} deve ter lista 'items' não vazia.")

            proc_items: list[dict[str, Any]] = []
            for sub_entry in raw_subitems:
                if not isinstance(sub_entry, Mapping):
                    raise ValueError(f"A entrada {item_counter} deve ser um objeto JSON.")
                inner_proc = sub_entry.get("procurement")
                if inner_proc is not None and inner_proc != proc:
                    raise ValueError(
                        f"A entrada {item_counter} tem procurement={inner_proc!r}, "
                        f"esperado {proc!r}."
                    )
                extracted = _extract_item(sub_entry, proc=proc, idx=item_counter)
                key = (norm_proc, extracted["item"])
                if key in seen_keys:
                    raise ValueError(
                        f"Par (contratação, item) duplicado na entrada: "
                        f"{(proc, extracted['item'])!r}."
                    )
                seen_keys.add(key)
                proc_items.append(extracted)
                item_counter += 1
            queue.append((proc, proc_items))
    else:
        seen_procs = {}
        current_proc: str | None = None
        current_norm_proc: str | None = None
        current_items: list[dict[str, Any]] = []
        for idx, entry in enumerate(raw_data):
            if not isinstance(entry, Mapping):
                raise ValueError(f"A entrada {idx} deve ser um objeto JSON.")
            proc = entry.get("procurement")
            if not isinstance(proc, str) or not proc.strip():
                raise ValueError(f"A entrada {idx} deve ter 'procurement' texto não vazio.")
            norm_proc = normalize_procurement_name(proc)
            if norm_proc != current_norm_proc:
                if norm_proc in seen_procs:
                    prev_proc = seen_procs[norm_proc]
                    raise ValueError(
                        f"A contratação {proc!r} não está contígua na ordem da fila "
                        f"(índice {idx}; repete {prev_proc!r})."
                    )
                if current_proc is not None:
                    queue.append((current_proc, current_items))
                seen_procs[norm_proc] = proc
                current_proc = proc
                current_norm_proc = norm_proc
                current_items = []
            elif proc != current_proc:
                raise ValueError(
                    f"A contratação {proc!r} (índice {idx}) repete {current_proc!r} "
                    "com grafia diferente (espaços ou maiúsculas/minúsculas)."
                )
            extracted = _extract_item(entry, proc=proc, idx=idx)
            key = (norm_proc, extracted["item"])
            if key in seen_keys:
                raise ValueError(
                    f"Par (contratação, item) duplicado na entrada: {(proc, extracted['item'])!r}."
                )
            seen_keys.add(key)
            current_items.append(extracted)
        if current_proc is not None:
            queue.append((current_proc, current_items))

    total_items = sum(len(proc_items) for _, proc_items in queue)
    if total_items < 2:
        raise ValueError(
            "O sorteio dos fins de semana exige pelo menos 2 itens para que os grupos A e B "
            f"não fiquem vazios (recebidos: {total_items})."
        )
    return queue


def compute_weekend_input_sha256(
    queue: Sequence[tuple[str, Sequence[Mapping[str, Any]]]],
) -> str:
    """Compute canonical queue-order SHA-256 (permutation-invariant within each procurement)."""
    canonical = [
        {
            "procurement": proc,
            "items": sorted(
                (
                    {
                        "procurement": entry["procurement"],
                        "item": entry["item"],
                        "description": entry["description"],
                        **_present_item_fields(entry),
                    }
                    for entry in proc_items
                ),
                key=lambda row: row["item"],
            ),
        }
        for proc, proc_items in queue
    ]
    payload = json.dumps(canonical, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _load_and_validate_previous_plan(prev_path: Path, *, current_rehearsal: bool) -> dict[str, Any]:
    if not prev_path.is_file():
        raise ValueError(f"Arquivo do plano anterior não encontrado: {prev_path}")
    try:
        raw = json.loads(prev_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"JSON inválido no arquivo do plano anterior: {prev_path}") from exc

    if not isinstance(raw, Mapping) or not isinstance(raw.get("items"), list) or not raw["items"]:
        raise ValueError(
            f"O plano anterior ({prev_path.name}) deve ser um plano de dia válido "
            "(ex.: plano-sabado.json ou plano-domingo.json) com 'items' não vazio."
        )

    plan_sha = raw.get("plan_sha256")
    if not isinstance(plan_sha, str) or not plan_sha.strip():
        raise ValueError(
            f"O plano anterior ({prev_path.name}) não possui 'plan_sha256' válido "
            "(use plano-sabado.json ou plano-domingo.json)."
        )
    expected_sha = compute_plan_sha256(raw)
    if plan_sha != expected_sha:
        raise ValueError(
            f"O plano anterior ({prev_path.name}) falhou na verificação de integridade "
            f"(plan_sha256 divergente)."
        )

    weekend_day = raw.get("weekend_day")
    if weekend_day not in WEEKEND_DAYS:
        raise ValueError(
            f"O plano anterior ({prev_path.name}) deve ser um plano de fim de semana "
            f"(weekend_day='saturday' ou 'sunday', recebido {weekend_day!r}); "
            "planos da sessão R3 não são aceitos."
        )

    if raw.get("rehearsal") is True and not current_rehearsal:
        raise ValueError(
            f"Recusado: o plano anterior ({prev_path.name}) é de ensaio (rehearsal=true) "
            "e não pode ser usado em um sorteio oficial."
        )

    procs: set[str] = set()
    for idx, entry in enumerate(raw["items"]):
        if not isinstance(entry, Mapping):
            raise ValueError(
                f"Item inválido na posição {idx} do plano anterior ({prev_path.name})."
            )
        proc = entry.get("procurement")
        if not isinstance(proc, str) or not proc.strip():
            raise ValueError(
                f"Item na posição {idx} do plano anterior ({prev_path.name}) sem 'procurement'."
            )
        procs.add(proc)

    return {
        "file": prev_path.name,
        "plan_sha256": plan_sha,
        "file_sha256": file_sha256(prev_path),
        "procurements": procs,
    }


def _build_day_plan(
    *,
    day: str,
    group_a_items: Sequence[Mapping[str, Any]],
    group_b_items: Sequence[Mapping[str, Any]],
    seed: int,
    input_sha256: str,
    target_size: int,
    rehearsal: bool,
) -> dict[str, Any]:
    day_rng = random.Random(f"weekend-day:{day}:{seed}")
    day_system_first = random.Random(f"weekend-day-order:{day}:{seed}").random() < 0.5

    if day == "saturday":
        cur_pool = [dict(it) for it in group_a_items]
        sys_pool = [dict(it) for it in group_b_items]
    elif day == "sunday":
        sys_pool = [dict(it) for it in group_a_items]
        cur_pool = [dict(it) for it in group_b_items]
    else:
        raise ValueError(f"weekend_day não suportado: {day!r}")

    day_rng.shuffle(sys_pool)
    day_rng.shuffle(cur_pool)

    sys_blocks = split_into_balanced_blocks(sys_pool, max_size=MAX_BLOCK_ITEMS)
    cur_blocks = split_into_balanced_blocks(cur_pool, max_size=MAX_BLOCK_ITEMS)
    day_rng.shuffle(sys_blocks)
    day_rng.shuffle(cur_blocks)

    n_common = min(len(sys_blocks), len(cur_blocks))
    coin_first_cond = "system" if day_system_first else "current_tool"

    raw_pairs: list[list[tuple[str, list[dict[str, Any]]]]] = []
    for idx in range(n_common):
        if day_system_first:
            raw_pairs.append([("system", sys_blocks[idx]), ("current_tool", cur_blocks[idx])])
        else:
            raw_pairs.append([("current_tool", cur_blocks[idx]), ("system", sys_blocks[idx])])

    # At most one extra block exists because |len(A) - len(B)| <= 1 implies
    # |len(sys_blocks) - len(cur_blocks)| <= 1. Place it at the end when its condition matches
    # coin_first_cond, or at the start otherwise, so blocks strictly alternate.
    if len(sys_blocks) > n_common:
        extra_spec = [("system", sys_blocks[n_common])]
        if coin_first_cond == "system":
            raw_pairs.append(extra_spec)
        else:
            raw_pairs.insert(0, extra_spec)
    elif len(cur_blocks) > n_common:
        extra_spec = [("current_tool", cur_blocks[n_common])]
        if coin_first_cond == "current_tool":
            raw_pairs.append(extra_spec)
        else:
            raw_pairs.insert(0, extra_spec)

    # Derive day_first_condition directly from the actual first block of the day.
    actual_first_cond = raw_pairs[0][0][0]
    actual_second_cond = "current_tool" if actual_first_cond == "system" else "system"

    pairs_count = len(raw_pairs)
    break_after_pairs = [p for p in range(2, pairs_count, 2)]

    plan_items: list[dict[str, Any]] = []
    plan_pairs: list[dict[str, Any]] = []
    block_counter = 0
    item_counter = 0

    for pair_idx, blocks_spec in enumerate(raw_pairs, start=1):
        pair_blocks: list[dict[str, Any]] = []
        pair_procs: list[str] = []
        for cond, blk_items in blocks_spec:
            block_counter += 1
            blk_refs: list[dict[str, str]] = []
            for entry in blk_items:
                item_counter += 1
                if entry["procurement"] not in pair_procs:
                    pair_procs.append(entry["procurement"])
                plan_items.append(
                    {
                        "index": item_counter,
                        "procurement": entry["procurement"],
                        "item": entry["item"],
                        "description": entry["description"],
                        **_present_item_fields(entry),
                        "weekend_group": entry["weekend_group"],
                        "condition": cond,
                        "block": block_counter,
                        "pair": pair_idx,
                    }
                )
                blk_refs.append({"procurement": entry["procurement"], "item": entry["item"]})
            pair_blocks.append(
                {
                    "block": block_counter,
                    "condition": cond,
                    "items": blk_refs,
                }
            )
        plan_pairs.append(
            {
                "pair": pair_idx,
                "procurements": pair_procs,
                "blocks": pair_blocks,
                "break_after": (pair_idx % 2 == 0 and pair_idx < pairs_count),
            }
        )

    plan_body: dict[str, Any] = {
        "seed": int(seed),
        "rehearsal": bool(rehearsal),
        "weekend_day": day,
        "weekend_groups": (
            {"A": "current_tool", "B": "system"}
            if day == "saturday"
            else {"A": "system", "B": "current_tool"}
        ),
        "pair_order": "per-session",
        "day_first_condition": actual_first_cond,
        "day_second_condition": actual_second_cond,
        "input_sha256": input_sha256,
        "target_size": int(target_size),
        "items_count": len(plan_items),
        "blocks_count": block_counter,
        "pairs_count": pairs_count,
        "break_after_pairs": break_after_pairs,
        "items": plan_items,
        "pairs": plan_pairs,
    }
    return {**plan_body, "plan_sha256": compute_plan_sha256(plan_body)}


def draw_weekend_items(
    raw_data: Any,
    *,
    seed: int,
    sample_size: int = WEEKEND_TARGET_SIZE,
    allow_fewer: bool = False,
    rehearsal: bool = False,
    forbidden_procurements: Collection[str] | None = None,
    previous_plan_name: str | None = None,
) -> dict[str, Any]:
    """Draw up to `sample_size` items in queue order and build Saturday & Sunday plans."""
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError(
            f"A semente (--seed) deve ser um inteiro não negativo, recebido: {seed!r}."
        )
    if isinstance(sample_size, bool) or not isinstance(sample_size, int) or sample_size < 2:
        raise ValueError(
            f"O tamanho da amostra (--sample-size) deve ser um inteiro >= 2, recebido: "
            f"{sample_size!r}."
        )

    queue = validate_weekend_draw_input(raw_data)
    if forbidden_procurements:
        forbidden_by_norm: dict[str, str] = {}
        for f_proc in forbidden_procurements:
            forbidden_by_norm.setdefault(normalize_procurement_name(f_proc), f_proc)
        repeated: list[str] = []
        for proc, _ in queue:
            norm_proc = normalize_procurement_name(proc)
            if norm_proc in forbidden_by_norm:
                prev_name = forbidden_by_norm[norm_proc]
                repeated.append(proc if proc == prev_name else f"{proc} (antes {prev_name})")
        if repeated:
            origin = f" ({previous_plan_name})" if previous_plan_name else ""
            raise ValueError(
                f"Recusado: a fila contém contratação(ões) já usada(s) no plano anterior{origin}: "
                f"{', '.join(repeated)}. O 2º fim de semana não pode repetir contratações do 1º."
            )

    input_sha256 = compute_weekend_input_sha256(queue)

    rng = random.Random(seed)
    drawn_by_proc: list[tuple[str, list[dict[str, Any]]]] = []
    drawn_total = 0

    for proc, proc_items in queue:
        needed = sample_size - drawn_total
        if needed <= 0:
            break
        ordered_pool = sorted(proc_items, key=lambda row: row["item"])
        if len(ordered_pool) <= needed:
            picked = [dict(it) for it in ordered_pool]
        else:
            picked = [dict(it) for it in rng.sample(ordered_pool, needed)]
        drawn_by_proc.append((proc, picked))
        drawn_total += len(picked)

    if drawn_total < sample_size and not allow_fewer:
        missing = sample_size - drawn_total
        item_word = "item" if drawn_total == 1 else "itens"
        faltam_verb = "falta" if missing == 1 else "faltam"
        raise ValueError(
            f"A entrada tem apenas {drawn_total} {item_word}; {faltam_verb} {missing} para "
            f"completar {sample_size}. A próxima contratação da fila completa os {sample_size} "
            f"(ou passe --allow-fewer caso a fila realmente não tenha mais itens)."
        )

    group_a: list[dict[str, Any]] = []
    group_b: list[dict[str, Any]] = []
    proc_summary: list[dict[str, Any]] = []

    available_counts = {proc: len(items) for proc, items in queue}
    for proc, picked in drawn_by_proc:
        rng.shuffle(picked)
        half = len(picked) // 2
        proc_a = picked[:half]
        proc_b = picked[half : 2 * half]
        if len(picked) % 2 == 1:
            extra = picked[-1]
            diff = len(group_a) - len(group_b)
            if diff == 0:
                if rng.random() < 0.5:
                    proc_a.append(extra)
                else:
                    proc_b.append(extra)
            elif diff > 0:
                proc_b.append(extra)
            else:
                proc_a.append(extra)

        for it in proc_a:
            it["weekend_group"] = "A"
            group_a.append(it)
        for it in proc_b:
            it["weekend_group"] = "B"
            group_b.append(it)

        proc_summary.append(
            {
                "procurement": proc,
                "available_count": available_counts[proc],
                "drawn_count": len(picked),
                "group_a_count": len(proc_a),
                "group_b_count": len(proc_b),
            }
        )

    saturday_plan = _build_day_plan(
        day="saturday",
        group_a_items=group_a,
        group_b_items=group_b,
        seed=seed,
        input_sha256=input_sha256,
        target_size=sample_size,
        rehearsal=rehearsal,
    )
    sunday_plan = _build_day_plan(
        day="sunday",
        group_a_items=group_a,
        group_b_items=group_b,
        seed=seed,
        input_sha256=input_sha256,
        target_size=sample_size,
        rehearsal=rehearsal,
    )

    fewer_than_target = drawn_total < sample_size
    below_rule_target = (not rehearsal) and (drawn_total < WEEKEND_TARGET_SIZE)
    summary = {
        "seed": int(seed),
        "rehearsal": bool(rehearsal),
        "input_sha256": input_sha256,
        "target_size": int(sample_size),
        "rule_target_size": WEEKEND_TARGET_SIZE,
        "drawn_count": drawn_total,
        "allow_fewer": bool(allow_fewer),
        "fewer_than_target": fewer_than_target,
        "below_rule_target": below_rule_target,
        "missing_for_target": max(0, sample_size - drawn_total),
        "missing_for_rule_target": (
            max(0, WEEKEND_TARGET_SIZE - drawn_total) if not rehearsal else 0
        ),
        "below_rule_note": (
            f"Amostra com {drawn_total} de {WEEKEND_TARGET_SIZE} itens da regra."
            if below_rule_target
            else None
        ),
        "group_a_count": len(group_a),
        "group_b_count": len(group_b),
        "procurements": proc_summary,
        "saturday_plan_sha256": saturday_plan["plan_sha256"],
        "sunday_plan_sha256": sunday_plan["plan_sha256"],
    }
    return {
        "saturday_plan": saturday_plan,
        "sunday_plan": sunday_plan,
        "summary": summary,
    }


def _write_json_exclusive(path: Path, data: Any) -> None:
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    try:
        with path.open("x", encoding="utf-8") as handle:
            handle.write(payload)
    except FileExistsError as exc:
        raise ValueError(f"Recusado sobrescrever arquivo de plano já existente: {path}") from exc


def run_weekend_draw(
    *,
    input_path: Path | str,
    output_dir: Path | str,
    seed: int,
    first_weekend: bool = False,
    previous_plan_path: Path | str | None = None,
    sample_size: int = WEEKEND_TARGET_SIZE,
    allow_fewer: bool = False,
    rehearsal: bool = False,
) -> dict[str, Any]:
    """Load queue input JSON, draw weekend plans, and write non-existing output files."""
    if first_weekend and previous_plan_path is not None:
        raise ValueError("Informe apenas um entre --first-weekend e --previous-plan, nunca ambos.")
    if not first_weekend and previous_plan_path is None:
        raise ValueError(
            "É obrigatório informar --first-weekend (1º fim de semana) ou "
            "--previous-plan CAMINHO (2º fim de semana)."
        )

    in_path = Path(input_path)
    if not in_path.is_file():
        raise ValueError(f"Arquivo de entrada JSON não encontrado: {in_path}")
    try:
        raw_data = json.loads(in_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"JSON inválido no arquivo de entrada do sorteio: {in_path}") from exc

    prev_info: dict[str, Any] | None = None
    if previous_plan_path is not None:
        prev_info = _load_and_validate_previous_plan(
            Path(previous_plan_path), current_rehearsal=bool(rehearsal)
        )

    resolved_out_dir = Path(output_dir).resolve()
    _validate_draw_output_privacy(resolved_out_dir)

    sat_path = resolved_out_dir / SATURDAY_PLAN_FILENAME
    sun_path = resolved_out_dir / SUNDAY_PLAN_FILENAME
    summary_path = resolved_out_dir / WEEKEND_SUMMARY_FILENAME
    existing = [p.name for p in (sat_path, sun_path, summary_path) if p.exists()]
    if existing:
        raise ValueError(
            f"Recusado sobrescrever arquivo(s) já existente(s) em {resolved_out_dir}: "
            f"{', '.join(existing)}."
        )

    drawn = draw_weekend_items(
        raw_data,
        seed=seed,
        sample_size=sample_size,
        allow_fewer=allow_fewer,
        rehearsal=rehearsal,
        forbidden_procurements=prev_info["procurements"] if prev_info else None,
        previous_plan_name=prev_info["file"] if prev_info else None,
    )
    summary_payload = {
        **drawn["summary"],
        "first_weekend": bool(first_weekend),
        "previous_plan_file": prev_info["file"] if prev_info else None,
        "previous_plan_sha256": prev_info["plan_sha256"] if prev_info else None,
        "previous_plan_file_sha256": prev_info["file_sha256"] if prev_info else None,
        "input_file": in_path.name,
        "input_file_sha256": file_sha256(in_path),
        "saturday_plan_file": SATURDAY_PLAN_FILENAME,
        "sunday_plan_file": SUNDAY_PLAN_FILENAME,
    }

    resolved_out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    try:
        _write_json_exclusive(sat_path, drawn["saturday_plan"])
        written.append(sat_path)
        _write_json_exclusive(sun_path, drawn["sunday_plan"])
        written.append(sun_path)
        _write_json_exclusive(summary_path, summary_payload)
        written.append(summary_path)
    except BaseException:
        for created in written:
            created.unlink(missing_ok=True)
        raise

    return {
        **summary_payload,
        "output_dir": str(resolved_out_dir),
        "saturday_plan_path": str(sat_path),
        "sunday_plan_path": str(sun_path),
        "summary_path": str(summary_path),
    }
