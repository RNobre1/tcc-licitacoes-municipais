"""Tests for tie-group metric cores (Deliverable 3) and candidate corpus masks (Deliverable 2)."""

from datetime import date

import numpy as np
import pytest

from evaluation.benchmark import (
    ALLOWED_MODALITIES,
    PublicItemSim,
    candidate_corpus_mask,
    compute_expected_mrr_at_k,
    compute_expected_mrr_at_k_from_groups,
    compute_expected_recall_at_k,
    compute_expected_recall_at_k_from_groups,
    compute_expected_success_at_k,
    compute_expected_success_at_k_from_groups,
    compute_tie_sensitivity,
    compute_tie_sensitivity_from_groups,
    filter_candidate_corpus,
    survey_date_window,
)

_EPOCH = date(1970, 1, 1)


def test_tie_group_metric_cores_match_literal_expectations_and_wrappers():
    # Groups: (4, 0), (8, 2), (6, 1), (10, 1), tail (50, 2); total_rel = 6
    ranked_scored = (
        [(i, 0.9) for i in range(1, 5)]
        + [(i, 0.7) for i in range(5, 13)]
        + [(i, 0.5) for i in range(13, 19)]
        + [(i, 0.3) for i in range(19, 29)]
        + [(i, 0.0) for i in range(29, 79)]
    )
    gt_ids = {6, 10, 15, 25, 40, 60}
    full_groups = [(4, 0), (8, 2), (6, 1), (10, 1), (50, 2)]
    # Prefix stops at first boundary >= max(20, top_n=20): 4 + 8 + 6 + 10 = 28 >= 20
    prefix_groups = [(4, 0), (8, 2), (6, 1), (10, 1)]
    total_rel = 6

    expected_recalls = {
        1: 0.0,
        5: (2.0 * (1.0 / 8.0)) / 6.0,
        10: (2.0 * (6.0 / 8.0)) / 6.0,
        20: (2.0 + 1.0 + 1.0 * (2.0 / 10.0)) / 6.0,
    }
    expected_successes = {
        1: 0.0,
        5: 1.0 - (6.0 / 8.0),
        10: 1.0 - (2.0 * 1.0) / (8.0 * 7.0),
        20: 1.0,
    }
    # First relevant group is (8, 2) at offset=4 -> ranks 5..11
    expected_mrr_20 = ((7 / 5) + (6 / 6) + (5 / 7) + (4 / 8) + (3 / 9) + (2 / 10) + (1 / 11)) / 28.0
    expected_sens_20 = {
        "recall_at_10": True,  # group (8, 2) spans 4..12 crossing 10 with 0 < 2 < 8
        "mrr_at_20": True,  # first rel group (8, 2) has m=8 > 1 and r=2 < 8
        "r2_pool": True,  # group (10, 1) spans 18..28 crossing top_n=20
    }

    for k in (1, 5, 10, 20):
        lit_recall = expected_recalls[k]
        assert compute_expected_recall_at_k_from_groups(full_groups, total_rel, k=k) == (
            pytest.approx(lit_recall, abs=1e-12)
        )
        assert compute_expected_recall_at_k_from_groups(prefix_groups, total_rel, k=k) == (
            pytest.approx(lit_recall, abs=1e-12)
        )
        assert compute_expected_recall_at_k(ranked_scored, gt_ids, k=k) == pytest.approx(
            lit_recall, abs=1e-12
        )

        lit_success = expected_successes[k]
        assert compute_expected_success_at_k_from_groups(full_groups, total_rel, k=k) == (
            pytest.approx(lit_success, abs=1e-12)
        )
        assert compute_expected_success_at_k_from_groups(prefix_groups, total_rel, k=k) == (
            pytest.approx(lit_success, abs=1e-12)
        )
        assert compute_expected_success_at_k(ranked_scored, gt_ids, k=k) == pytest.approx(
            lit_success, abs=1e-12
        )

    assert compute_expected_mrr_at_k_from_groups(full_groups, total_rel, k=20) == pytest.approx(
        expected_mrr_20, abs=1e-12
    )
    assert compute_expected_mrr_at_k_from_groups(prefix_groups, total_rel, k=20) == pytest.approx(
        expected_mrr_20, abs=1e-12
    )
    assert compute_expected_mrr_at_k(ranked_scored, gt_ids, k=20) == pytest.approx(
        expected_mrr_20, abs=1e-12
    )

    assert compute_tie_sensitivity_from_groups(full_groups, total_rel, top_n=20) == expected_sens_20
    assert (
        compute_tie_sensitivity_from_groups(prefix_groups, total_rel, top_n=20) == expected_sens_20
    )
    assert compute_tie_sensitivity(ranked_scored, gt_ids, top_n=20) == expected_sens_20

    # Group crossing positions 16..22 only (catches mutant cutting tie-sensitivity prefix at 15)
    late_ranked = (
        [(i, 0.9) for i in range(1, 17)]
        + [(i, 0.5) for i in range(17, 23)]
        + [(i, 0.1) for i in range(23, 33)]
    )
    late_groups = [(16, 0), (6, 2), (10, 1)]
    late_gt = {18, 20, 25}
    expected_late_sens = {
        "recall_at_10": False,
        "mrr_at_20": True,
        "r2_pool": True,
    }
    assert compute_tie_sensitivity_from_groups(late_groups, 3, top_n=20) == expected_late_sens
    assert compute_tie_sensitivity(late_ranked, late_gt, top_n=20) == expected_late_sens


def test_tie_group_metric_cores_handle_huge_last_group_without_materializing_ids():
    # Simulates a BM25 query with 5 matching items and a 14,500,000-item zero-score group
    groups = [(5, 1), (14_500_000, 1)]
    total_rel = 2

    # Recall@10: all 1 from first group + 5/14_500_000 from second group, divided by 2
    recall_10 = compute_expected_recall_at_k_from_groups(groups, total_rel, k=10)
    assert recall_10 == pytest.approx((1.0 + 5.0 / 14_500_000) / 2.0, abs=1e-12)

    # Success@10: first group completely inside top 10 and has r=1 -> 1.0
    assert compute_expected_success_at_k_from_groups(groups, total_rel, k=10) == 1.0

    # MRR@20: first group has r=1, m=5, offset=0 -> (1/5) * (1/1 + 1/2 + 1/3 + 1/4 + 1/5)
    expected_mrr = (1.0 / 5.0) * sum(1.0 / j for j in range(1, 6))
    assert compute_expected_mrr_at_k_from_groups(groups, total_rel, k=20) == pytest.approx(
        expected_mrr, abs=1e-12
    )

    # Tie sensitivity: group 2 crosses 10 with 0 < r=1 < m, group 1 has m=5, r=1 < 5
    assert compute_tie_sensitivity_from_groups(groups, total_rel, top_n=20) == {
        "recall_at_10": True,
        "mrr_at_20": True,
        "r2_pool": True,
    }


def test_tie_group_metric_cores_edge_cases():
    assert compute_expected_recall_at_k_from_groups([], 2, k=10) == 0.0
    assert compute_expected_recall_at_k_from_groups([(5, 1)], 0, k=10) == 0.0
    assert compute_expected_recall_at_k_from_groups([(5, 1)], 1, k=0) == 0.0
    assert compute_expected_success_at_k_from_groups([(5, 0)], 1, k=10) == 0.0
    assert compute_expected_mrr_at_k_from_groups([(5, 0)], 1, k=20) == 0.0
    assert compute_tie_sensitivity_from_groups([], 0, top_n=20) == {
        "recall_at_10": False,
        "mrr_at_20": False,
        "r2_pool": False,
    }


def test_survey_date_window_and_candidate_corpus_mask_leap_day_and_boundaries():
    # Leap day: 2024-02-29 -> start is 2023-02-28 (day=28 fallback), both ends inclusive
    assert survey_date_window(date(2024, 2, 29)) == (date(2023, 2, 28), date(2024, 2, 29))

    candidate_dates = [
        date(2023, 2, 27),  # 1 day before start -> False
        date(2023, 2, 28),  # exact start -> True
        date(2023, 3, 1),  # inside -> True
        date(2024, 2, 29),  # exact end (leap day) -> True
        date(2024, 3, 1),  # 1 day after end -> False
        date(2023, 2, 28),  # modality 5 -> False
        date(2024, 2, 29),  # modality 9 -> False
        date(2023, 10, 15),  # modality 7 -> True
        date(2023, 10, 15),  # modality 8 -> True
    ]
    modalities = [6, 6, 6, 6, 6, 5, 9, 7, 8]

    pub_days = np.array([(d - _EPOCH).days for d in candidate_dates], dtype=np.int32)
    mod_arr = np.array(modalities, dtype=np.int8)

    mask = candidate_corpus_mask(pub_days, mod_arr, survey_date=date(2024, 2, 29))
    assert mask.dtype == bool
    assert mask.tolist() == [False, True, True, True, False, False, False, True, True]

    # Must match filter_candidate_corpus identically
    sim_items = [
        PublicItemSim(id=idx, published_on=d, modality=m)
        for idx, (d, m) in enumerate(zip(candidate_dates, modalities, strict=True))
    ]
    filtered = filter_candidate_corpus(
        sim_items, survey_date=date(2024, 2, 29), allowed_modalities=ALLOWED_MODALITIES
    )
    assert [it.id for it in filtered] == np.flatnonzero(mask).tolist()


def test_candidate_corpus_mask_standard_date_boundaries():
    survey = date(2026, 6, 27)
    assert survey_date_window(survey) == (date(2025, 6, 27), date(2026, 6, 27))

    dates = [date(2025, 6, 26), date(2025, 6, 27), date(2026, 6, 27), date(2026, 6, 28)]
    pub_days = np.array([(d - _EPOCH).days for d in dates], dtype=np.int32)
    mod_arr = np.array([6, 7, 8, 6], dtype=np.int8)

    mask = candidate_corpus_mask(pub_days, mod_arr, survey_date=survey)
    assert mask.tolist() == [False, True, True, False]

    # Empty arrays
    empty_mask = candidate_corpus_mask(
        np.array([], dtype=np.int32), np.array([], dtype=np.int8), survey_date=survey
    )
    assert empty_mask.shape == (0,)
    assert empty_mask.dtype == bool
