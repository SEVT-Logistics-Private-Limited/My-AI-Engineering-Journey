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
- **Fix:** the command sent is where the joint should be that much later (`robot.py`, `_lead_arm`, `_lead_base`). Now 1.3 mm and 1.0 mm.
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
