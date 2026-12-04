"""Vectorized scipy.sparse replica of rank_bm25.BM25Okapi (0.2.2)."""

from __future__ import annotations

import gzip
import json
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
from scipy import sparse

from evaluation.benchmark import group_tied_scored_ids


def tokenize_bm25(text: str) -> list[str]:
    """Match BM25SearchMethod tokenization: whitespace split, lowercased, non-empty."""
    return [token.lower() for token in text.split() if token.strip()]


class SparseBM25Corpus:
    """Term-frequency CSR matrix built once over distinct descriptions."""

    def __init__(
        self,
        *,
        tf_csr: sparse.csr_matrix,
        doc_len: np.ndarray,
        term_to_col: dict[str, int],
    ) -> None:
        self.tf_csr = tf_csr
        self.doc_len = doc_len
        self.term_to_col = term_to_col
        self.num_descriptions = tf_csr.shape[0]
        self.vocab_size = tf_csr.shape[1]

    @classmethod
    def from_descriptions(cls, descriptions: Iterable[str]) -> SparseBM25Corpus:
        from array import array

        indices = array("i")
        data = array("i")
        indptr = array("q", [0])
        doc_lens = array("i")
        term_to_col: dict[str, int] = {}

        for text in descriptions:
            tokens = tokenize_bm25(text)
            doc_lens.append(len(tokens))
            freqs: dict[int, int] = {}
            for tok in tokens:
                col = term_to_col.get(tok)
                if col is None:
                    col = len(term_to_col)
                    term_to_col[tok] = col
                freqs[col] = freqs.get(col, 0) + 1
            for col in sorted(freqs):
                indices.append(col)
                data.append(freqs[col])
            indptr.append(len(indices))

        num_rows = len(doc_lens)
        vocab_size = len(term_to_col)
        indptr_arr = np.frombuffer(indptr, dtype=np.int64).copy()
        del indptr
        indices_arr = np.frombuffer(indices, dtype=np.int32).copy()
        del indices
        data_arr = np.frombuffer(data, dtype=np.int32).copy()
        del data
        doc_len_arr = np.frombuffer(doc_lens, dtype=np.int32).copy()
        del doc_lens

        tf_csr = sparse.csr_matrix(
            (data_arr, indices_arr, indptr_arr),
            shape=(num_rows, vocab_size),
        )
        tf_csr.has_canonical_format = True
        return cls(tf_csr=tf_csr, doc_len=doc_len_arr, term_to_col=term_to_col)

    @classmethod
    def from_jsonl_gz(cls, path: Path | str) -> SparseBM25Corpus:
        def _iter_texts() -> Iterable[str]:
            with gzip.open(Path(path), "rt", encoding="utf-8", newline="\n") as fh:
                for expected_i, line in enumerate(fh):
                    obj = json.loads(line)
                    if obj.get("i") != expected_i:
                        raise ValueError(
                            f"Descriptions index mismatch at row {expected_i}: got {obj.get('i')!r}"
                        )
                    yield str(obj["t"])

        return cls.from_descriptions(_iter_texts())

    def _document_frequencies(
        self,
        desc_counts: np.ndarray,
        *,
        block_rows: int = 500_000,
    ) -> np.ndarray:
        """Compute per-term item document frequency nd weighted by desc_counts."""
        nd = np.zeros(self.vocab_size, dtype=np.int64)
        if self.num_descriptions == 0 or self.vocab_size == 0:
            return nd

        counts_i64 = np.asarray(desc_counts, dtype=np.int64)
        indptr = self.tf_csr.indptr
        indices = self.tf_csr.indices

        for start in range(0, self.num_descriptions, block_rows):
            end = min(start + block_rows, self.num_descriptions)
            nnz_start = int(indptr[start])
            nnz_end = int(indptr[end])
            if nnz_end == nnz_start:
                continue
            block_indptr = indptr[start : end + 1] - nnz_start
            block_indices = indices[nnz_start:nnz_end]
            block_ones = np.ones(nnz_end - nnz_start, dtype=np.int64)
            block_bin = sparse.csr_matrix(
                (block_ones, block_indices, block_indptr),
                shape=(end - start, self.vocab_size),
            )
            nd += np.asarray(block_bin.T @ counts_i64[start:end], dtype=np.int64)

        return nd

    def _extract_active_query_csc(
        self,
        active_mask: np.ndarray,
        selected_cols: Sequence[int],
        *,
        block_rows: int = 1_000_000,
    ) -> sparse.csc_matrix:
        """Extract CSC matrix of shape (num_descriptions, len(selected_cols)) over active rows."""
        n_sel = len(selected_cols)
        if n_sel == 0 or self.num_descriptions == 0:
            return sparse.csc_matrix((self.num_descriptions, n_sel), dtype=np.int32)

        from array import array

        col_remap = np.full(self.vocab_size, -1, dtype=np.int32)
        col_remap[np.asarray(selected_cols, dtype=np.int32)] = np.arange(n_sel, dtype=np.int32)

        indptr = self.tf_csr.indptr
        indices = self.tf_csr.indices
        data = self.tf_csr.data

        out_rows = array("i")
        out_cols = array("i")
        out_data = array("i")

        for start in range(0, self.num_descriptions, block_rows):
            end = min(start + block_rows, self.num_descriptions)
            local_indptr = indptr[start : end + 1]
            nnz_start = int(local_indptr[0])
            nnz_end = int(local_indptr[-1])
            if nnz_end == nnz_start:
                continue

            local_counts = np.diff(local_indptr)
            local_active = active_mask[start:end]
            # Broadcast row active flag to each nonzero entry in block
            nz_active = np.repeat(local_active, local_counts)
            local_indices = indices[nnz_start:nnz_end]
            mapped_cols = col_remap[local_indices]
            keep = nz_active & (mapped_cols >= 0)
            if not np.any(keep):
                continue

            local_row_ids = np.repeat(np.arange(start, end, dtype=np.int32), local_counts)
            out_rows.extend(local_row_ids[keep].tolist())
            out_cols.extend(mapped_cols[keep].tolist())
            out_data.extend(data[nnz_start:nnz_end][keep].tolist())

        if not out_data:
            return sparse.csc_matrix((self.num_descriptions, n_sel), dtype=np.int32)

        rows_arr = np.frombuffer(out_rows, dtype=np.int32)
        cols_arr = np.frombuffer(out_cols, dtype=np.int32)
        vals_arr = np.frombuffer(out_data, dtype=np.int32)
        return sparse.csc_matrix(
            (vals_arr, (rows_arr, cols_arr)),
            shape=(self.num_descriptions, n_sel),
        )

    def build_date_model(
        self,
        desc_counts: np.ndarray,
        *,
        empty_count: int = 0,
        k1: float = 1.5,
        b: float = 0.75,
        epsilon: float = 0.25,
        query_terms: set[str] | None = None,
    ) -> BM25DateModel:
        """Build a per-survey-date BM25Okapi model matching rank_bm25==0.2.2 exactly."""
        counts = np.asarray(desc_counts, dtype=np.int32)
        if counts.ndim != 1 or counts.shape[0] != self.num_descriptions:
            raise ValueError(
                f"desc_counts must have shape ({self.num_descriptions},), got {counts.shape}"
            )
        if empty_count < 0:
            raise ValueError(f"empty_count cannot be negative: {empty_count}")

        corpus_size = int(np.sum(counts, dtype=np.int64)) + int(empty_count)
        if corpus_size <= 0:
            raise ValueError("Candidate corpus C(q) for BM25 cannot be empty")

        num_doc = int(np.dot(self.doc_len.astype(np.int64), counts.astype(np.int64)))
        avgdl = num_doc / corpus_size

        nd = self._document_frequencies(counts)
        nz_mask = nd > 0
        active_nd = nd[nz_mask].astype(np.float64)

        idf_full = np.zeros(self.vocab_size, dtype=np.float64)
        if active_nd.size > 0:
            raw_idfs = np.log(corpus_size - active_nd + 0.5) - np.log(active_nd + 0.5)
            average_idf = float(raw_idfs.sum() / raw_idfs.size)
            eps_floor = float(epsilon) * average_idf
            adjusted_idfs = np.where(raw_idfs < 0.0, eps_floor, raw_idfs)
            idf_full[nz_mask] = adjusted_idfs

        if query_terms is None:
            selected_cols = np.flatnonzero(nz_mask).tolist()
            col_to_sub = {col: idx for idx, col in enumerate(selected_cols)}
            selected_term_to_col = {
                term: col_to_sub[col] for term, col in self.term_to_col.items() if col in col_to_sub
            }
        else:
            selected_pairs = sorted(
                (self.term_to_col[t], t)
                for t in query_terms
                if t in self.term_to_col and nd[self.term_to_col[t]] > 0
            )
            selected_cols = [col for col, _t in selected_pairs]
            selected_term_to_col = {t: idx for idx, (_col, t) in enumerate(selected_pairs)}

        active_mask = counts > 0
        sub_csc = self._extract_active_query_csc(active_mask, selected_cols)
        sub_idf = (
            idf_full[np.asarray(selected_cols, dtype=np.int32)]
            if selected_cols
            else np.empty(0, dtype=np.float64)
        )

        return BM25DateModel(
            sub_csc=sub_csc,
            doc_len=self.doc_len,
            desc_counts=counts,
            term_to_subcol=selected_term_to_col,
            sub_idf=sub_idf,
            corpus_size=corpus_size,
            avgdl=avgdl,
            k1=k1,
            b=b,
            epsilon=epsilon,
        )


class BM25DateModel:
    """Exact per-survey-date BM25Okapi scorer restricted to active C(q) rows."""

    def __init__(
        self,
        *,
        sub_csc: sparse.csc_matrix,
        doc_len: np.ndarray,
        desc_counts: np.ndarray,
        term_to_subcol: dict[str, int],
        sub_idf: np.ndarray,
        corpus_size: int,
        avgdl: float,
        k1: float,
        b: float,
        epsilon: float,
    ) -> None:
        self.sub_csc = sub_csc
        self.doc_len = doc_len
        self.desc_counts = desc_counts
        self.term_to_subcol = term_to_subcol
        self.sub_idf = sub_idf
        self.corpus_size = corpus_size
        self.avgdl = avgdl
        self.k1 = float(k1)
        self.b = float(b)
        self.epsilon = float(epsilon)
        self.num_descriptions = len(doc_len)

    def score_nonzero_descriptions(self, query_text: str) -> tuple[np.ndarray, np.ndarray]:
        """Return (desc_indices, scores) for active descriptions with non-zero score, descending."""
        q_tokens = tokenize_bm25(query_text)
        if not q_tokens or self.sub_csc.shape[1] == 0:
            return np.empty(0, dtype=np.int32), np.empty(0, dtype=np.float64)

        rows_parts: list[np.ndarray] = []
        contrib_parts: list[np.ndarray] = []

        indptr = self.sub_csc.indptr
        indices = self.sub_csc.indices
        data = self.sub_csc.data
        k1 = self.k1
        b = self.b
        avgdl = self.avgdl

        for q in q_tokens:
            col = self.term_to_subcol.get(q)
            if col is None:
                continue
            idf_q = float(self.sub_idf[col])
            if idf_q == 0.0:
                continue
            start = int(indptr[col])
            end = int(indptr[col + 1])
            if end == start:
                continue

            col_rows = indices[start:end]
            col_tfs = data[start:end].astype(np.float64)
            col_dl = self.doc_len[col_rows].astype(np.float64)
            denom = col_tfs + k1 * (1.0 - b + b * col_dl / avgdl)
            contribs = idf_q * (col_tfs * (k1 + 1.0) / denom)
            rows_parts.append(col_rows)
            contrib_parts.append(contribs)

        if not rows_parts:
            return np.empty(0, dtype=np.int32), np.empty(0, dtype=np.float64)

        if len(rows_parts) == 1:
            unique_rows = rows_parts[0].astype(np.int32, copy=False)
            scores = contrib_parts[0]
        else:
            all_rows = np.concatenate(rows_parts)
            all_contribs = np.concatenate(contrib_parts)
            unique_rows, inverse = np.unique(all_rows, return_inverse=True)
            scores = np.zeros(unique_rows.size, dtype=np.float64)
            np.add.at(scores, inverse, all_contribs)

        nz_mask = scores != 0.0
        if not np.all(nz_mask):
            unique_rows = unique_rows[nz_mask]
            scores = scores[nz_mask]

        if unique_rows.size == 0:
            return np.empty(0, dtype=np.int32), np.empty(0, dtype=np.float64)

        order = np.argsort(-scores, kind="stable")
        return unique_rows[order].astype(np.int32, copy=False), scores[order]

    def score_descriptions(self, query_text: str) -> np.ndarray:
        """Return dense float64 scores across all descriptions (inactive descriptions get 0.0)."""
        out = np.zeros(self.num_descriptions, dtype=np.float64)
        desc_idx, scores = self.score_nonzero_descriptions(query_text)
        if desc_idx.size > 0:
            out[desc_idx] = scores
        return out


def compare_bm25_against_reference(
    item_ids: Sequence[int],
    item_descriptions: Sequence[str],
    queries: Sequence[str],
    *,
    k1: float = 1.5,
    b: float = 0.75,
    epsilon: float = 0.25,
    top_n: int = 20,
) -> dict[str, Any]:
    """Compare SparseBM25Corpus replica against rank_bm25.BM25Okapi on aggregate metrics only."""
    from rank_bm25 import BM25Okapi

    if len(item_ids) != len(item_descriptions):
        raise ValueError("item_ids and item_descriptions must have equal length")
    if not item_ids:
        raise ValueError("Cannot compare BM25 on empty corpus")
    if not queries:
        raise ValueError("Cannot compare BM25 on zero queries")

    distinct_descriptions = sorted(d for d in set(item_descriptions) if d != "")
    desc_to_idx = {desc: idx for idx, desc in enumerate(distinct_descriptions)}
    empty_count = sum(1 for d in item_descriptions if d == "")
    item_desc_idx = np.array(
        [-1 if d == "" else desc_to_idx[d] for d in item_descriptions], dtype=np.int32
    )
    non_empty_idx = item_desc_idx[item_desc_idx >= 0]
    desc_counts = np.bincount(non_empty_idx, minlength=len(distinct_descriptions)).astype(np.int32)

    corpus = SparseBM25Corpus.from_descriptions(distinct_descriptions)
    query_terms = {tok for q in queries for tok in tokenize_bm25(q)}
    date_model = corpus.build_date_model(
        desc_counts,
        empty_count=empty_count,
        k1=k1,
        b=b,
        epsilon=epsilon,
        query_terms=query_terms,
    )

    nd = corpus._document_frequencies(desc_counts)
    half_corpus = len(item_ids) / 2.0
    neg_idf_cols = set(np.flatnonzero((nd > 0) & (nd > half_corpus)).tolist())

    ref_corpus_tokens = [tokenize_bm25(d) for d in item_descriptions]
    ref_bm25 = BM25Okapi(ref_corpus_tokens, k1=k1, b=b, epsilon=epsilon)

    max_abs_diff = 0.0
    max_rel_diff = 0.0
    identical_top20 = 0
    queries_with_negative_idf_terms = 0

    for query in queries:
        q_tokens = tokenize_bm25(query)
        if any(corpus.term_to_col.get(tok) in neg_idf_cols for tok in q_tokens):
            queries_with_negative_idf_terms += 1
        ref_scores = np.asarray(ref_bm25.get_scores(q_tokens), dtype=np.float64)
        rep_desc_scores = date_model.score_descriptions(query)
        rep_scores = np.where(
            item_desc_idx >= 0, rep_desc_scores[np.maximum(item_desc_idx, 0)], 0.0
        )

        abs_diffs = np.abs(rep_scores - ref_scores)
        q_abs = float(np.max(abs_diffs))
        if q_abs > max_abs_diff:
            max_abs_diff = q_abs

        nz = ref_scores != 0.0
        if np.any(nz):
            q_rel = float(np.max(abs_diffs[nz] / np.abs(ref_scores[nz])))
            if q_rel > max_rel_diff:
                max_rel_diff = q_rel

        ref_groups = group_tied_scored_ids(list(zip(item_ids, ref_scores.tolist(), strict=True)))
        rep_groups = group_tied_scored_ids(list(zip(item_ids, rep_scores.tolist(), strict=True)))

        def _prefix_sets(groups: list[tuple[float, list[Any]]]) -> list[frozenset[Any]]:
            res: list[frozenset[Any]] = []
            offset = 0
            for _score, ids in groups:
                if offset >= top_n:
                    break
                res.append(frozenset(ids))
                offset += len(ids)
            return res

        if _prefix_sets(ref_groups) == _prefix_sets(rep_groups):
            identical_top20 += 1

    return {
        "sample_items": len(item_ids),
        "empty_items": empty_count,
        "distinct_descriptions": len(distinct_descriptions),
        "queries_count": len(queries),
        "queries_with_negative_idf_terms": queries_with_negative_idf_terms,
        "max_abs_diff": max_abs_diff,
        "max_rel_diff": max_rel_diff,
        "identical_top20_tie_group_count": identical_top20,
        "identical_top20_tie_group_share": identical_top20 / len(queries),
        "parameters": {"k1": k1, "b": b, "epsilon": epsilon},
    }
