# Failures

Every failure in any gate gets an entry here before it is fixed: what happened (label, station pair, seed),
why (the root cause), the fix, and the regression test that reproduces it. Labels: `plan` · `perception` ·
`turn` · `grasp` · `transit` · `limit` · `place`.

| # | Phase / gate | Label | Pair · seed | Root cause | Fix | Regression test |
|---|---|---|---|---|---|---|
| F1 | Phase 2 · E2-free (seed 50000, run 1) | (gate test) | all stations, target 54 on | The test, not the adapters: it drew targets from the whole workspace box (some unreachable, some at floor level) and never went home between them. The arm got stuck at target 54 **in the front run as well**, and from then on front and station runs flailed differently (690 mm) | Targets must be reachable by the E-IK rule, with the hand ≥ 5 cm above the floor; back home before each target | `test_free_motion_is_exact_without_the_wrist_contact`; rerun of seed 50000: 100/100 targets converged, ≤ 0.35 mm at every station |
| F2 | Phase 2 · E2 (flat cube, run 1) | `place` (toppled) | STATION_B · 50146 (front: success) | Not a frame defect: a latent failure mode of the live release controller. The descending fingers tip the cube about 11° before the grasp. In about 0.5% of picks, everywhere including the live front box, the gripper then closes on a cube tilted by 30–45°. About 1 in 5 such holds topples when released. At B, the direction-dependent wrist friction (design D6) moved the grasp to 39° tilt (width 28 mm across an edge), and it toppled. Tuning seed 10097 topples at STATION_A the same way | **Open:** decision pending (see the Phase 2 PR) | Seeds 50146@B and 10097@A must succeed |
