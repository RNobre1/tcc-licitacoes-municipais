"""Exact chunked vector scorer reading vectors.py output directories via memmap."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import numpy as np

_CHUNK_FILE_RE = re.compile(r"^chunk-\d{5}\.npy$")


def validate_vectors_dir_metadata(
    vectors_dir: Path | str,
) -> tuple[Path, dict[str, Any], list[tuple[Path, int]]]:
    """Validate manifest.json and chunk counts/shapes/dtypes without re-hashing chunks."""
    out_dir = Path(vectors_dir)
    manifest_path = out_dir / "manifest.json"
    if not manifest_path.is_file():
        raise ValueError(f"Missing manifest.json in {out_dir}")

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid manifest.json in {out_dir}") from exc

    if not isinstance(manifest, dict):
        raise ValueError(f"Malformed manifest.json in {out_dir}: expected object")

    expected_rows = manifest.get("rows")
    expected_dim = manifest.get("dim")
    expected_dtype = manifest.get("dtype")
    chunks = manifest.get("chunks")

    if isinstance(expected_rows, bool) or not isinstance(expected_rows, int) or expected_rows <= 0:
        raise ValueError(f"Invalid rows in manifest.json ({out_dir}): {expected_rows!r}")
    if isinstance(expected_dim, bool) or not isinstance(expected_dim, int) or expected_dim <= 0:
        raise ValueError(f"Invalid dim in manifest.json ({out_dir}): {expected_dim!r}")
    if expected_dtype != "float32":
        raise ValueError(f"Unsupported dtype in manifest.json ({out_dir}): {expected_dtype!r}")
    if not isinstance(chunks, list) or not chunks:
        raise ValueError(f"Manifest {out_dir} must contain a non-empty chunks list")

    chunk_specs: list[tuple[Path, int]] = []
    manifest_files: list[str] = []
    sum_rows = 0

    for entry in chunks:
        if not isinstance(entry, dict):
            raise ValueError(f"Malformed chunk entry in {out_dir}: {entry!r}")
        name = entry.get("file")
        chunk_rows = entry.get("rows")
        if (
            not isinstance(name, str)
            or not _CHUNK_FILE_RE.match(name)
            or isinstance(chunk_rows, bool)
            or not isinstance(chunk_rows, int)
            or chunk_rows <= 0
        ):
            raise ValueError(f"Malformed chunk metadata in {out_dir}: {entry!r}")

        chunk_path = out_dir / name
        if not chunk_path.is_file():
            raise ValueError(f"Missing chunk file in {out_dir}: {name}")

        arr = np.load(chunk_path, mmap_mode="r")
        try:
            if arr.dtype != np.float32:
                raise ValueError(
                    f"Dtype mismatch for chunk {name} in {out_dir}: "
                    f"expected float32, got {arr.dtype}"
                )
            if arr.ndim != 2 or arr.shape != (chunk_rows, expected_dim):
                raise ValueError(
                    f"Shape mismatch for chunk {name} in {out_dir}: "
                    f"expected {(chunk_rows, expected_dim)}, got {arr.shape}"
                )
        finally:
            del arr

        manifest_files.append(name)
        chunk_specs.append((chunk_path, chunk_rows))
        sum_rows += chunk_rows

    if len(set(manifest_files)) != len(manifest_files):
        raise ValueError(f"Duplicate chunk file entries in manifest.json ({out_dir})")

    disk_chunks = {
        p.name for p in out_dir.iterdir() if p.is_file() and _CHUNK_FILE_RE.match(p.name)
    }
    if disk_chunks != set(manifest_files):
        extra = sorted(disk_chunks - set(manifest_files))
        raise ValueError(
            f"Chunk count/set on disk does not match manifest.json ({out_dir}): extra={extra}"
        )

    if sum_rows != expected_rows:
        raise ValueError(
            f"Total chunk rows ({sum_rows}) != manifest rows ({expected_rows}) in {out_dir}"
        )

    return out_dir, manifest, chunk_specs


def load_query_vectors(
    query_vectors_dir: Path | str,
    *,
    expected_dim: int | None = None,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Load encoded query vectors from a vectors.py directory after metadata validation."""
    _dir, manifest, chunk_specs = validate_vectors_dir_metadata(query_vectors_dir)
    dim = int(manifest["dim"])
    if expected_dim is not None and dim != expected_dim:
        raise ValueError(
            f"Query vector dim ({dim}) does not match corpus vector dim ({expected_dim})"
        )

    rows = int(manifest["rows"])
    out = np.empty((rows, dim), dtype=np.float32)
    offset = 0
    for chunk_path, chunk_rows in chunk_specs:
        arr = np.load(chunk_path, mmap_mode="r")
        out[offset : offset + chunk_rows] = arr
        del arr
        offset += chunk_rows

    return out, manifest


def vectors_provenance_summary(manifest: dict[str, Any]) -> dict[str, Any]:
    """Return compact provenance metadata for a vectors.py directory without hashes over chunks."""
    chunk_shas = [str(entry.get("sha256", "")) for entry in manifest.get("chunks", [])]
    chunks_digest = hashlib.sha256(json.dumps(chunk_shas).encode("utf-8")).hexdigest()
    return {
        "model": manifest.get("model"),
        "revision": manifest.get("revision"),
        "prefix": manifest.get("prefix"),
        "rows": manifest.get("rows"),
        "dim": manifest.get("dim"),
        "dtype": manifest.get("dtype"),
        "chunk_count": len(chunk_shas),
        "chunks_sha256_list_digest": chunks_digest,
    }


class ExactVectorScorer:
    """Chunked exact float32 cosine/dot-product scorer over a vectors.py directory."""

    def __init__(
        self,
        vectors_dir: Path | str,
        *,
        name: str = "semantic",
        empty_vectors_dir: Path | str | None = None,
    ) -> None:
        out_dir, manifest, chunk_specs = validate_vectors_dir_metadata(vectors_dir)
        self.name = name
        self.vectors_dir = out_dir
        self.manifest = manifest
        self.rows = int(manifest["rows"])
        self.dim = int(manifest["dim"])
        self._chunk_specs = chunk_specs

        self.empty_vector: np.ndarray | None = None
        self.empty_manifest: dict[str, Any] | None = None
        if empty_vectors_dir is not None:
            _edir, empty_manifest, empty_chunks = validate_vectors_dir_metadata(empty_vectors_dir)
            if int(empty_manifest["rows"]) != 1:
                raise ValueError(
                    f"Empty passage vector dir must have rows=1, got {empty_manifest['rows']}"
                )
            if int(empty_manifest["dim"]) != self.dim:
                raise ValueError(
                    f"Empty passage vector dim ({empty_manifest['dim']}) != corpus dim ({self.dim})"
                )
            if empty_manifest.get("model") != manifest.get("model") or empty_manifest.get(
                "revision"
            ) != manifest.get("revision"):
                raise ValueError(
                    f"Model/revision mismatch between corpus and empty passage vectors for '{name}'"
                )
            if empty_manifest.get("prefix") != manifest.get("prefix"):
                raise ValueError(
                    f"Empty passage prefix ({empty_manifest.get('prefix')!r}) must match "
                    f"document prefix ({manifest.get('prefix')!r}) for '{name}'"
                )
            arr = np.load(empty_chunks[0][0], mmap_mode="r")
            self.empty_vector = np.array(arr[0], dtype=np.float32, copy=True)
            del arr
            self.empty_manifest = empty_manifest

    def provenance(self) -> dict[str, Any]:
        info = vectors_provenance_summary(self.manifest)
        if self.empty_manifest is not None:
            empty_prov = vectors_provenance_summary(self.empty_manifest)
            empty_prov["vector_file_sha256"] = str(
                self.empty_manifest["chunks"][0].get("sha256", "")
            )
            if "input_sha256" in self.empty_manifest:
                empty_prov["input_sha256"] = self.empty_manifest["input_sha256"]
            info["empty_passage"] = empty_prov
        return info

    def _prepare_queries(self, query_vectors: np.ndarray) -> np.ndarray:
        q = np.asarray(query_vectors, dtype=np.float32)
        if q.ndim != 2 or q.shape[1] != self.dim:
            raise ValueError(
                f"Expected 2-D query_vectors with shape (Q, {self.dim}), got {q.shape}"
            )
        return q

    def iter_chunk_scores(self, query_vectors: np.ndarray) -> Iterator[tuple[int, np.ndarray]]:
        """Yield (row_offset, chunk_scores) with chunk_scores bounded to (Q, chunk_rows)."""
        q_f32 = self._prepare_queries(query_vectors)
        offset = 0
        for chunk_path, chunk_rows in self._chunk_specs:
            chunk_arr = np.load(chunk_path, mmap_mode="r")
            chunk_scores = np.matmul(q_f32, chunk_arr.T)
            del chunk_arr
            yield offset, chunk_scores
            offset += chunk_rows

    def score_active_descriptions(
        self,
        query_vectors: np.ndarray,
        active_desc_mask: np.ndarray,
    ) -> np.ndarray:
        """Compute float32 scores restricted to active descriptions in C(q)."""
        mask = np.asarray(active_desc_mask, dtype=bool)
        if mask.ndim != 1 or mask.shape[0] != self.rows:
            raise ValueError(
                f"active_desc_mask must be 1-D bool of length {self.rows}, got {mask.shape}"
            )

        q_f32 = self._prepare_queries(query_vectors)
        n_active = int(mask.sum())
        out = np.empty((q_f32.shape[0], n_active), dtype=np.float32)
        write_pos = 0
        for offset, chunk_scores in self.iter_chunk_scores(q_f32):
            chunk_rows = chunk_scores.shape[1]
            local_mask = mask[offset : offset + chunk_rows]
            take = int(local_mask.sum())
            if take > 0:
                out[:, write_pos : write_pos + take] = chunk_scores[:, local_mask]
                write_pos += take
        return out

    def rank_top_descriptions(
        self,
        query_vectors: np.ndarray,
        desc_counts_per_query: Sequence[np.ndarray],
        *,
        empty_counts_per_query: Sequence[int] | None = None,
        top_depth: int = 20,
    ) -> list[tuple[np.ndarray, np.ndarray]]:
        """Return descending (desc_indices, float32_scores) prefixes through top_depth items.

        Uses only query vectors and per-description C(q) item counts; never touches labels.
        Sentinel description index -1 represents empty descriptions when empty_counts > 0.
        """
        q_f32 = self._prepare_queries(query_vectors)
        n_queries = q_f32.shape[0]
        if len(desc_counts_per_query) != n_queries:
            raise ValueError(
                f"Expected {n_queries} desc_counts arrays, got {len(desc_counts_per_query)}"
            )
        if top_depth <= 0:
            raise ValueError("top_depth must be positive")

        if empty_counts_per_query is not None:
            if len(empty_counts_per_query) != n_queries:
                raise ValueError(
                    f"Expected {n_queries} empty_counts, got {len(empty_counts_per_query)}"
                )
            empty_counts = [int(c) for c in empty_counts_per_query]
            if any(c < 0 for c in empty_counts):
                raise ValueError("empty_counts cannot contain negative values")
        else:
            empty_counts = [0] * n_queries

        has_empty_items = any(c > 0 for c in empty_counts)
        if has_empty_items and self.empty_vector is None:
            raise ValueError(
                f"ExactVectorScorer '{self.name}' requires empty_vectors_dir because "
                "candidate corpus C(q) contains empty descriptions (description_index == -1)"
            )

        for counts in desc_counts_per_query:
            if counts.ndim != 1 or counts.shape[0] != self.rows:
                raise ValueError(
                    f"desc_counts array must have shape ({self.rows},), got {counts.shape}"
                )

        kept_idx: list[np.ndarray] = [np.empty(0, dtype=np.int32) for _ in range(n_queries)]
        kept_scores: list[np.ndarray] = [np.empty(0, dtype=np.float32) for _ in range(n_queries)]
        kept_counts: list[np.ndarray] = [np.empty(0, dtype=np.int32) for _ in range(n_queries)]
        cutoffs = np.full(n_queries, -np.inf, dtype=np.float32)

        offset = 0
        for chunk_path, chunk_rows in self._chunk_specs:
            chunk_arr = np.load(chunk_path, mmap_mode="r")
            if has_empty_items and offset == 0:
                assert self.empty_vector is not None
                combined = np.vstack([chunk_arr, self.empty_vector[None, :]])
                del chunk_arr
                full_scores = np.matmul(q_f32, combined.T)
                del combined
                chunk_scores = full_scores[:, :chunk_rows]
                empty_scores = full_scores[:, chunk_rows]
                for q_idx, e_count in enumerate(empty_counts):
                    if e_count > 0:
                        e_score = np.float32(empty_scores[q_idx])
                        kept_idx[q_idx] = np.array([-1], dtype=np.int32)
                        kept_scores[q_idx] = np.array([e_score], dtype=np.float32)
                        kept_counts[q_idx] = np.array([e_count], dtype=np.int32)
                        if e_count >= top_depth:
                            cutoffs[q_idx] = e_score
            else:
                chunk_scores = np.matmul(q_f32, chunk_arr.T)
                del chunk_arr
            local_cache: dict[int, tuple[np.ndarray, np.ndarray]] = {}

            for q_idx in range(n_queries):
                counts_arr = desc_counts_per_query[q_idx]
                key = id(counts_arr)
                cached = local_cache.get(key)
                if cached is None:
                    chunk_counts = counts_arr[offset : offset + chunk_rows]
                    local_pos = np.flatnonzero(chunk_counts > 0)
                    local_counts = chunk_counts[local_pos].astype(np.int32, copy=False)
                    cached = (local_pos, local_counts)
                    local_cache[key] = cached

                local_pos, local_counts = cached
                if local_pos.size == 0:
                    continue

                new_scores = chunk_scores[q_idx, local_pos]
                cutoff_q = cutoffs[q_idx]
                if cutoff_q > -np.inf:
                    sel = new_scores >= cutoff_q
                    if not np.any(sel):
                        continue
                    sel_scores = new_scores[sel]
                    sel_idx = (offset + local_pos[sel]).astype(np.int32)
                    sel_counts = local_counts[sel]
                else:
                    sel_scores = new_scores
                    sel_idx = (offset + local_pos).astype(np.int32)
                    sel_counts = local_counts

                if kept_scores[q_idx].size > 0:
                    cand_scores = np.concatenate([kept_scores[q_idx], sel_scores])
                    cand_idx = np.concatenate([kept_idx[q_idx], sel_idx])
                    cand_counts = np.concatenate([kept_counts[q_idx], sel_counts])
                else:
                    cand_scores = sel_scores
                    cand_idx = sel_idx
                    cand_counts = sel_counts

                order = np.argsort(-cand_scores, kind="stable")
                cand_scores = cand_scores[order]
                cand_idx = cand_idx[order]
                cand_counts = cand_counts[order]

                cum = np.cumsum(cand_counts, dtype=np.int64)
                if cum[-1] >= top_depth:
                    pos = int(np.searchsorted(cum, top_depth, side="left"))
                    new_cutoff = np.float32(cand_scores[pos])
                    end = int(np.searchsorted(-cand_scores, -new_cutoff, side="right"))
                    kept_scores[q_idx] = cand_scores[:end]
                    kept_idx[q_idx] = cand_idx[:end]
                    kept_counts[q_idx] = cand_counts[:end]
                    cutoffs[q_idx] = new_cutoff
                else:
                    kept_scores[q_idx] = cand_scores
                    kept_idx[q_idx] = cand_idx
                    kept_counts[q_idx] = cand_counts

            offset += chunk_rows

        return list(zip(kept_idx, kept_scores, strict=True))
