import json
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError


def _write_synthetic_index(base_dir: Path) -> tuple[Path, Path]:
    vocab = [
        "unidade",
        "und",
        "cx",
        "caixa 100 un",
        "kg",
        "ml",
        "duzia",
        "serviço",
        "kit",
        "coisa rara",
    ]
    # Counts per vocab index:
    # 0 unidade: 4, 1 und: 2, 2 cx: 2, 3 caixa 100 un: 1, 4 kg: 2,
    # 5 ml: 1, 6 duzia: 1, 7 serviço: 2, 8 kit: 1, 9 coisa rara: 3 (total 19 items)
    unit_codes = np.array(
        [0, 0, 0, 0, 1, 1, 2, 2, 3, 4, 4, 5, 6, 7, 7, 8, 9, 9, 9],
        dtype=np.int32,
    )
    item_ids = np.arange(100, 100 + len(unit_codes), dtype=np.int64)
    # Put NaN (missing price) on item_id 103 (unit=unidade) to check price gating
    prices = np.full(len(unit_codes), 10.0, dtype=np.float64)
    prices[3] = np.nan

    npz_path = base_dir / "items.npz"
    np.savez(npz_path, item_id=item_ids, unit=unit_codes, price=prices)

    manifest_path = base_dir / "items.npz.manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "format": 2,
                "rows": len(unit_codes),
                "unit_vocab": vocab,
            }
        ),
        encoding="utf-8",
    )
    return npz_path, manifest_path


def test_report_unit_coverage_synthetic_end_to_end(tmp_path: Path, capsys):
    from evaluation.real_data import RealBenchmarkDataset

    npz_path, _manifest = _write_synthetic_index(tmp_path)
    tuning_path = tmp_path / "tuning_run.json"
    tuning_path.write_text(
        json.dumps(
            {
                "split": "tuning",
                "split_hash": "hash_1",
                "finalist": "arctic",
                "ranked_ids_by_method": {
                    "arctic": {
                        # Item 1 (unit="unidade"): candidates:
                        # 100 ("unidade", priced) -> before YES, after YES
                        # 104 ("und", priced)     -> before NO,  after YES
                        # 103 ("unidade", NaN)    -> before NO,  after NO (unpriced)
                        # 112 ("duzia", priced)   -> pure-measure pair (dozen/unit)
                        # 116 ("coisa rara", priced) -> before NO, after NO
                        "q1": [100, 104, 103, 112, 116],
                        # Item 2 (unit="g"): candidates:
                        # 109 ("kg", priced)      -> pure-measure pair (g/kg)
                        # 111 ("ml", priced)      -> unrelated
                        "q2": [109, 111],
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    fake_dataset = RealBenchmarkDataset(
        split_name="tuning",
        split_hash="hash_1",
        tuning_items=("q1", "q2"),
        measurement_items=("m1",),
        active_item_ids={"q1", "q2"},
        finalist=None,
        benchmark_items=[
            {
                "item_id": "q1",
                "unit": "unidade",
                "description": "SECRET DESC",
                "chosen_prices": [1],
            },
            {"item_id": "q2", "unit": "grama", "description": "OTHER SECRET", "chosen_prices": [1]},
        ],
        all_query_items=[],
    )

    report_out = tmp_path / "coverage_report.json"
    with patch(
        "ingestion.management.commands.report_unit_coverage.load_real_benchmark_items",
        return_value=fake_dataset,
    ) as mock_loader:
        call_command(
            "report_unit_coverage",
            tuning_output=str(tuning_path),
            items_index=str(npz_path),
            eval_dir=str(tmp_path),
            pattern="fake_*.json",
            output=str(report_out),
            allow_real_data=True,
        )

    assert mock_loader.call_args.kwargs["split_name"] == "tuning"
    payload = json.loads(report_out.read_text(encoding="utf-8"))

    # Part 1: unit_vocab + items.npz counts
    vocab_cov = payload["vocab_coverage"]
    assert vocab_cov["total_spellings"] == 10
    assert vocab_cov["recognized_spellings"] == 9
    assert vocab_cov["catalog_recognized_spellings"] == 7
    assert vocab_cov["project_recognized_spellings"] == 2
    assert vocab_cov["unrecognized_spellings"] == 1
    assert vocab_cov["total_items"] == 19
    assert vocab_cov["recognized_items"] == 16
    assert vocab_cov["catalog_recognized_items"] == 13
    assert vocab_cov["project_recognized_items"] == 3
    assert vocab_cov["unrecognized_items"] == 3
    assert vocab_cov["top_unrecognized"] == [
        {"spelling": "coisa rara", "count": 3, "share": pytest.approx(3 / 19)}
    ]

    # Part 2: tuning split proximity before vs after
    # q1: before 1/5 = 0.2, after 2/5 = 0.4; q2: before 0/2 = 0.0, after 0/2 = 0.0
    # mean item fraction: before = 0.1, after = 0.2
    tun = payload["tuning_proximity"]
    assert tun["finalist"] == "arctic"
    assert tun["items_count"] == 2
    assert tun["total_pairs"] == 7
    assert tun["before_defined_pairs"] == 1
    assert tun["after_defined_pairs"] == 2
    assert tun["before_item_mean_fraction"] == pytest.approx(0.1)
    assert tun["after_item_mean_fraction"] == pytest.approx(0.2)

    # Part 3: pure-measure pairs where units differ under closed vocabulary
    pm = payload["pure_measure_pairs"]
    assert pm["total_pairs"] == 2
    assert pm["by_pair"] == {"g_kg": 1, "ml_l": 0, "dozen_unit": 1}

    # Privacy guard: never leak descriptions into stdout or JSON output
    stdout_text = capsys.readouterr().out
    assert "SECRET DESC" not in stdout_text
    assert "OTHER SECRET" not in stdout_text
    assert "SECRET DESC" not in report_out.read_text(encoding="utf-8")


def test_report_unit_coverage_rejects_measurement_split_tuning_file(tmp_path: Path):
    npz_path, _manifest = _write_synthetic_index(tmp_path)
    bad_tuning = tmp_path / "measurement_run.json"
    bad_tuning.write_text(
        json.dumps({"split": "measurement", "finalist": "arctic", "ranked_ids_by_method": {}}),
        encoding="utf-8",
    )

    with pytest.raises(CommandError, match="tuning"):
        call_command(
            "report_unit_coverage",
            tuning_output=str(bad_tuning),
            items_index=str(npz_path),
            eval_dir=str(tmp_path),
            pattern="fake_*.json",
            allow_real_data=True,
        )
