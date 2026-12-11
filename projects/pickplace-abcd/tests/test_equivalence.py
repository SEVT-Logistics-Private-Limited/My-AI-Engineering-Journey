"""Smoke versions of the Phase 2 gates (the full gates: scripts/equivalence.py, results in docs/data/)."""

import math

import numpy as np
import pytest

from pickplace_abcd import equivalence as E


@pytest.fixture(scope="module")
def e1_runs():
    """E1 smoke: 20 tuning seeds, release controller (camera), live env vs the station env at 0 deg."""
    live = E.run_condition(E.Condition("e1-live", "live", "FRONT", "perception"), 20, 10000)
    station = E.run_condition(E.Condition("e1-front", "station", "FRONT", "perception"), 20, 10000)
    return live, station


def test_e1_smoke_20_seeds_bit_identical(e1_runs):
    live, station = e1_runs
    result = E.compare_identical(live, station)
    assert result["identical"] == 20, result["mismatches"]
    assert all(len(p) > 0 for p in live["paths"])


def test_e1_comparison_catches_a_difference(e1_runs):
    live, station = e1_runs
    tampered = dict(station, paths=[p.copy() for p in station["paths"]], digests=list(station["digests"]))
    tampered["paths"][3][5, 0] += 1e-12
    tampered["digests"][7] = "0" * 64
    result = E.compare_identical(live, tampered)
    assert result["identical"] == 18
    assert {m["seed"] for m in result["mismatches"]} == {10003, 10007}


def test_e2_comparison_reports_outcome_mismatch():
    path = np.zeros((5, 6))
    ref = {"episodes": 2, "seed": 50000, "records": [{"outcome": "success"}] * 2, "paths": [path, path]}
    run = {"episodes": 2, "seed": 50000, "records": [{"outcome": "success"}, {"outcome": "pick_failed"}],
           "paths": [path, path + 0.002]}
    r = E.compare_rotated(ref, run)
    assert r["same_outcome"] == 1
    assert r["outcome_mismatches"] == [{"seed": 50001, "front": "success", "here": "pick_failed"}]
    assert r["seeds_over_path_tol"] == 1
    assert math.isclose(r["cube_path_mm"]["max"], 1000 * 0.002 * math.sqrt(3), abs_tol=1e-3)   # reported to 1 um


def test_records_compare_nan_as_equal():
    assert E._same({"a": float("nan"), "b": 1}, {"a": float("nan"), "b": 1})
    assert not E._same({"a": 1.0}, {"a": 1.0 + 1e-15})
    assert not E._same({"a": 1.0}, {"b": 1.0})


def test_free_motion_is_exact_without_the_wrist_contact():
    r = E.free_motion_equivalence([130.0, -45.0], 4, 10000, filter_wrist_contact=True)
    for s in r["stations"].values():
        assert s["ticks"] == r["ticks"]
        assert s["max_hand_m"] <= E.E2_PATH_TOL
