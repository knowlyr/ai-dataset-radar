"""Tests for event-by-event Kaplan-Meier `steps` and right-censoring `censored_points` export (#5D-1).

Verifies:
  1. `compute_kaplan_meier()` exports exact event-by-event step coordinates `steps` and
     per-event right-censoring marks `censored_points` matching textbook KM math
     (including empty cohorts, all-events, all-censored, tied event+censor times,
     0-day breakthroughs, and right-censored follow-up extending past the last event).
  2. Both `benchmark_saturation.cohorts[*].km_rel_to_70` (Epoch Full) and
     `multi_source_km.cohorts[*].km_rel_to_70` propagate `steps` & `censored_points`
     through `parse_epoch_benchmark_zip()` and `build_halflife_snapshot()` while staying
     100% clean of benchmark/vendor names and passing Gate 1.
  3. Gate 1 stays strictly backward-compatible with legacy snapshots lacking `steps` /
     `censored_points`, while hard-blocking malformed or inconsistent step arrays.
"""

from __future__ import annotations

import copy
from pathlib import Path
import sys

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from halflife_sanitizer import assert_payload_external_clean
from halflife_snapshot import build_halflife_snapshot
from refresh_observatory import validate_gate1_schema_and_sanitization
from scrapers.epoch_benchmarks import compute_kaplan_meier, parse_epoch_benchmark_zip
from test_observatory_p0p1_coverage import _build_p0p1_epoch_zip


def test_compute_kaplan_meier_exports_exact_steps_and_right_censored_points() -> None:
    # Mixed events + right censoring (including a tie at t=6.0 and tail censoring at t=14.0)
    # n=6:
    #   t=2.0: d=1, c=0 -> S = 5/6 = 0.8333, at_risk -> 5
    #   t=4.0: d=0, c=1 -> S = 5/6 (censored at 0.8333), at_risk -> 4
    #   t=6.0: d=1, c=1 -> event first: S = (5/6)*(3/4) = 0.625; censored at 0.625, at_risk -> 2
    #   t=10.0: d=1, c=0 -> S = 0.625*(1/2) = 0.3125, at_risk -> 1
    #   t=14.0: d=0, c=1 -> S = 0.3125 (tail plateau extends to 14.0), at_risk -> 0
    km = compute_kaplan_meier(
        [
            (2.0, True),
            (4.0, False),
            (6.0, True),
            (6.0, False),
            (10.0, True),
            (14.0, False),
        ]
    )
    assert km["n"] == 6
    assert km["events"] == 3
    assert km["censored"] == 3
    assert km["median_months"] == 10.0
    assert km["tail_survival"] == 0.312
    assert km["steps"] == [
        [0.0, 1.0],
        [2.0, 0.8333],
        [6.0, 0.625],
        [10.0, 0.3125],
        [14.0, 0.3125],
    ]
    assert km["censored_points"] == [
        [4.0, 0.8333, 1],
        [6.0, 0.625, 1],
        [14.0, 0.3125, 1],
    ]
    assert sum(pt[2] for pt in km["censored_points"]) == km["censored"]


def test_compute_kaplan_meier_edge_cases_empty_all_censored_all_events_and_zero_day() -> None:
    empty = compute_kaplan_meier([])
    assert empty["steps"] == []
    assert empty["censored_points"] == []

    all_cens = compute_kaplan_meier([(3.5, False), (3.5, False), (9.2, False)])
    assert all_cens["events"] == 0
    assert all_cens["censored"] == 3
    assert all_cens["tail_survival"] == 1.0
    assert all_cens["steps"] == [[0.0, 1.0], [9.2, 1.0]]
    assert all_cens["censored_points"] == [[3.5, 1.0, 2], [9.2, 1.0, 1]]

    all_ev = compute_kaplan_meier([(0.0, True), (5.0, True)])
    assert all_ev["events"] == 2
    assert all_ev["censored"] == 0
    assert all_ev["steps"] == [[0.0, 1.0], [0.0, 0.5], [5.0, 0.0]]
    assert all_ev["censored_points"] == []


def test_epoch_and_multi_source_snapshots_export_valid_km_steps_and_pass_gate1() -> None:
    epoch = parse_epoch_benchmark_zip(_build_p0p1_epoch_zip(), snapshot_date="2026-12-26")
    snap = build_halflife_snapshot(
        epoch_data=epoch,
        snapshot_date="2026-12-26",
    )
    assert_payload_external_clean(snap, context="km_steps_snapshot")
    assert validate_gate1_schema_and_sanitization(snap) == []

    # Both Epoch Full cohorts and Multi-Source KM cohorts carry exact steps & censored_points
    for pool_label, cohorts in (
        ("epoch", snap["benchmark_saturation"]["cohorts"]),
        ("multi_source", snap["multi_source_km"]["cohorts"]),
    ):
        assert cohorts, pool_label
        for c in cohorts:
            km = c["km_rel_to_70"]
            assert isinstance(km["steps"], list) and len(km["steps"]) >= 2, (pool_label, c["era"])
            assert km["steps"][0] == [0.0, 1.0]
            assert isinstance(km["censored_points"], list)
            assert sum(pt[2] for pt in km["censored_points"]) == km["censored"]
            assert abs(round(km["steps"][-1][1], 3) - km["tail_survival"]) <= 0.001

    # Legacy snapshot without `steps` / `censored_points` still passes Gate 1 cleanly
    legacy = copy.deepcopy(snap)
    for c in legacy["benchmark_saturation"]["cohorts"]:
        c["km_rel_to_70"].pop("steps", None)
        c["km_rel_to_70"].pop("censored_points", None)
        c["km_50_to_70"].pop("steps", None)
        c["km_50_to_70"].pop("censored_points", None)
    for c in legacy["multi_source_km"]["cohorts"]:
        c["km_rel_to_70"].pop("steps", None)
        c["km_rel_to_70"].pop("censored_points", None)
    assert validate_gate1_schema_and_sanitization(legacy) == []

    # Corrupted censored_points count or non-monotonic steps fail Gate 1
    bad_count = copy.deepcopy(snap)
    bad_count["benchmark_saturation"]["cohorts"][-1]["km_rel_to_70"]["censored_points"] = []
    if bad_count["benchmark_saturation"]["cohorts"][-1]["km_rel_to_70"]["censored"] > 0:
        errs = validate_gate1_schema_and_sanitization(bad_count)
        assert any("km_censored_points_count_mismatch" in e for e in errs), errs

    bad_mono = copy.deepcopy(snap)
    bad_mono["benchmark_saturation"]["cohorts"][0]["km_rel_to_70"]["steps"] = [[0.0, 1.0], [5.0, 0.5], [10.0, 0.8]]
    errs_mono = validate_gate1_schema_and_sanitization(bad_mono)
    assert any("non_monotonic_km_steps" in e for e in errs_mono), errs_mono
