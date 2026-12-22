"""Tests for the R3 timing session item draw (C42 / C34)."""

from __future__ import annotations

import hashlib
import json
import os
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
        assert set(row.keys()) == {"procurement", "item", "description", "unit", "quantity"}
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


def _assert_no_sentinels(exc_msg: str, sentinels: tuple[str, ...]) -> None:
    for s in sentinels:
        assert s not in exc_msg, f"Sentinel {s!r} leaked into error message: {exc_msg!r}"


def test_i1_draw_errors_omit_identifiers_and_content_and_report_positions(tmp_path: Path):
    from evaluation.battery.draw_common import (
        apportion_hamilton,
        load_json_file,
        load_quotation_reports,
        parse_item_stratum_id,
        resolve_sample_exclusions,
    )
    from evaluation.battery.timing_session_draw import (
        draw_timing_session_items,
        run_timing_session_draw,
    )

    sentinels = (
        "SEGREDO_REP",
        "SEGREDO_ITEM",
        "SEGREDO_DESC",
        "SEGREDO_ARQUIVO",
        "SEGREDO_CODIGO",
    )

    # 1. apportion_hamilton & parse_item_stratum_id & load_json_file
    with pytest.raises(ValueError, match="1st stratum") as exc:
        apportion_hamilton({"SEGREDO_REP_A": -1, "SEGREDO_REP_B": 5}, 2)
    _assert_no_sentinels(str(exc.value), sentinels)

    with pytest.raises(ValueError) as exc:
        parse_item_stratum_id("SEGREDO_ITEM_SEM_NUMERO")
    _assert_no_sentinels(str(exc.value), sentinels)

    missing_json = tmp_path / "SEGREDO_ARQUIVO_ausente.json"
    with pytest.raises(ValueError) as exc:
        load_json_file(missing_json, label="Sample pairs file")
    _assert_no_sentinels(str(exc.value), sentinels)

    # 2. _coerce_candidate / draw_timing_session_items failure paths (lines 66, 111-132, 190-192)
    valid_row = {
        "item_id": "SEGREDO_REP_1_1",
        "report_id": "SEGREDO_REP_1",
        "item_number": 1,
        "short_description": "Curta",
        "description": "SEGREDO_DESC_1",
        "quantity": "2",
        "unit": "UN",
    }

    with pytest.raises(ValueError, match="2nd") as exc:
        draw_timing_session_items(
            [valid_row, "SEGREDO_ITEM_INVALID_RAW"],  # type: ignore[list-item]
            judged_item_ids=[],
            price_guess_item_ids=[],
            sample_size=1,
            expected_judged_count=None,
            expected_price_guess_count=None,
            expected_eligible_count=None,
        )
    _assert_no_sentinels(str(exc.value), sentinels)

    for bad_patch in (
        {"short_description": 123},
        {"description": None},
        {"item_id": " SEGREDO_ITEM_BAD "},
        {"item_id": "SEGREDO_REP_1_1"},  # duplicate of 1st
        {"report_id": " SEGREDO_REP_BAD "},
        {"item_number": "17"},
        {"description": "   ", "short_description": ""},
        {"unit": "   "},
        {"quantity": None},
    ):
        bad_row = {
            **valid_row,
            "item_id": "SEGREDO_ITEM_2",
            "item_number": 2,
            **bad_patch,
        }
        with pytest.raises(ValueError, match="2nd") as exc:
            draw_timing_session_items(
                [valid_row, bad_row],
                judged_item_ids=[],
                price_guess_item_ids=[],
                sample_size=2,
                expected_judged_count=None,
                expected_price_guess_count=None,
                expected_eligible_count=None,
            )
        _assert_no_sentinels(str(exc.value), sentinels)

    # single-item stratum refusal must print stratum ordinal, never report_id
    one_item_universe = [
        {
            "item_id": f"SEGREDO_REP_A_{i}",
            "report_id": "SEGREDO_REP_A",
            "item_number": i,
            "short_description": f"S1-{i}",
            "description": f"SEGREDO_DESC_A_{i}",
            "quantity": "1",
            "unit": "UN",
        }
        for i in range(1, 53)
    ] + [
        {
            "item_id": f"SEGREDO_REP_B_{i}",
            "report_id": "SEGREDO_REP_B",
            "item_number": i,
            "short_description": f"S2-{i}",
            "description": f"SEGREDO_DESC_B_{i}",
            "quantity": "1",
            "unit": "UN",
        }
        for i in range(1, 3)
    ]
    with pytest.raises(ValueError, match="2nd") as exc:
        draw_timing_session_items(
            one_item_universe,
            judged_item_ids=[],
            price_guess_item_ids=[],
            sample_size=40,
            expected_judged_count=None,
            expected_price_guess_count=None,
            expected_eligible_count=None,
        )
    _assert_no_sentinels(str(exc.value), sentinels)

    # 3. _load_price_guess_exclusions failure paths (lines 295-298)
    eval_base = _build_synthetic_r3_eval_dir(
        tmp_path / "pg_errs",
        report_specs=[("SEGREDO_REP_Alfa_Cotacao", 2, 18)],
        judged_measurement_indices={"SEGREDO_REP_Alfa_Cotacao": [3]},
        price_guess_measurement_indices={"SEGREDO_REP_Alfa_Cotacao": [4]},
        extra_price_guess_tuning=0,
    )
    anc_path = eval_base / "palpites" / "ancora-pontuacao.json"
    anc_path.write_text(
        json.dumps([{"item_id": "SEGREDO_ITEM_4"}, {"item_id": "SEGREDO_ITEM_4"}]),
        encoding="utf-8",
    )
    # 1st entry outside split (SEGREDO_ITEM_4 not in split)
    with pytest.raises(ValueError, match="1st") as exc:
        run_timing_session_draw(
            eval_dir=eval_base,
            output_dir=tmp_path / "out_pg_1",
            sample_size=4,
            expected_judged_count=1,
            expected_price_guess_count=1,
            expected_eligible_count=16,
        )
    _assert_no_sentinels(str(exc.value), sentinels)

    # Duplicate item_id at 2nd entry
    anc_path.write_text(
        json.dumps(
            [
                {"item_id": "SEGREDO_REP_Alfa_Cotacao_4"},
                {"item_id": "SEGREDO_REP_Alfa_Cotacao_4"},
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="2nd") as exc:
        run_timing_session_draw(
            eval_dir=eval_base,
            output_dir=tmp_path / "out_pg_2",
            sample_size=4,
            expected_judged_count=1,
            expected_price_guess_count=1,
            expected_eligible_count=16,
        )
    _assert_no_sentinels(str(exc.value), sentinels)

    # 4. run_timing_session_draw item/report validation failure paths (lines 370-381)
    def make_sentinel_eval(sub: str) -> Path:
        return _build_synthetic_r3_eval_dir(
            tmp_path / sub,
            report_specs=[
                ("SEGREDO_REP_Alfa_Cotacao", 5, 15),
                ("SEGREDO_REP_Beta_Cotacao", 5, 15),
            ],
            judged_measurement_indices={
                "SEGREDO_REP_Alfa_Cotacao": [6],
                "SEGREDO_REP_Beta_Cotacao": [],
            },
            price_guess_measurement_indices={
                "SEGREDO_REP_Alfa_Cotacao": [7],
                "SEGREDO_REP_Beta_Cotacao": [],
            },
            extra_price_guess_tuning=0,
        )

    # Missing item 17 from 1st report
    e_miss_item = make_sentinel_eval("miss_item")
    r1_path = e_miss_item / "SEGREDO_REP_Alfa_Cotacao.json"
    r1_data = json.loads(r1_path.read_text(encoding="utf-8"))
    r1_data["items"] = [it for it in r1_data["items"] if it["item_number"] != 17]
    r1_path.write_text(json.dumps(r1_data), encoding="utf-8")
    with pytest.raises(ValueError, match="17th.*1st") as exc:
        run_timing_session_draw(
            eval_dir=e_miss_item,
            output_dir=tmp_path / "out_miss_item",
            sample_size=10,
            expected_judged_count=1,
            expected_price_guess_count=1,
            expected_eligible_count=28,
        )
    _assert_no_sentinels(str(exc.value), sentinels)

    # Missing stratum (remove 2nd report file, rename another so glob finds 1st report)
    e_miss_rep = make_sentinel_eval("miss_rep")
    (e_miss_rep / "SEGREDO_REP_Beta_Cotacao.json").unlink()
    with pytest.raises(ValueError, match="(?i)missing") as exc:
        run_timing_session_draw(
            eval_dir=e_miss_rep,
            output_dir=tmp_path / "out_miss_rep",
            sample_size=10,
            expected_judged_count=1,
            expected_price_guess_count=1,
            expected_eligible_count=28,
        )
    _assert_no_sentinels(str(exc.value), sentinels)

    # Invalid short_description at 17th item of 1st report
    e_bad_short = make_sentinel_eval("bad_short")
    r1_path = e_bad_short / "SEGREDO_REP_Alfa_Cotacao.json"
    r1_data = json.loads(r1_path.read_text(encoding="utf-8"))
    for it in r1_data["items"]:
        if it["item_number"] == 17:
            it["short_description"] = 999
    r1_path.write_text(json.dumps(r1_data), encoding="utf-8")
    with pytest.raises(ValueError, match="17th.*1st") as exc:
        run_timing_session_draw(
            eval_dir=e_bad_short,
            output_dir=tmp_path / "out_bad_short",
            sample_size=10,
            expected_judged_count=1,
            expected_price_guess_count=1,
            expected_eligible_count=28,
        )
    _assert_no_sentinels(str(exc.value), sentinels)

    # Missing description at 17th item of 1st report
    e_bad_desc = make_sentinel_eval("bad_desc")
    r1_path = e_bad_desc / "SEGREDO_REP_Alfa_Cotacao.json"
    r1_data = json.loads(r1_path.read_text(encoding="utf-8"))
    for it in r1_data["items"]:
        if it["item_number"] == 17:
            it["description"] = None
    r1_path.write_text(json.dumps(r1_data), encoding="utf-8")
    with pytest.raises(ValueError, match="17th.*1st") as exc:
        run_timing_session_draw(
            eval_dir=e_bad_desc,
            output_dir=tmp_path / "out_bad_desc",
            sample_size=10,
            expected_judged_count=1,
            expected_price_guess_count=1,
            expected_eligible_count=28,
        )
    _assert_no_sentinels(str(exc.value), sentinels)

    # 5. draw_common.resolve_sample_exclusions & load_quotation_reports failure paths
    e_bad_pa = make_sentinel_eval("bad_pa")
    pa_path = e_bad_pa / "julgamento" / "pares-amostra.json"
    pa_path.write_text(
        json.dumps(
            [{"par": "P1", "item": "SEGREDO_CODIGO_1", "consulta": "SEGREDO_DESC_NAO_CASA"}]
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="1st") as exc:
        resolve_sample_exclusions(
            sample_pairs_path=pa_path,
            item_queries_by_id={"SEGREDO_REP_A_1": "Outra query"},
        )
    _assert_no_sentinels(str(exc.value), sentinels)

    pa_path.write_text(
        json.dumps(
            [
                {"par": "P1", "item": "SEGREDO_CODIGO_1", "consulta": "SEGREDO_DESC_1"},
                {"par": "P2", "item": "SEGREDO_CODIGO_1", "consulta": "SEGREDO_DESC_2"},
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="inconsistent.*2nd|2nd.*inconsistent") as exc:
        resolve_sample_exclusions(
            sample_pairs_path=pa_path,
            item_queries_by_id={"SEGREDO_REP_A_1": "SEGREDO_DESC_1"},
        )
    _assert_no_sentinels(str(exc.value), sentinels)

    rep_err_dir = tmp_path / "rep_err_dir"
    rep_err_dir.mkdir()
    (rep_err_dir / "SEGREDO_ARQUIVO_1_Cotacao.json").write_text(
        json.dumps(
            {"report_id": "SEGREDO_REP_1", "items": [{"item_number": 1}, {"item_number": 1}]}
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="2nd.*1st|1st.*2nd") as exc:
        load_quotation_reports(rep_err_dir)
    _assert_no_sentinels(str(exc.value), sentinels)


def test_i2_cadastro_stores_verbatim_report_description_not_composed_query(tmp_path: Path):
    from evaluation.battery.timing_session_draw import run_timing_session_draw
    from evaluation.benchmark import compose_query_text

    eval_dir = _build_synthetic_r3_eval_dir(tmp_path / "verbatim_desc")
    out_dir = eval_dir / "sessao-tempo"
    run_timing_session_draw(eval_dir=eval_dir, output_dir=out_dir)

    itens = json.loads((out_dir / "itens.json").read_text(encoding="utf-8"))
    cadastro = json.loads((out_dir / "cadastro.json").read_text(encoding="utf-8"))
    manifesto = json.loads((out_dir / "manifesto.json").read_text(encoding="utf-8"))
    label_to_report = manifesto["label_to_report_id"]

    # Map original report items by (report_id, item_number)
    report_items: dict[tuple[str, int], dict] = {}
    for rep_id in label_to_report.values():
        rep_data = json.loads((eval_dir / f"{rep_id}.json").read_text(encoding="utf-8"))
        for entry in rep_data["items"]:
            report_items[(rep_id, entry["item_number"])] = entry

    assert len(cadastro) == 40
    for it_row, cad_row in zip(itens, cadastro, strict=True):
        rep_id = label_to_report[cad_row["procurement"]]
        orig = report_items[(rep_id, cad_row["item"])]
        assert orig["short_description"] != orig["description"]
        expected_composed = compose_query_text(orig["short_description"], orig["description"])
        assert expected_composed != orig["description"]

        assert cad_row["short_description"] == orig["short_description"]
        assert cad_row["description"] == orig["description"]
        assert cad_row["description"] != expected_composed
        assert it_row["description"] == expected_composed


def test_i2_fixed_synthetic_sample_snapshot(tmp_path: Path):
    from evaluation.battery.timing_session_draw import (
        TIMING_SESSION_DRAW_SEED,
        run_timing_session_draw,
    )

    eval_dir = _build_synthetic_r3_eval_dir(tmp_path / "snapshot")
    out_dir = eval_dir / "sessao-tempo"
    run_timing_session_draw(
        eval_dir=eval_dir,
        output_dir=out_dir,
        seed=TIMING_SESSION_DRAW_SEED,
    )
    manifesto = json.loads((out_dir / "manifesto.json").read_text(encoding="utf-8"))
    assert manifesto["drawn_item_ids"] == [
        "Cotacao_Alfa_02_18",
        "Cotacao_Alfa_02_22",
        "Cotacao_Alfa_02_27",
        "Cotacao_Alfa_02_33",
        "Cotacao_Alfa_02_34",
        "Cotacao_Alfa_02_38",
        "Cotacao_Alfa_02_40",
        "Cotacao_Alfa_02_41",
        "Cotacao_Alfa_02_43",
        "Cotacao_Alfa_02_46",
        "Cotacao_Alfa_02_53",
        "Cotacao_Alfa_02_56",
        "Cotacao_Alfa_02_58",
        "Cotacao_Alfa_02_59",
        "Cotacao_Alfa_02_60",
        "Cotacao_Alfa_02_65",
        "Cotacao_Alfa_02_66",
        "Cotacao_Beta_01_19",
        "Cotacao_Beta_01_22",
        "Cotacao_Beta_01_26",
        "Cotacao_Beta_01_27",
        "Cotacao_Beta_01_30",
        "Cotacao_Beta_01_31",
        "Cotacao_Beta_01_33",
        "Cotacao_Beta_01_34",
        "Cotacao_Beta_01_35",
        "Cotacao_Beta_01_40",
        "Cotacao_Beta_01_43",
        "Cotacao_Beta_01_47",
        "Cotacao_Beta_01_50",
        "Cotacao_Beta_01_58",
        "Cotacao_Beta_01_60",
        "Cotacao_Beta_01_62",
        "Cotacao_Beta_01_68",
        "Cotacao_Beta_01_71",
        "Cotacao_Beta_01_74",
        "Cotacao_Beta_01_75",
        "Cotacao_Beta_01_79",
        "Cotacao_Beta_01_80",
        "Cotacao_Beta_01_82",
    ]


def test_m1_force_write_failure_on_second_or_third_file_leaves_all_targets_untouched(
    tmp_path: Path, monkeypatch
):
    from evaluation.battery.timing_session_draw import run_timing_session_draw

    eval_dir = _build_synthetic_r3_eval_dir(tmp_path / "atomic_draw")
    out_dir = eval_dir / "sessao-tempo"
    run_timing_session_draw(eval_dir=eval_dir, output_dir=out_dir, seed=101)

    orig_itens = (out_dir / "itens.json").read_bytes()
    orig_cadastro = (out_dir / "cadastro.json").read_bytes()
    orig_manifesto = (out_dir / "manifesto.json").read_bytes()

    orig_write_text = Path.write_text

    def _make_flaky_write(fail_idx: int, parents: list[Path]):
        calls = 0

        def _flaky(self: Path, data: str, *args, **kwargs):
            nonlocal calls
            if self.parent == out_dir:
                calls += 1
                parents.append(self.parent)
                if calls == fail_idx:
                    raise OSError(f"simulated write failure #{fail_idx}")
            return orig_write_text(self, data, *args, **kwargs)

        return _flaky

    for fail_on_call in (2, 3):
        seen_parents: list[Path] = []
        monkeypatch.setattr(Path, "write_text", _make_flaky_write(fail_on_call, seen_parents))
        with pytest.raises(OSError, match="simulated write failure"):
            run_timing_session_draw(
                eval_dir=eval_dir,
                output_dir=out_dir,
                seed=202,
                force=True,
            )
        monkeypatch.undo()

        assert seen_parents and all(parent == out_dir for parent in seen_parents)
        assert (out_dir / "itens.json").read_bytes() == orig_itens
        assert (out_dir / "cadastro.json").read_bytes() == orig_cadastro
        assert (out_dir / "manifesto.json").read_bytes() == orig_manifesto
        assert sorted(f.name for f in out_dir.iterdir()) == [
            "cadastro.json",
            "itens.json",
            "manifesto.json",
        ]


def test_d2_itens_json_uses_per_procurement_positions_matching_cadastro_order(tmp_path: Path):
    from evaluation.battery.timing_session_draw import run_timing_session_draw
    from evaluation.benchmark import compose_query_text

    eval_dir = _build_synthetic_r3_eval_dir(tmp_path / "d2_positions")
    out_dir = eval_dir / "sessao-tempo"
    run_timing_session_draw(eval_dir=eval_dir, output_dir=out_dir)

    itens = json.loads((out_dir / "itens.json").read_text(encoding="utf-8"))
    cadastro = json.loads((out_dir / "cadastro.json").read_text(encoding="utf-8"))

    p1_items = [r["item"] for r in itens if r["procurement"] == "Processo 1"]
    p2_items = [r["item"] for r in itens if r["procurement"] == "Processo 2"]
    assert p1_items == [str(i) for i in range(1, 18)]
    assert p2_items == [str(i) for i in range(1, 24)]

    # Each position follows cadastro.json order within its procurement
    pos_by_proc: dict[str, int] = {}
    for it_row, cad_row in zip(itens, cadastro, strict=True):
        proc = cad_row["procurement"]
        pos_by_proc[proc] = pos_by_proc.get(proc, 0) + 1
        assert it_row["procurement"] == proc
        assert it_row["item"] == str(pos_by_proc[proc])
        assert it_row["description"] == compose_query_text(
            cad_row["short_description"], cad_row["description"]
        )


def test_d3_itens_json_includes_raw_report_unit_and_quantity(tmp_path: Path):
    from evaluation.battery.timing_session_draw import run_timing_session_draw
    from evaluation.battery.timing_session_page import create_timing_session_plan

    eval_dir = _build_synthetic_r3_eval_dir(tmp_path / "d3_draw")
    # Customize one item in Alfa with explicit "Caixa com 100" unit
    rep_path = eval_dir / "Cotacao_Alfa_02.json"
    rep_data = json.loads(rep_path.read_text(encoding="utf-8"))
    for it in rep_data["items"]:
        it["unit"] = "Caixa com 100"
        it["quantity"] = "12.5"
    rep_path.write_text(json.dumps(rep_data, ensure_ascii=False, indent=2), encoding="utf-8")

    out_dir = eval_dir / "sessao-tempo"
    run_timing_session_draw(eval_dir=eval_dir, output_dir=out_dir)

    itens = json.loads((out_dir / "itens.json").read_text(encoding="utf-8"))
    cadastro = json.loads((out_dir / "cadastro.json").read_text(encoding="utf-8"))
    assert len(itens) == 40
    for it_row, cad_row in zip(itens, cadastro, strict=True):
        assert "unit" in it_row
        assert "quantity" in it_row
        assert it_row["unit"] == cad_row["unit"]
        assert it_row["quantity"] == cad_row["quantity"]
        if it_row["procurement"] == "Processo 1":
            assert it_row["unit"] == "Caixa com 100"
            assert it_row["quantity"] == "12.5"

    # Raw unit must NOT be canonicalized to CAT:CX
    assert "CAT:CX" not in (out_dir / "itens.json").read_text(encoding="utf-8")

    # create_timing_session_plan accepts itens.json directly and carries unit/quantity
    plan = create_timing_session_plan(itens, seed=42)
    assert all("unit" in entry and "quantity" in entry for entry in plan["items"])


def _staged_replace_failing_on(fail_idx: int, out_dir: Path, real_replace):
    """Fail the Nth replacement of a staged temporary file into out_dir, pass every other call."""
    calls = 0

    def _flaky(src, dst, *args, **kwargs):
        nonlocal calls
        if Path(src).suffix == ".tmp" and Path(dst).parent == out_dir:
            calls += 1
            if calls == fail_idx:
                raise OSError(f"simulated replace failure #{fail_idx}")
        return real_replace(src, dst, *args, **kwargs)

    return _flaky


def test_os_replace_failure_on_second_or_third_file_restores_previous_outputs(
    tmp_path: Path, monkeypatch
):
    from evaluation.battery.timing_session_draw import run_timing_session_draw

    eval_dir = _build_synthetic_r3_eval_dir(tmp_path / "replace_draw")
    out_dir = eval_dir / "sessao-tempo"
    run_timing_session_draw(eval_dir=eval_dir, output_dir=out_dir, seed=101)

    orig = {
        name: (out_dir / name).read_bytes()
        for name in ("itens.json", "cadastro.json", "manifesto.json")
    }

    real_replace = os.replace
    for fail_on_call in (2, 3):
        monkeypatch.setattr(
            os, "replace", _staged_replace_failing_on(fail_on_call, out_dir, real_replace)
        )
        with pytest.raises(OSError, match="simulated replace failure"):
            run_timing_session_draw(eval_dir=eval_dir, output_dir=out_dir, seed=202, force=True)
        monkeypatch.setattr(os, "replace", real_replace)

        for name, data in orig.items():
            assert (out_dir / name).read_bytes() == data, (
                f"{name} changed after call {fail_on_call}"
            )
        assert sorted(f.name for f in out_dir.iterdir()) == sorted(orig)


def test_os_replace_failure_without_previous_outputs_leaves_no_file(tmp_path: Path, monkeypatch):
    from evaluation.battery.timing_session_draw import run_timing_session_draw

    eval_dir = _build_synthetic_r3_eval_dir(tmp_path / "replace_fresh")
    out_dir = eval_dir / "sessao-tempo"

    real_replace = os.replace
    monkeypatch.setattr(os, "replace", _staged_replace_failing_on(2, out_dir, real_replace))
    with pytest.raises(OSError, match="simulated replace failure"):
        run_timing_session_draw(eval_dir=eval_dir, output_dir=out_dir, seed=101)
    monkeypatch.setattr(os, "replace", real_replace)

    assert not out_dir.exists() or not any(f.is_file() for f in out_dir.iterdir())
