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


def test_free_motion_is_exact_when_contact_free():
    r = E.free_motion_equivalence([130.0, -45.0], 4, 10000, contact_free=True)
    assert E.free_motion_passed(r), r


def test_free_motion_f3_floor_strike_is_switched_off():
    """F3: target 15 of gate seed 55000 (x 0.672, y -0.238, z 0.107, yaw 33.3 deg) makes the full-force move_to
    strike the floor with a fingertip for one tick. Contact-free, that tick has no contact and the hand path is exact."""
    cfg = __import__("pickplace.config", fromlist=["load_config"]).load_config()
    target = E.reachable_targets(16, 55000, cfg)[15]
    floor = E.free_motion_equivalence([45.0], 1, 0, contact_free=True, cfg=cfg, goals=[target], floor_contact=True)
    off = E.free_motion_equivalence([45.0], 1, 0, contact_free=True, cfg=cfg, goals=[target])
    assert floor["front_contact_ticks"] > 0 and not E.free_motion_passed(floor)      # the strike, as in run 2
    assert E.free_motion_passed(off), off


def test_free_motion_fails_on_any_contact():
    r = {"contact_free": True, "ticks": 10, "front_contact_ticks": 0,
         "stations": {"45": {"ticks": 10, "contact_ticks": 1, "max_hand_m": 0.0}}}
    assert not E.free_motion_passed(r)
    r["stations"]["45"]["contact_ticks"] = 0
    assert E.free_motion_passed(r)
    assert not E.free_motion_passed(dict(r, contact_free=False))
