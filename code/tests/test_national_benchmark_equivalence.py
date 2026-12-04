"""Equivalence, guard, provenance, and no-oracle tests for national R1 runner."""

import gzip
import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from evaluation.battery.export import write_queries_jsonl_gz
from evaluation.battery.vectors import encode_corpus
from evaluation.benchmark import (
    ALLOWED_MODALITIES,
    BenchmarkOrchestrator,
    BM25SearchMethod,
    FakeDeterministicEmbeddingModel,
    PublicItemSim,
    SemanticSearchMethod,
    create_dataset_split,
)


def _write_vectors_dir_raw(
    out_dir: Path,
    vectors: np.ndarray,
    *,
    model_name: str,
    revision: str,
    prefix: str,
    input_sha256: str = "synthetic",
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    chunk_path = out_dir / "chunk-00000.npy"
    f32 = np.asarray(vectors, dtype=np.float32)
    with open(chunk_path, "wb") as fh:
        np.save(fh, f32)
    sha = hashlib.sha256(chunk_path.read_bytes()).hexdigest()
    manifest = {
        "model": model_name,
        "revision": revision,
        "prefix": prefix,
        "input_sha256": input_sha256,
        "rows": int(f32.shape[0]),
        "dim": int(f32.shape[1]),
        "dtype": "float32",
        "normalized": True,
        "chunks": [{"file": "chunk-00000.npy", "rows": int(f32.shape[0]), "sha256": sha}],
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return out_dir


def _write_synthetic_vectors(
    items_corpus: list[PublicItemSim],
    queries: list[dict],
    base_dir: Path,
    model_name: str = "fake-embed",
    revision: str = "v1",
) -> dict[str, Path]:
    """Build descriptions.jsonl.gz, items.npz (with -1 for empty), and vectors dirs."""
    embedder = FakeDeterministicEmbeddingModel()

    # Non-empty distinct descriptions for allowed modalities, sorted by UTF-8 bytes (C collation)
    distinct_descs = sorted(
        {
            it.description
            for it in items_corpus
            if it.modality in ALLOWED_MODALITIES and it.description
        },
        key=lambda s: s.encode("utf-8"),
    )
    desc_to_idx = {d: idx for idx, d in enumerate(distinct_descs)}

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
            for idx, text in enumerate(distinct_descs):
                line_bytes = (json.dumps({"i": idx, "t": text}, ensure_ascii=False) + "\n").encode(
                    "utf-8"
                )
                content_hasher.update(line_bytes)
                gz.write(line_bytes)

    desc_manifest = {
        "format": 1,
        "rows": len(distinct_descs),
        "file_sha256": file_hasher.hexdigest(),
        "content_sha256": content_hasher.hexdigest(),
        "source": "synthetic",
        "order": 'description COLLATE "C" ascending',
    }
    Path(f"{desc_path}.manifest.json").write_text(json.dumps(desc_manifest), encoding="utf-8")

    # Export items.npz (allowed modalities sorted by item_id ascending; empty "" -> -1)
    allowed_items = sorted(
        [it for it in items_corpus if it.modality in ALLOWED_MODALITIES],
        key=lambda it: it.id,
    )
    empty_count = sum(1 for it in allowed_items if it.description == "")
    epoch = date(1970, 1, 1)
    item_id_arr = np.array([it.id for it in allowed_items], dtype=np.int64)
    desc_idx_arr = np.array(
        [-1 if it.description == "" else desc_to_idx[it.description] for it in allowed_items],
        dtype=np.int32,
    )
    pub_days_arr = np.array(
        [(it.published_on - epoch).days for it in allowed_items], dtype=np.int32
    )
    mod_arr = np.array([it.modality for it in allowed_items], dtype=np.int8)

    items_npz_path = base_dir / "items.npz"
    np.savez(
        items_npz_path,
        item_id=item_id_arr,
        description_index=desc_idx_arr,
        published_on=pub_days_arr,
        modality=mod_arr,
    )
    items_manifest = {
        "format": 1,
        "rows": len(allowed_items),
        "distinct_description_index_count": len(distinct_descs),
        "descriptions_rows": len(distinct_descs),
        "descriptions_content_sha256": desc_manifest["content_sha256"],
        "empty_description_count": empty_count,
        "null_description_count": 0,
        "sample_seed": 42,
        "sample_checked": len(distinct_descs),
        "sample_distinct_indices_checked": len(distinct_descs),
        "sample_mismatches": 0,
        "dtypes": {
            "item_id": "int64",
            "description_index": "int32",
            "published_on": "int32",
            "modality": "int8",
        },
        "allowed_modalities": list(ALLOWED_MODALITIES),
        "order": "item_id ascending",
    }
    Path(f"{items_npz_path}.manifest.json").write_text(json.dumps(items_manifest), encoding="utf-8")

    # Encode passage vectors into two chunks to exercise multi-chunk boundary
    corpus_vec_dir = base_dir / "vectors_corpus"
    encode_corpus(
        input_path=desc_path,
        output_dir=corpus_vec_dir,
        model=model_name,
        revision=revision,
        prefix="",
        encode_fn=lambda texts: np.array(embedder.embed_passages(texts), dtype=np.float32),
        chunk_rows=3,
        log_fn=lambda _msg: None,
    )

    queries_path = base_dir / "queries.jsonl.gz"
    write_queries_jsonl_gz(queries, queries_path)
    query_vec_dir = base_dir / "vectors_queries"
    encode_corpus(
        input_path=queries_path,
        output_dir=query_vec_dir,
        model=model_name,
        revision=revision,
        prefix="",
        encode_fn=lambda texts: np.array(embedder.embed_queries(texts), dtype=np.float32),
        chunk_rows=2,
        log_fn=lambda _msg: None,
    )

    # Empty passage vector matching FakeDeterministicEmbeddingModel.embed_passages([""])
    empty_vec_dir = _write_vectors_dir_raw(
        base_dir / "vectors_empty",
        np.array(embedder.embed_passages([""]), dtype=np.float32),
        model_name=model_name,
        revision=revision,
        prefix="",
    )

    return {
        "descriptions": desc_path,
        "items_index": items_npz_path,
        "corpus_vectors": corpus_vec_dir,
        "query_vectors": query_vec_dir,
        "empty_vectors": empty_vec_dir,
        "queries": queries_path,
    }


def _build_equivalence_fixture():
    """Build synthetic fixture with ties, dupes, empty descs, <20 hits, out-of-window."""
    corpus = [
        # Exact duplicates & ties for paper query (q1)
        PublicItemSim(
            id=101,
            description="Papel sulfite A4 75g branco",
            price=Decimal("20"),
            unit="UNIDADE",
            published_on=date(2026, 5, 1),
            modality=6,
        ),
        PublicItemSim(
            id=102,
            description="Papel sulfite A4 75g branco",  # duplicate -> exact tie with 101
            price=Decimal("21"),
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=7,
        ),
        PublicItemSim(
            id=103,
            description="Caderno capa dura A4",
            price=Decimal("15"),
            unit="UNIDADE",
            published_on=date(2026, 5, 12),
            modality=8,
        ),
        PublicItemSim(
            id=104,
            description="Borracha branca escolar macia",
            price=Decimal("2"),
            unit="UNIDADE",
            published_on=date(2026, 4, 1),
            modality=6,
        ),
        # Another exact tie pair (same words reordered -> identical embedding vector)
        PublicItemSim(
            id=105,
            description="Caneta azul esferografica fina",
            price=Decimal("2"),
            unit="UNIDADE",
            published_on=date(2026, 4, 15),
            modality=6,
        ),
        PublicItemSim(
            id=106,
            description="Fina esferografica azul caneta",
            price=Decimal("3"),
            unit="UNIDADE",
            published_on=date(2026, 4, 16),
            modality=6,
        ),
        # Item from earlier date (inside 2025-05-20..2026-05-20 window)
        PublicItemSim(
            id=107,
            description="Grampeador metalico grande mesa",
            price=Decimal("30"),
            unit="UNIDADE",
            published_on=date(2025, 6, 15),
            modality=6,
        ),
        # Out-of-window items (too old for 2026-06-01, and future relative to 2026-06-01)
        PublicItemSim(
            id=108,
            description="Papel sulfite A4 75g branco",  # OUT OF WINDOW for 2026-06-01
            price=Decimal("19"),
            unit="UNIDADE",
            published_on=date(2025, 5, 31),
            modality=6,
        ),
        PublicItemSim(
            id=109,
            description="Papel sulfite A4 75g branco",  # future relative to 2026-06-01
            price=Decimal("22"),
            unit="UNIDADE",
            published_on=date(2026, 6, 2),
            modality=6,
        ),
        # Disallowed modality item
        PublicItemSim(
            id=110,
            description="Caneta azul esferografica fina",
            price=Decimal("1.5"),
            unit="UNIDADE",
            published_on=date(2026, 5, 1),
            modality=5,  # NOT in ALLOWED_MODALITIES (6, 7, 8)
        ),
        # Empty-description items inside C(q) and outside C(q)
        PublicItemSim(
            id=111,
            description="",
            price=Decimal("4"),
            unit="UNIDADE",
            published_on=date(2026, 5, 15),
            modality=6,
        ),
        PublicItemSim(
            id=112,
            description="",
            price=Decimal("4"),
            unit="UNIDADE",
            published_on=date(2025, 5, 1),  # outside window for both survey dates
            modality=6,
        ),
    ]
    # Add 22 unrelated filler items inside window & modality so corpus size > 20 and BM25 queries
    # get fewer than 20 non-zero matches (creating a large 0-score tail group!)
    for idx in range(22):
        corpus.append(
            PublicItemSim(
                id=200 + idx,
                description=f"Parafuso sextavado galvanizado lote {idx}",
                price=Decimal("5"),
                unit="UNIDADE",
                published_on=date(2026, 3, 1),
                modality=6,
            )
        )

    queries = [
        {
            "item_id": "q_1",
            "report_id": "rep_a",
            "item_kind": "product",
            "description": "Papel sulfite branco resma",
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("20.0")],
            "ground_truth": {101, 102},
        },
        {
            "item_id": "q_2",
            "report_id": "rep_a",
            "item_kind": "product",
            "description": "Caneta azul ponta media",
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("2.0")],
            "ground_truth": {105},
        },
        {
            "item_id": "q_3",
            "report_id": "rep_b",
            "item_kind": "product",
            "description": "Grampeador metalico mesa",
            "unit": "UNIDADE",
            "survey_date": date(2026, 5, 20),  # second survey date! includes 107 (2025-06-15)
            "chosen_prices": [Decimal("30.0")],
            "ground_truth": {107},
        },
        {
            "item_id": "q_4",
            "report_id": "rep_b",
            "item_kind": "product",
            "description": "Termo inexistente sem correspondencia",  # 0 BM25 hits -> 0 tie group
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("10.0")],
            "ground_truth": {205},
        },
    ]
    return corpus, queries


def test_national_r1_matches_orchestrator_on_synthetic_equivalence_fixture(tmp_path: Path):
    """GATE: National R1 matches BenchmarkOrchestrator on metrics, ties, finalist, and R1."""
    from evaluation.battery.national import run_national_r1

    corpus, queries = _build_equivalence_fixture()
    paths = _write_synthetic_vectors(corpus, queries, tmp_path, model_name="fake-embed")

    orch = BenchmarkOrchestrator(
        n_noise_draws=50,
        n_bootstrap_resamples=1000,
        seed=42,
        top_n=20,
    )
    ref = orch.run_benchmark(
        items=queries,
        corpus=corpus,
        split_name="tuning",
        candidate_methods=[
            SemanticSearchMethod(model=FakeDeterministicEmbeddingModel(), name="e5")
        ],
        baseline_method=BM25SearchMethod(name="bm25"),
        synthetic=True,
        top_n=20,
    )

    nat = run_national_r1(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
        split_name="tuning",
        split_hash="synthetic-hash",
        synthetic=True,
        top_n=20,
        n_bootstrap_resamples=1000,
        seed=42,
    )

    assert nat["finalist"] == ref["finalist"]
    assert set(nat["methods"].keys()) == set(ref["methods"].keys())

    for method_name in ref["methods"]:
        ref_m = ref["methods"][method_name]["metrics"]
        nat_m = nat["methods"][method_name]["metrics"]
        for metric_key, ref_val in ref_m.items():
            assert nat_m[metric_key] == pytest.approx(ref_val, rel=1e-12, abs=1e-12), (
                f"{method_name}.{metric_key}: {nat_m[metric_key]} != {ref_val}"
            )
        assert (
            nat["methods"][method_name]["tie_sensitivity"]
            == ref["methods"][method_name]["tie_sensitivity"]
        )

    assert nat["tie_sensitivity"] == ref["tie_sensitivity"]
    assert nat["r1_acceptance"]["outcome"] == ref["r1_acceptance"]["outcome"]
    assert nat["r1_acceptance"]["diff_mean"] == pytest.approx(
        ref["r1_acceptance"]["diff_mean"], rel=1e-12, abs=1e-12
    )
    assert list(nat["r1_acceptance"]["ci_95"]) == pytest.approx(
        list(ref["r1_acceptance"]["ci_95"]), rel=1e-12, abs=1e-12
    )
    assert list(nat["r1_acceptance"]["ci_90"]) == pytest.approx(
        list(ref["r1_acceptance"]["ci_90"]), rel=1e-12, abs=1e-12
    )
    assert nat["r1_acceptance"]["p_value"] == pytest.approx(
        ref["r1_acceptance"]["p_value"], rel=1e-12, abs=1e-12
    )

    assert nat["r2"] is None
    assert nat["r2_status"] == "not computed at national scale (pending decision)"
    assert "provenance" in nat
    assert nat["provenance"]["vectors"]["e5"]["corpus"]["model"] == "fake-embed"
    assert nat["provenance"]["vectors"]["e5"]["corpus"]["revision"] == "v1"
    assert "chunks_sha256_list_digest" in nat["provenance"]["vectors"]["e5"]["corpus"]
    assert "vector_file_sha256" in nat["provenance"]["vectors"]["e5"]["corpus"]["empty_passage"]
    assert nat["provenance"]["empty_descriptions_in_c_q"] == {
        "2026-05-20": 1,
        "2026-06-01": 1,
    }
    assert "items_manifest" in nat["provenance"]
    assert "descriptions_manifest" in nat["provenance"]
    assert nat["provenance"]["bm25_replica"]["k1"] == 1.5
    assert nat["provenance"]["bm25_replica"]["b"] == 0.75
    assert nat["provenance"]["bm25_replica"]["epsilon"] == 0.25


def test_national_r1_with_nonzero_empty_passage_vector_and_refusal(tmp_path: Path):
    """Hand-written non-zero empty-passage vector scores -1 items and empty_dirs is required."""
    from evaluation.battery.national import run_national_r1

    corpus, queries = _build_equivalence_fixture()
    paths = _write_synthetic_vectors(corpus, queries, tmp_path, model_name="hand-model")

    # Overwrite corpus, query, and empty dirs with hand-written dim=4 normalized float32 vectors
    # Query vectors = [1, 0, 0, 0]; empty passage vector = [0.99, sqrt(1-0.99^2), 0, 0]
    # All non-empty passages = [0.1, sqrt(1-0.01), 0, 0] -> dot=0.1, whereas empty (-1) gives 0.99!
    desc_manifest = json.loads(
        Path(f"{paths['descriptions']}.manifest.json").read_text(encoding="utf-8")
    )
    queries_manifest = json.loads(
        Path(f"{paths['queries']}.manifest.json").read_text(encoding="utf-8")
    )
    n_desc = int(desc_manifest["rows"])
    hand_corpus = _write_vectors_dir_raw(
        tmp_path / "hand_corpus",
        np.tile(
            np.array([[0.1, float(np.sqrt(0.99)), 0.0, 0.0]], dtype=np.float32),
            (n_desc, 1),
        ),
        model_name="hand-model",
        revision="v1",
        prefix="passage: ",
    )
    hand_queries = _write_vectors_dir_raw(
        tmp_path / "hand_queries",
        np.tile(np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32), (len(queries), 1)),
        model_name="hand-model",
        revision="v1",
        prefix="query: ",
        input_sha256=queries_manifest["file_sha256"],
    )
    hand_empty = _write_vectors_dir_raw(
        tmp_path / "hand_empty",
        np.array([[0.99, float(np.sqrt(1.0 - 0.99**2)), 0.0, 0.0]], dtype=np.float32),
        model_name="hand-model",
        revision="v1",
        prefix="passage: ",
    )

    # Missing empty_dirs must refuse because items.npz contains description_index == -1
    with pytest.raises(ValueError, match="empty"):
        run_national_r1(
            eval_items=queries,
            all_query_items=queries,
            descriptions_path=paths["descriptions"],
            items_index_path=paths["items_index"],
            model_dirs={"hand": hand_corpus},
            query_dirs={"hand": hand_queries},
            queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
            split_name="tuning",
            split_hash="h",
            synthetic=True,
            top_n=20,
            n_bootstrap_resamples=100,
            seed=42,
        )

    res = run_national_r1(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"hand": hand_corpus},
        query_dirs={"hand": hand_queries},
        empty_dirs={"hand": hand_empty},
        queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        top_n=20,
        n_bootstrap_resamples=100,
        seed=42,
    )
    # Item 111 has description="" inside C(q), so it ranks #1 for every query under "hand"
    for q in queries:
        assert res["ranked_ids_by_method"]["hand"][q["item_id"]][0] == 111
    empty_sha = json.loads((hand_empty / "manifest.json").read_text())["chunks"][0]["sha256"]
    assert (
        res["provenance"]["vectors"]["hand"]["corpus"]["empty_passage"]["vector_file_sha256"]
        == empty_sha
    )


def test_national_r1_no_oracle_scorers_never_see_labels(tmp_path: Path):
    """Mutating ground_truth and chosen_prices leaves all ranked outputs identical."""
    from evaluation.battery.national import run_national_r1

    corpus, queries_a = _build_equivalence_fixture()
    paths = _write_synthetic_vectors(corpus, queries_a, tmp_path)

    queries_b = []
    for q in queries_a:
        mutated = dict(q)
        mutated["ground_truth"] = {200, 201}
        mutated["chosen_prices"] = [Decimal("999.99")]
        queries_b.append(mutated)

    res_a = run_national_r1(
        eval_items=queries_a,
        all_query_items=queries_a,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        top_n=20,
        n_bootstrap_resamples=100,
        seed=42,
    )
    res_b = run_national_r1(
        eval_items=queries_b,
        all_query_items=queries_b,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        top_n=20,
        n_bootstrap_resamples=100,
        seed=42,
    )

    assert res_a["ranked_ids_by_method"] == res_b["ranked_ids_by_method"]


def test_run_national_benchmark_guards_and_dry_run(tmp_path: Path):
    """CLI guards (--allow-real-data, --thresholds-note) are enforced."""
    eval_dir = tmp_path / "avaliacao"
    eval_dir.mkdir()

    with pytest.raises(CommandError, match="--allow-real-data"):
        call_command("run_national_benchmark", split="tuning", eval_dir=str(eval_dir))

    with pytest.raises(CommandError, match="--thresholds-note"):
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(eval_dir),
            allow_real_data=True,
        )


@pytest.mark.django_db
def test_run_national_benchmark_cli_dry_run_and_full_measurement_flow(monkeypatch, tmp_path: Path):
    """Test CLI flow: --dry-run writes queries, tuning selects finalist, measurement checks pin."""
    from ingestion.models import PublicItem

    corpus, queries = _build_equivalence_fixture()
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

    eval_dir = tmp_path / "avaliacao"
    eval_dir.mkdir()
    split = create_dataset_split(queries, tuning_fraction=0.5, seed=42)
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
    (eval_dir / "ground_truth_resolved.json").write_text(
        json.dumps({"resolved_items": resolved_items}), encoding="utf-8"
    )

    by_report: dict[str, dict] = {}
    for q in queries:
        rep_id, it_num_str = q["item_id"].rsplit("_", 1)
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
    for rep_id, payload in by_report.items():
        (eval_dir / f"report_{rep_id}.json").write_text(json.dumps(payload), encoding="utf-8")

    note_path = tmp_path / "synthetic-thresholds.md"
    note_path.write_text("---\nstatus: aceita\n---\n", encoding="utf-8")
    monkeypatch.setattr(
        "evaluation.management.commands.run_national_benchmark.check_thresholds_note_guard",
        lambda _p, split_hash=None, tuning_output_hash=None: "synthetic note",
    )

    # 1. Dry-run with NO vector dirs writes queries + empty_passage.jsonl.gz before scoring
    queries_out = tmp_path / "battery" / "queries.jsonl.gz"
    dry_out = tmp_path / "dry_should_not_exist.json"
    call_command(
        "run_national_benchmark",
        split="tuning",
        eval_dir=str(eval_dir),
        pattern="report_*.json",
        thresholds_note=str(note_path),
        queries_output=str(queries_out),
        output=str(dry_out),
        allow_real_data=True,
        dry_run=True,
    )
    assert queries_out.is_file()
    assert (queries_out.parent / "empty_passage.jsonl.gz").is_file()
    assert not dry_out.exists()
    q_manifest = json.loads(Path(f"{queries_out}.manifest.json").read_text(encoding="utf-8"))
    assert q_manifest["rows"] == len(queries)
    assert q_manifest["item_ids"] == sorted(q["item_id"] for q in queries)

    # 2. Encode vectors and run full tuning + measurement CLI
    battery_dir = tmp_path / "battery"
    paths = _write_synthetic_vectors(corpus, queries, battery_dir, model_name="fake-embed")
    tuning_out = eval_dir / "national_benchmark_tuning_results.json"
    call_command(
        "run_national_benchmark",
        split="tuning",
        eval_dir=str(eval_dir),
        pattern="report_*.json",
        thresholds_note=str(note_path),
        descriptions=str(paths["descriptions"]),
        items_index=str(paths["items_index"]),
        queries_output=str(paths["queries"]),
        model_dir=[f"e5={paths['corpus_vectors']}"],
        query_dir=[f"e5={paths['query_vectors']}"],
        empty_dir=[f"e5={paths['empty_vectors']}"],
        output=str(tuning_out),
        allow_real_data=True,
    )
    tuning_data = json.loads(tuning_out.read_text(encoding="utf-8"))
    assert tuning_data["split"] == "tuning"
    assert tuning_data["items_count"] == len(split.tuning_items)
    assert tuning_data["r2"] is None
    assert tuning_data["r2_status"] == "not computed at national scale (pending decision)"
    assert tuning_data["finalist"] == "e5"

    # Mismatched query/model pair should fail
    with pytest.raises(CommandError, match="Missing --query-dir|do not match"):
        call_command(
            "run_national_benchmark",
            split="tuning",
            eval_dir=str(eval_dir),
            pattern="report_*.json",
            thresholds_note=str(note_path),
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            allow_real_data=True,
        )

    # 3. Measurement run succeeds using pinned finalist
    meas_out = eval_dir / "national_benchmark_measurement_results.json"
    call_command(
        "run_national_benchmark",
        split="measurement",
        eval_dir=str(eval_dir),
        pattern="report_*.json",
        thresholds_note=str(note_path),
        descriptions=str(paths["descriptions"]),
        items_index=str(paths["items_index"]),
        queries_output=str(paths["queries"]),
        model_dir=[f"e5={paths['corpus_vectors']}"],
        query_dir=[f"e5={paths['query_vectors']}"],
        empty_dir=[f"e5={paths['empty_vectors']}"],
        tuning_output=str(tuning_out),
        finalist="e5",
        output=str(meas_out),
        allow_real_data=True,
    )
    meas_data = json.loads(meas_out.read_text(encoding="utf-8"))
    assert meas_data["split"] == "measurement"
    assert meas_data["items_count"] == len(split.measurement_items)
    assert meas_data["finalist"] == "e5"
    assert meas_data["r2"] is None
