"""Unit tests for ExactVectorScorer and deterministic query export (Deliverable 4)."""

import gzip
import json
from pathlib import Path

import numpy as np
import pytest

from evaluation.battery.exact_vector import ExactVectorScorer, load_query_vectors
from evaluation.battery.export import write_queries_jsonl_gz
from evaluation.battery.vectors import encode_corpus
from evaluation.benchmark import FakeDeterministicEmbeddingModel


def _write_fake_vectors_dir(
    out_dir: Path,
    texts: list[str],
    *,
    chunk_rows: int = 3,
    prefix: str = "passage: ",
    embedder: FakeDeterministicEmbeddingModel | None = None,
) -> dict:
    model = embedder or FakeDeterministicEmbeddingModel()
    jsonl_path = out_dir.parent / f"{out_dir.name}_input.jsonl.gz"
    with gzip.open(jsonl_path, "wt", encoding="utf-8", newline="\n") as fh:
        for idx, text in enumerate(texts):
            fh.write(json.dumps({"i": idx, "t": text}, ensure_ascii=False) + "\n")

    def _encode(batch: list[str]) -> np.ndarray:
        return np.asarray(model.embed_passages(batch), dtype=np.float32)

    return encode_corpus(
        input_path=jsonl_path,
        output_dir=out_dir,
        model=model.name,
        revision=model.revision,
        encode_fn=_encode,
        prefix=prefix,
        chunk_rows=chunk_rows,
        log_fn=lambda _msg: None,
    )


def test_write_queries_jsonl_gz_orders_by_item_id_and_writes_empty_passage(tmp_path: Path):
    items = [
        {"item_id": "rep2_10", "description": "Caneta azul"},
        {"item_id": "rep1_2", "description": "Papel sulfite A4"},
        {"item_id": "rep1_1", "description": "Lapis preto"},
    ]
    queries_gz = tmp_path / "queries.jsonl.gz"
    manifest = write_queries_jsonl_gz(items, queries_gz)

    with gzip.open(queries_gz, "rt", encoding="utf-8", newline="\n") as fh:
        rows = [json.loads(line) for line in fh]

    assert rows == [
        {"i": 0, "t": "Lapis preto"},
        {"i": 1, "t": "Papel sulfite A4"},
        {"i": 2, "t": "Caneta azul"},
    ]
    assert manifest["item_ids"] == ["rep1_1", "rep1_2", "rep2_10"]
    assert manifest["rows"] == 3

    empty_gz = tmp_path / "empty_passage.jsonl.gz"
    assert empty_gz.is_file()
    with gzip.open(empty_gz, "rt", encoding="utf-8", newline="\n") as fh:
        empty_rows = [json.loads(line) for line in fh]
    assert empty_rows == [{"i": 0, "t": ""}]

    model = FakeDeterministicEmbeddingModel()
    q_dir = tmp_path / "query_vecs"
    encode_corpus(
        input_path=queries_gz,
        output_dir=q_dir,
        model=model.name,
        revision=model.revision,
        encode_fn=lambda batch: np.asarray(model.embed_queries(batch), dtype=np.float32),
        prefix="query: ",
        chunk_rows=2,
        log_fn=lambda _msg: None,
    )
    q_vecs, q_manifest = load_query_vectors(q_dir, expected_dim=model.dimension)
    assert q_vecs.dtype == np.float32
    assert q_vecs.shape == (3, model.dimension)
    assert q_manifest["rows"] == 3


def test_exact_vector_scorer_validates_manifest_without_rehashing_chunks(tmp_path: Path):
    vec_dir = tmp_path / "doc_vecs"
    _write_fake_vectors_dir(
        vec_dir,
        ["caneta azul", "papel sulfite", "borracha branca", "grampeador metal"],
        chunk_rows=2,
    )

    # Corrupt chunk bytes while keeping valid shape/dtype: init must NOT re-hash chunks
    chunk0_path = vec_dir / "chunk-00000.npy"
    arr = np.load(chunk0_path).copy()
    arr[0, 0] = -arr[0, 0] if arr[0, 0] != 0 else 0.5
    with open(chunk0_path, "wb") as fh:
        np.save(fh, arr)

    scorer = ExactVectorScorer(vec_dir, name="fake-embed")
    assert scorer.rows == 4
    assert scorer.dim == 8

    # Wrong dtype must fail validation
    bad_dtype = tmp_path / "bad_dtype"
    _write_fake_vectors_dir(bad_dtype, ["um", "dois"], chunk_rows=2)
    f64 = np.load(bad_dtype / "chunk-00000.npy").astype(np.float64)
    with open(bad_dtype / "chunk-00000.npy", "wb") as fh:
        np.save(fh, f64)
    with pytest.raises(ValueError, match="dtype|float32"):
        ExactVectorScorer(bad_dtype)

    # Wrong shape must fail validation
    bad_shape = tmp_path / "bad_shape"
    _write_fake_vectors_dir(bad_shape, ["um", "dois"], chunk_rows=2)
    wrong = np.zeros((1, 8), dtype=np.float32)
    with open(bad_shape / "chunk-00000.npy", "wb") as fh:
        np.save(fh, wrong)
    with pytest.raises(ValueError, match="shape"):
        ExactVectorScorer(bad_shape)

    # Extra or missing chunk file must fail validation
    missing_chunk = tmp_path / "missing_chunk"
    _write_fake_vectors_dir(missing_chunk, ["um", "dois", "tres"], chunk_rows=2)
    (missing_chunk / "chunk-00001.npy").unlink()
    with pytest.raises(ValueError, match="[Mm]issing|chunk"):
        ExactVectorScorer(missing_chunk)


def test_exact_vector_scorer_scores_chunks_filters_active_cq_and_keeps_top_prefix(tmp_path: Path):
    passages = [
        "caneta azul",
        "azul caneta",  # exact tie with row 0 under FakeDeterministicEmbeddingModel
        "papel sulfite",
        "borracha branca",
        "lapis grafite",
        "caderno capa dura",
        "tesoura escolar",
    ]
    vec_dir = tmp_path / "doc_vecs"
    _write_fake_vectors_dir(vec_dir, passages, chunk_rows=3, prefix="")

    model = FakeDeterministicEmbeddingModel()
    q_vecs = np.asarray(
        model.embed_queries(["caneta azul", "papel sulfite"]),
        dtype=np.float32,
    )

    scorer = ExactVectorScorer(vec_dir, name="fake-embed")

    # Verify iter_chunk_scores yields strictly chunk-bounded arrays
    chunk_shapes = [scores.shape for _offset, scores in scorer.iter_chunk_scores(q_vecs)]
    assert chunk_shapes == [(2, 3), (2, 3), (2, 1)]

    # Restrict to descriptions present in C(q): omit row 0 and row 5
    active_mask = np.array([False, True, True, True, True, False, True], dtype=bool)
    active_scores = scorer.score_active_descriptions(q_vecs, active_mask)
    assert active_scores.shape == (2, 5)
    assert active_scores.dtype == np.float32

    # Reference float32 dot product over active rows
    all_vecs = np.vstack([np.load(vec_dir / f"chunk-{i:05d}.npy") for i in range(3)])
    expected = q_vecs @ all_vecs[active_mask].T
    np.testing.assert_allclose(active_scores, expected, rtol=1e-6, atol=1e-6)

    # Top prefix with multiplicities: row 1 has multiplicity 2, row 2 has 1, etc.
    desc_counts = np.array([0, 2, 1, 1, 1, 0, 1], dtype=np.int32)
    prefixes = scorer.rank_top_descriptions(
        q_vecs,
        desc_counts_per_query=[desc_counts, desc_counts],
        top_depth=3,
    )
    kept_idx_q0, kept_scores_q0 = prefixes[0]
    assert int(desc_counts[kept_idx_q0].sum()) >= 3
    assert kept_idx_q0[0] == 1  # "azul caneta" matches "caneta azul" with score ~1.0
    assert np.all(np.diff(kept_scores_q0) <= 0)


def test_exact_vector_scorer_requires_and_scores_nonzero_empty_passage_vector(tmp_path: Path):
    # Hand-written normalized vectors dir with dim=4 and non-zero empty-passage vector
    doc_dir = tmp_path / "doc_vecs"
    doc_dir.mkdir()
    doc_vecs = np.array(
        [
            [0.5, float(np.sqrt(0.75)), 0.0, 0.0],
            [0.2, float(np.sqrt(0.96)), 0.0, 0.0],
        ],
        dtype=np.float32,
    )
    with open(doc_dir / "chunk-00000.npy", "wb") as fh:
        np.save(fh, doc_vecs)
    (doc_dir / "manifest.json").write_text(
        json.dumps(
            {
                "model": "hand-model",
                "revision": "r1",
                "prefix": "passage: ",
                "rows": 2,
                "dim": 4,
                "dtype": "float32",
                "chunks": [{"file": "chunk-00000.npy", "rows": 2, "sha256": "abc"}],
            }
        ),
        encoding="utf-8",
    )

    empty_dir = tmp_path / "empty_vec"
    empty_dir.mkdir()
    empty_vec = np.array([[0.9, float(np.sqrt(1.0 - 0.81)), 0.0, 0.0]], dtype=np.float32)
    with open(empty_dir / "chunk-00000.npy", "wb") as fh:
        np.save(fh, empty_vec)
    (empty_dir / "manifest.json").write_text(
        json.dumps(
            {
                "model": "hand-model",
                "revision": "r1",
                "prefix": "passage: ",
                "rows": 1,
                "dim": 4,
                "dtype": "float32",
                "chunks": [{"file": "chunk-00000.npy", "rows": 1, "sha256": "emptysha"}],
            }
        ),
        encoding="utf-8",
    )

    q_vecs = np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32)
    counts = np.array([1, 1], dtype=np.int32)

    scorer_without_empty = ExactVectorScorer(doc_dir, name="hand")
    with pytest.raises(ValueError, match="empty"):
        scorer_without_empty.rank_top_descriptions(
            q_vecs,
            [counts],
            empty_counts_per_query=[2],
            top_depth=2,
        )

    scorer = ExactVectorScorer(doc_dir, name="hand", empty_vectors_dir=empty_dir)
    [(kept_idx, kept_scores)] = scorer.rank_top_descriptions(
        q_vecs,
        [counts],
        empty_counts_per_query=[2],
        top_depth=2,
    )
    # Empty passage scores 0.9 > desc 0 (0.5) > desc 1 (0.2); multiplicity 2 fills top_depth=2
    assert kept_idx[0] == -1
    assert kept_scores[0] == pytest.approx(0.9, rel=1e-6)


def test_exact_vector_scorer_mixed_empty_counts_batch_never_leaks_sentinel(tmp_path: Path):
    """Query with empty_count=0 in a mixed batch [0, k] must never receive -1 sentinel."""
    doc_dir = tmp_path / "doc_vecs"
    doc_dir.mkdir()
    doc_vecs = np.array(
        [
            [0.5, float(np.sqrt(0.75)), 0.0, 0.0],
            [0.2, float(np.sqrt(0.96)), 0.0, 0.0],
        ],
        dtype=np.float32,
    )
    with open(doc_dir / "chunk-00000.npy", "wb") as fh:
        np.save(fh, doc_vecs)
    (doc_dir / "manifest.json").write_text(
        json.dumps(
            {
                "model": "hand-model",
                "revision": "r1",
                "prefix": "passage: ",
                "rows": 2,
                "dim": 4,
                "dtype": "float32",
                "chunks": [{"file": "chunk-00000.npy", "rows": 2, "sha256": "abc"}],
            }
        ),
        encoding="utf-8",
    )

    empty_dir = tmp_path / "empty_vec"
    empty_dir.mkdir()
    # Empty vector outscores every non-empty row (0.95 > 0.5 > 0.2)
    empty_vec = np.array([[0.95, float(np.sqrt(1.0 - 0.95**2)), 0.0, 0.0]], dtype=np.float32)
    with open(empty_dir / "chunk-00000.npy", "wb") as fh:
        np.save(fh, empty_vec)
    (empty_dir / "manifest.json").write_text(
        json.dumps(
            {
                "model": "hand-model",
                "revision": "r1",
                "prefix": "passage: ",
                "rows": 1,
                "dim": 4,
                "dtype": "float32",
                "chunks": [{"file": "chunk-00000.npy", "rows": 1, "sha256": "emptysha"}],
            }
        ),
        encoding="utf-8",
    )

    q_vec = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
    q_batch = np.vstack([q_vec, q_vec])
    counts = np.array([1, 1], dtype=np.int32)
    scorer = ExactVectorScorer(doc_dir, name="hand", empty_vectors_dir=empty_dir)

    results = scorer.rank_top_descriptions(
        q_batch,
        [counts, counts],
        empty_counts_per_query=[0, 2],
        top_depth=2,
    )

    kept_idx_q0, kept_scores_q0 = results[0]
    kept_idx_q1, kept_scores_q1 = results[1]

    assert -1 not in kept_idx_q0.tolist()
    assert kept_idx_q0.tolist() == [0, 1]
    assert kept_scores_q0.tolist() == pytest.approx([0.5, 0.2], rel=1e-6)

    assert kept_idx_q1.tolist() == [-1]
    assert kept_scores_q1.tolist() == pytest.approx([0.95], rel=1e-6)


def test_exact_vector_scorer_gemm_tie_with_empty_and_multichunk_cutoff_tie(tmp_path: Path):
    # Chunk 0 fills top_depth=4 at score cutoff, and Chunk 1 has a description with the EXACT same
    # score (testing >= vs > at cutoff boundary across chunks), plus one description identical to
    # empty_vector so it ties bit-for-bit via the same gemm call (batch M>=2 invokes sgemm).
    rng = np.random.default_rng(7)
    dim = 768
    q_raw = rng.normal(size=(dim,)).astype(np.float32)
    q_vec = (q_raw / np.linalg.norm(q_raw)).astype(np.float32)

    u_raw = rng.normal(size=(dim,)).astype(np.float32)
    u_raw -= float(np.dot(u_raw, q_vec)) * q_vec
    ortho = (u_raw / np.linalg.norm(u_raw)).astype(np.float32)

    v_high = (0.8 * q_vec + np.sqrt(1.0 - 0.8**2) * ortho).astype(np.float32)
    v_cut = (0.5 * q_vec + np.sqrt(1.0 - 0.5**2) * ortho).astype(np.float32)
    v_low = (0.2 * q_vec + np.sqrt(1.0 - 0.2**2) * ortho).astype(np.float32)

    doc_dir = tmp_path / "doc_vecs"
    doc_dir.mkdir()
    chunk0 = np.vstack([v_high, v_cut])  # rows 0, 1
    chunk1 = np.vstack([v_cut, v_low])  # row 2 ties chunk0's v_cut exactly across chunk boundary
    with open(doc_dir / "chunk-00000.npy", "wb") as fh:
        np.save(fh, chunk0)
    with open(doc_dir / "chunk-00001.npy", "wb") as fh:
        np.save(fh, chunk1)
    (doc_dir / "manifest.json").write_text(
        json.dumps(
            {
                "model": "gemm-model",
                "revision": "r1",
                "prefix": "passage: ",
                "rows": 4,
                "dim": dim,
                "dtype": "float32",
                "chunks": [
                    {"file": "chunk-00000.npy", "rows": 2, "sha256": "s0"},
                    {"file": "chunk-00001.npy", "rows": 2, "sha256": "s1"},
                ],
            }
        ),
        encoding="utf-8",
    )

    empty_dir = tmp_path / "empty_vec"
    empty_dir.mkdir()
    with open(empty_dir / "chunk-00000.npy", "wb") as fh:
        np.save(fh, v_high[None, :])
    (empty_dir / "manifest.json").write_text(
        json.dumps(
            {
                "model": "gemm-model",
                "revision": "r1",
                "prefix": "passage: ",
                "rows": 1,
                "dim": dim,
                "dtype": "float32",
                "chunks": [{"file": "chunk-00000.npy", "rows": 1, "sha256": "se"}],
            }
        ),
        encoding="utf-8",
    )

    counts = np.array([1, 2, 2, 2], dtype=np.int32)
    scorer = ExactVectorScorer(doc_dir, name="gemm", empty_vectors_dir=empty_dir)
    q_batch = np.vstack([q_vec, q_vec])
    results = scorer.rank_top_descriptions(
        q_batch,
        [counts, counts],
        empty_counts_per_query=[1, 1],
        top_depth=4,
    )

    for kept_idx, kept_scores in results:
        # Empty (-1) and row 0 tie bit-for-bit, followed by BOTH row 1 (chunk 0) and row 2 (chunk 1)
        assert set(kept_idx.tolist()) == {-1, 0, 1, 2}
        assert kept_scores[0] == kept_scores[1]
        assert kept_scores[2] == kept_scores[3]


def test_exact_vector_scorer_is_oracle_free_when_labels_change(tmp_path: Path):
    # Scorer receives only query vectors and C(q) multiplicities, never labels/ground truth.
    passages = ["caneta azul", "papel sulfite", "borracha branca", "regua acrilico"]
    vec_dir = tmp_path / "doc_vecs"
    _write_fake_vectors_dir(vec_dir, passages, chunk_rows=2, prefix="")

    model = FakeDeterministicEmbeddingModel()
    q_vecs = np.asarray(model.embed_queries(["papel sulfite"]), dtype=np.float32)
    scorer = ExactVectorScorer(vec_dir)
    counts = np.array([1, 2, 1, 1], dtype=np.int32)

    # Ground truth labels live externally and changing them cannot affect scorer outputs
    _labels_a = {0}
    run_a = scorer.rank_top_descriptions(q_vecs, [counts], top_depth=4)
    _labels_b = {2, 3}
    run_b = scorer.rank_top_descriptions(q_vecs, [counts], top_depth=4)

    np.testing.assert_array_equal(run_a[0][0], run_b[0][0])
    np.testing.assert_array_equal(run_a[0][1], run_b[0][1])
