# Failures

Every failure in a gate, a rehearsal or the plan's own numbers gets an entry: what, why, fix, and the test that would catch it again.
Rehearsals use tuning seeds (10000–49999) and are not gates.

| # | Where found | Label | What | Status |
|---|---|---|---|---|
| H1 | sentence generator, comparing with the reference planner | plan | "bedroom three" is an unknown room in the spec, but the reference answers `INVALID_REQUEST` | open: the contract is Rekha's file, settle in J1 |
| H2 | S1 rehearsal, seeds 21591, 21651, 22916, 22948 | alignment, grasp | "no place to stand" for 4 of 600 blocks on the bedside table | closed |
| H3 | first small gate | limit | the last 1 cm/s was braked away at once, above 0.5 m/s² | closed |
| H4 | manual sessions, seed 12005 | grasp | a finger touched the study table while unfolding: the arm trailed its command by up to 19 mm | closed |
| H5 | manual sessions, seeds 12004, 12005 | carry | a finger touched the study table while folding with a block: the check assumed open fingers | closed |
| H6 | manual sessions, seeds 13010, 13016 | grasp, limit | the arm left its path by up to 26 mm at sharp corners and sudden starts | closed |
| H7 | the same | grasp | the planned 3 mm clearance was not applied to every pair of shapes | closed |
| H8 | manual session 13055 | grasp | a block pushed over the near edge of the bed fell on the robot | closed |
| H9 | manual sessions 13058, 13046 | navigation, grasp | hand-back stopped with a label when a dropped block closed the way home, or the arm could not fold | closed |

## H1: "bedroom three"

- **What:** spec section 4.3, row 7 lists "bedroom 3" as an unknown room (`INVALID_LOCATION`), and the reference planner has "bedroom three" in
  its list of unknown rooms. But the reference checks "more than one block" first (row 3), and its word list contains "three". So
  "fetch the cube from bedroom three" is refused with `INVALID_REQUEST`.
- **Why it matters:** both planners refuse and nothing moves, but J2 compares codes. The two sides must agree on one.
- **Now:** the held-out generator never uses "bedroom three". "bedroom 3" and "bedroom number 5" are used and agree.
- **Suggested fix in J1:** remove "bedroom three/four/five" before counting blocks, as the reference already does for "bedroom two".

## H2: no place to stand at the bedside table

- **What:** the arm planner said a straight 12 cm move down "would flip the arm" and refused all five stances.
- **Why:** the arm has seven joints for a six-number hand pose. The search for joints ended as soon as the hand was on target, while the spare
  joint was still up to 16° from where it settles. The next point on the line settled it in one step, which looked like a flip.
- **Fix:** a solution counts only once the joints have stopped moving too (`arm.py`, `SETTLED_RAD`).
- **Test:** `test_arm.py::test_every_allowed_block_can_be_picked_from_somewhere` (with the failing spots), `test_solutions_are_settled`.

## H3: braking harder than allowed

- **What:** between two moves the robot cleared its remaining speed (at most 1 cm/s) at once and then started the next move: up to 0.63 m/s².
- **Fix:** ending a move now brakes within the limit; only a safe stop holds at once.
- **Test:** the referee in `gates.py` checks the acceleration on every control step of every test.

## H4: the arm trailed its command

- **What:** measured on a normal unfolding move: hand up to 19 mm behind the commanded pose, wheels up to 20 mm.
- **Why:** each motor's damping makes it follow (damping ÷ stiffness) seconds late: 0.05 s for the big joints, 0.1 s for the wrist. The wrist
  being later than the shoulder bends the hand's path away from the one that was checked.
- **Fix:** the command sent is where the joint should be that much later (`world.py`, `_lead_arm`, `_lead_base`). Now 1.3 mm and 1.0 mm.
- **Test:** `test_arm.py::test_the_arm_follows_its_command`, `test_drive.py::test_the_wheels_follow`.

## H5: fingers reach lower when closed

- **What:** folding after a pick at the study table touched its edge with a finger pad.
- **Why:** the collision check used the open gripper. Closed on a block, the fingertips reach 12 mm further.
- **Fix:** the check uses the closed fingers whenever a block is held or about to be lifted (`kit.py`, `on_block`).
- **Test:** `test_arm.py::test_the_check_knows_closed_fingers`.

## H6: corners no real joint can follow

- **What:** seen in manual sessions on the counter: 26 mm between command and hand within 0.04 s; a pad touched the counter while unfolding.
- **Why:** paths made of several pieces changed direction at full speed, and a pressed key moved the hand at full speed at once.
- **Fix:** paths slow down where they bend (`motion.py`, `timed`: at most 200°/s²), and the hand a person steers speeds up and brakes at
  1.2 m/s², only going where it can still stop. Worst tracking error in 36 fetches over six surfaces: 3.0 mm.
- **Test:** `test_arm.py::test_the_arm_follows_its_command`; the manual gate measures the real grip point's height on every step.

## H7: a clearance that was only partly there

- **What:** the closest point of a "checked" path was 2.3 mm from the counter although 3 mm were asked for.
- **Why:** MuJoCo filters pairs in two passes, and the first one has its own margin (`body_margin`), which was still 0.
- **Fix:** both margins are set, and the clearance is now 6 mm: twice the worst tracking error. All 720 random block positions tried on the
  six surfaces can still be picked.
- **Test:** `test_arm.py::test_checked_paths_keep_their_clearance`.

## H8: a block pushed onto the robot

- **What:** in Arm mode a person can push a block with the hand. Pulled over the near edge it fell on the robot's base.
- **Fix:** close to a block at the near edge the hand no longer moves toward the robot, and the page says why.
- **Test:** `test_manual.py::test_a_person_at_the_controls` (seed 13055 is in it).

## H9: a hand-back that could not finish

- **What:** a block put down in the middle of the kitchen closed the only way home; and in a far corner the arm found no way to fold.
- **Fix:** folding tries more ways, also through the pose where Arm mode began. If the way home is closed, the world is reset and the page
  says why, as the plan asks. For a person at the controls it is a message, not a stop.
- **Test:** `test_manual.py::test_a_person_at_the_controls` (seeds 13058 and 13046 are in it).

## H10: "no progress" on a good route

- **What:** in the browser check, "Go to bedroom 2" from bedroom 1 stopped with `navigation: no progress, also after planning again`.
  Every direct drive between the two bedrooms failed, always at the same spot: 27 of 144 room-to-room drives.
- **Why:** progress was measured with the straight-line distance to the goal and the angle to the final heading. Leaving one bedroom for the
  other, the robot turns round and first drives away from its goal, so for 3 s that number did not fall. Commands never drive that way
  (they go from the hall to a room and back), and the scripted people took the message for a refusal, so no test had seen it.
- **Fix:** progress is measured along the route. The scripted people of gate M now fail when the robot gets stuck by itself. All 144 drives work.
- **Test:** `test_drive.py::test_from_every_room_to_every_room`, and the trip in `scripts/browser_drive_check.cjs`.

## H11: a sideways step that waited for a turn it may not make

- **What:** first runs with slipping wheels (Stage 3): 8 of 121 commands stopped with `alignment: did not reach (1.26, 6.66) in 11 s`.
- **Why:** lining up slides the base with the arm out, and then the robot may not turn. A marker read on the way changed the heading it
  believes by a few tenths of a degree, and the step waited for that to go away.
- **Fix:** with the arm out, the heading the robot has is the heading it keeps (`base.py`, `straight`). The arm reaches for where the
  camera saw the block, so nothing else changes.
- **Test:** `test_where.py::test_a_step_with_the_arm_out_never_waits_for_a_turn`, and every Stage 3 command.

## H12: sure of a place that was wrong

- **What:** a person drove 7 m without passing a marker. At the next one the robot was 32 mm off and claimed 13 mm at most.
- **Why:** the heading was 6° off by then. The filter corrects along a straight line, and a marker 1 m away moves on an arc.
- **Fix:** the correction is worked out again from each better estimate (`where.py`, `ROUNDS`): 1 to 2 mm at the same spot.
- **Test:** `test_where.py::test_one_marker_is_enough_after_a_long_way`. The referee compares claim and truth on every step of Stage 3.

## H13: a block squeezed off the table

- **What:** in Arm mode, closing the fingers on the corner of a block at the near edge shot it off the table, onto the robot's base.
- **Why:** nothing stopped a person from closing a crooked gripper there. The scripted person did it because the simulation's `block_yaw`
  gave a meaningless angle for a block that had rolled onto another side. (The robot measures the angle with its camera.)
- **Fix:** close to the near edge the gripper closes only when it is square over the block, and the page says so. `block_yaw` uses the
  edge that lies flattest.
- **Test:** `test_manual.py::test_a_person_at_the_controls_with_slipping_wheels` (seed 21032), `test_house.py::test_a_rolled_block_has_an_angle`.

## H14: into a door frame without markers

- **What:** a test that takes all markers away: after 5 m the robot touched the frame of bedroom 1's door, before the 6 m stop of the plan.
- **Why:** with 2% off in distance and turning, the robot can be 15 cm wrong after 5 m. A door leaves 16 cm on each side.
- **Fix:** besides the plan's two rules (slow after 3 m, stop after 6 m) it stops as soon as it is less sure of its place than the nearest
  thing is far. With the markers in place this never happens: in 24 fetches (13,000 readings) the gap was always larger.
- **Test:** `test_where.py::test_without_markers_it_slows_down_and_stops`.

## H15: a standing arm that suddenly swung and threw its block

- **What:** in the browser check a person held "forward" over the drop table. The arm said "reaches no further"; a moment later it swung by
  itself and the block fell out: `carry: BLUE_BLOCK is no longer between the fingers`. 1 of 10 scripted repeats did the same.
- **Why:** three things together.
  1. Straight down and 28 cm above the table, the wrist is at its limit after 1 cm. Arm mode started there.
  2. At that limit the solver suddenly used the arm's spare motion: joint 3 went from 0 to 57°/s in one step.
  3. The vendored model gives the motors no inertia. After such a jolt they overshot on every 2 ms step, and the joints shook at 20 rad/s.
- **Fix:** the motors have the inertia of a 100:1 gear (`world.py`, `MOTOR_INERTIA`): replaying the same commands, the arm stays within 0.13°
  instead of 20.8°. By hand the spare motion is at most 10°/s. No joint is told to go onto its hard stop. Arm mode starts at a height with room
  ahead, and too high up the page says "lower the hand first". If the arm is ever more than 3° from where it was told to be, the robot stops
  safely.
- **Test:** four tests at the end of `test_arm.py`, `test_manual.py::test_the_arm_starts_low_enough_to_reach_the_slots`.

## H16: on the page, a block left on the floor was not noticed

- **What:** found by reading: after "Done", the plan wants the blocks checked and the world reset if one lies outside the marked areas. The
  scripted people of gate M did that check themselves; the page's own program did not.
- **Fix:** the check is part of handing back (`manual.py`, `_finish`), so every user of manual control gets it.
- **Test:** `test_web.py::test_a_block_left_on_the_floor_resets_the_world`.

## H17: an old robot blinded a new one

- **What:** in the full test run, seven Stage 3 tests stopped with `navigation: the floor marker … was not seen`. Alone they passed.
- **Why:** every camera had its own graphics context. When Python cleaned up the robot of an earlier test file, MuJoCo freed its pictures in
  whichever context was active, and that was the new robot's. The demo has one robot per process, so it could not happen there.
- **Fix:** all cameras of a process share one graphics context (`camera.py`).
- **Test:** `test_data.py::test_an_old_camera_never_blinds_another`.
