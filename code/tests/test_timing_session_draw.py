"""Tests for the R3 timing session item draw (C42 / C34)."""

from __future__ import annotations

import hashlib
import json
import random
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest
from django.core.management import CommandError, call_command


def _build_synthetic_r3_eval_dir(
    base_dir: Path,
    *,
    report_specs: list[tuple[str, int, int]] | None = None,
    judged_measurement_indices: dict[str, list[int]] | None = None,
    price_guess_measurement_indices: dict[str, list[int]] | None = None,
    extra_price_guess_tuning: int = 3,
    shuffle_inputs: bool = False,
) -> Path:
    """Create a synthetic evaluation directory matching the real R3 universe counts.

    Default setup (139 measurement items -> 7 judged + 11 price_guess + 121 eligible):
    - Tuning: 20 items (plus optional price_guess items from tuning to verify
      only measurement-partition exclusions are counted).
    - Measurement: Beta has 77 items (4 judged, 4 price_guess -> 69 eligible),
      Alfa has 59 items (3 judged, 5 price_guess -> 51 eligible),
      Gama has 3 items (0 judged, 2 price_guess -> 1 eligible).
      Total measurement = 139, judged = 7, price_guess = 11, eligible = 121.
      Hamilton(40) over (51, 69, 1) -> (17, 23, 0).
    """
    eval_dir = base_dir / "eval"
    julgamento_dir = eval_dir / "julgamento"
    palpites_dir = eval_dir / "palpites"
    julgamento_dir.mkdir(parents=True, exist_ok=True)
    palpites_dir.mkdir(parents=True, exist_ok=True)

    if report_specs is None:
        # (report_id, tuning_count, measurement_count)
        report_specs = [
            ("Cotacao_Beta_01", 10, 77),
            ("Cotacao_Alfa_02", 7, 59),
            ("Cotacao_Gama_03", 3, 3),
        ]
    if judged_measurement_indices is None:
        judged_measurement_indices = {
            "Cotacao_Beta_01": [11, 12, 13, 14],
            "Cotacao_Alfa_02": [8, 9, 10],
            "Cotacao_Gama_03": [],
        }
    if price_guess_measurement_indices is None:
        price_guess_measurement_indices = {
            "Cotacao_Beta_01": [15, 16, 17, 18],
            "Cotacao_Alfa_02": [11, 12, 13, 14, 15],
            "Cotacao_Gama_03": [4, 5],
        }

    tuning_ids: list[str] = []
    measurement_ids: list[str] = []
    judged_queries: list[tuple[str, str]] = []
    anchor_rows: list[dict] = []

    raw_units = ["UN", "  unid. ", "CAIXA\n", "KG"]

    for rep_idx, (rep_id, n_tune, n_meas) in enumerate(report_specs):
        total = n_tune + n_meas
        rep_items = []
        judged_set = set(judged_measurement_indices.get(rep_id, []))
        pg_set = set(price_guess_measurement_indices.get(rep_id, []))

        for num in range(1, total + 1):
            item_id = f"{rep_id}_{num}"
            is_tuning = num <= n_tune
            if is_tuning:
                tuning_ids.append(item_id)
            else:
                measurement_ids.append(item_id)

            short_desc = f"Item {rep_idx + 1}-{num:03d}"
            # Keep internal spacing/newlines intact to test verbatim preservation in cadastro.json
            spec_desc = f"SEGREDO_SPEC_{rep_idx + 1}_{num:03d}  linha1\nlinha2"
            raw_unit = raw_units[(num + rep_idx) % len(raw_units)]
            qty: str | float = f"{num}.5" if num % 2 == 0 else num * 3

            rep_items.append(
                {
                    "item_number": num,
                    "short_description": short_desc,
                    "description": spec_desc,
                    "unit": raw_unit,
                    "quantity": qty,
                    "chosen_prices": [
                        {"unit_price": str(Decimal("10.00") + num)},
                        {"unit_price": str(Decimal("20.00") + num)},
                    ],
                }
            )

            if num in judged_set:
                judged_queries.append((item_id, f"{short_desc} {spec_desc}"))
            if num in pg_set:
                anchor_rows.append(
                    {
                        "order": len(anchor_rows) + 1,
                        "item_id": item_id,
                        "report_id": rep_id,
                        "geometric_mean_anchor": float(15 + num),
                    }
                )

        if shuffle_inputs:
            random.Random(777 + rep_idx).shuffle(rep_items)

        (eval_dir / f"{rep_id}.json").write_text(
            json.dumps({"report_id": rep_id, "items": rep_items}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    for idx in range(min(extra_price_guess_tuning, len(tuning_ids))):
        iid = tuning_ids[idx]
        rep_id = iid.rpartition("_")[0]
        anchor_rows.append(
            {
                "order": len(anchor_rows) + 1,
                "item_id": iid,
                "report_id": rep_id,
                "geometric_mean_anchor": 12.34,
            }
        )

    tuning_written = sorted(tuning_ids, reverse=shuffle_inputs)
    meas_written = sorted(measurement_ids, reverse=shuffle_inputs)
    split_hash = hashlib.sha256(
        json.dumps(
            {"tuning_items": tuning_written, "measurement_items": meas_written},
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    (eval_dir / "dataset_split.json").write_text(
        json.dumps(
            {
                "total_eligible_items": len(tuning_written) + len(meas_written),
                "tuning_count": len(tuning_written),
                "measurement_count": len(meas_written),
                "sha256_hash": split_hash,
                "tuning_items": tuning_written,
                "measurement_items": meas_written,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    pairs_payload = []
    pair_n = 1
    ordered_judged = list(reversed(judged_queries)) if shuffle_inputs else judged_queries
    for idx, (_iid, query) in enumerate(ordered_judged, start=1):
        code = f"I{idx:03d}"
        for c_idx in range(2):
            pairs_payload.append(
                {
                    "par": f"P{pair_n:04d}",
                    "item": code,
                    "consulta": query,
                    "candidato": f"Candidato {pair_n}-{c_idx}",
                }
            )
            pair_n += 1
    (julgamento_dir / "pares-amostra.json").write_text(
        json.dumps(pairs_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if shuffle_inputs:
        random.Random(888).shuffle(anchor_rows)
    (palpites_dir / "ancora-pontuacao.json").write_text(
        json.dumps(anchor_rows, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return eval_dir


def test_hamilton_69_51_1_allocates_23_17_0():
    from evaluation.battery.draw_common import apportion_hamilton

    alloc = apportion_hamilton({"R_A": 69, "R_B": 51, "R_C": 1}, 40)
    assert alloc == {"R_A": 23, "R_B": 17, "R_C": 0}
    assert sum(alloc.values()) == 40


def test_draw_timing_session_items_reproducibility_order_invariance_and_privacy(
    tmp_path: Path, capsys
):
    from evaluation.battery.timing_session_draw import TIMING_SESSION_DRAW_SEED

    assert TIMING_SESSION_DRAW_SEED == 999521271

    eval_a = _build_synthetic_r3_eval_dir(tmp_path / "run_a", shuffle_inputs=False)
    eval_b = _build_synthetic_r3_eval_dir(tmp_path / "run_b", shuffle_inputs=True)
    out_a = eval_a / "sessao-tempo"
    out_b = eval_b / "sessao-tempo"

    call_command(
        "draw_timing_session_items",
        eval_dir=str(eval_a),
        output_dir=str(out_a),
    )
    stdout_text = capsys.readouterr().out

    # Stdout prints counts only: no descriptions, report names, or item_ids
    assert "SEGREDO_SPEC" not in stdout_text
    assert "Cotacao_Alfa_02" not in stdout_text
    assert "Cotacao_Beta_01" not in stdout_text
    assert "Cotacao_Gama_03" not in stdout_text
    assert "Cotacao_" not in stdout_text
    assert "40" in stdout_text
    assert "121" in stdout_text

    call_command(
        "draw_timing_session_items",
        eval_dir=str(eval_b),
        output_dir=str(out_b),
    )

    itens_a = json.loads((out_a / "itens.json").read_text(encoding="utf-8"))
    itens_b = json.loads((out_b / "itens.json").read_text(encoding="utf-8"))
    cadastro_a = json.loads((out_a / "cadastro.json").read_text(encoding="utf-8"))
    cadastro_b = json.loads((out_b / "cadastro.json").read_text(encoding="utf-8"))
    manifesto_a = json.loads((out_a / "manifesto.json").read_text(encoding="utf-8"))

    assert itens_a == itens_b
    assert cadastro_a == cadastro_b
    assert len(itens_a) == 40
    assert len(cadastro_a) == 40

    # Active reports sorted by report_id: Cotacao_Alfa_02 (51->17), Cotacao_Beta_01 (69->23);
    # Cotacao_Gama_03 (1->0) gets 0 items and no label.
    assert manifesto_a["seed"] == 999521271
    assert manifesto_a["rng"] == "numpy.random.default_rng"
    assert manifesto_a["numpy_version"] == np.__version__
    assert manifesto_a["sample_size"] == 40
    assert manifesto_a["universe_count"] == 139
    assert manifesto_a["excluded_judged_count"] == 7
    assert manifesto_a["excluded_price_guess_count"] == 11
    assert manifesto_a["excluded_count"] == 18
    assert manifesto_a["eligible_count"] == 121
    assert manifesto_a["drawn_counts_by_stratum"] == {
        "Cotacao_Alfa_02": 17,
        "Cotacao_Beta_01": 23,
        "Cotacao_Gama_03": 0,
    }
    assert manifesto_a["label_to_report_id"] == {
        "Processo 1": "Cotacao_Alfa_02",
        "Processo 2": "Cotacao_Beta_01",
    }

    # No excluded items and no tuning items appear in drawn_item_ids
    drawn_ids = set(manifesto_a["drawn_item_ids"])
    assert len(drawn_ids) == 40
    assert drawn_ids.isdisjoint(set(manifesto_a["excluded_judged_item_ids"]))
    assert drawn_ids.isdisjoint(set(manifesto_a["excluded_price_guess_item_ids"]))
    for iid in drawn_ids:
        rep_id, _, num_str = iid.rpartition("_")
        num = int(num_str)
        # In our synthetic setup: tuning is 1..10 for Beta, 1..7 for Alfa, 1..3 for Gama
        if rep_id == "Cotacao_Alfa_02":
            assert num > 7
        elif rep_id == "Cotacao_Beta_01":
            assert num > 10
        else:
            raise AssertionError(f"Unexpected report drawn: {rep_id}")

    # Privacy of itens.json and cadastro.json: zero report names or numbers
    itens_raw_text = (out_a / "itens.json").read_text(encoding="utf-8")
    cadastro_raw_text = (out_a / "cadastro.json").read_text(encoding="utf-8")
    assert "Cotacao_" not in itens_raw_text
    assert "Cotacao_Alfa_02" not in cadastro_raw_text
    assert "Cotacao_Beta_01" not in cadastro_raw_text
    assert "Cotacao_Gama_03" not in cadastro_raw_text

    # Check schema and verbatim preservation of text/unit/quantity
    proc_counts: dict[str, int] = {}
    for row in itens_a:
        assert set(row.keys()) == {"procurement", "item", "description"}
        assert isinstance(row["item"], str)
        proc_counts[row["procurement"]] = proc_counts.get(row["procurement"], 0) + 1
    assert proc_counts == {"Processo 1": 17, "Processo 2": 23}

    # Verify build_timing_session_page accepts itens.json directly
    from evaluation.battery.timing_session_page import create_timing_session_plan

    plan = create_timing_session_plan(itens_a, seed=42)
    assert plan["items_count"] == 40
    assert plan["blocks_count"] == 14
    assert plan["pairs_count"] == 7

    # Check cadastro.json preserves unit/description verbatim (even unstripped "  unid. " and "\n")
    raw_units_seen = {row["unit"] for row in cadastro_a}
    assert "  unid. " in raw_units_seen
    assert "CAIXA\n" in raw_units_seen
    for row in cadastro_a:
        assert set(row.keys()) == {
            "procurement",
            "item",
            "short_description",
            "description",
            "quantity",
            "unit",
        }
        assert "  linha1\nlinha2" in row["description"]

    # Check manifest SHA-256 digests match written files and input files
    assert (
        manifesto_a["output_files"]["items"]["sha256"]
        == hashlib.sha256((out_a / "itens.json").read_bytes()).hexdigest()
    )
    assert (
        manifesto_a["output_files"]["registration"]["sha256"]
        == hashlib.sha256((out_a / "cadastro.json").read_bytes()).hexdigest()
    )
    assert (
        manifesto_a["input_files"]["price_guess_anchor"]["sha256"]
        == hashlib.sha256((eval_a / "palpites" / "ancora-pontuacao.json").read_bytes()).hexdigest()
    )
    assert manifesto_a["code_version"]["git_commit"]


def test_draw_timing_session_items_refusals(tmp_path: Path):
    from evaluation.battery.timing_session_draw import (
        draw_timing_session_items,
        run_timing_session_draw,
    )

    # 1. Refuses overwrite unless --force
    eval_dir = _build_synthetic_r3_eval_dir(tmp_path / "overwrite")
    out_dir = eval_dir / "sessao-tempo"
    call_command("draw_timing_session_items", eval_dir=str(eval_dir), output_dir=str(out_dir))
    with pytest.raises(CommandError, match="overwrite|--force"):
        call_command("draw_timing_session_items", eval_dir=str(eval_dir), output_dir=str(out_dir))
    call_command(
        "draw_timing_session_items",
        eval_dir=str(eval_dir),
        output_dir=str(out_dir),
        force=True,
    )

    # 2. Refuses repo output outside dados-dominio/
    fake_repo = tmp_path / "fake_repo"
    (fake_repo / ".git").mkdir(parents=True)
    with pytest.raises(CommandError, match="git repository|dados-dominio"):
        call_command(
            "draw_timing_session_items",
            eval_dir=str(eval_dir),
            output_dir=str(fake_repo / "code" / "sessao-tempo"),
        )
    allowed = fake_repo / "dados-dominio" / "sessao-tempo"
    call_command("draw_timing_session_items", eval_dir=str(eval_dir), output_dir=str(allowed))
    assert (allowed / "itens.json").is_file()

    # 3. Refuses wrong judged exclusion count (6 instead of 7)
    bad_j = _build_synthetic_r3_eval_dir(
        tmp_path / "bad_judged",
        judged_measurement_indices={
            "Cotacao_Beta_01": [11, 12, 13],
            "Cotacao_Alfa_02": [8, 9, 10],
            "Cotacao_Gama_03": [],
        },
    )
    with pytest.raises(ValueError, match="judged"):
        run_timing_session_draw(eval_dir=bad_j, output_dir=bad_j / "out")

    # 4. Refuses wrong price guess exclusion count (10 instead of 11 in measurement)
    bad_pg = _build_synthetic_r3_eval_dir(
        tmp_path / "bad_pg",
        price_guess_measurement_indices={
            "Cotacao_Beta_01": [15, 16, 17, 18],
            "Cotacao_Alfa_02": [11, 12, 13, 14],
            "Cotacao_Gama_03": [4, 5],
        },
    )
    with pytest.raises(ValueError, match="price guess"):
        run_timing_session_draw(eval_dir=bad_pg, output_dir=bad_pg / "out")

    # 5. Refuses wrong eligible count (e.g. expected_eligible != 121)
    bad_elig = _build_synthetic_r3_eval_dir(
        tmp_path / "bad_elig",
        report_specs=[
            ("Cotacao_Beta_01", 10, 76),
            ("Cotacao_Alfa_02", 7, 59),
            ("Cotacao_Gama_03", 3, 3),
        ],
    )
    with pytest.raises(ValueError, match="eligible"):
        run_timing_session_draw(eval_dir=bad_elig, output_dir=bad_elig / "out")

    # 6. Refuses tampered dataset_split.json sha256_hash
    bad_split = _build_synthetic_r3_eval_dir(tmp_path / "bad_split")
    sp_path = bad_split / "dataset_split.json"
    sp = json.loads(sp_path.read_text(encoding="utf-8"))
    sp["sha256_hash"] = "0" * 64
    sp_path.write_text(json.dumps(sp), encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256"):
        run_timing_session_draw(eval_dir=bad_split, output_dir=bad_split / "out")

    # 7. Refuses when Hamilton allocates exactly 1 item to a report
    # 52 + 2 = 54 eligible, sample_size=40 -> 52*40/54=38.52, 2*40/54=1.48 -> (39, 1)
    one_item_universe = [
        {
            "item_id": f"R1_{i}",
            "report_id": "R1",
            "item_number": i,
            "short_description": f"S1-{i}",
            "description": f"D1-{i}",
            "quantity": "1",
            "unit": "UN",
        }
        for i in range(1, 53)
    ] + [
        {
            "item_id": f"R2_{i}",
            "report_id": "R2",
            "item_number": i,
            "short_description": f"S2-{i}",
            "description": f"D2-{i}",
            "quantity": "1",
            "unit": "UN",
        }
        for i in range(1, 3)
    ]
    with pytest.raises(ValueError, match="1 item|at least 2"):
        draw_timing_session_items(
            one_item_universe,
            judged_item_ids=[],
            price_guess_item_ids=[],
            sample_size=40,
            expected_judged_count=None,
            expected_price_guess_count=None,
            expected_eligible_count=None,
        )
