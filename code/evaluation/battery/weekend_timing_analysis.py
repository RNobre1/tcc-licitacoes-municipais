"""Weekend controlled timing analysis for January (C52)."""

from __future__ import annotations

import json
import math
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scipy import stats

from evaluation.battery.timing_session_analysis import (
    INTERVAL_METHOD,
    LONG_ITEM_SECONDS_THRESHOLD,
    R3_ACCEPTANCE_MARGIN,
    VALID_CONDITIONS,
    _linear_quantile,
    _load_and_merge_exports,
    _load_and_validate_plan,
)
from evaluation.battery.timing_session_page import validate_repo_output_privacy
from evaluation.files import atomic_write_json, file_sha256


@dataclass(frozen=True, slots=True)
class WeekendInput:
    weekend_number: int
    saturday_plan_path: Path | str
    saturday_export_paths: Sequence[Path | str]
    sunday_plan_path: Path | str
    sunday_export_paths: Sequence[Path | str]


def _validate_weekend_plan_pair(
    sat_plan: Mapping[str, Any],
    sat_by_key: Mapping[tuple[str, str], Mapping[str, Any]],
    sun_plan: Mapping[str, Any],
    sun_by_key: Mapping[tuple[str, str], Mapping[str, Any]],
    *,
    weekend_number: int,
) -> dict[tuple[str, str], str]:
    if sat_plan.get("rehearsal") is not False:
        raise ValueError(f"Weekend {weekend_number} Saturday plan must have rehearsal=false")
    if sun_plan.get("rehearsal") is not False:
        raise ValueError(f"Weekend {weekend_number} Sunday plan must have rehearsal=false")

    if sat_plan.get("weekend_day") != "saturday":
        raise ValueError(
            f"Weekend {weekend_number} Saturday plan must have weekend_day='saturday', "
            f"got {sat_plan.get('weekend_day')!r}"
        )
    if sun_plan.get("weekend_day") != "sunday":
        raise ValueError(
            f"Weekend {weekend_number} Sunday plan must have weekend_day='sunday', "
            f"got {sun_plan.get('weekend_day')!r}"
        )

    if sat_plan.get("input_sha256") != sun_plan.get("input_sha256"):
        raise ValueError(
            f"Weekend {weekend_number} Saturday and Sunday plans have different input_sha256"
        )
    if sat_plan.get("seed") != sun_plan.get("seed"):
        raise ValueError(f"Weekend {weekend_number} Saturday and Sunday plans have different seeds")

    if set(sat_by_key) != set(sun_by_key):
        raise ValueError(
            f"Weekend {weekend_number} Saturday and Sunday plans do not cover the same items"
        )

    group_by_key: dict[tuple[str, str], str] = {}
    for key, sat_entry in sat_by_key.items():
        sun_entry = sun_by_key[key]
        grp_sat = sat_entry.get("weekend_group")
        grp_sun = sun_entry.get("weekend_group")
        if grp_sat not in ("A", "B") or grp_sat != grp_sun:
            raise ValueError(
                f"Weekend {weekend_number} item {key!r} has invalid/mismatched weekend_group"
            )
        exp_sat_cond = "current_tool" if grp_sat == "A" else "system"
        exp_sun_cond = "system" if grp_sat == "A" else "current_tool"
        if sat_entry.get("condition") != exp_sat_cond:
            raise ValueError(
                f"Weekend {weekend_number} Saturday item {key!r} has condition="
                f"{sat_entry.get('condition')!r}, expected {exp_sat_cond!r}"
            )
        if sun_entry.get("condition") != exp_sun_cond:
            raise ValueError(
                f"Weekend {weekend_number} Sunday item {key!r} has condition="
                f"{sun_entry.get('condition')!r}, expected {exp_sun_cond!r}"
            )
        group_by_key[key] = grp_sat

    return group_by_key


def _parse_estimated_value(raw_val: Any, *, field: str, idx: int) -> float | None:
    if raw_val is None:
        return None
    if isinstance(raw_val, bool) or not isinstance(raw_val, int | float):
        raise ValueError(f"Estimated values entry {idx} has invalid {field!r}: {raw_val!r}")
    val = float(raw_val)
    if not math.isfinite(val) or val <= 0.0:
        raise ValueError(
            f"Estimated values entry {idx} must have positive finite {field!r}, got {val!r}"
        )
    return val


def _load_estimated_values(
    path: Path,
    *,
    all_planned_keys: set[tuple[str, str]],
    paired_keys: set[tuple[str, str]],
) -> tuple[dict[str, Any], str]:
    if not path.is_file():
        raise ValueError(f"Estimated values JSON file does not exist: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid JSON in estimated values file: {path}") from exc

    entries = raw.get("items") if isinstance(raw, Mapping) else raw
    if not isinstance(entries, list):
        raise ValueError("Estimated values JSON must be a list of item objects")

    by_item_id = {f"{proc}_{item}": (proc, item) for proc, item in all_planned_keys}
    by_unique_item: dict[str, list[tuple[str, str]]] = {}
    for proc, item in all_planned_keys:
        by_unique_item.setdefault(item, []).append((proc, item))

    seen_keys: set[tuple[str, str]] = set()
    matched_paired = 0
    excluded_unpaired = 0
    missing_value = 0
    sys_logs: list[float] = []
    cur_logs: list[float] = []

    for idx, row in enumerate(entries):
        if not isinstance(row, Mapping):
            raise ValueError(f"Estimated values entry {idx} must be a JSON object")

        if "procurement" in row and "item" in row:
            proc = row.get("procurement")
            item = row.get("item")
            if not isinstance(proc, str) or not isinstance(item, str):
                raise ValueError(f"Estimated values entry {idx} has invalid procurement/item")
            key = (proc, item)
            if key not in all_planned_keys:
                raise ValueError(
                    f"Estimated values entry {idx} item {key!r} is outside the weekend plans"
                )
        elif "item_id" in row:
            iid = row.get("item_id")
            if not isinstance(iid, str) or not iid.strip():
                raise ValueError(f"Estimated values entry {idx} has invalid 'item_id'")
            if iid in by_item_id:
                key = by_item_id[iid]
            else:
                matches = by_unique_item.get(iid, [])
                if len(matches) == 1:
                    key = matches[0]
                elif len(matches) > 1:
                    raise ValueError(
                        f"Estimated values entry {idx} item_id {iid!r} is ambiguous across plans"
                    )
                else:
                    raise ValueError(
                        f"Estimated values entry {idx} item_id {iid!r} is outside the weekend plans"
                    )
        elif "item" in row:
            item = row.get("item")
            if not isinstance(item, str) or not item.strip():
                raise ValueError(f"Estimated values entry {idx} has invalid 'item'")
            matches = by_unique_item.get(item, [])
            if len(matches) == 1:
                key = matches[0]
            elif len(matches) > 1:
                raise ValueError(
                    f"Estimated values entry {idx} item {item!r} is ambiguous without procurement"
                )
            else:
                raise ValueError(
                    f"Estimated values entry {idx} item {item!r} is outside the weekend plans"
                )
        else:
            raise ValueError(
                f"Estimated values entry {idx} must identify an item "
                "('procurement'+'item' or 'item_id')"
            )

        if key in seen_keys:
            raise ValueError(f"Duplicate item {key!r} in estimated values file")
        seen_keys.add(key)

        if "current_tool" in row and "bank" in row:
            raise ValueError(
                f"Estimated values entry {idx} must not specify both 'current_tool' and 'bank'"
            )
        if "current_tool" in row:
            cur_raw = row["current_tool"]
            cur_field = "current_tool"
        elif "bank" in row:
            cur_raw = row["bank"]
            cur_field = "bank"
        else:
            raise ValueError(f"Estimated values entry {idx} missing 'current_tool' (or 'bank')")

        if "system" not in row:
            raise ValueError(f"Estimated values entry {idx} missing 'system'")

        cur_val = _parse_estimated_value(cur_raw, field=cur_field, idx=idx)
        sys_val = _parse_estimated_value(row["system"], field="system", idx=idx)

        if key not in paired_keys:
            excluded_unpaired += 1
            continue

        matched_paired += 1
        if cur_val is None or sys_val is None:
            missing_value += 1
            continue

        cur_logs.append(math.log(cur_val))
        sys_logs.append(math.log(sys_val))

    both_count = len(sys_logs)
    if both_count > 0:
        geom_sys = math.exp(math.fsum(sys_logs) / both_count)
        geom_cur = math.exp(math.fsum(cur_logs) / both_count)
        ratio: float | None = geom_sys / geom_cur
        geom_mean_value: dict[str, float] | None = {
            "system": geom_sys,
            "current_tool": geom_cur,
        }
    else:
        ratio = None
        geom_mean_value = None

    return (
        {
            "provided": True,
            "input_entries_count": len(entries),
            "matched_paired_items_count": matched_paired,
            "excluded_unpaired_items_count": excluded_unpaired,
            "missing_value_items_count": missing_value,
            "both_values_items_count": both_count,
            "geom_mean_value": geom_mean_value,
            "ratio_system_over_current_tool": ratio,
        },
        file_sha256(path),
    )


def _summarize_point_8_counts(
    paired_records_by_cond: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    estimated_value_summary: dict[str, Any],
) -> dict[str, Any]:
    paired_count = len(paired_records_by_cond["system"])
    prices_chosen: dict[str, Any] = {}
    reached_three: dict[str, Any] = {}
    no_price: dict[str, Any] = {}

    for cond in VALID_CONDITIONS:
        recs = paired_records_by_cond[cond]
        p_vals = sorted(int(r["prices_chosen"]) for r in recs)
        r3_cnt = sum(1 for r in recs if r["reached_three"])
        np_cnt = sum(1 for r in recs if r["outcome"] == "no_price")
        n = len(recs)
        prices_chosen[cond] = {
            "count": n,
            "total": sum(p_vals),
            "mean": (sum(p_vals) / n) if n else None,
            "median": _linear_quantile(p_vals, 0.5) if n else None,
        }
        reached_three[cond] = {
            "count": r3_cnt,
            "total": n,
            "proportion": (r3_cnt / n) if n else None,
        }
        no_price[cond] = {
            "count": np_cnt,
            "total": n,
            "proportion": (np_cnt / n) if n else None,
        }

    return {
        "paired_items_count": paired_count,
        "prices_chosen": prices_chosen,
        "reached_three": reached_three,
        "no_price": no_price,
        "estimated_value": estimated_value_summary,
    }


def _fmt_pt_float(val: float, decimals: int = 4) -> str:
    return f"{val:.{decimals}f}".replace(".", ",")


def _fmt_pt_pct(val: float) -> str:
    return f"{val * 100:.1f}%".replace(".", ",")


def _describe_second_day_change(ratio: float) -> str:
    diff = ratio - 1.0
    if abs(diff) < 1e-9:
        return "sem variação"
    if diff < 0:
        return f"{_fmt_pt_pct(-diff)} mais rápido"
    return f"{_fmt_pt_pct(diff)} mais lento"


def render_weekend_report_text(result: Mapping[str, Any]) -> str:
    """Render concise Portuguese summary text without leaking descriptions or observations."""
    lines: list[str] = []
    w_count = int(result["weekends_count"])
    w_label = "1 fim de semana" if w_count == 1 else f"{w_count} fins de semana"
    lines.append(f"Medição dos fins de semana de janeiro (C52) — {w_label}")
    lines.append("")

    planned = int(result["planned_items_count"])
    paired = int(result["paired_items_count"])
    excluded = int(result["excluded_items_count"])
    lines.append(f"Amostra pareada: {paired} de {planned} itens concluídos nas duas ferramentas.")
    if excluded > 0:
        reasons = result["excluded_items_by_reason"]
        lines.append(
            f"Itens que saíram da conta: {excluded} "
            f"(faltou sábado / só domingo: {reasons['missing_saturday']}; "
            f"faltou domingo / só sábado: {reasons['missing_sunday']}; "
            f"faltaram nos dois dias: {reasons['missing_both']}). "
            "Todos os números abaixo usam apenas os itens pareados."
        )
    else:
        lines.append("Nenhum item saiu da conta.")

    lines.append("")
    sat_r = float(result["by_day"]["saturday"]["ratio"])
    sun_r = float(result["by_day"]["sunday"]["ratio"])
    ref_margin = float(result["r3_reference_margin"])

    if result["opposite_sides_of_one"]:
        lines.append(
            "Razão conjunta (sistema / banco de preços): não apresentada como resumo "
            "porque a razão de sábado e a de domingo ficaram em lados opostos de 1."
        )
        lines.append(
            f"Razão por dia (descritiva, sem teste): sábado = {_fmt_pt_float(sat_r)}; "
            f"domingo = {_fmt_pt_float(sun_r)}."
        )
        lines.append(
            f"Referência do R3: {_fmt_pt_float(ref_margin, 2)} (sem veredito nesta medida)."
        )
    else:
        joint = result["joint"]
        j_ratio = float(joint["ratio"])
        ci_95 = joint["ci_95"]
        df = int(joint["degrees_of_freedom"])
        if ci_95 is not None:
            ci_str = f"IC 95%: [{_fmt_pt_float(ci_95[0])}; {_fmt_pt_float(ci_95[1])}]"
        else:
            ci_str = "IC 95%: indisponível (graus de liberdade insuficientes)"
        lines.append(
            f"Razão conjunta (sistema / banco de preços): {_fmt_pt_float(j_ratio)} "
            f"({ci_str}; gl = {df})."
        )
        lines.append(
            f"Referência do R3: {_fmt_pt_float(ref_margin, 2)} "
            "(sem veredito — o R3 é decidido apenas pela sessão)."
        )
        lines.append(
            f"Razão por dia (descritiva, sem teste): sábado = {_fmt_pt_float(sat_r)}; "
            f"domingo = {_fmt_pt_float(sun_r)}."
        )

    sec = result["second_day_ratio"]
    sys_sec = float(sec["system"])
    cur_sec = float(sec["current_tool"])
    lines.append(
        f"Segundo dia vs. primeiro (domingo / sábado, descritivo): "
        f"sistema = {_fmt_pt_float(sys_sec)} ({_describe_second_day_change(sys_sec)}); "
        f"banco de preços = {_fmt_pt_float(cur_sec)} ({_describe_second_day_change(cur_sec)})."
    )
    lines.append(
        "Observação: nos dois dias cada ferramenta avaliou itens diferentes, "
        "portanto esta razão mistura aprendizado e dificuldade dos itens (apenas descrição)."
    )

    lines.append("")
    p8 = result["point_8"]
    pc_sys = p8["prices_chosen"]["system"]
    pc_cur = p8["prices_chosen"]["current_tool"]
    r3_sys = p8["reached_three"]["system"]
    r3_cur = p8["reached_three"]["current_tool"]
    np_sys = p8["no_price"]["system"]
    np_cur = p8["no_price"]["current_tool"]

    lines.append(f"Resultado (ponto 8, sobre os mesmos {p8['paired_items_count']} itens):")
    lines.append(
        f"- Preços aceitos: sistema = {pc_sys['total']} (média {_fmt_pt_float(pc_sys['mean'], 2)}, "
        f"mediana {_fmt_pt_float(pc_sys['median'], 2)}); "
        f"banco de preços = {pc_cur['total']} (média {_fmt_pt_float(pc_cur['mean'], 2)}, "
        f"mediana {_fmt_pt_float(pc_cur['median'], 2)})."
    )
    lines.append(
        f"- Itens com três ou mais preços: "
        f"sistema = {r3_sys['count']}/{r3_sys['total']} ({_fmt_pt_pct(r3_sys['proportion'])}); "
        f"banco de preços = {r3_cur['count']}/{r3_cur['total']} "
        f"({_fmt_pt_pct(r3_cur['proportion'])})."
    )
    lines.append(
        f"- Itens sem preço comparável (desistência): "
        f"sistema = {np_sys['count']}/{np_sys['total']} ({_fmt_pt_pct(np_sys['proportion'])}); "
        f"banco de preços = {np_cur['count']}/{np_cur['total']} "
        f"({_fmt_pt_pct(np_cur['proportion'])})."
    )

    ev = p8["estimated_value"]
    if not ev["provided"]:
        lines.append("- Valores estimados: não informados.")
    elif ev["both_values_items_count"] == 0:
        lines.append(
            "- Valores estimados: arquivo informado, mas nenhum item pareado tem ambos os valores."
        )
    else:
        lines.append(
            f"- Valores estimados (sistema / banco de preços, sobre "
            f"{ev['both_values_items_count']} itens com ambos os valores): "
            f"razão das médias geométricas = {_fmt_pt_float(ev['ratio_system_over_current_tool'])}."
        )

    warnings = result["warnings"]
    if warnings["long_items_count"] > 0 or warnings["gap_items_count"] > 0:
        lines.append("")
        lines.append(
            f"Avisos operacionais (não alteram o cálculo): "
            f"itens acima de 1.800 s = {warnings['long_items_count']}; "
            f"itens com intervalo automático (> 60 s) = {warnings['gap_items_count']}."
        )

    return "\n".join(lines) + "\n"


def analyze_weekends(
    weekends: Sequence[WeekendInput],
    *,
    estimated_values_path: Path | str | None = None,
    output_path: Path | str | None = None,
    text_output_path: Path | str | None = None,
) -> dict[str, Any]:
    """Analyze 1 or 2 controlled timing weekends according to C52 decision rules."""
    if not weekends or len(weekends) > 2:
        raise ValueError(f"Expected 1 or 2 weekends, got {len(weekends)}")

    if output_path is not None:
        validate_repo_output_privacy(Path(output_path), label="weekend timing analysis")
    if text_output_path is not None:
        validate_repo_output_privacy(Path(text_output_path), label="weekend timing text report")

    seen_weekend_nums: set[int] = set()
    seen_procs: set[str] = set()
    all_planned_keys: set[tuple[str, str]] = set()
    all_paired_keys: set[tuple[str, str]] = set()

    paired_records_by_cond: dict[str, list[dict[str, Any]]] = {"system": [], "current_tool": []}
    weekend_summaries: list[dict[str, Any]] = []
    weekend_provenance: list[dict[str, Any]] = []

    cell_means_contrast: list[float] = []
    cell_sizes_flat: list[int] = []
    cell_sizes_nested: dict[str, dict[str, int]] = {}
    ss_residual = 0.0
    total_planned = 0
    total_paired = 0
    total_missing_sat = 0
    total_missing_sun = 0
    total_missing_both = 0
    total_long_items = 0
    total_gap_items = 0

    sat_day_logs: list[float] = []
    sun_day_logs: list[float] = []
    second_day_sys_logs: list[float] = []
    second_day_cur_logs: list[float] = []

    for w_inp in sorted(weekends, key=lambda w: w.weekend_number):
        if w_inp.weekend_number in seen_weekend_nums:
            raise ValueError(f"Duplicate weekend number: {w_inp.weekend_number}")
        seen_weekend_nums.add(w_inp.weekend_number)

        sat_plan, sat_by_key = _load_and_validate_plan(Path(w_inp.saturday_plan_path))
        sun_plan, sun_by_key = _load_and_validate_plan(Path(w_inp.sunday_plan_path))

        group_by_key = _validate_weekend_plan_pair(
            sat_plan,
            sat_by_key,
            sun_plan,
            sun_by_key,
            weekend_number=w_inp.weekend_number,
        )

        w_procs = {proc for proc, _ in sat_by_key}
        overlap = seen_procs & w_procs
        if overlap:
            raise ValueError(
                "Weekends must use different procurements; overlapping: "
                + ", ".join(sorted(overlap))
            )
        seen_procs.update(w_procs)

        sat_records, sat_exp_prov = _load_and_merge_exports(
            w_inp.saturday_export_paths,
            plan_sha256=str(sat_plan["plan_sha256"]),
            plan_by_key=sat_by_key,
        )
        sun_records, sun_exp_prov = _load_and_merge_exports(
            w_inp.sunday_export_paths,
            plan_sha256=str(sun_plan["plan_sha256"]),
            plan_by_key=sun_by_key,
        )

        sat_map = {(r["procurement"], r["item"]): r for r in sat_records}
        sun_map = {(r["procurement"], r["item"]): r for r in sun_records}

        planned_keys = set(group_by_key.keys())
        paired_keys = set(sat_map.keys()) & set(sun_map.keys())
        missing_sat = len(set(sun_map.keys()) - set(sat_map.keys()))
        missing_sun = len(set(sat_map.keys()) - set(sun_map.keys()))
        missing_both = len(planned_keys - (set(sat_map.keys()) | set(sun_map.keys())))

        all_planned_keys.update(planned_keys)
        all_paired_keys.update(paired_keys)
        total_planned += len(planned_keys)
        total_paired += len(paired_keys)
        total_missing_sat += missing_sat
        total_missing_sun += missing_sun
        total_missing_both += missing_both

        # Group paired records into A and B cells for this weekend
        a_sat_logs: list[float] = []
        a_sun_logs: list[float] = []
        b_sat_logs: list[float] = []
        b_sun_logs: list[float] = []
        contrasts_a: list[float] = []
        contrasts_b: list[float] = []

        for key in sorted(paired_keys):
            sat_rec = sat_map[key]
            sun_rec = sun_map[key]
            grp = group_by_key[key]
            ln_sat = math.log(float(sat_rec["active_seconds"]))
            ln_sun = math.log(float(sun_rec["active_seconds"]))

            if grp == "A":
                # Saturday = current_tool, Sunday = system
                a_sat_logs.append(ln_sat)
                a_sun_logs.append(ln_sun)
                contrasts_a.append(ln_sun - ln_sat)
                paired_records_by_cond["current_tool"].append(sat_rec)
                paired_records_by_cond["system"].append(sun_rec)
            else:
                # Saturday = system, Sunday = current_tool
                b_sat_logs.append(ln_sat)
                b_sun_logs.append(ln_sun)
                contrasts_b.append(ln_sat - ln_sun)
                paired_records_by_cond["system"].append(sat_rec)
                paired_records_by_cond["current_tool"].append(sun_rec)

        if not contrasts_a or not contrasts_b:
            raise ValueError(
                f"Weekend {w_inp.weekend_number} requires at least one paired item in both "
                f"group A (got {len(contrasts_a)}) and group B (got {len(contrasts_b)})"
            )

        mean_a = math.fsum(contrasts_a) / len(contrasts_a)
        mean_b = math.fsum(contrasts_b) / len(contrasts_b)
        cell_means_contrast.extend([mean_a, mean_b])
        cell_sizes_flat.extend([len(contrasts_a), len(contrasts_b)])
        cell_sizes_nested[f"weekend_{w_inp.weekend_number}"] = {
            "A": len(contrasts_a),
            "B": len(contrasts_b),
        }

        ss_residual += sum((d - mean_a) ** 2 for d in contrasts_a)
        ss_residual += sum((d - mean_b) ** 2 for d in contrasts_b)

        mean_a_sat = math.fsum(a_sat_logs) / len(a_sat_logs)
        mean_a_sun = math.fsum(a_sun_logs) / len(a_sun_logs)
        mean_b_sat = math.fsum(b_sat_logs) / len(b_sat_logs)
        mean_b_sun = math.fsum(b_sun_logs) / len(b_sun_logs)

        w_sat_log = mean_b_sat - mean_a_sat
        w_sun_log = mean_a_sun - mean_b_sun
        sat_day_logs.append(w_sat_log)
        sun_day_logs.append(w_sun_log)
        second_day_sys_logs.append(mean_a_sun - mean_b_sat)
        second_day_cur_logs.append(mean_b_sun - mean_a_sat)

        sat_long = sorted(
            int(sat_map[k]["plan_index"])
            for k in paired_keys
            if float(sat_map[k]["active_seconds"]) > LONG_ITEM_SECONDS_THRESHOLD
        )
        sun_long = sorted(
            int(sun_map[k]["plan_index"])
            for k in paired_keys
            if float(sun_map[k]["active_seconds"]) > LONG_ITEM_SECONDS_THRESHOLD
        )
        sat_gaps = sorted(
            int(sat_map[k]["plan_index"]) for k in paired_keys if sat_map[k]["has_gap"]
        )
        sun_gaps = sorted(
            int(sun_map[k]["plan_index"]) for k in paired_keys if sun_map[k]["has_gap"]
        )
        total_long_items += len(sat_long) + len(sun_long)
        total_gap_items += len(sat_gaps) + len(sun_gaps)

        weekend_summaries.append(
            {
                "weekend": w_inp.weekend_number,
                "planned_items_count": len(planned_keys),
                "paired_items_count": len(paired_keys),
                "excluded_items_count": len(planned_keys) - len(paired_keys),
                "excluded_items_by_reason": {
                    "missing_saturday": missing_sat,
                    "missing_sunday": missing_sun,
                    "missing_both": missing_both,
                },
                "cell_sizes": {"A": len(contrasts_a), "B": len(contrasts_b)},
                "cell_mean_log_contrast": {"A": mean_a, "B": mean_b},
                "saturday_ratio": math.exp(w_sat_log),
                "sunday_ratio": math.exp(w_sun_log),
                "long_items": {"saturday": sat_long, "sunday": sun_long},
                "gap_items": {"saturday": sat_gaps, "sunday": sun_gaps},
            }
        )
        weekend_provenance.append(
            {
                "weekend": w_inp.weekend_number,
                "seed": sat_plan.get("seed"),
                "input_sha256": sat_plan.get("input_sha256"),
                "saturday_plan_sha256": sat_plan["plan_sha256"],
                "sunday_plan_sha256": sun_plan["plan_sha256"],
                "saturday_exports": sat_exp_prov,
                "sunday_exports": sun_exp_prov,
            }
        )

    w_count = len(weekend_summaries)
    cells_count = len(cell_means_contrast)  # 2 * w_count
    df = total_paired - cells_count
    log_estimate = math.fsum(cell_means_contrast) / cells_count

    log_sat_ratio = math.fsum(sat_day_logs) / w_count
    log_sun_ratio = math.fsum(sun_day_logs) / w_count
    sat_ratio = math.exp(log_sat_ratio)
    sun_ratio = math.exp(log_sun_ratio)

    sat_cmp = round(sat_ratio, 12)
    sun_cmp = round(sun_ratio, 12)
    opposite_sides = (sat_cmp < 1.0 and sun_cmp > 1.0) or (sat_cmp > 1.0 and sun_cmp < 1.0)

    if df < 1:
        log_res_var: float | None = None
        se: float | None = None
        raw_ci_95: list[float] | None = None
    else:
        log_res_var = ss_residual / df
        se = math.sqrt(
            (log_res_var / (cells_count**2)) * math.fsum(1.0 / k for k in cell_sizes_flat)
        )
        t_95 = float(stats.t.ppf(0.975, df))
        raw_ci_95 = [
            math.exp(log_estimate - t_95 * se),
            math.exp(log_estimate + t_95 * se),
        ]

    if opposite_sides:
        joint_block: dict[str, Any] = {
            "interval_method": INTERVAL_METHOD,
            "ratio": None,
            "ci_95": None,
            "omitted_reason": "saturday_and_sunday_on_opposite_sides_of_one",
            "log_estimate": None,
            "standard_error": se,
            "degrees_of_freedom": int(df),
            "log_residual_variance": log_res_var,
            "cells_count": cells_count,
            "paired_items_count": total_paired,
            "cell_sizes": cell_sizes_nested,
        }
    else:
        joint_block = {
            "interval_method": INTERVAL_METHOD,
            "ratio": math.exp(log_estimate),
            "ci_95": raw_ci_95,
            "omitted_reason": "insufficient_degrees_of_freedom" if raw_ci_95 is None else None,
            "log_estimate": log_estimate,
            "standard_error": se,
            "degrees_of_freedom": int(df),
            "log_residual_variance": log_res_var,
            "cells_count": cells_count,
            "paired_items_count": total_paired,
            "cell_sizes": cell_sizes_nested,
        }

    second_day_sys = math.exp(math.fsum(second_day_sys_logs) / w_count)
    second_day_cur = math.exp(math.fsum(second_day_cur_logs) / w_count)

    if estimated_values_path is not None:
        est_summary, est_sha256 = _load_estimated_values(
            Path(estimated_values_path),
            all_planned_keys=all_planned_keys,
            paired_keys=all_paired_keys,
        )
    else:
        est_summary = {
            "provided": False,
            "input_entries_count": 0,
            "matched_paired_items_count": 0,
            "excluded_unpaired_items_count": 0,
            "missing_value_items_count": 0,
            "both_values_items_count": 0,
            "geom_mean_value": None,
            "ratio_system_over_current_tool": None,
        }
        est_sha256 = None

    point_8 = _summarize_point_8_counts(
        paired_records_by_cond,
        estimated_value_summary=est_summary,
    )

    result: dict[str, Any] = {
        "weekends_count": w_count,
        "planned_items_count": total_planned,
        "paired_items_count": total_paired,
        "excluded_items_count": total_planned - total_paired,
        "excluded_items_by_reason": {
            "missing_saturday": total_missing_sat,
            "missing_sunday": total_missing_sun,
            "missing_both": total_missing_both,
        },
        "r3_reference_margin": R3_ACCEPTANCE_MARGIN,
        "opposite_sides_of_one": opposite_sides,
        "joint": joint_block,
        "by_day": {
            "saturday": {"ratio": sat_ratio, "log_ratio": log_sat_ratio},
            "sunday": {"ratio": sun_ratio, "log_ratio": log_sun_ratio},
        },
        "second_day_ratio": {
            "system": second_day_sys,
            "current_tool": second_day_cur,
            "note": (
                "Descriptive ratio sunday/saturday of geometric means per tool across "
                "paired items; mixes learning and item difficulty."
            ),
        },
        "point_8": point_8,
        "weekends": weekend_summaries,
        "warnings": {
            "long_items_count": total_long_items,
            "gap_items_count": total_gap_items,
        },
        "provenance": {
            "r3_reference_margin": R3_ACCEPTANCE_MARGIN,
            "interval_method": INTERVAL_METHOD,
            "estimated_values_sha256": est_sha256,
            "weekends": weekend_provenance,
        },
    }

    if output_path is not None:
        atomic_write_json(Path(output_path), result)
    if text_output_path is not None:
        t_path = Path(text_output_path)
        t_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_txt = Path(f"{t_path}.tmp")
        tmp_txt.write_text(render_weekend_report_text(result), encoding="utf-8")
        os.replace(tmp_txt, t_path)

    return result
