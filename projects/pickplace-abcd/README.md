# Pick & Place ABCD

**Move the block between four stations around the arm**: *"move the block from A to C"*. The robot finds the block, picks it, swings it and places it, for all 12 station pairs, with 0 failures in every gate, including end to end with the planner side's service reading typed sentences (Phase 9). See the [roadmap](ROADMAP.md).

**Web demo (Phase 10): [open the demo](https://abcd.yellowsea-1b2af215.centralindia.azurecontainerapps.io/)**: type an instruction in a browser and watch it run in 3D; its own Azure app, separate from the live one, deployed 18 Dec 2026. 300/300 commands in a row through the demo's code path. It runs only while someone has it open: the first visit after a quiet spell waits for the app to start, and a page with no command for 10 minutes pauses (press Resume). See [docs/web_demo.md](docs/web_demo.md).

```
          A (+45°)        D (−45°)
              \              /
                 [ PANDA ]
              /              \
          B (+130°)       C (−130°)
```

**How:** each station is the live project's front box turned about the base joint. Thin adapters put the simulator into the station's own frame, so the live pick and place skills (3,600/3,600 in v10) run unchanged, without retraining. Turning to a station and swinging between stations are scripted joint-1 moves: maths, not learning.

**Never touches the live project:** [`vision-rl-pickplace`](../vision-rl-pickplace) is imported as a library, never edited and never redeployed. [`scripts/check_live_untouched.sh`](scripts/check_live_untouched.sh) enforces this on every PR.

## Run it

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt     # the live project (editable), then this package
pytest -q
python scripts/limit_audit.py       # joint-limit audit: sets the back stations' angle
python scripts/equivalence.py       # Phase 2 gate: E0, E-IK, E2-free, E1, E2 (about 15 min on 4 cores)
python scripts/perception_gate.py   # Phase 3 gate: detection, four-camera search, empty stations (about 2 min)
python scripts/pick_gate.py         # Phase 4 gate: turn to each station, then pick, 2,400 episodes (about 11 min on 4 cores)
python scripts/swing_gate.py        # Phase 5 gate: 12 swings x 300, margin, rebase, hand-over, 4,200 episodes (about 32 min on 4 cores)
python scripts/run_task.py --from A --to C                     # one command; --instruct "..." (repeatable), --planner-url URL
python scripts/executor_gate.py --seeds 35000-38599 --scale 0.1  # Phase 7 gate: shared cases, stops before motion, 12 x 300 commands
python scripts/phase9_gate.py --key prep-smoke --seeds 43000-44343 --scale 0.05  # Phase 9: the planner reads typed sentences (see docs/planner_integration.md)
python scripts/verify_abcd.py --tests mixed --mixed-seeds 17200-20199 --scale 0.1  # Phase 8: release run (see docs/results.md)
python scripts/chain_gate.py --learned  # Phase 6 gate: full chain a->b, 12 x 300 flat + 12 x 300 rotated, plus the learned place (about 75 min on 4 cores)
python scripts/record_gate.py --seeds 34200-34499 --scale 0.1 --out /tmp/rec   # Stage 2.2: recording changes nothing, replays exactly
python scripts/takeover_gate.py --seeds 34500-34799 --scale 0.1 --out /tmp/to  # Stage 2.3: fault -> safe stop -> filtered takeover -> success
python scripts/make_dataset.py --seeds 28000-28143 --out /tmp/abcd_expert_v1  # Stage 2.4: small LeRobot v2.1 dataset (tuning seeds)
scripts/check_live_untouched.sh     # guard: no live file changed, live tests pass
```

| File | What it holds |
|---|---|
| [config/abcd.yaml](config/abcd.yaml) | Stations, station frame, joint limits, camera masks, turn and swing limits |
| [src/pickplace_abcd/frames.py](src/pickplace_abcd/frames.py) | World ↔ station rotation for points, yaws and actions |
| [src/pickplace_abcd/stations.py](src/pickplace_abcd/stations.py) | Layout loading and `validate()` |
| [src/pickplace_abcd/adapters.py](src/pickplace_abcd/adapters.py) | `FramedScene`, `FramedCamera`: the simulator seen from a station |
| [src/pickplace_abcd/controller.py](src/pickplace_abcd/controller.py) | `StationController`: the live arm controller in a station's frame |
| [src/pickplace_abcd/env.py](src/pickplace_abcd/env.py) | `StationPickPlaceEnv`: the live env at any station (`set_station`) |
| [src/pickplace_abcd/world.py](src/pickplace_abcd/world.py), [cameras.py](src/pickplace_abcd/cameras.py) | The station world (drop zones) and the four masked station cameras with the search FIND |
| [src/pickplace_abcd/pick.py](src/pickplace_abcd/pick.py), [release.py](src/pickplace_abcd/release.py) | `ABCDRelease`: the live hybrid controller plus a pick check (and a push-over for a block left on an edge, F8) and a place check with re-place (F2, F4, F5) and a let-go check (F10) |
| [src/pickplace_abcd/reseat.py](src/pickplace_abcd/reseat.py) | `reseat`: the transport grasp before a swing (set down on the centre line, look, scripted pick: a centred hold, F9, F11) |
| [src/pickplace_abcd/chain.py](src/pickplace_abcd/chain.py) | `ABCDChain`: the full chain, pick at a, re-seat, swing, place in b's zone, and the final check (at b only) |
| [src/pickplace_abcd/motion.py](src/pickplace_abcd/motion.py) | `turn_to` and `swing`: the scripted joint-1 moves (minimum jerk), with their limits checked every tick |
| [src/pickplace_abcd/boundary.py](src/pickplace_abcd/boundary.py), [equivalence.py](src/pickplace_abcd/equivalence.py) | Equivalence tests E0, E-IK, E2-free, E1, E2 |
| [src/pickplace_abcd/executor.py](src/pickplace_abcd/executor.py) | `ABCDExecutor`: sessions (the block kept between commands) and commands: read, look, plan, then FIND, PICK, PLACE, END |
| [src/pickplace_abcd/planning/](src/pickplace_abcd/planning/) | Plan Spec v2 (vendored from the planner side), the rule planner, the planner client (5 s, checked, fallback) and the rule planner's HTTP app |
| [src/pickplace_abcd/data/](src/pickplace_abcd/data/) | Stage 2: LeRobot v2.1 schema, command tap and recorder, writer and validator, takeover switch with its safety filter ([docs/stage2_data.md](docs/stage2_data.md)) |
| [docs/planner_integration.md](docs/planner_integration.md) | What the robot sends the planner and expects back, how to test a planner against it, notes on the v2 draft |
| [docs/results.md](docs/results.md) | The release verification (Phase 8): every gate's result at one commit, and 3,000 mixed commands in a row |
| [docs/design.md](docs/design.md) | Joint-limit audit, layout decisions, adapters, findings, deviations from the plan |
| [docs/failures.md](docs/failures.md) | Every gate failure: root cause, fix, regression test |
| [docs/physical_ai_direction.md](docs/physical_ai_direction.md), [docs/stage1_decision_record.md](docs/stage1_decision_record.md) | The next direction (learned Physical AI stack) and the Stage 1 decisions (proposed, for the lead's sign-off) |
