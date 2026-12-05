"""Unit tests for the shared per-item R2 core and national R2 integration/CLI options."""

from __future__ import annotations

import hashlib
import json
import math
import random
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from django.core.management import CommandError, call_command

from evaluation.benchmark import PublicItemSim, create_dataset_split
from tests.battery_test_helpers import WhitespaceSpecialTokenizer, build_synthetic_battery


def test_shared_r2_core_exact_price_only_and_system_tie_stream():
    """Shared evaluate_item_r2 computes exact price-only Recall@10 and keeps tie_rng stream."""
    from evaluation.benchmark import (
        R2FinalistCandidate,
        R2ItemResult,
        build_in_memory_price_only_group_provider,
        evaluate_item_r2,
    )

    whole_cq = [PublicItemSim(id=i, price=Decimal("10.00"), unit="UNIDADE") for i in range(1, 16)]
    gt_ids = {1, 15}
    provider = build_in_memory_price_only_group_provider(whole_cq, gt_ids, k=10)
    finalist_groups = [
        (
            0.9,
            [
                R2FinalistCandidate(id=i, price=Decimal("10.00"), unit="unidade")
                for i in range(1, 16)
            ],
        )
    ]

    item_res = evaluate_item_r2(
        item_id="core_1",
        chosen_prices=[Decimal("10.00")],
        item_unit="UNIDADE",
        ground_truth_ids=gt_ids,
        finalist_score_groups=finalist_groups,
        price_only_group_provider=provider,
        sigmas=(0.0, 0.25),
        n_noise_draws=20,
        seed=42,
        top_n=15,
    )

    assert isinstance(item_res, R2ItemResult)
    with pytest.raises(TypeError):
        _, _, _, _, _ = item_res  # type: ignore[misc]
    with pytest.raises(AttributeError):
        item_res.is_easy = False  # type: ignore[misc]
    assert item_res.is_easy is True
    # 2 relevant out of 15 all tied at price 10.0 -> expected Recall@10 = (2 * (10 / 15)) / 2 = 2/3
    assert item_res.price_only_r10[0.0] == pytest.approx(10.0 / 15.0, abs=1e-12)
    assert item_res.price_only_r10[0.25] == pytest.approx(10.0 / 15.0, abs=1e-12)
    assert set(item_res.system_r10.keys()) == {0.0, 0.25}
    assert 0.0 <= item_res.no_anchor_r10 <= 1.0
    assert item_res.proximity_defined_fraction == 1.0


def test_run_national_r1_computes_r2_fields_and_removes_r2_status(tmp_path: Path):
    """run_national_r1 returns R2 blocks, constants, and omits r2_status."""
    from evaluation.battery.national import run_national_r1

    survey_day = date(2026, 6, 1)
    corpus = [
        PublicItemSim(
            id=1,
            description="caderno escolar",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("12.00"),
        ),
        PublicItemSim(
            id=20,
            description="caneta esferografica",
            unit="UNIDADE",
            published_on=date(2026, 5, 11),
            modality=6,
            price=Decimal("2.50"),
        ),
        *[
            PublicItemSim(
                id=idx,
                description="material diverso",
                unit="UNIDADE",
                published_on=date(2026, 5, 12),
                modality=6,
                price=Decimal("5.00"),
            )
            for idx in range(2, 17)
        ],
    ]
    queries = [
        {
            "item_id": "q1",
            "description": "caderno escolar",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("12.00")],
            "ground_truth": {1},
        },
        {
            "item_id": "q2",
            "description": "caneta",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.50")],
            "ground_truth": {20},
        },
    ]

    paths = build_synthetic_battery(corpus, queries, tmp_path)
    res = run_national_r1(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=paths["queries_manifest"],
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        top_n=20,
        n_noise_draws=15,
        n_bootstrap_resamples=50,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )

    assert "r2_status" not in res
    assert res["constants"]["n_noise_draws"] == 15
    assert res["constants"]["r2_tie_break_seed"] == 42
    assert isinstance(res["r2"], dict)
    assert set(res["r2"].keys()) == {
        "g_sigma",
        "gain_over_price_only_sigma",
        "system_recall_at_10",
        "system_no_anchor_recall_at_10",
        "proximity_defined_fraction",
        "definitions",
        "price_only_baseline",
        "easy_items_count",
    }
    assert set(res["r2"]["g_sigma"].keys()) == {"0.0", "0.1", "0.25", "0.5", "1.0"}
    assert set(res["r2"]["gain_over_price_only_sigma"].keys()) == {
        "0.0",
        "0.1",
        "0.25",
        "0.5",
        "1.0",
    }
    assert set(res["r2"]["system_recall_at_10"].keys()) == {"0.0", "0.1", "0.25", "0.5", "1.0"}
    assert set(res["r2"]["definitions"].keys()) == {
        "r2_schema",
        "g_sigma",
        "gain_over_price_only_sigma",
        "proximity_defined_fraction",
    }
    assert res["r2"]["definitions"]["r2_schema"] == 2
    assert res["r2"]["easy_items_count"] == 2
    assert isinstance(res["r2_acceptance"], dict)
    assert set(res["r2_acceptance"].keys()) == {"accepted", "sigma_025_ci", "hard_gain_ci"}


@pytest.mark.django_db
def test_run_national_benchmark_exposes_noise_draws_cli_option(monkeypatch, tmp_path: Path):
    """CLI exposes --noise-draws (default 200) and forwards it into constants.n_noise_draws."""
    from ingestion.models import PublicItem

    corpus = [
        PublicItemSim(
            id=idx,
            description="caderno azul" if idx == 1 else f"item diverso {idx}",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00") if idx == 1 else Decimal("50.00"),
        )
        for idx in range(1, 15)
    ]
    for it in corpus:
        PublicItem.objects.create(
            cnpj="11111111000111",
            year=2026,
            purchase_sequence=100,
            item_number=it.id,
            pk=it.id,
            description=it.description,
            unit=it.unit,
            quantity=Decimal("1"),
            estimated_unit_price=it.price,
            awarded_unit_price=None,
            secret_budget=False,
            published_on=it.published_on,
            agency_name="Prefeitura Ficticia",
            agency_cnpj="11111111000111",
            state="PA",
            modality=it.modality,
            item_kind="product",
        )

    queries = [
        {
            "item_id": "rep1_1",
            "description": "caderno azul",
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        },
        {
            "item_id": "rep1_2",
            "description": "caderno azul",
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        },
        {
            "item_id": "rep2_1",
            "description": "caderno azul",
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        },
    ]

    split = create_dataset_split(queries, tuning_fraction=0.67, seed=42)
    eval_dir = tmp_path / "eval"
    eval_dir.mkdir()
    (eval_dir / "dataset_split.json").write_text(
        json.dumps(
            {
                "tuning_items": list(split.tuning_items),
                "measurement_items": list(split.measurement_items),
                "sha256_hash": split.sha256_hash,
            }
        ),
        encoding="utf-8",
    )
    resolved_items = {}
    by_report: dict[str, dict] = {}
    for q in queries:
        rep_id, it_num_str = q["item_id"].rsplit("_", 1)
        for gt_idx, gt_id in enumerate(sorted(q["ground_truth"]), start=1):
            resolved_items[f"{rep_id}_it{it_num_str}_p{gt_idx}"] = {
                "cnpj": "11111111000111",
                "year": 2026,
                "purchase_sequence": 100,
                "item_number": gt_id,
                "found": True,
                "item_kind": "product",
            }
        rep = by_report.setdefault(
            rep_id,
            {
                "report_id": rep_id,
                "survey_end": q["survey_date"].strftime("%d/%m/%Y"),
                "items": [],
            },
        )
        rep["items"].append(
            {
                "item_number": int(it_num_str),
                "description": q["description"],
                "unit": q["unit"],
                "chosen_prices": [{"unit_price": str(p)} for p in q["chosen_prices"]],
            }
        )
    (eval_dir / "ground_truth_resolved.json").write_text(
        json.dumps({"resolved_items": resolved_items}), encoding="utf-8"
    )
    for rep_id, payload in by_report.items():
        (eval_dir / f"report_{rep_id}.json").write_text(json.dumps(payload), encoding="utf-8")

    note_path = tmp_path / "synthetic-thresholds.md"
    note_path.write_text("---\nstatus: aceita\n---\n", encoding="utf-8")

    monkeypatch.setattr(
        "evaluation.management.commands.run_national_benchmark.load_length_tokenizer",
        lambda *, model, revision: WhitespaceSpecialTokenizer(),
    )
    monkeypatch.setattr(
        "evaluation.management.commands.run_national_benchmark.check_thresholds_note_guard",
        lambda _p, split_hash=None, tuning_output_hash=None: "synthetic note",
    )

    paths = build_synthetic_battery(corpus, queries, tmp_path / "battery")
    grid_file = eval_dir / "national_bm25_tuning_results.json"
    grid_file.write_text(
        json.dumps(
            {
                "split": "tuning",
                "synthetic": False,
                "split_hash": split.sha256_hash,
                "top_n": 20,
                "items_count": len(split.tuning_items),
                "provenance": {
                    "descriptions_manifest_sha256": hashlib.sha256(
                        Path(f"{paths['descriptions']}.manifest.json").read_bytes()
                    ).hexdigest(),
                    "items_manifest_sha256": hashlib.sha256(
                        Path(f"{paths['items_index']}.manifest.json").read_bytes()
                    ).hexdigest(),
                },
                "selected": {
                    "k1": 1.5,
                    "b": 0.75,
                    "epsilon": 0.25,
                    "rule": "highest_mean_recall_at_10",
                },
            }
        ),
        encoding="utf-8",
    )
    out_file = eval_dir / "tuning_r2.json"

    call_command(
        "run_national_benchmark",
        split="tuning",
        eval_dir=str(eval_dir),
        pattern="report_*.json",
        thresholds_note=str(note_path),
        bm25_grid_output=str(grid_file),
        descriptions=str(paths["descriptions"]),
        items_index=str(paths["items_index"]),
        queries_output=str(paths["queries"]),
        model_dir=[f"e5={paths['corpus_vectors']}"],
        query_dir=[f"e5={paths['query_vectors']}"],
        empty_dir=[f"e5={paths['empty_vectors']}"],
        output=str(out_file),
        noise_draws=12,
        allow_real_data=True,
    )
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert data["constants"]["n_noise_draws"] == 12
    assert "r2_status" not in data

    with pytest.raises(CommandError, match="noise-draws"):
        call_command(
            "run_national_benchmark",
            split="tuning",
            eval_dir=str(eval_dir),
            pattern="report_*.json",
            thresholds_note=str(note_path),
            bm25_grid_output=str(grid_file),
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            noise_draws=0,
            allow_real_data=True,
        )


def _scan_price_log_distance_violations(
    eval_root: Path,
    *,
    defining_path: Path,
) -> tuple[int, list[str]]:
    """Return (defining_hits, violation_descriptions) under eval_root via AST + regex."""
    import ast
    import re

    regex_net = re.compile(r"round\s*\(\s*abs\s*\(\s*(?:math\.)?log\b")
    violations: list[str] = []
    defining_hits = 0
    resolved_def = defining_path.resolve()

    def _is_int_nine(node: ast.AST) -> bool:
        return isinstance(node, ast.Constant) and type(node.value) is int and node.value == 9

    def _is_constant_ref(node: ast.AST) -> bool:
        return (isinstance(node, ast.Name) and node.id == "PRICE_LOG_DISTANCE_DECIMALS") or (
            isinstance(node, ast.Attribute) and node.attr == "PRICE_LOG_DISTANCE_DECIMALS"
        )

    for py_file in sorted(eval_root.rglob("*.py")):
        src = py_file.read_text(encoding="utf-8")
        rel = str(py_file.relative_to(eval_root))
        regex_matches = regex_net.findall(src)
        if py_file.resolve() == resolved_def:
            defining_hits = len(regex_matches)
            continue

        if regex_matches:
            violations.append(f"{rel}: regex literal match")

        tree = ast.parse(src, filename=str(py_file))
        for node in ast.walk(tree):
            if _is_constant_ref(node):
                violations.append(
                    f"{rel}:{getattr(node, 'lineno', 0)}: "
                    "PRICE_LOG_DISTANCE_DECIMALS used outside defining module"
                )
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if alias.name == "PRICE_LOG_DISTANCE_DECIMALS":
                        violations.append(
                            f"{rel}:{node.lineno}: "
                            "imported PRICE_LOG_DISTANCE_DECIMALS outside defining module"
                        )
            elif isinstance(node, ast.Call):
                is_round_call = (isinstance(node.func, ast.Name) and node.func.id == "round") or (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr in {"round", "round_", "around"}
                )
                if not is_round_call:
                    continue
                second_pos = node.args[1] if len(node.args) >= 2 else None
                kw_prec = next(
                    (kw.value for kw in node.keywords if kw.arg in {"ndigits", "decimals"}),
                    None,
                )
                for arg in (second_pos, kw_prec):
                    if arg is not None and (_is_int_nine(arg) or _is_constant_ref(arg)):
                        violations.append(
                            f"{rel}:{node.lineno}: precision-9 rounding call {ast.unparse(node)}"
                        )

    return defining_hits, violations


def test_price_log_distance_single_source_and_scan_guard(tmp_path: Path):
    """Rounded log distance has one defining module and AST+regex guard catches bypasses."""
    import evaluation.benchmark as benchmark_mod
    from evaluation.battery import price_index
    from evaluation.battery.price_index import PRICE_LOG_DISTANCE_DECIMALS, price_log_distance

    assert PRICE_LOG_DISTANCE_DECIMALS == 9
    assert price_log_distance(12.5, 10.0) == round(abs(math.log(12.5 / 10.0)), 9)

    # Oracles live in tests/r2_reference_oracles.py, no longer in production benchmark module
    assert not hasattr(benchmark_mod, "rank_by_price_only")
    assert not hasattr(benchmark_mod, "classify_easy_hard_items")

    eval_root = Path(price_index.__file__).resolve().parent.parent
    defining_path = Path(price_index.__file__).resolve()
    defining_hits, offenders = _scan_price_log_distance_violations(
        eval_root, defining_path=defining_path
    )
    assert defining_hits == 1
    assert offenders == []

    # Self-test AST + regex guard on synthetic modules covering bypass variants
    fake_eval = tmp_path / "fake_eval"
    fake_eval.mkdir()
    fake_def = fake_eval / "price_index.py"
    fake_def.write_text(
        "import math\nPRICE_LOG_DISTANCE_DECIMALS = 9\n"
        "def price_log_distance(p, a):\n"
        "    return round(abs(math.log(p / a)), PRICE_LOG_DISTANCE_DECIMALS)\n",
        encoding="utf-8",
    )
    (fake_eval / "np_variant.py").write_text(
        "import numpy as np\ndef f(p, a):\n    return np.round(np.abs(np.log(p / a)), 9)\n",
        encoding="utf-8",
    )
    (fake_eval / "two_stmt_variant.py").write_text(
        "import math\ndef f(p, a):\n    v = abs(math.log(p / a))\n    return round(v, 9)\n",
        encoding="utf-8",
    )
    (fake_eval / "alias_and_fabs_variant.py").write_text(
        "import math as m\n"
        "def f(p, a):\n    return round(m.fabs(m.log(p / a)), 9)\n"
        "def g(p, a):\n    return abs(round(m.log(p / a), 9))\n",
        encoding="utf-8",
    )
    (fake_eval / "const_leak.py").write_text(
        "from .price_index import PRICE_LOG_DISTANCE_DECIMALS\n"
        "import math\n"
        "def f(p, a):\n"
        "    return round(abs(math.log(p / a)), PRICE_LOG_DISTANCE_DECIMALS)\n",
        encoding="utf-8",
    )
    fake_def_hits, fake_violations = _scan_price_log_distance_violations(
        fake_eval, defining_path=fake_def
    )
    assert fake_def_hits == 1
    assert any(v.startswith("np_variant.py:") for v in fake_violations)
    assert any(v.startswith("two_stmt_variant.py:") for v in fake_violations)
    assert sum(1 for v in fake_violations if v.startswith("alias_and_fabs_variant.py:")) >= 2
    assert any(v.startswith("const_leak.py:") for v in fake_violations)


def test_national_r2_large_boundary_group_avoids_materializing_all_members(
    monkeypatch, tmp_path: Path
):
    """A 200,000-member tied boundary group builds <= top_n*draws candidates, not 200,000."""
    import gzip
    import hashlib

    import numpy as np

    import evaluation.benchmark as bm
    from evaluation.battery.export import write_queries_jsonl_gz
    from evaluation.battery.national import run_national_r1
    from evaluation.battery.vectors import encode_corpus

    n_items = 200_000
    base_dir = tmp_path / "large_boundary"
    base_dir.mkdir()

    desc_path = base_dir / "descriptions.jsonl.gz"
    content_hasher = hashlib.sha256()
    file_hasher = hashlib.sha256()
    with open(desc_path, "wb") as raw_fh:

        class _HW:
            def write(self, data):
                raw = bytes(data)
                file_hasher.update(raw)
                return raw_fh.write(raw)

            def flush(self):
                raw_fh.flush()

            def tell(self):
                return raw_fh.tell()

        with gzip.GzipFile(filename="", mode="wb", fileobj=_HW(), mtime=0) as gz:
            line = (json.dumps({"i": 0, "t": "caderno escolar padrao"}) + "\n").encode("utf-8")
            content_hasher.update(line)
            gz.write(line)
    Path(f"{desc_path}.manifest.json").write_text(
        json.dumps(
            {
                "format": 1,
                "rows": 1,
                "file_sha256": file_hasher.hexdigest(),
                "content_sha256": content_hasher.hexdigest(),
            }
        ),
        encoding="utf-8",
    )

    pub_days = (date(2026, 5, 10) - date(1970, 1, 1)).days
    items_npz = base_dir / "items.npz"
    np.savez(
        items_npz,
        item_id=np.arange(1, n_items + 1, dtype=np.int64),
        description_index=np.zeros(n_items, dtype=np.int32),
        published_on=np.full(n_items, pub_days, dtype=np.int32),
        modality=np.full(n_items, 6, dtype=np.int8),
        price=np.where(np.arange(n_items) % 2 == 0, 10.0, 20.0).astype(np.float64),
        unit=np.zeros(n_items, dtype=np.int32),
    )
    Path(f"{items_npz}.manifest.json").write_text(
        json.dumps(
            {
                "format": 2,
                "rows": n_items,
                "distinct_description_index_count": 1,
                "descriptions_rows": 1,
                "descriptions_content_sha256": content_hasher.hexdigest(),
                "empty_description_count": 0,
                "null_description_count": 0,
                "unit_vocab": ["unidade"],
                "unit_vocab_size": 1,
                "order": "item_id ascending",
            }
        ),
        encoding="utf-8",
    )

    queries = [
        {
            "item_id": "q1",
            "description": "caderno escolar padrao",
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1, 2},
        }
    ]
    queries_path = base_dir / "queries.jsonl.gz"
    ep_path = base_dir / "empty_passage.jsonl.gz"
    write_queries_jsonl_gz(queries, queries_path, empty_passage_output=ep_path, overwrite=True)
    q_manifest = Path(f"{queries_path}.manifest.json")

    def _fixed_encode(texts: list[str]) -> np.ndarray:
        return np.tile(np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32), (len(texts), 1))

    c_dir = base_dir / "v_c"
    q_dir = base_dir / "v_q"
    e_dir = base_dir / "v_e"
    for inp, out_dir in [(desc_path, c_dir), (queries_path, q_dir), (ep_path, e_dir)]:
        encode_corpus(
            input_path=inp,
            output_dir=out_dir,
            model="fake",
            revision="v1",
            prefix="",
            encode_fn=_fixed_encode,
            chunk_rows=10,
            log_fn=lambda _msg: None,
        )

    import tracemalloc

    import evaluation.battery.national as nat_mod

    finalist_cand_inits = 0
    mutable_cand_inits = 0
    r2_peak_bytes: list[int] = []
    orig_fc_init = bm.R2FinalistCandidate.__init__
    orig_mc_init = bm._MutablePriceCandidate.__init__
    orig_build_groups = nat_mod._build_groups_and_top_ids_from_scored_descriptions
    orig_eval_r2 = nat_mod.evaluate_item_r2

    def count_fc(self, *args, **kwargs):
        nonlocal finalist_cand_inits
        finalist_cand_inits += 1
        return orig_fc_init(self, *args, **kwargs)

    def count_mc(self, *args, **kwargs):
        nonlocal mutable_cand_inits
        mutable_cand_inits += 1
        return orig_mc_init(self, *args, **kwargs)

    def traced_build_groups(*args, **kwargs):
        if not tracemalloc.is_tracing():
            tracemalloc.start()
        else:
            tracemalloc.reset_peak()
        return orig_build_groups(*args, **kwargs)

    def traced_eval_r2(*args, **kwargs):
        try:
            return orig_eval_r2(*args, **kwargs)
        finally:
            if tracemalloc.is_tracing():
                _, peak = tracemalloc.get_traced_memory()
                r2_peak_bytes.append(peak)
                tracemalloc.stop()

    monkeypatch.setattr(bm.R2FinalistCandidate, "__init__", count_fc)
    monkeypatch.setattr(bm._MutablePriceCandidate, "__init__", count_mc)
    monkeypatch.setattr(
        nat_mod, "_build_groups_and_top_ids_from_scored_descriptions", traced_build_groups
    )
    monkeypatch.setattr(nat_mod, "evaluate_item_r2", traced_eval_r2)

    try:
        res = run_national_r1(
            eval_items=queries,
            all_query_items=queries,
            descriptions_path=desc_path,
            items_index_path=items_npz,
            model_dirs={"e5": c_dir},
            query_dirs={"e5": q_dir},
            empty_dirs={"e5": e_dir},
            queries_manifest_path=q_manifest,
            split_name="tuning",
            split_hash="h",
            synthetic=True,
            top_n=20,
            n_noise_draws=5,
            n_bootstrap_resamples=20,
            seed=42,
            length_tokenizer=WhitespaceSpecialTokenizer(),
        )
    finally:
        if tracemalloc.is_tracing():
            tracemalloc.stop()

    assert finalist_cand_inits == 0
    assert mutable_cand_inits <= 20 * 5
    # Real peak for prefix build + evaluate_item_r2 on 200k members is ~151 KiB;
    # .copy() on slices (~4 MiB) and list(range)/tolist (~7 MiB) exceed 1.5 MiB.
    assert len(r2_peak_bytes) == 1
    assert max(r2_peak_bytes) < 1_500_000
    assert isinstance(res["r2"]["gain_over_price_only_sigma"]["0.25"], float)
    assert isinstance(res["r2"]["g_sigma"]["0.25"], float)


def test_national_r2_releases_per_date_price_indexes_and_prefixes_across_dates(
    monkeypatch, tmp_path: Path
):
    """DatePriceIndex and R2 prefixes for date 1 are released before date 2 completes."""
    import weakref

    import evaluation.battery.national as national_mod
    from evaluation.battery.exact_vector import ExactVectorScorer
    from evaluation.battery.national import run_national_r1
    from evaluation.battery.price_index import DatePriceIndex

    corpus = [
        PublicItemSim(
            id=i,
            description=f"caderno item {i % 3}",
            unit="UNIDADE",
            published_on=date(2026, 5, 10) if i <= 25 else date(2026, 6, 10),
            modality=6,
            price=Decimal("10.00"),
        )
        for i in range(1, 51)
    ]
    queries = [
        {
            "item_id": "q_d1",
            "description": "caderno item 1",
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        },
        {
            "item_id": "q_d2",
            "description": "caderno item 2",
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 20),
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {29},
        },
    ]
    paths = build_synthetic_battery(corpus, queries, tmp_path)

    date_array_refs: list[weakref.ref] = []
    prefix_group_refs: list[weakref.ref] = []
    date1_array_alive_at_date2: list[bool] = []
    date1_prefix_alive_at_date2: list[bool] = []

    orig_from_prices = DatePriceIndex.from_prices
    orig_build_prefix = national_mod._build_r2_prefix_for_desc_group
    orig_rank = ExactVectorScorer.rank_top_descriptions

    @classmethod
    def spy_from_prices(cls, cq_prices):
        idx = orig_from_prices.__func__(cls, cq_prices)
        date_array_refs.append(weakref.ref(idx.unique_prices))
        return idx

    def spy_build_prefix(*args, **kwargs):
        grp = orig_build_prefix(*args, **kwargs)
        prefix_group_refs.append(weakref.ref(grp))
        return grp

    def spy_rank(self, *args, **kwargs):
        if len(date_array_refs) >= 2:
            date1_array_alive_at_date2.append(date_array_refs[0]() is not None)
            date1_prefix_alive_at_date2.append(any(r() is not None for r in prefix_group_refs))
        return orig_rank(self, *args, **kwargs)

    monkeypatch.setattr(DatePriceIndex, "from_prices", spy_from_prices)
    monkeypatch.setattr(national_mod, "_build_r2_prefix_for_desc_group", spy_build_prefix)
    monkeypatch.setattr(ExactVectorScorer, "rank_top_descriptions", spy_rank)

    run_national_r1(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=paths["queries_manifest"],
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        top_n=20,
        n_noise_draws=5,
        n_bootstrap_resamples=20,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )

    assert len(date_array_refs) == 2
    assert len(prefix_group_refs) >= 2
    assert date1_array_alive_at_date2 and all(not alive for alive in date1_array_alive_at_date2)
    assert date1_prefix_alive_at_date2 and all(not alive for alive in date1_prefix_alive_at_date2)
    assert all(r() is None for r in date_array_refs)
    assert all(r() is None for r in prefix_group_refs)


def test_r2_unit_none_normalizes_to_empty_not_literal_none(monkeypatch, tmp_path: Path):
    """unit=None on a query item normalizes to empty string for RF23, never \"none\"."""
    import pricing.ranking as ranking_mod
    from evaluation.battery.national import run_national_r1
    from evaluation.benchmark import (
        BenchmarkOrchestrator,
        FakeDeterministicEmbeddingModel,
        SemanticSearchMethod,
    )

    survey_day = date(2026, 6, 1)
    corpus = [
        PublicItemSim(
            id=1,
            description="caderno escolar",
            unit="",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        ),
        PublicItemSim(
            id=2,
            description="caderno escolar",
            unit="none",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        ),
    ]
    queries_none = [
        {
            "item_id": "q_none",
            "description": "caderno escolar",
            "unit": None,
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        }
    ]
    queries_omitted = [
        {
            "item_id": "q_omitted",
            "description": "caderno escolar",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        }
    ]

    recorded_units: list[str | None] = []
    orig_rank_candidates = ranking_mod.rank_candidates

    def spy_rank_candidates(candidates, expected_price=None, item_unit=None):
        recorded_units.append(item_unit)
        return orig_rank_candidates(candidates, expected_price=expected_price, item_unit=item_unit)

    monkeypatch.setattr(ranking_mod, "rank_candidates", spy_rank_candidates)

    orch = BenchmarkOrchestrator(n_noise_draws=4, n_bootstrap_resamples=20, seed=42, top_n=20)
    semantic = SemanticSearchMethod(FakeDeterministicEmbeddingModel(), name="fake_sem")

    orch.run_benchmark(
        items=queries_none,
        corpus=corpus,
        split_name="tuning",
        candidate_methods=[semantic],
        synthetic=True,
    )
    assert recorded_units and set(recorded_units) == {""}

    recorded_units.clear()
    paths = build_synthetic_battery(corpus, queries_none, tmp_path / "nat_none")
    run_national_r1(
        eval_items=queries_none,
        all_query_items=queries_none,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"fake_sem": paths["corpus_vectors"]},
        query_dirs={"fake_sem": paths["query_vectors"]},
        empty_dirs={"fake_sem": paths["empty_vectors"]},
        queries_manifest_path=paths["queries_manifest"],
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        top_n=20,
        n_noise_draws=4,
        n_bootstrap_resamples=20,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )
    assert recorded_units and set(recorded_units) == {""}

    recorded_units.clear()
    orch.run_benchmark(
        items=queries_omitted,
        corpus=corpus,
        split_name="tuning",
        candidate_methods=[semantic],
        synthetic=True,
    )
    assert recorded_units and set(recorded_units) == {"unidade"}


def test_r2_easy_hard_uses_geometric_mean_not_arithmetic_or_first_price():
    """Easy/hard classification uses geometric mean anchor, not arithmetic or first."""
    import statistics

    import numpy as np

    from evaluation.battery.price_index import DatePriceIndex
    from evaluation.benchmark import (
        R2FinalistCandidate,
        build_in_memory_price_only_group_provider,
        evaluate_item_r2,
    )
    from tests.r2_reference_oracles import classify_easy_hard_items

    # chosen = [4, 100] -> geo = 20, arith = 52, first = 4.
    # Pool: 10 items at 4.0, 10 items at 52.0, and 1 relevant GT item at 20.0.
    # Under geometric mean (20.0), GT is rank 1 -> easy=True.
    # Under arithmetic (52.0) or first (4.0), 10 distractors tie at 0 -> rank 11 (easy=False).
    chosen = [Decimal("4.00"), Decimal("100.00")]
    prices = [4.0] * 10 + [52.0] * 10 + [20.0]
    gt = {20}
    cands = [
        PublicItemSim(id=i, price=Decimal(str(p)), unit="UNIDADE") for i, p in enumerate(prices)
    ]
    fin = [
        (
            0.5,
            [
                R2FinalistCandidate(id=i, price=Decimal(str(p)), unit="unidade")
                for i, p in enumerate(prices)
            ],
        )
    ]

    mem_prov = build_in_memory_price_only_group_provider(cands, gt, k=10)
    is_easy_mem = evaluate_item_r2(
        item_id="geo_mem",
        chosen_prices=chosen,
        item_unit="UNIDADE",
        ground_truth_ids=gt,
        finalist_score_groups=fin,
        price_only_group_provider=mem_prov,
        sigmas=(0.0,),
        n_noise_draws=1,
        seed=1,
        top_n=20,
    ).is_easy
    assert is_easy_mem is True

    idx = DatePriceIndex.from_prices(np.array(prices, dtype=np.float64))
    nat_prov = idx.build_query_provider([20.0])
    is_easy_nat = evaluate_item_r2(
        item_id="geo_nat",
        chosen_prices=chosen,
        item_unit="UNIDADE",
        ground_truth_ids=gt,
        finalist_score_groups=fin,
        price_only_group_provider=nat_prov,
        sigmas=(0.0,),
        n_noise_draws=1,
        seed=1,
        top_n=20,
    ).is_easy
    assert is_easy_nat is True

    # Seeded sweep vs reference oracle classify_easy_hard_items(anchor=geometric_mean)
    rng = random.Random(3)
    arith_diffs = 0
    for t in range(50):
        n = rng.choice([12, 24, 50])
        bank = [
            round(math.exp(rng.uniform(0, 4)), rng.choice([2, 4])) for _ in range(rng.randint(2, 6))
        ]
        pool_prices = [rng.choice(bank) if rng.random() > 0.15 else None for _ in range(n)]
        q_chosen = [
            Decimal(repr(round(math.exp(rng.uniform(0, 4)), 2))) for _ in range(rng.randint(1, 4))
        ]
        q_gt = set(rng.sample(range(n), rng.randint(1, 3)))
        geo = statistics.geometric_mean([float(c) for c in q_chosen])
        arith = statistics.fmean([float(c) for c in q_chosen])
        pool_cands = [
            PublicItemSim(id=i, price=Decimal(repr(p)) if p else None, unit="UNIDADE")
            for i, p in enumerate(pool_prices)
        ]
        oracle_geo = classify_easy_hard_items(pool_cands, anchor=geo, ground_truth_ids=q_gt, k=10)
        oracle_arith = classify_easy_hard_items(
            pool_cands, anchor=arith, ground_truth_ids=q_gt, k=10
        )
        arith_diffs += int(oracle_geo != oracle_arith)

        fin_g = [
            (
                0.5,
                [
                    R2FinalistCandidate(
                        id=i,
                        price=Decimal(repr(pool_prices[i])) if pool_prices[i] else Decimal("0"),
                        unit="unidade",
                    )
                    for i in range(min(n, 25))
                ],
            )
        ]
        e1 = evaluate_item_r2(
            item_id=f"sw_{t}",
            chosen_prices=q_chosen,
            item_unit="UNIDADE",
            ground_truth_ids=q_gt,
            finalist_score_groups=fin_g,
            price_only_group_provider=build_in_memory_price_only_group_provider(
                pool_cands, q_gt, k=10
            ),
            sigmas=(0.0,),
            n_noise_draws=1,
            seed=1,
            top_n=20,
        ).is_easy
        arr = np.array([p if p else np.nan for p in pool_prices], dtype=np.float64)
        e2 = evaluate_item_r2(
            item_id=f"sw_{t}",
            chosen_prices=q_chosen,
            item_unit="UNIDADE",
            ground_truth_ids=q_gt,
            finalist_score_groups=fin_g,
            price_only_group_provider=DatePriceIndex.from_prices(arr).build_query_provider(
                [float(arr[i]) for i in q_gt]
            ),
            sigmas=(0.0,),
            n_noise_draws=1,
            seed=1,
            top_n=20,
        ).is_easy
        assert e1 is oracle_geo
        assert e2 is oracle_geo
    assert arith_diffs > 0


def test_r2_rf23_rounds_anchor_to_four_decimals_and_provider_rounds_nine_decimals():
    """RF23 anchor is rounded to 4 decimals (B07) and price-only distances to 9 decimals (B22)."""
    import numpy as np

    from evaluation.battery.price_index import DatePriceIndex
    from evaluation.benchmark import (
        R2FinalistCandidate,
        build_in_memory_price_only_group_provider,
        evaluate_item_r2,
    )

    def _eval_b07_case(
        case_id: str, chosen: list[Decimal], distractor: Decimal, gt_price: Decimal
    ) -> float:
        fin_cands = [R2FinalistCandidate(id=i, price=distractor, unit="unidade") for i in range(10)]
        fin_cands.append(R2FinalistCandidate(id=10, price=gt_price, unit="unidade"))
        whole = [
            PublicItemSim(id=i, price=c.price, unit="UNIDADE") for i, c in enumerate(fin_cands)
        ]
        prov = build_in_memory_price_only_group_provider(whole, {10}, k=10)
        eval_res = evaluate_item_r2(
            item_id=case_id,
            chosen_prices=chosen,
            item_unit="UNIDADE",
            ground_truth_ids={10},
            finalist_score_groups=[(0.9, fin_cands)],
            price_only_group_provider=prov,
            sigmas=(0.0,),
            n_noise_draws=1,
            seed=42,
            top_n=20,
        )
        return eval_res.system_r10[0.0]

    # B07a (finer precision / unrounded): chosen=[10.00, 10.55] -> geo=10.27131929...,
    # round(a, 4)=10.2713 ties distractors (R@10=0); unrounded / round(>=5) puts GT at rank 1.
    assert (
        _eval_b07_case(
            "b07_finer",
            [Decimal("10.00"), Decimal("10.55")],
            Decimal("10.2713"),
            Decimal("10.27132"),
        )
        == 0.0
    )
    # B07b (coarser precision, reviewer fixture): round(4)=10.2713 gives R@10=0;
    # round(3)=10.271 and round(2)=10.27 give R@10=1.
    assert (
        _eval_b07_case(
            "b07_rev",
            [Decimal("10.00"), Decimal("10.55")],
            Decimal("10.2713"),
            Decimal("10.2709"),
        )
        == 0.0
    )
    # B07c (round 3/2/1 AND truncation to 4 decimals): chosen=[5.00, 5.25] -> geo=5.12347538...,
    # round(a,4)=5.1235 gives R@10=0; round(3/2/1)=5.123/5.12/5.1 and trunc(4)=5.1234 give R@10=1.
    assert (
        _eval_b07_case(
            "b07_trunc_r1",
            [Decimal("5.00"), Decimal("5.25")],
            Decimal("5.1235"),
            Decimal("5.1234"),
        )
        == 0.0
    )

    # B22: 9-decimal rounding ties within 5e-10 and separates >= 1e-9 on both providers
    anchor = 100.0
    p_tied_1 = anchor * math.exp(1e-11)
    p_tied_2 = anchor * math.exp(2e-11)
    p_distinct = anchor * math.exp(1e-9)

    mem_cands = [
        PublicItemSim(id=1, price=Decimal(repr(p_tied_1))),
        PublicItemSim(id=2, price=Decimal(repr(p_tied_2))),
        PublicItemSim(id=3, price=Decimal(repr(p_distinct))),
    ]
    mem_prov = build_in_memory_price_only_group_provider(mem_cands, {2}, k=10)
    nat_arr = np.array([p_tied_1, p_tied_2, p_distinct], dtype=np.float64)
    nat_prov = DatePriceIndex.from_prices(nat_arr).build_query_provider([p_tied_2])

    assert mem_prov(anchor) == [(2, 1), (1, 0)]
    assert nat_prov(anchor, 10) == [(2, 1), (1, 0)]


def test_r2_hand_computed_g_sigma_with_vs_without_anchor():
    """Hand-computed G(sigma) = system(sigma) - system(no anchor) differs from price-only gain."""
    from evaluation.benchmark import (
        BenchmarkOrchestrator,
        BM25SearchMethod,
    )

    survey_day = date(2026, 6, 1)
    # 10 distractors in HIGH band (>= 0.80) at price 30.0, plus 1 GT item at 0.85 and price 10.0.
    # Midpoint sqrt(10 * 30) = 17.3205. For item_id="hand_g_6", seed=42, n_draws=1:
    # anchors are 0.0->10.0, 0.1->11.3554, 0.25->13.7406 (GT rank 1 -> R@10=1.0),
    # 0.5->18.8805, 1.0->35.6473 (distractors closer -> GT rank 11 -> R@10=0.0).
    # No-anchor orders by (band, -similarity, id): distractors take ranks 1..10 -> R@10=0.0.
    # Meanwhile price-only also puts GT at rank 1 for sigma<=0.25, so gain_over_price_only=0.0.
    corpus = [
        PublicItemSim(
            id=i,
            description=f"distractor {i}",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("30.00"),
        )
        for i in range(1, 11)
    ] + [
        PublicItemSim(
            id=11,
            description="relevant target",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        )
    ]

    class DistinctHighBandMethod:
        name = "high_sem"

        def rank(self, query, candidates):
            scores = {i: 1.0 - 0.01 * i for i in range(1, 11)}
            scores[11] = 0.85
            return [(c, scores[c.id]) for c in candidates]

    items = [
        {
            "item_id": "hand_g_6",
            "description": "query item",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {11},
        }
    ]

    res = BenchmarkOrchestrator(
        n_noise_draws=1, n_bootstrap_resamples=20, seed=42, top_n=20
    ).run_benchmark(
        items=items,
        corpus=corpus,
        split_name="tuning",
        candidate_methods=[DistinctHighBandMethod()],
        baseline_method=BM25SearchMethod(),
        synthetic=True,
        top_n=20,
    )

    r2 = res["r2"]
    assert set(r2.keys()) == {
        "g_sigma",
        "gain_over_price_only_sigma",
        "system_recall_at_10",
        "system_no_anchor_recall_at_10",
        "proximity_defined_fraction",
        "definitions",
        "price_only_baseline",
        "easy_items_count",
    }
    assert set(r2["definitions"].keys()) == {
        "r2_schema",
        "g_sigma",
        "gain_over_price_only_sigma",
        "proximity_defined_fraction",
    }
    assert r2["definitions"]["r2_schema"] == 2
    assert isinstance(r2["definitions"]["g_sigma"], str)
    assert isinstance(r2["definitions"]["gain_over_price_only_sigma"], str)
    assert isinstance(r2["definitions"]["proximity_defined_fraction"], str)
    assert "draws" in r2["definitions"]["proximity_defined_fraction"]
    assert "null" in r2["definitions"]["proximity_defined_fraction"]
    assert "Mean over items" in r2["definitions"]["proximity_defined_fraction"]
    assert r2["system_no_anchor_recall_at_10"] == 0.0
    assert r2["system_recall_at_10"] == {
        "0.0": 1.0,
        "0.1": 1.0,
        "0.25": 1.0,
        "0.5": 0.0,
        "1.0": 0.0,
    }
    assert r2["g_sigma"] == {
        "0.0": 1.0,
        "0.1": 1.0,
        "0.25": 1.0,
        "0.5": 0.0,
        "1.0": 0.0,
    }
    assert r2["gain_over_price_only_sigma"] == {
        "0.0": 0.0,
        "0.1": 0.0,
        "0.25": 0.0,
        "0.5": 0.0,
        "1.0": 0.0,
    }


def test_r2_no_anchor_equals_finalist_plain_recall_at_10_without_ties():
    """With distinct similarities across all bands, no-anchor equals plain finalist Recall@10."""
    from evaluation.benchmark import BenchmarkOrchestrator, BM25SearchMethod

    survey_day = date(2026, 6, 1)
    # 15 candidates spanning all 3 bands (high >=0.80, med 0.60..0.80, low <0.60)
    # and mixed units/missing prices. Plain finalist order is strictly decreasing similarity.
    corpus = [
        PublicItemSim(
            id=i,
            description=f"cand {i}",
            unit="CAIXA" if i % 2 == 0 else "UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=None if i == 4 else Decimal(f"{i * 5}.00"),
        )
        for i in range(1, 16)
    ]

    class MultiBandDistinctMethod:
        name = "multi_band"

        def rank(self, query, candidates):
            return sorted(
                [(c, 0.99 - 0.04 * (c.id - 1)) for c in candidates],
                key=lambda pair: -pair[1],
            )

    items = [
        {
            "item_id": "no_tie_hit_9",
            "description": "q1",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {9, 12},
        },
        {
            "item_id": "no_tie_hit_2_5",
            "description": "q2",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {2, 5},
        },
    ]

    res = BenchmarkOrchestrator(
        n_noise_draws=10, n_bootstrap_resamples=20, seed=42, top_n=20
    ).run_benchmark(
        items=items,
        corpus=corpus,
        split_name="tuning",
        candidate_methods=[MultiBandDistinctMethod()],
        baseline_method=BM25SearchMethod(),
        synthetic=True,
        top_n=20,
    )

    plain_r10 = res["methods"]["multi_band"]["metrics"]["recall_at_10"]
    assert plain_r10 == pytest.approx(0.75, abs=1e-12)
    assert res["r2"]["system_no_anchor_recall_at_10"] == pytest.approx(plain_r10, abs=1e-12)


def test_r2_no_anchor_reuses_same_draw_ranks_and_kills_separate_draw_or_r1_expected(monkeypatch):
    """No-anchor arm uses the identical per-draw sys_ranks and differs from R1 expected value."""
    from evaluation.benchmark import (
        BenchmarkOrchestrator,
        BM25SearchMethod,
        R2FinalistCandidate,
        build_in_memory_price_only_group_provider,
        evaluate_item_r2,
    )

    # 1. With 25 tied items and top_n=20, gt={25}, n_noise_draws=3:
    #    R1 expected Recall@10 = 10/25 = 0.4, impossible in 3 discrete draws (multiples of 1/3).
    whole = [PublicItemSim(id=i, price=Decimal("10.00"), unit="UNIDADE") for i in range(1, 26)]
    gt = {25}
    prov = build_in_memory_price_only_group_provider(whole, gt, k=10)
    fin = [
        (
            0.9,
            [
                R2FinalistCandidate(id=i, price=Decimal("10.00"), unit="unidade")
                for i in range(1, 26)
            ],
        )
    ]

    recorded_calls: list[tuple[Any, tuple[tuple[int, float, str, str], ...]]] = []
    from evaluation.benchmark import _default_rank_rf23

    def spy_rf23(candidates, anchor=None, unit="UNIDADE"):
        recorded_calls.append(
            (
                anchor,
                tuple((c.id, float(c.price), str(c.similarity), c.unit) for c in candidates),
            )
        )
        return _default_rank_rf23(candidates, anchor=anchor, unit=unit)

    sigmas = (0.0, 0.25)
    n_draws = 3
    eval_res = evaluate_item_r2(
        item_id="same_draws_item",
        chosen_prices=[Decimal("10.00")],
        item_unit="UNIDADE",
        ground_truth_ids=gt,
        finalist_score_groups=fin,
        price_only_group_provider=prov,
        sigmas=sigmas,
        n_noise_draws=n_draws,
        seed=42,
        top_n=20,
        rank_rf23_fn=spy_rf23,
    )
    no_anchor_mean = eval_res.no_anchor_r10

    # Discrete draw average of {0, 1} over 3 draws cannot be 0.4 (the R1 expected value)
    assert abs(no_anchor_mean - 0.4) > 0.05
    assert no_anchor_mean in (0.0, pytest.approx(1.0 / 3.0), pytest.approx(2.0 / 3.0), 1.0)

    # Every draw makes len(sigmas) anchored calls + 1 anchor=None call with identical candidates/ids
    calls_per_draw = len(sigmas) + 1
    assert len(recorded_calls) == n_draws * calls_per_draw
    for d in range(n_draws):
        chunk = recorded_calls[d * calls_per_draw : (d + 1) * calls_per_draw]
        anchored = [snap for anc, snap in chunk if anc is not None]
        no_anchor = [snap for anc, snap in chunk if anc is None]
        assert len(anchored) == len(sigmas)
        assert len(no_anchor) == 1
        assert no_anchor[0] == anchored[0]

    # 2. Prove via full BenchmarkOrchestrator that sigma sys_means and tie_rng stay untouched
    corpus = [
        PublicItemSim(
            id=i,
            description="tied item",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        )
        for i in range(1, 26)
    ]

    class AllTiedMethod:
        name = "all_tied"

        def rank(self, query, candidates):
            return [(c, 0.9) for c in candidates]

    orch_calls: list[tuple[Any, tuple[tuple[int, float, str, str], ...]]] = []
    orig_rank_rf23 = BenchmarkOrchestrator.rank_with_rf23

    def spy_orch_rf23(self, candidates, anchor=None, unit="UNIDADE"):
        orch_calls.append(
            (
                anchor,
                tuple((c.id, float(c.price), str(c.similarity), c.unit) for c in candidates),
            )
        )
        return orig_rank_rf23(self, candidates, anchor=anchor, unit=unit)

    monkeypatch.setattr(BenchmarkOrchestrator, "rank_with_rf23", spy_orch_rf23)
    BenchmarkOrchestrator(
        n_noise_draws=4, n_bootstrap_resamples=10, seed=7, top_n=20
    ).run_benchmark(
        items=[
            {
                "item_id": "tied_q",
                "description": "tied item",
                "unit": "UNIDADE",
                "survey_date": date(2026, 6, 1),
                "chosen_prices": [Decimal("10.00")],
                "ground_truth": {25},
            }
        ],
        corpus=corpus,
        split_name="tuning",
        candidate_methods=[AllTiedMethod()],
        baseline_method=BM25SearchMethod(),
        synthetic=True,
        top_n=20,
    )
    assert len(orch_calls) == 4 * 6
    for d in range(4):
        chunk = orch_calls[d * 6 : (d + 1) * 6]
        anchored = [snap for anc, snap in chunk if anc is not None]
        no_anchor = [snap for anc, snap in chunk if anc is None]
        assert len(anchored) == 5
        assert len(no_anchor) == 1
        assert no_anchor[0] == anchored[0]


def test_r2_proximity_defined_fraction_exact_unit_mismatches_and_missing_price(tmp_path: Path):
    """proximity_defined_fraction counts top-20 items with positive price and matching unit."""
    from evaluation.battery.national import run_national_r1
    from evaluation.benchmark import (
        BenchmarkOrchestrator,
        BM25SearchMethod,
        FakeDeterministicEmbeddingModel,
        SemanticSearchMethod,
    )

    survey_day = date(2026, 6, 1)
    # 5 items in C(q) with identical description:
    # 1: matching unit ("UNIDADE") + positive price -> defined
    # 2: matching unit ("  unidade ") + positive price -> defined
    # 3: unit mismatch ("CAIXA") + positive price -> undefined
    # 4: matching unit ("UNIDADE") + missing/non-positive price -> undefined
    # 5: unit mismatch ("") + positive price -> undefined
    # Exact fraction = 2 / 5 = 0.4
    corpus = [
        PublicItemSim(
            id=1,
            description="papel sulfite",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        ),
        PublicItemSim(
            id=2,
            description="papel sulfite",
            unit="  unidade ",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("11.00"),
        ),
        PublicItemSim(
            id=3,
            description="papel sulfite",
            unit="CAIXA",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("12.00"),
        ),
        PublicItemSim(
            id=4,
            description="papel sulfite",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=None,
        ),
        PublicItemSim(
            id=5,
            description="papel sulfite",
            unit="",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("13.00"),
        ),
    ]
    queries = [
        {
            "item_id": "q_prox",
            "description": "papel sulfite",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        }
    ]
    embedder = FakeDeterministicEmbeddingModel()
    embedder.name = "e5"
    embedder.revision = "v1"

    ref = BenchmarkOrchestrator(
        n_noise_draws=5, n_bootstrap_resamples=20, seed=42, top_n=20
    ).run_benchmark(
        items=queries,
        corpus=corpus,
        split_name="tuning",
        candidate_methods=[SemanticSearchMethod(model=embedder, name="e5")],
        baseline_method=BM25SearchMethod(),
        synthetic=True,
        top_n=20,
    )
    assert ref["r2"]["proximity_defined_fraction"] == pytest.approx(0.4, abs=1e-12)

    paths = build_synthetic_battery(corpus, queries, tmp_path)
    nat = run_national_r1(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=paths["queries_manifest"],
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        top_n=20,
        n_noise_draws=5,
        n_bootstrap_resamples=20,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )
    assert nat["r2"]["proximity_defined_fraction"] == pytest.approx(0.4, abs=1e-12)


def test_r2_no_anchor_mean_over_400_draws_kills_draw_zero_mutant():
    """25 tied items over 400 draws averages ~0.4 (kills G05 draw-0-only mutant)."""
    from evaluation.benchmark import (
        R2FinalistCandidate,
        build_in_memory_price_only_group_provider,
        evaluate_item_r2,
    )

    whole = [PublicItemSim(id=i, price=Decimal("10.00"), unit="UNIDADE") for i in range(1, 26)]
    gt = {25}
    prov = build_in_memory_price_only_group_provider(whole, gt, k=10)
    fin = [
        (
            0.9,
            [
                R2FinalistCandidate(id=i, price=Decimal("10.00"), unit="unidade")
                for i in range(1, 26)
            ],
        )
    ]

    res = evaluate_item_r2(
        item_id="core_25",
        chosen_prices=[Decimal("10.00")],
        item_unit="UNIDADE",
        ground_truth_ids=gt,
        finalist_score_groups=fin,
        price_only_group_provider=prov,
        sigmas=(0.0, 0.25, 1.0),
        n_noise_draws=400,
        seed=42,
        top_n=20,
    )
    assert abs(res.no_anchor_r10 - 0.4) < 0.10
    assert res.no_anchor_r10 == pytest.approx(0.385, abs=1e-12)
    for sigma in (0.0, 0.25, 1.0):
        assert res.system_r10[sigma] == res.no_anchor_r10


def test_r2_hand_computed_g_sigma_10_vs_36_kills_last_sigma_mutant():
    """With GT at 36.00 and distractors at 10.00, sigma=1.0 hits 1.0 while no-anchor is 0.0."""
    from evaluation.benchmark import BenchmarkOrchestrator, BM25SearchMethod

    survey_day = date(2026, 6, 1)
    corpus = [
        PublicItemSim(
            id=i,
            description=f"distractor {i}",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        )
        for i in range(1, 11)
    ] + [
        PublicItemSim(
            id=11,
            description="relevant target",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("36.00"),
        )
    ]

    class DistinctHighBandMethod:
        name = "high_sem"

        def rank(self, query, candidates):
            scores = {i: 1.0 - 0.01 * i for i in range(1, 11)}
            scores[11] = 0.85
            return [(c, scores[c.id]) for c in candidates]

    res = BenchmarkOrchestrator(
        n_noise_draws=1, n_bootstrap_resamples=20, seed=42, top_n=20
    ).run_benchmark(
        items=[
            {
                "item_id": "hand_g_6",
                "description": "query item",
                "unit": "UNIDADE",
                "survey_date": survey_day,
                "chosen_prices": [Decimal("10.00")],
                "ground_truth": {11},
            }
        ],
        corpus=corpus,
        split_name="tuning",
        candidate_methods=[DistinctHighBandMethod()],
        baseline_method=BM25SearchMethod(),
        synthetic=True,
        top_n=20,
    )

    r2 = res["r2"]
    assert r2["system_no_anchor_recall_at_10"] == 0.0
    assert r2["system_recall_at_10"] == {
        "0.0": 0.0,
        "0.1": 0.0,
        "0.25": 0.0,
        "0.5": 0.0,
        "1.0": 1.0,
    }
    assert r2["g_sigma"] == {
        "0.0": 0.0,
        "0.1": 0.0,
        "0.25": 0.0,
        "0.5": 0.0,
        "1.0": 1.0,
    }


def test_r2_proximity_defined_fraction_averages_across_items_not_max():
    """proximity_defined_fraction averages item fractions (0.75 and 0.25 -> 0.5, kills G18 max)."""
    from evaluation.benchmark import BenchmarkOrchestrator, BM25SearchMethod

    survey_day = date(2026, 6, 1)
    corpus = [
        PublicItemSim(
            id=i,
            description=f"cand {i}",
            unit="UNIDADE" if i <= 6 else "CAIXA",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        )
        for i in range(1, 9)
    ]

    class RankAllMethod:
        name = "rank_all"

        def rank(self, query, candidates):
            return [(c, 0.9 - 0.01 * c.id) for c in candidates]

    res = BenchmarkOrchestrator(
        n_noise_draws=5, n_bootstrap_resamples=20, seed=42, top_n=20
    ).run_benchmark(
        items=[
            {
                "item_id": "item_unidade",
                "description": "q1",
                "unit": "UNIDADE",
                "survey_date": survey_day,
                "chosen_prices": [Decimal("10.00")],
                "ground_truth": {1},
            },
            {
                "item_id": "item_caixa",
                "description": "q2",
                "unit": "CAIXA",
                "survey_date": survey_day,
                "chosen_prices": [Decimal("10.00")],
                "ground_truth": {7},
            },
        ],
        corpus=corpus,
        split_name="tuning",
        candidate_methods=[RankAllMethod()],
        baseline_method=BM25SearchMethod(),
        synthetic=True,
        top_n=20,
    )
    assert res["r2"]["proximity_defined_fraction"] == pytest.approx(0.5, abs=1e-12)


def test_national_r2_proximity_defined_fraction_uses_finalist_not_first_method(tmp_path: Path):
    """National proximity_defined_fraction uses finalist rather than first candidate (kills G20)."""
    from evaluation.battery.national import run_national_r1
    from evaluation.benchmark import (
        BenchmarkOrchestrator,
        BM25SearchMethod,
        SemanticSearchMethod,
    )

    survey_day = date(2026, 6, 1)
    # Query unit UNIDADE.
    # Candidates 1..5 are UNIDADE ("target unidade", contains GT id=1).
    # Candidates 6..15 are CAIXA ("distractor caixa").
    # "alpha_first" prefers "distractor caixa" (CAIXA -> prox fraction 0.0 at top_n=5).
    # "zeta_finalist" prefers "target unidade" (UNIDADE -> prox fraction 1.0 at top_n=5, finalist).
    corpus = [
        PublicItemSim(
            id=i,
            description="target unidade" if i <= 5 else "distractor caixa",
            unit="UNIDADE" if i <= 5 else "CAIXA",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        )
        for i in range(1, 16)
    ]
    queries = [
        {
            "item_id": "q_g20",
            "description": "buscar target",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        }
    ]

    class FixedMapEmbedder:
        dimension = 4

        def __init__(self, name: str, table: dict[str, list[float]]):
            self.name = name
            self.revision = "v1"
            self._table = table

        def embed_passages(self, texts, batch_size=64, max_length=None):
            return [self._table.get(t, [0.0, 0.0, 1.0, 0.0]) for t in texts]

        def embed_queries(self, texts, batch_size=64, max_length=None):
            return [self._table.get(t, [1.0, 0.0, 0.0, 0.0]) for t in texts]

    alpha_model = FixedMapEmbedder(
        "alpha_first",
        {
            "buscar target": [1.0, 0.0, 0.0, 0.0],
            "distractor caixa": [0.95, 0.3122499, 0.0, 0.0],
            "target unidade": [0.1, 0.9949874, 0.0, 0.0],
        },
    )
    zeta_model = FixedMapEmbedder(
        "zeta_finalist",
        {
            "buscar target": [1.0, 0.0, 0.0, 0.0],
            "target unidade": [0.95, 0.3122499, 0.0, 0.0],
            "distractor caixa": [0.1, 0.9949874, 0.0, 0.0],
        },
    )

    ref = BenchmarkOrchestrator(
        n_noise_draws=5, n_bootstrap_resamples=20, seed=42, top_n=5
    ).run_benchmark(
        items=queries,
        corpus=corpus,
        split_name="tuning",
        candidate_methods=[
            SemanticSearchMethod(model=alpha_model, name="alpha_first"),
            SemanticSearchMethod(model=zeta_model, name="zeta_finalist"),
        ],
        baseline_method=BM25SearchMethod(),
        synthetic=True,
        top_n=5,
    )
    assert ref["finalist"] == "zeta_finalist"
    assert ref["r2"]["proximity_defined_fraction"] == pytest.approx(1.0, abs=1e-12)

    alpha_paths = build_synthetic_battery(corpus, queries, tmp_path / "alpha", embedder=alpha_model)
    zeta_paths = build_synthetic_battery(corpus, queries, tmp_path / "zeta", embedder=zeta_model)

    nat = run_national_r1(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=zeta_paths["descriptions"],
        items_index_path=zeta_paths["items_index"],
        model_dirs={
            "alpha_first": alpha_paths["corpus_vectors"],
            "zeta_finalist": zeta_paths["corpus_vectors"],
        },
        query_dirs={
            "alpha_first": alpha_paths["query_vectors"],
            "zeta_finalist": zeta_paths["query_vectors"],
        },
        empty_dirs={
            "alpha_first": alpha_paths["empty_vectors"],
            "zeta_finalist": zeta_paths["empty_vectors"],
        },
        queries_manifest_path=zeta_paths["queries_manifest"],
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        top_n=5,
        n_noise_draws=5,
        n_bootstrap_resamples=20,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )
    assert nat["finalist"] == "zeta_finalist"
    assert nat["r2"]["proximity_defined_fraction"] == pytest.approx(1.0, abs=1e-12)


def test_r2_proximity_defined_fraction_mean_over_draws_on_boundary_tie_group():
    """proximity_defined_fraction averages across all draws, not draw 0 only."""
    from evaluation.benchmark import (
        R2FinalistCandidate,
        build_in_memory_price_only_group_provider,
        evaluate_item_r2,
    )

    whole = [
        PublicItemSim(
            id=i,
            price=Decimal("10.00"),
            unit="UNIDADE" if i < 10 else "CAIXA",
        )
        for i in range(40)
    ]
    fin = [
        (
            0.9,
            [
                R2FinalistCandidate(
                    id=i,
                    price=Decimal("10.00"),
                    unit="unidade" if i < 10 else "caixa",
                )
                for i in range(40)
            ],
        )
    ]
    prov = build_in_memory_price_only_group_provider(whole, {0}, k=10)
    res = evaluate_item_r2(
        item_id="prox_40_c",
        chosen_prices=[Decimal("10.00")],
        item_unit="UNIDADE",
        ground_truth_ids={0},
        finalist_score_groups=fin,
        price_only_group_provider=prov,
        sigmas=(0.0,),
        n_noise_draws=200,
        seed=42,
        top_n=20,
    )
    # Draw 0 alone is 0.35 (err 0.098); 200-draw mean is 0.25225 (true expectation 0.25).
    assert res.proximity_defined_fraction == pytest.approx(0.25225, abs=1e-12)
    assert abs(res.proximity_defined_fraction - 0.25) < 0.01


def test_r2_empty_prefix_returns_none_and_guards_zero_division():
    """Empty finalist prefix does not raise ZeroDivisionError and returns None fraction."""
    from evaluation.benchmark import (
        build_in_memory_price_only_group_provider,
        evaluate_item_r2,
    )

    prov = build_in_memory_price_only_group_provider(
        [PublicItemSim(id=1, price=Decimal("10.00"), unit="UNIDADE")], {1}, k=10
    )
    empty_res = evaluate_item_r2(
        item_id="empty_prefix",
        chosen_prices=[Decimal("10.00")],
        item_unit="UNIDADE",
        ground_truth_ids={1},
        finalist_score_groups=[],
        price_only_group_provider=prov,
        sigmas=(0.0,),
        n_noise_draws=5,
        seed=42,
        top_n=20,
    )
    assert empty_res.proximity_defined_fraction is None


def test_r2_proximity_defined_fraction_excludes_empty_items_and_reports_null_when_all_empty():
    """Items with no candidates are excluded from mean; all-empty reports null."""
    from evaluation.benchmark import BenchmarkOrchestrator, BM25SearchMethod

    # 1. Mixed orchestrator: one populated item (3/4 = 0.75) + one item with empty C(q) (None)
    # Empty item is excluded from mean, so overall fraction stays 0.75 (not 0.375).
    corpus = [
        PublicItemSim(
            id=i,
            description=f"cand {i}",
            unit="UNIDADE" if i <= 3 else "CAIXA",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        )
        for i in range(1, 5)
    ]

    class RankAllMethod:
        name = "rank_all"

        def rank(self, query, candidates):
            return [(c, 0.9 - 0.01 * c.id) for c in candidates]

    mixed_res = BenchmarkOrchestrator(
        n_noise_draws=5, n_bootstrap_resamples=20, seed=42, top_n=20
    ).run_benchmark(
        items=[
            {
                "item_id": "populated",
                "description": "q1",
                "unit": "UNIDADE",
                "survey_date": date(2026, 6, 1),
                "chosen_prices": [Decimal("10.00")],
                "ground_truth": {1},
            },
            {
                "item_id": "empty_cq",
                "description": "q2",
                "unit": "UNIDADE",
                "survey_date": date(2020, 1, 1),
                "chosen_prices": [Decimal("10.00")],
                "ground_truth": {1},
            },
        ],
        corpus=corpus,
        split_name="tuning",
        candidate_methods=[RankAllMethod()],
        baseline_method=BM25SearchMethod(),
        synthetic=True,
        top_n=20,
    )
    assert mixed_res["r2"]["proximity_defined_fraction"] == pytest.approx(0.75, abs=1e-12)

    # 3. All items empty -> None (null in JSON)
    all_empty_res = BenchmarkOrchestrator(
        n_noise_draws=5, n_bootstrap_resamples=20, seed=42, top_n=20
    ).run_benchmark(
        items=[
            {
                "item_id": "empty_only",
                "description": "q_empty",
                "unit": "UNIDADE",
                "survey_date": date(2020, 1, 1),
                "chosen_prices": [Decimal("10.00")],
                "ground_truth": {1},
            }
        ],
        corpus=corpus,
        split_name="tuning",
        candidate_methods=[RankAllMethod()],
        baseline_method=BM25SearchMethod(),
        synthetic=True,
        top_n=20,
    )
    assert all_empty_res["r2"]["proximity_defined_fraction"] is None
    assert (
        json.loads(json.dumps(all_empty_res, default=str))["r2"]["proximity_defined_fraction"]
        is None
    )


def test_r2_multi_draw_g_sigma_rounds_4_places_and_system_recall_unrounded():
    """With >1 draws, g_sigma rounds to 4 places (G10) and system_recall_at_10 is raw (G11)."""
    from evaluation.benchmark import (
        R2FinalistCandidate,
        build_in_memory_price_only_group_provider,
        evaluate_item_r2,
        summarize_r2_results,
    )

    # 15 tied high-band items: id=15 (GT) at price 10.00, distractors at 30.00, top_n=15, 3 draws.
    # No-anchor puts GT in top 10 in k/3 draws (1/3 or 2/3); sigma=0.0 ranks GT #1 (1.0).
    whole = [
        PublicItemSim(
            id=i,
            price=Decimal("10.00") if i == 15 else Decimal("30.00"),
            unit="UNIDADE",
        )
        for i in range(1, 16)
    ]
    gt = {15}
    prov = build_in_memory_price_only_group_provider(whole, gt, k=10)
    fin = [
        (
            0.9,
            [
                R2FinalistCandidate(
                    id=i,
                    price=Decimal("10.00") if i == 15 else Decimal("30.00"),
                    unit="unidade",
                )
                for i in range(1, 16)
            ],
        )
    ]
    res = evaluate_item_r2(
        item_id="g10_g11_item",
        chosen_prices=[Decimal("10.00")],
        item_unit="UNIDADE",
        ground_truth_ids=gt,
        finalist_score_groups=fin,
        price_only_group_provider=prov,
        sigmas=(0.0, 0.25),
        n_noise_draws=3,
        seed=42,
        top_n=15,
    )
    assert res.no_anchor_r10 in (pytest.approx(1.0 / 3.0), pytest.approx(2.0 / 3.0))
    expected_diff = round(res.system_r10[0.0] - res.no_anchor_r10, 4)
    assert expected_diff in (0.3333, 0.6667)

    _, r2_block = summarize_r2_results(
        sigmas=(0.0, 0.25),
        item_system_r10={
            0.0: [res.no_anchor_r10],
            0.25: [res.system_r10[0.25]],
        },
        item_po_r10={0.0: [res.price_only_r10[0.0]], 0.25: [res.price_only_r10[0.25]]},
        item_no_anchor_r10=[0.0],
        item_proximity_defined_fractions=[res.proximity_defined_fraction],
        easy_items_count=1,
        hard_indices=[],
        fin_r10=[1.0],
        bm_r10=[0.0],
        r1_acceptance={"outcome": "accepted", "ci_95": [0.1, 0.9], "ci_90": [0.2, 0.8]},
        n_items=1,
        n_bootstrap_resamples=10,
        seed=42,
    )
    assert r2_block["g_sigma"]["0.0"] == round(res.no_anchor_r10, 4)
    assert r2_block["g_sigma"]["0.0"] != round(res.no_anchor_r10, 3)
    assert r2_block["system_recall_at_10"]["0.0"] == pytest.approx(res.no_anchor_r10, abs=1e-12)
    assert r2_block["system_recall_at_10"]["0.0"] != round(res.no_anchor_r10, 4)


def _run_national_for_t25(paths, queries, model_dirs, query_dirs, empty_dirs, **kw):
    from evaluation.battery.national import run_national_r1

    return run_national_r1(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs=model_dirs,
        query_dirs=query_dirs,
        empty_dirs=empty_dirs,
        queries_manifest_path=paths["queries_manifest"],
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        n_bootstrap_resamples=20,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        **kw,
    )


class _FixedMapEmbedder:
    dimension = 4

    def __init__(self, name: str, table: dict[str, list[float]]):
        self.name = name
        self.revision = "v1"
        self._table = table

    def embed_passages(self, texts, batch_size=64, max_length=None):
        return [self._table.get(t, [0.0, 0.0, 1.0, 0.0]) for t in texts]

    def embed_queries(self, texts, batch_size=64, max_length=None):
        return [self._table.get(t, [1.0, 0.0, 0.0, 0.0]) for t in texts]


def test_national_proximity_fraction_follows_item_across_survey_dates(tmp_path: Path):
    """Three items on two survey dates: 1/3 only if each item's fraction lands in its own slot."""
    from evaluation.benchmark import (
        BenchmarkOrchestrator,
        BM25SearchMethod,
        FakeDeterministicEmbeddingModel,
        SemanticSearchMethod,
    )

    corpus = [
        PublicItemSim(
            id=i,
            description="papel sulfite",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        )
        for i in range(1, 6)
    ]

    def q(item_id, unit, day):
        return {
            "item_id": item_id,
            "description": "papel sulfite",
            "unit": unit,
            "survey_date": day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        }

    queries = [
        q("q_a", "UNIDADE", date(2026, 6, 1)),
        q("q_b", "CAIXA", date(2026, 6, 15)),
        q("q_c", "CAIXA", date(2026, 6, 15)),
    ]
    embedder = FakeDeterministicEmbeddingModel()
    embedder.name = "e5"
    embedder.revision = "v1"
    ref = BenchmarkOrchestrator(
        n_noise_draws=5, n_bootstrap_resamples=20, seed=42, top_n=20
    ).run_benchmark(
        items=queries,
        corpus=corpus,
        split_name="tuning",
        candidate_methods=[SemanticSearchMethod(model=embedder, name="e5")],
        baseline_method=BM25SearchMethod(),
        synthetic=True,
        top_n=20,
    )
    assert ref["r2"]["proximity_defined_fraction"] == pytest.approx(1.0 / 3.0, abs=1e-12)

    paths = build_synthetic_battery(corpus, queries, tmp_path)
    nat = _run_national_for_t25(
        paths,
        queries,
        {"e5": paths["corpus_vectors"]},
        {"e5": paths["query_vectors"]},
        {"e5": paths["empty_vectors"]},
        top_n=20,
        n_noise_draws=5,
    )
    assert nat["r2"]["proximity_defined_fraction"] == pytest.approx(1.0 / 3.0, abs=1e-12)


def test_national_proximity_fraction_uses_middle_finalist_of_three_methods(tmp_path: Path):
    """Finalist sits between two methods with fraction 0.0: first, last, sorted-first all fail."""
    corpus = [
        PublicItemSim(
            id=i,
            description="target unidade" if i <= 5 else "distractor caixa",
            unit="UNIDADE" if i <= 5 else "CAIXA",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        )
        for i in range(1, 16)
    ]
    queries = [
        {
            "item_id": "q_mid",
            "description": "buscar target",
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        }
    ]
    prefers_caixa = {
        "buscar target": [1.0, 0.0, 0.0, 0.0],
        "distractor caixa": [0.95, 0.3122499, 0.0, 0.0],
        "target unidade": [0.1, 0.9949874, 0.0, 0.0],
    }
    prefers_unidade = {
        "buscar target": [1.0, 0.0, 0.0, 0.0],
        "target unidade": [0.95, 0.3122499, 0.0, 0.0],
        "distractor caixa": [0.1, 0.9949874, 0.0, 0.0],
    }
    models = {
        "a_first": _FixedMapEmbedder("a_first", prefers_caixa),
        "m_finalist": _FixedMapEmbedder("m_finalist", prefers_unidade),
        "z_last": _FixedMapEmbedder("z_last", prefers_caixa),
    }
    built = {
        n: build_synthetic_battery(corpus, queries, tmp_path / n, embedder=m)
        for n, m in models.items()
    }
    nat = _run_national_for_t25(
        built["m_finalist"],
        queries,
        {n: b["corpus_vectors"] for n, b in built.items()},
        {n: b["query_vectors"] for n, b in built.items()},
        {n: b["empty_vectors"] for n, b in built.items()},
        top_n=5,
        n_noise_draws=5,
    )
    assert nat["finalist"] == "m_finalist"
    assert nat["r2"]["proximity_defined_fraction"] == pytest.approx(1.0, abs=1e-12)
    assert nat["r2"]["system_no_anchor_recall_at_10"] == pytest.approx(1.0, abs=1e-12)


def test_r2_proximity_defined_flag_computed_once_per_pool_member(monkeypatch):
    """evaluate_item_r2 caches proximity_defined per pool member instead of calling per draw."""
    import evaluation.benchmark as bm
    from evaluation.benchmark import (
        R2FinalistCandidate,
        build_in_memory_price_only_group_provider,
        evaluate_item_r2,
    )

    prox_calls = 0
    orig_compute_proximity = bm.compute_proximity

    def spy_compute_proximity(*args, **kwargs):
        nonlocal prox_calls
        prox_calls += 1
        return orig_compute_proximity(*args, **kwargs)

    monkeypatch.setattr(bm, "compute_proximity", spy_compute_proximity)

    whole = [
        PublicItemSim(
            id=i,
            price=Decimal(f"{10 + i}.00"),
            unit="UNIDADE" if i % 2 else "CAIXA",
        )
        for i in range(1, 21)
    ]
    groups = [
        (
            0.95 - 0.01 * i,
            [
                R2FinalistCandidate(
                    id=i,
                    price=Decimal(f"{10 + i}.00"),
                    unit="unidade" if i % 2 else "caixa",
                )
            ],
        )
        for i in range(1, 21)
    ]
    prov = build_in_memory_price_only_group_provider(whole, {1}, k=10)
    res = evaluate_item_r2(
        item_id="once_per_member",
        chosen_prices=[Decimal("11.00")],
        item_unit="UNIDADE",
        ground_truth_ids={1},
        finalist_score_groups=groups,
        price_only_group_provider=prov,
        sigmas=(0.0, 0.25),
        n_noise_draws=200,
        seed=42,
        top_n=20,
    )
    assert res.proximity_defined_fraction == pytest.approx(0.5, abs=1e-12)
    assert prox_calls == 20


def test_r2_proximity_defined_fraction_pins_none_item_unit_vs_unidade():
    """item_unit=None matches empty candidate units (0.6); UNIDADE matches UNIDADE (0.4)."""
    from evaluation.benchmark import (
        R2FinalistCandidate,
        build_in_memory_price_only_group_provider,
        evaluate_item_r2,
    )

    whole = [
        PublicItemSim(
            id=i,
            price=Decimal("10.00"),
            unit="" if i <= 3 else "UNIDADE",
        )
        for i in range(1, 6)
    ]
    groups = [
        (
            0.95 - 0.01 * i,
            [
                R2FinalistCandidate(
                    id=i,
                    price=Decimal("10.00"),
                    unit="" if i <= 3 else "UNIDADE",
                )
            ],
        )
        for i in range(1, 6)
    ]
    prov = build_in_memory_price_only_group_provider(whole, {1}, k=10)

    res_none = evaluate_item_r2(
        item_id="pin_none",
        chosen_prices=[Decimal("10.00")],
        item_unit=None,
        ground_truth_ids={1},
        finalist_score_groups=groups,
        price_only_group_provider=prov,
        sigmas=(0.0,),
        n_noise_draws=5,
        seed=42,
        top_n=20,
    )
    assert res_none.proximity_defined_fraction == pytest.approx(0.6, abs=1e-12)

    res_unidade = evaluate_item_r2(
        item_id="pin_unidade",
        chosen_prices=[Decimal("10.00")],
        item_unit="UNIDADE",
        ground_truth_ids={1},
        finalist_score_groups=groups,
        price_only_group_provider=prov,
        sigmas=(0.0,),
        n_noise_draws=5,
        seed=42,
        top_n=20,
    )
    assert res_unidade.proximity_defined_fraction == pytest.approx(0.4, abs=1e-12)


def test_r2_national_uses_closed_unit_vocabulary_over_unit_vocab(tmp_path: Path):
    """National R2 harness matches CX / CX C/12 with caixa and excludes UN."""
    from evaluation.battery.national import run_national_r1
    from evaluation.benchmark import FakeDeterministicEmbeddingModel

    survey_day = date(2026, 6, 1)
    corpus = [
        PublicItemSim(
            id=1,
            description="luva descartavel",
            unit="CX",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("40.00"),
        ),
        PublicItemSim(
            id=2,
            description="luva descartavel",
            unit="CX C/12",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("42.00"),
        ),
        PublicItemSim(
            id=3,
            description="luva descartavel",
            unit="UN",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("5.00"),
        ),
        PublicItemSim(
            id=4,
            description="luva descartavel",
            unit="CAIXA 100 UN",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("50.00"),
        ),
    ]
    queries = [
        {
            "item_id": "q_cx",
            "description": "luva descartavel",
            "unit": "caixa",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("40.00")],
            "ground_truth": {1},
        }
    ]
    paths = build_synthetic_battery(corpus, queries, tmp_path)
    FakeDeterministicEmbeddingModel()
    nat = run_national_r1(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=paths["queries_manifest"],
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        top_n=20,
        n_noise_draws=5,
        n_bootstrap_resamples=20,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )
    # 3 of 4 candidates are boxes (CX, CX C/12, CAIXA 100 UN); UN does not match box
    assert nat["r2"]["proximity_defined_fraction"] == pytest.approx(0.75, abs=1e-12)
