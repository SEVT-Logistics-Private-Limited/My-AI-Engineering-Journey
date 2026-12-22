# Failures

Every failure in a gate, a rehearsal or the plan's own numbers gets an entry: what, why, fix, and the test that would catch it again.
Rehearsals use tuning seeds (10000–49999) and are not gates.

| # | Where found | Label | What | Status |
|---|---|---|---|---|
| H1 | sentence generator, comparing with the reference planner | plan | "bedroom three" is an unknown room in the spec, but the reference answers `INVALID_REQUEST` | open: the contract is Rekha's file, settle in J1 |
| H2 | S1 rehearsal, seeds 21591, 21651, 22916, 22948 | alignment, grasp | "no place to stand" for 4 of 600 blocks on the bedside table | closed |
| H3 | first small gate | limit | the last 1 cm/s was braked away at once, above 0.5 m/s² | closed |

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
