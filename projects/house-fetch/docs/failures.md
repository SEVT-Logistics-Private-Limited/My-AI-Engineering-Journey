# Failures

Every failure in a gate, a rehearsal or the plan's own numbers gets an entry: what, why, fix, and the test that would catch it again.
Rehearsals use tuning seeds (10000–49999) and are not gates.

| # | Where found | Label | What | Status |
|---|---|---|---|---|
| H1 | sentence generator, comparing with the reference planner | plan | "bedroom three" is an unknown room in the spec, but the reference answers `INVALID_REQUEST` | closed |
| H2 | S1 rehearsal, seeds 21591, 21651, 22916, 22948 | alignment, grasp | "no place to stand" for 4 of 600 blocks on the bedside table | closed |
| H3 | first small gate | limit | the last 1 cm/s was braked away at once, above 0.5 m/s² | closed |
| H4 | manual sessions, seed 12005 | grasp | a finger touched the study table while unfolding: the arm trailed its command by up to 19 mm | closed |
| H5 | manual sessions, seeds 12004, 12005 | carry | a finger touched the study table while folding with a block: the check assumed open fingers | closed |
| H6 | manual sessions, seeds 13010, 13016 | grasp, limit | the arm left its path by up to 26 mm at sharp corners and sudden starts | closed |
| H7 | the same | grasp | the planned 3 mm clearance was not applied to every pair of shapes | closed |
| H8 | manual session 13055 | grasp | a block pushed over the near edge of the bed fell on the robot | closed |
| H9 | manual sessions 13058, 13046 | navigation, grasp | hand-back stopped with a label when a dropped block closed the way home, or the arm could not fold | closed |
| H10 | browser check, "Go to bedroom 2" | navigation | "no progress" on 27 of 144 room-to-room drives: progress was measured in a straight line | closed |
| H11 | first runs with slipping wheels, 8 of 121 | alignment | lining up waited for a turn the robot may not make with its arm out | closed |
| H12 | manual sessions with slipping wheels | navigation | 32 mm off its place while claiming 13 mm at most | closed |
| H13 | manual session 21032 | grasp | closing on the corner of a block shot it off the table | closed |
| H14 | a test without markers | navigation | touched a door frame before the plan's 6 m stop | closed |
| H15 | browser check | carry | an arm that stood still swung round and threw its block | closed |
| H16 | reading the code | place | on the page, a block left on the floor did not reset the world | closed |
| H17 | full test run, 7 tests | navigation | cleaning up an old robot blinded a new one in the same process | closed |
| H18 | browser check on a phone | alignment | the hand turned too fast to line up with a thumb | closed |
| H19 | manual session 21132, at the counter | grasp | the arm stretched out straight and could not be moved back | closed |
| H20 | manual session 21147, in a doorway | navigation | "turn to a floor marker" did not say which way, and the person did nothing | closed |
| H21 | manual session 21455, beside a bedside table | limit | the hand slid over the table 1 cm lower than allowed | closed |
| H22 | manual session 21501, counter | grasp | a block held firmly counted as "the fingers did not come to rest" | closed |
| H23 | **gate M, stage 3**, session 135114, at the drop table | navigation | "drive away a little first", said the page; the scripted person kept turning | closed |
| H24 | **the same gate run**, sessions 135019, 135112, 135154, 135160 | limit, navigation | the robot set off alone up to 15 cm unsure of its place, then stopped dead on the way | closed |
| H25 | manual session 38184 | limit | "25 mm off its estimate, but sure to 23 mm": the test took a likely range for a hard limit | closed |
| H26 | manual session 38174 | limit | back + up + turn held at a block on the edge: the hand crept sideways instead of going up | closed |
| H27 | Stage 3 floor pick 23714 | grasp | "the arm cannot reach the block safely": a block 9 cm from the bed, and no room to spare in the plan | closed |
| H28 | manual session 39147 (Stage 2) | limit | 19 mm from a wall's corner instead of 20: the closest point fell between two checked points | closed |
| H29 | takeover 40401 | grasp | the scripted person ignored "lower the hand first" (its mistake, not the robot's) | closed |
| H30 | takeover 40453 | limit | stopped dead from 0.2 m/s at the 6 m rule, on a short straight move | closed |
| H31 | takeovers 42003, 42010, 42017, 42045, manual session 40208 | limit, grasp | three mistakes of the test itself, none of the robot | closed |
| H32 | code review before the gates | plan | a planner's answer that took longer than 1.7 s was thrown away; the limit is 5 s | closed |
| H33 | code review before the gates | perception, grasp, carry | a contact while the robot stood still ended as "something went wrong in the robot's program" | closed |
| H34 | takeover 45094 | grasp | the scripted person ignored "Drive to a floor marker" at the last step (its mistake, not the robot's) | closed |
| H35 | takeover 48206 | grasp | by hand, a block on the floor 9 cm from the bed was out of reach: the bed beside it counted as the surface below | closed |
| H36 | gripping blocks by hand all over the floor spot, 32711 | grasp | with the hand as near to the bed as allowed, even straight up was refused | closed |
| H37 | manual sessions 48323, 48410, 48413 | limit | closing the fingers low in front of the counter, a fingertip touched it | closed |
| H38 | manual session 46321, takeover 49811 | limit, grasp | folding the arm by itself: the hand passed 4.7 cm above a table, or found no way at all | closed |
| H39 | found while checking the fix of H38 | carry | a held block had no safety distance of its own: by hand it could be pushed to 3 mm from the bed | closed |
| H40 | manual session 11425 on GitHub (Stage 3) | limit | 19 mm from a wall instead of 20: a floor marker read up to 6° wrong, and the robot believed it | closed |
| H41 | manual session 36028 (Stage 3), then a study along a wall | limit | after much turning its heading is badly known: it looked ahead, but not at how unsure it would be there | closed |
| H42 | found while checking the fix of H40: session 36008 | navigation | a block lying on the edge of a floor marker turned the reading by up to 1.4° | closed |
| H43 | takeover 40060 on GitHub (Stage 3) | limit | 19 mm from the bed instead of 20: it was still turning while it passed, on a route along the bed's edge | closed |
| H44 | takeovers 43143, 43146 and manual session 45812 on GitHub (Stage 3) | grasp, limit | very unsure of its place in a door, or in a corner: neither the person nor "Go to" could move the robot | closed |
| H45 | **gate M, Stage 1:** manual session 151040, 1 failure in 210 runs | grasp | the hand went down beside a table, and the upper arm came down on a block on it: the arm check knew the house, not the blocks | closed |
| H46 | **gate S3:** command 211005, 1 failure in 687 runs | perception | the robot lined up beside the bed with its hand still far out: 14 mm from the bed, and there the arm refused to move | closed |
| H47 | a study of the worst case after H45, 13 of 60 sessions | grasp | the open finger came down on a block near the edge of a table and dragged it over the edge, onto the robot | closed |
| H48 | **gate R9:** takeover 143285, 1 failure in 289 runs (Stage 3) | grasp | 5 cm unsure of its place, the robot kept away from a wall and said only "Wall ahead"; the person did not know what would help | closed |
| H49 | a study of the worst case after H47, 4 of 200 sessions (Stage 3) | grasp | closing on a block that stands askew, the fingers were still turning it after 2 s; that ended the turn | closed |
| H50 | a study with a clumsy person, 1 of 40 sessions | carry | gripped high up and off centre, a block hung on a corner of the fingertips and slipped out on the way | closed |
| H51 | the clumsy person in Stage 3, 1 of 110 sessions | grasp | with the hand turned by 78° low over the counter, the arm found no way to fold; that ended the turn | closed |
| H52 | **gate R10:** the first try with the final container, 9 of 10 visitors cut off | connection | the test's visitors never pinged the server as the page does, so it closed them as gone (the test's mistake, not the robot's) | closed |
| H53 | trying everyday sentences on the reference planner before J1 | plan | "don’t bring the red block" with a phone's apostrophe, questions and cancellations were taken for a fetch; "the red coloured block" lost its colour | closed |
| H54 | 717 sentences that people typed or said to home robots, before the release of the planner | plan | words the rules did not know were skipped, so "take the red block from the kitchen to Taylor" brought it to the hall | fixed in revision 3 of the spec |
| H55 | a rehearsal of the Azure setup, two containers side by side | connection | after a command that was refused at once, the test script pressed Reset too early and gave up (its mistake, not the robot's) | closed |
| H56 | **gate J3:** 2 failures in 1,444 runs, seeds 114002 and 114198 | plan | the trained planner refused two good sentences: it had read them right, but was less than 90% sure | closed |
| H57 | **the live demo**, the user's own test in the kitchen | perception | the robot drove to both places of the room, one after the other, and came home with nothing | closed |
| H58 | 240 practice runs of the faster robot (0.8 m/s), seed 45088 | navigation | unsure of its place it began to brake, read a floor marker right after, and gave up all the same | closed |
| H59 | practice drives of the faster robot, there and back | navigation | on the way home it passed a floor marker without seeing it, and drove up to 3.8 m by its wheels alone | closed |
| H60 | **gate S3** of the faster robot, seed 542881 | alignment | for a block at the outermost corner of a bedside table it found no place to stand, and stopped safely | closed |
| H61 | **gate R9** of the faster robot, seeds 565265 and 565266 | navigation | the scripted person who takes over did not show the robot a floor marker and gave up; the robot had stopped safely | closed |
| H62 | **the live demo**, the user's question after testing it | plan | asked again for what it had fetched already, the robot was right to stay, but the page did not say why, and not where one looks | closed |
| H63 | practice of gate T, 3 of 20 sessions | limit | the test took a robot that still rolled for one that stood, and its first step by hand for a jump | closed |
| H64 | practice of gate M, 1 of 300 sessions | limit | the test counted opposite keys, held together, as keys that the robot does not react to | closed |
| H65 | **the driving check in a real browser**, 1 of 270 checks | navigation | the test waited 0.35 s for the answer to a button and took the silence for the end of the drive | closed |

## H1: "bedroom three"

- **What:** spec section 4.3, row 7 lists "bedroom 3" as an unknown room (`INVALID_LOCATION`), and the reference planner has "bedroom three" in
  its list of unknown rooms. But the reference checks "more than one block" first (row 3), and its word list contains "three". So
  "fetch the cube from bedroom three" is refused with `INVALID_REQUEST`.
- **Why it matters:** both planners refuse and nothing moves, but J2 compares codes. The two sides must agree on one.
- **Fix (J1, 26 December 2026):** the number of a bedroom is taken out before blocks are counted, for every number.
- **Test:** shared case `V3-INVALID_LOCATION-05`; the held-out generator uses "bedroom three" too.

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

## H18: too fast to line up on a phone

- **What:** in the browser check on a phone the hand swung 20° to each side of the block for a minute and never lined up.
- **Why:** the hand turned at 45°/s at every speed setting, and that scripted thumb needs up to half a second to let go.
- **Fix:** turning follows the chosen speed: 15, 30 or 45°/s. The scripted thumb also remembers where the buttons are.
- **Test:** `test_manual.py::test_twist_speeds`, and the phone's trip in `scripts/browser_drive_check.cjs`.

## H19: stuck with a straight arm

- **What:** at the counter a person lifted the block straight up. At 1.00 m the hand stopped, and no key moved it up or back any more.
- **Why:** the elbow was exactly straight. From there the solver sees no way to bend it: bringing the hand closer starts with a movement
  of zero length.
- **Fix:** by hand the elbow stays bent at least 8° (it costs up to 8 mm of reach), and the page says "bring the hand back first". Typed
  commands work out the whole movement before it starts, so they cannot get stuck there.
- **Test:** `test_manual.py::test_the_arm_never_gets_stuck_stretched_out`, and the session itself.

## H20: which way is the marker?

- **What:** a person drove a block by keys from the study table into the doorway of bedroom 2. Unsure of its place by 8 cm, the robot stopped
  and said "turn to a floor marker". The scripted person kept pushing forward for two minutes.
- **Why:** the marker lay 2° outside the picture, on the left. The message did not say so, and the scripted person ignored it.
- **Fix:** the page says "turn left to the floor marker" (or right, or "drive to a floor marker" if none is near). The scripted person does
  what the page says. If there is no room to turn, the page says "drive away a little first", as before.
- **Test:** `test_manual.py::test_unsure_of_its_place_the_page_says_which_way_to_turn`, and the session itself.

## H21: a trace of "up" opened the way over the table

- **What:** next to bedside table 1 the hand was 4 cm above the table's height, which is fine beside it. Moving sideways it went on over
  the table, where 5 cm is the least. It touched nothing.
- **Why:** the check let a rising hand through, so that "up" always works. A leftover upward speed of 0.013 mm/s from the key before
  counted as rising.
- **Fix:** the hand may never get deeper below the lowest point allowed where it is; already below it, only along and up are free. The
  check now covers the next step as well as the point where the hand would stop, because a corner can lie between the two.
- **Test:** `test_manual.py::test_the_hand_never_slides_over_furniture_it_is_too_low_for`, and the session itself.

## H22: fingers that hold a block tremble

- **What:** a person gripped the block on the counter. The fingers held it, but after 2 s the robot stopped: "the fingers did not come to
  rest".
- **Why:** held between the fingers of a tilted hand, the simulated contact makes the gap tremble by up to 0.1 mm. The check wanted five
  steps in a row with less than 0.02 mm of movement. Typed commands use the same check, so it could have stopped one of them too.
- **Fix:** at rest means less than 0.2 mm of movement in 0.2 s.
- **Test:** `test_fetch.py::test_fingers_trembling_on_a_block_are_at_rest`, and the session itself.

## H23: no room to turn

- **What:** the first run of gate M in Stage 3 (commit b15f77c, seeds 135000 on) stopped here. A person drove a block by keys to the drop
  table and wanted to turn toward it. Unsure of its place by 2.5 cm, the robot had no room to turn there and said "No room to turn here:
  drive away a little first". The scripted person kept the turn key down for a minute.
- **Why:** the robot was right and said what to do. As in H20, the scripted person did not do what the page says.
- **Fix:** it now drives to a spot with room, turns there and comes back.
- **Test:** the session itself, in `test_manual.py::test_a_person_at_the_controls_with_slipping_wheels`. The gate starts again on new seeds.

## H24: setting off without knowing where it is

- **What:** four wandering sessions of the same gate run. The person had driven round near home, mostly turning, without passing a floor
  marker. Then "Go to the hall" stopped dead from 0.26 m/s (three times, against the limit of 0.5 m/s² for braking), and a typed command
  stopped on its way: "sure of its place only to 14 cm here".
- **Why:** two causes.
  - The robot set off alone whenever it was less than 15 cm unsure. The rule of H14 then stopped it at the first narrow place.
  - That rule looked only at where the robot was, not where it would be after braking. So it had to freeze. With the braking fixed, one
    session still came to 19 mm from a table (20 mm is the least).
- **Fix:**
  - Less sure than 6 cm, it reads a marker before it sets off: it turns toward the nearest one, or moves to where one is in sight. At
    home there is none in sight, because the drop table's marker is under the robot.
  - The rule looks as far ahead along the route as braking takes, and keeps 1 cm more. It brakes along the route, then stops. On 100
    normal commands there was always at least 9 mm to spare.
- **Test:** `test_where.py::test_unsure_of_its_place_it_reads_a_marker_before_it_sets_off`, `::test_without_markers_it_slows_down_and_stops`
  (now also checks the braking), and the sessions themselves.

## H25: three standard deviations are not a limit

- **What:** on a typed command after a manual session the robot was 25 mm from where it thought it was, and claimed at most 23 mm. It
  touched nothing and kept its distance; only the referee's own check of the estimate failed.
- **Why:** the claim is three standard deviations, and the simulated wheels have random jitter. In 3,000 simulated stretches without
  markers one went past the claim, by 4%. A full Stage 3 gate has tens of thousands of stretches, so a hard limit there fails a perfect
  robot. The plan has no such rule; it was ours, to catch an estimate that is wrong (H12: 32 mm off, 13 claimed).
- **Fix:** the referee now fails a run at five standard deviations, and every run reports the largest share of the claim it reached
  ("of its claim" in the results). H12 would still fail.
- **Test:** `test_where.py::test_the_claim_is_honest`: over 300 stretches the error stays within the claim but for chance, and is not
  far below it either.

## H26: creeping instead of going up

- **What:** the person who presses everything held "back", "up" and "turn the hand" with the fingers round a block at the table's edge.
  Back and turn were refused, rightly. But the hand did not go up either. It crept sideways at 0.2 mm/s for over a minute.
- **Why:** when the wanted movement is refused, the hand tries one direction at a time and takes the first that works. The camera stood
  1° off the hand's axis, so "back" had a tiny sideways share. That share was tried before "up", and it worked.
- **Fix:** up or down is tried first, then the larger sideways direction. A share below a tenth is skipped. The script also expected
  "No block between the fingers", but here "At the edge: put the hand square over the block first" is the right answer; it takes both now.
- **Test:** `test_manual.py::test_up_works_when_the_other_keys_held_with_it_do_not`, and session 38174.

## H27: no room to spare beside the bed

- **What:** a block at the edge of the floor area, 9 cm from bed 2. The robot found it, lined up, measured it, and then stopped safely:
  "the arm cannot reach the block safely".
- **Why:** where to stand was planned with the hand passing the bed at the smallest allowed distance, to the millimetre. The robot then
  stood 1 mm differently, and its last look ended 2 cm nearer to the bed than the plan assumed. A check without physics, 100 blocks on
  each surface with the robot standing a few millimetres off, showed the same weakness at the bedside table (24 of 100) and the study
  table (5 of 100). There the check counted the robot's body, which stands 2 cm from the bed or the wall on purpose.
- **Fix:**
  - Where to stand is chosen with 1 cm more room than needed. Only if that is impossible, with the usual room.
  - A cube can be held four ways, not two. Half a turn puts the wrist camera on the free side.
  - The last look is right above the block, where the pick starts.
  - Where the arm can't reach 12 cm above the grip, it moves in from 8 cm.
  - The arm's distance rule no longer counts the body, which does not move while the arm works.
  - If the arm still cannot reach, the robot lines up again and looks again, at most three times, and says so.
- **After it:** the same check, now with 300 blocks on each surface and half of them on the border: 0 of 1,800 failed.
- **Test:** `test_fetch.py::test_where_to_stand_leaves_room_to_spare`, `::test_out_of_reach_it_lines_up_again`, and the run itself.

## H28: too close to a corner

- **What:** a person slid past the corner of a wall, and the robot came 19 mm from it. 20 mm is the least.
- **Why:** before every step the guard checks the way the robot would brake, at 9 points. Past a corner the closest point is in the middle
  of that way, and it fell between two of the points. The guard saw 1 to 3 mm more room than there was.
- **Fix:** the movement it chooses is checked again at 64 points.
- **Test:** `test_manual.py::test_it_keeps_its_distance_when_it_slips_past_a_corner`, and the session itself.

## H29: too high for a far block

- **What:** the block slipped away to the far side of the table and a person took over. "The arm reaches no further at this height: lower
  the hand first", said the page. The scripted person went on 18 cm above the table and gave up.
- **Why:** the higher the hand, the less far it reaches. The hint was right; the script knew nothing of it.
- **Fix:** the scripted person now does what the page says and comes in 12 cm above the table.
- **Test:** `test_data.py::test_takeovers_that_once_failed`.

## H30: the 6 m stop on a short move

- **What:** the camera's lens was covered, and the robot had driven almost 6 m without a marker. A person took over and pressed "Go to".
  The robot first moved straight, to a place with a marker, passed the 6 m on the way and stopped dead from 0.2 m/s.
- **Why:** the braking before the 6 m rule (H24) was only in the code that follows a route, not in the short straight moves.
- **Fix:** the rule is now in the wheels: the nearer to 6 m, the slower, for every movement. It stops from less than 1 cm/s.
- **Test:** `test_where.py::test_without_markers_it_slows_down_and_stops`, `test_data.py::test_takeovers_that_once_failed`.

## H31: three mistakes of the test itself

- **"17 mm from a wall or furniture"** (42003, 42010, 42017): the robot had parked itself 2 cm from the bed, as planned, give or take 4 mm
  of position error. Then a person took over and drove away, and the referee blamed them for the distance at the start. Now the person may
  not bring it closer than it stood; from 2 cm on, the usual rule holds.
- **"No room to turn here"** (42045): the scripted person kept turning in the gap between bed and wall until the robot stood crosswise and
  fitted no way. Now they do what the page says: drive away a little, turn square there, and go straight through.
- **"Put down the red block"** (40208): the person who presses everything closed the gripper "on nothing", and by luck the hand was right
  round the block. The robot gripped it, as it should. The script now puts it down and goes on.
- **Test:** the sessions, in `test_data.py::test_takeovers_that_once_failed` and `test_manual.py`.

## H32: the planner had 1.7 seconds, not 5

- **What:** measured with a planner that thinks for 2, 3 and 4.5 s: each correct answer was dropped after 1.67 s with "no answer within
  5 s". In the joint test (J2) a fallback counts as a failure, so the planner side would have failed for our mistake.
- **Why:** the HTTP library limits each phase of a call, not the sum. A third of the limit for each of three phases kept the sum right, but
  nearly all of the time is spent in one phase: waiting for the answer.
- **Fix:** one limit of 5 s over the whole call, a second try included. Measured again: 4.5 s is used, 6 s falls back after 5.00 s.
- **Test:** `test_client.py::test_the_whole_limit_is_the_planners_to_use`, with a real server.
- **Elsewhere:** the client in `projects/pickplace-abcd` has the same line. On one computer its planner answered within 22 ms, so nothing
  showed; the live service was not timed. It needs its own small fix there.

## H33: a contact with no name

- **What:** movements turned a contact into a safe stop with a label, but the short waits between them did not. A contact there would have
  shown as an error of the program and started a new world, without saying what was touched. It never happened in a run.
- **Fix:** every step of a command and every automatic move by hand carries a label from its first to its last moment.
- **Test:** `test_fetch.py::test_a_contact_while_standing_still_is_a_safe_stop`,
  `test_manual.py::test_a_contact_in_an_automatic_move_is_a_safe_stop`.

## H34: pushing against "Drive to a floor marker"

- **What:** a person drove a block to the drop table with the keys. The robot knew its place only to 7 cm, so it kept that much further from
  the table and said why. The scripted person pushed for a minute and gave up.
- **Why:** on the way through the house the script did what the page says. In the last half metre it did not.
- **Fix:** the script follows the page at every step: when the robot asks for a floor marker and has not got anywhere for 2 s, it drives to
  one and comes back. Here that took 6 s.
- **Test:** the same takeover, in `test_data.py::test_takeovers_that_once_failed`.

## H35: a floor block beside the bed

- **What:** in arm mode the hand stopped half a metre above a block on the floor: "The table is right below". There was no table. The block
  lay at the edge of the floor spot, 9 cm from the bed.
- **Why:** two rules took what is *beside* the hand for what is *below* it. The surface in front was the furniture nearest to the robot's
  middle line, here the bed. And the lowest height counted all furniture within 9 cm of the grip point.
- **Fix:** the floor spot now counts as the surface in front when the hand points at it. Over the floor, the lowest height counts only
  furniture the grip point may really be over. The collision check guards the sides: with slipping wheels it now allows for how far off the
  hand may really be (12 mm in most cases, 20 mm at most) instead of always 9 mm.
- **Also:** next to the bed there is room for the wrist camera on one side only, so by hand the wrist now turns 140° each way and a cube can
  be held all four ways, as the robot itself does. The scripted person learned to lift the hand clear before turning it.
- **Test:** `test_manual.py::test_a_floor_block_beside_the_bed_can_be_gripped`, `test_the_surface_in_front`, and the same takeover in
  `test_data.py::test_takeovers_that_once_failed`.

## H36: refused to go up

- **What:** the hand stood as near to the bed as it may come. Now every key could be answered with "That would touch the bed", even straight up.
- **Why:** the check knew only "too near" and "not too near". A rounding error of a thousandth of a millimetre made "up" count as nearer.
- **Fix:** where the hand is as near as allowed, it can still slide along or move away. A move may bring it nearer by at most 2% of its own way,
  and by 0.1% once half of the 6 mm is used up. The first try, a fixed allowance per step, was wrong: while a person kept pushing, the hand
  crept 3 mm nearer in tiny steps.
- **Test:** `test_manual.py::test_beside_an_obstacle_the_hand_can_go_along_and_away_but_no_nearer`. Then 400 floor blocks with slipping
  wheels, half of them on the edge of the spot: 400 of 400 gripped by hand.

## H37: fingertips swing down as they close

- **What:** the scripted person who tries what is not allowed held the hand low in front of the counter and pressed "grip". A fingertip
  touched the counter's edge: 3 of 46 such sessions.
- **Why:** the first fix of H35 let the hand get lower beside the counter. That showed a check that was always missing: closing fingers move
  inward and up to 13 mm further down, and only the open hand had been checked. A test beside the bed then showed that the closed hand is not
  enough either: there the fingertips touch halfway.
- **Fix:** before the fingers close or let go, every position on the way is checked, 18 steps from open to closed. No room: "The fingers would
  touch the counter south here: move the hand away first". The arm stands still meanwhile, so 3 mm are enough instead of 6. And beside a
  table the hand stays as high as before H35.
- **Test:** `test_manual.py::test_the_fingers_close_only_where_their_tips_have_room`, and the three sessions in
  `test_a_person_at_the_controls` and `test_a_person_at_the_controls_with_slipping_wheels`.

## H38: folding the arm while a person drives

- **What:** in one session the hand swung down to 4.7 cm above the kitchen table while the arm folded by itself; by hand it must stay 5 cm up.
  After a takeover over the counter the arm did not fold at all: "move the hand up", said the page, but up was out of reach.
- **Why:** four causes.
  1. The 5 cm rule was checked for the person's own moves, not for the moves the robot makes for them.
  2. The fold knew one way back over the body, and turned the hand on that way. With the hand tilted 45° and turned 42°, the arm would have
     flipped over.
  3. The arm has one joint more than it needs. While a person moves the hand, that joint may lag behind (H15). The robot's own straight
     moves start from where it should be, so from a lagging arm each of them looked like a flip.
  4. In Stage 3 the robot's own moves keep 15 mm from everything, because its place in the house is a little uncertain. That was asked of its
     own body too (even 30 mm, because the margins of both parts add up), and straight above a table, where nothing is uncertain. A person may
     bring the hand to 6 mm from both.
- **Found with:** a study without physics: the hand wanders over every surface, then the arm folds or the person presses "look". Before the
  fix, 4 of 1,000 poses could not fold or came too low, and "look" was refused in 97 of 1,000, mostly for cause 3. In Stage 3, 9 of about
  3,000 more could not fold for cause 4.
- **Fix:** while a person drives, the 5 cm rule is part of the check of every arm move. The fold tries three ways back over the body; if none
  works, it lifts the hand above everything near it, or brings it closer, step by step. On a straight move a lagging joint catches up on the
  way. From its own body and above a surface the arm keeps 6 mm in every stage. If the arm still cannot fold, the page says what helps:
  "bring the hand closer first".
- **Test:** in `test_manual.py`: `test_the_arm_folds_by_itself_from_low_beside_a_table`, `test_the_elbow_may_lag_behind_the_hand`,
  `test_no_move_by_hand_takes_the_hand_low_over_a_table`, and session 46321; in `test_data.py` the takeover. The study again, after
  the fix: 4,000 poses in Stage 3, all fold.

## H39: a held block had no safety distance

- **What:** nothing failed. While fixing H38 I measured what the collision check really keeps, and found that only the arm and the hand had the
  6 mm. A held block counted as "touching" only once it would overlap something.
- **Why it matters:** turned the right way, a block reaches 9 mm further than the fingers. By hand, a person could push it to 2.8 mm from the side
  of the bed, which is within the arm's tracking error: a touch there is a safe stop.
- **Fix:** a held block keeps the same distance as the hand, in every stage and for the robot's own moves too. Only straight down it may come
  as near as it needs to, to be put on a surface.
- **Test:** `test_manual.py::test_a_floor_block_beside_the_bed_can_be_gripped`, the case with the hand turned 90°. It fails on the code before.

## H40: one corner of a floor marker

- **What:** in a practice run on GitHub the wandering person drove to 19 mm from a wall, with wheels that slip. The robot keeps 2 cm plus all it is
  unsure of, so it was further off than it claimed.
- **Why:** a marker's place came from its four corners alone. From 0.8 m on, OpenCV sometimes gives up on one corner and leaves it up to a pixel
  off. At the edge of the picture it may also guess a corner that is not in it. A pixel is worth 2 to 6 degrees there; the robot counted on 1.5
  at most. After a long way without markers it believes such a reading completely. In 20 of 3,594 simulated cases it was then further off than it
  claimed, once by 13 cm with 4 cm claimed.
- **Not to be replayed by its seed:** the same session passes on our own machine. GitHub's graphics library draws the pictures a little
  differently. The cause was found by reading markers from 6,000 random places. The referee now reports where the robot stood and where it
  thought it was.
- **Fix:** the whole marker counts. Its known pattern is moved and turned until it lies on the one in the picture: about a thousand points decide, and
  only three numbers are open. The worst of 1,423 readings is 0.3 mm and 0.13 degrees off (before: 7 mm and 5.9 degrees). A picture that does not
  look like the marker's pattern is not believed. The same 3,594 cases again: never further off than a fifth of the claim.
- **Test:** `test_where.py::test_a_marker_far_away_does_not_mislead_the_robot`: four places where the old reader was 2.7 to 5.3 degrees off.
  `test_a_marker_that_does_not_look_like_its_number_is_not_believed`.

## H41: how unsure it will be

- **What:** the wandering person turned the robot by 220° at home, then pressed "Go to the kitchen". The robot passed the corner of a door at 19 mm
  instead of 20, although its position was only 4 cm off and it claimed no better than 11.
- **Why:** the robot knew its place to 4 cm, but its heading only to 7 degrees: 220° with wheels that may be 2% off. A wrong heading becomes a
  wrong place while driving. Half a metre on, it was unsure by 11 cm. It looked as far ahead as braking takes (H24), but with the number of now.
  - Driving by hand had the same look-ahead.
  - Worse, and found by thinking it through: standing nearer to a wall than its margin, a person could drive on along the wall, because that
    "does not get closer". With the heading and the wheels as wrong as they can be, and no marker in sight, the robot touched the wall in 4 of
    12 tries. No session had ever done that for long enough.
- **Fix:**
  - The robot works out how unsure it will be at each pose it looks ahead to, and keeps the distance that needs.
  - Near a wall it may slide along only as long as it surely keeps 2 cm. Then it edges away from the wall by itself, and the page says why. In
    the same 12 tries it never came nearer than 31 mm.
  - It sets off alone only if it will still be sure to 10 cm one metre further on. If not, it reads a marker first.
- **Test:** `test_manual.py::test_along_a_wall_it_moves_away_as_it_gets_less_sure`, session 36028,
  `test_where.py::test_it_knows_how_unsure_it_will_be_further_on` and `::test_after_much_turning_it_reads_a_marker_first`.

## H42: a block on a floor marker

- **What:** in 4 of 290 sessions some readings of a marker were 0.4 to 0.6 degrees off, several in a row and the same way. Nothing failed, but the
  robot did not know it.
- **Why:** a person had dropped a block on the white edge of the marker. All points of the pattern counted the same (H40), so the few under the
  block pulled the whole marker round. In 1,901 readings with blocks on and beside markers it was up to 1.4 degrees.
- **Fix:** a point that is much too dark or too bright for the pattern counts for little. With blocks on them, markers are now read nearly as
  well as without: 0.19 degrees at worst. A marker whose code is covered is not recognised at all, as before.
- **Test:** `test_where.py::test_a_block_on_a_marker_does_not_turn_it`.

## H43: turning beside the bed

- **What:** after pulling the block out of the hand (one of the takeover tests), the person drove away by hand and pressed "Go to" the bedside
  table. The robot passed the bed at 19 mm; while a person is in charge it must keep 20.
- **Why:** the robot is a square: 48 cm wide when straight, 68 cm across its corners. It turned to its final direction wherever it happened to
  be, here beside the bed. And its route was the shortest one, so it ran along the bed at the smallest distance allowed although the passage is a
  metre wide. That left 38 mm, and it was sure of its place to 33. For driving by itself its rule allows that (1 cm and two thirds of the
  claim); for a person's session it is too little.
- **Fix,** in Stage 3 only:
  - A route keeps to the middle where there is room: 45 cm from everything instead of 38, at doors too. Routes are 3% longer and take 4% more time.
  - Before a narrow place the robot slows down until it has finished turning.
  - The same trip now keeps 39 mm. In ordinary commands the room above the robot's own stop rule grew from 5 to 15 mm at the tightest place,
    and to more than 34 mm nearly everywhere else.
- **Test:** `test_where.py::test_with_slipping_wheels_routes_keep_to_the_middle`, `::test_it_has_turned_before_it_stands_close_to_something`,
  and takeover 40060 in `test_data.py`.

## H44: too unsure of its place to move on

- **What:** three runs of the practice on GitHub. Twice a person took over after something had covered the camera for the floor markers, and could
  not get the robot out of the door of bedroom 2: "No room to turn here: drive away a little first", but there was no room for driving either.
  Once "Go to", pressed in the corner beside the drop table, only turned the robot a little each time and stopped.
- **Why:**
  - Without markers the robot stops after 6 m, wherever that is. Here it was the door, sure of its place to 26 cm with 18 cm beside it. In a
    person's hands it keeps as far from things as it is unsure of its place, more strictly since H41: in the door nothing was allowed.
  - The camera was clean again by then, with a marker right in front of it. But the robot looked for markers only after it had moved.
  - In the corner it was sure to 5 cm and had 6 cm of room: enough to drive away, not to turn first.
- **Fix,** in Stage 3 only:
  - More than 5 cm unsure, it also looks for markers while it stands still, once a second.
  - More than 15 cm unsure, it goes only where there is room to turn round. So it stops before a door or the hall, not in it.
  - By hand, the robot keeps clear by three quarters of what it is unsure of and 3 cm; up to 12 cm that is all of it, as before. In 3,000
    long ways without markers it was never further off, along either axis of the map.
  - Without room to turn, but more of it a little further on, it first drives there as it stands.
- **Test:** `test_where.py::test_a_lens_that_is_clean_again_is_used_at_once`, `::test_lost_it_stays_where_it_can_turn_round`,
  `::test_out_of_a_corner_it_drives_before_it_turns`; takeover 43143 in `test_data.py`; session 45812 in `test_manual.py`.

## H45: the upper arm on a block

- **What:** gate M, Stage 1, seeds from 151000 on commit `1d12b65`: 210 sessions, 1 failure. A script that misuses the controls held "down"
  with the empty hand beside the kitchen low table. The hand went down to 14 cm above the floor, and the upper arm came down on the blue
  block near the end of the table. The run ended with a contact.
- **Why:** before every move by hand, the arm is checked against the house. Blocks were left out: the robot can't know where they really are.
  Only the hand had rules about them (H13). With the hand below the top of the table, the rest of the arm is low enough to reach them too.
- **Fix:** as long as a person, who sees the blocks, is at the controls, the arm check counts them where they are. The hand may still touch
  them; the arm may not. That holds for the robot's own moves too: folding, unfolding and "Look". The message is "That would touch the blue
  block". On its own, the robot never lowers the hand beside a table.
- **Test:** `test_manual.py::test_the_arm_does_not_come_down_on_a_block` and session 151040.

## H46: lining up beside the bed with the hand far out

- **What:** gate S3, seeds from 183000 and 211000 on commit `1d12b65`, share 2 of 4: 687 runs, 1 failure. The green block lay at the edge of
  the floor spot, 9 cm from the bed. The robot lined up with it and then stopped safely: "the arm would touch bed_2".
- **Why:** the first look at the floor is made with the hand 52 cm ahead. For a block at the far side the robot then rolls up to 10 cm closer,
  with the hand still there. That brought the hand beside the bed, 14 mm from it. The arm may come no nearer than 15 mm in Stage 3, so it
  refused the next move from there. Where the hand looks from next had been checked, but not where it was on the way.
- **Fix:** if the hand, as it is, would come within 25 mm of something at the next stand (16 mm in Stages 1 and 2), it first goes to where it
  will look from there.
  In 160 fetches with the block always at that edge, 3 failed before and none after.
- **Test:** `test_fetch.py::test_lining_up_beside_the_bed_keeps_the_hand_away_from_it`.

## H47: a block dragged over the edge of a table

- **What:** not a gate, but a study made to look for more like H45: one to three blocks 2.5 to 7.5 cm from the near edge of a table, and a person
  who pushes them about with a low hand. In 13 of 60 sessions a block fell onto the robot, and the session ended with a contact.
- **Why:** the hand may push blocks. Near the edge it was not allowed to move toward the robot or to turn, but it was allowed to come down on a
  block and to move sideways. An open finger then stood on the block, tilted it and dragged it along, in any direction.
- **Fix:** the arm check now decides, from the real shapes. On its way down, the hand comes near no block. Less than 5 cm from the near edge, it
  touches a block only by closing on it; the same goes for blocks that lie against such a block. "Look" first goes straight up.
- **After:** the same 60 sessions: none.
- **Test:** `test_manual.py::test_the_hand_does_not_come_down_on_a_block`.

## H48: "Wall ahead" was not enough

- **What:** gate R9, takeovers from 143000 on commit `ef9bcb2`, share 2 of 2: 289 runs, 1 failure. A person took over after the floor camera had been
  covered and drove toward the bedside table. Between the bed and the wall the robot stopped and said "Wall ahead". The person kept pushing for
  almost two minutes, until the time was up.
- **Why:** it had read no marker for 2 m and was 4.7 cm unsure of its place. It rightly kept that much more distance, which left no way through.
  But it only spoke of its doubt, and of the floor marker that would end it, from 5 cm on.
- **Fix:** it says so from 2.5 cm on. From there, being unsure costs more room than the distance it keeps anyway.
- **Test:** `test_manual.py::test_a_little_unsure_is_enough_to_ask_for_a_marker`; takeover 143285 in `test_data.py`.

## H49: fingers that turn a block for longer than 2 s

- **What:** the study of H47 in Stage 3, sessions 23203, 23216, 23258 and 23310 (4 of 200): "the fingers did not come to rest", a safe stop, and the
  world had to be reset.
- **Why:** closing on a block that stands askew, the fingers turn it into line. That can take almost 4 s (25° askew), and a block caught by
  its corner creeps on for longer. The robot waited 2 s and then took it for a fault. Its own grips are never askew.
- **Fix:** it waits up to 5 s. By hand, fingers that still move then are a bad grip and no fault: they open again, and the page says "Turn the hand in
  line with the block".
- **After:** the same 200 sessions: none.
- **Test:** `test_manual.py::test_a_block_askew_is_turned_into_line_or_let_go_again`.

## H50: a block held by a corner

- **What:** a study with a fourth scripted person, a clumsy one, who grips askew and off centre, lets go in odd places and presses anything:
  1 of 40 sessions (16614). "Holding the green block", and 8 s later it was no longer between the fingers.
- **Why:** after closing, the robot looked at the gap and at the colour between the fingers. Both were right, but the hand was 24 mm off and too high: only a
  corner of the fingertips touched the block, and it crept out.
- **Fix:** by hand, a grip counts only when at least 15% of the finger pads lie on the block. Otherwise the fingers open again, and the page says what helps.
  Measured in 47 grips: with more than that, a block slid by 1 mm in 20 s (median; at most 5), with less by 3 mm (at most 18), and one was lost. The
  robot's own grips have 26% to 80%.
- **After:** 130 sessions of that person with 237 grips: no block lost, no safe stop.
- **Test:** `test_manual.py::test_a_block_held_by_a_corner_is_let_go_again`.

## H51: a twisted hand that could not fold

- **What:** the clumsy person of H50 in Stage 3, 1 of 110 sessions (16837). The person handed back with the hand low over the counter, 78° turned and close
  to the robot: "the arm could not be folded safely", a safe stop, and the world had to be reset.
- **Why:** so close the arm cannot rise, and with the wrist turned that far its elbow and the open finger would have come too near the counter on every way to
  the folded arm. The robot tried to bring the hand back and up in nine ways, but never to turn it.
- **Fix:** when all nine fail, it turns the hand back first, half the way and then straight. A run in which one of the nine worked is unchanged.
- **Also:** if the arm could not follow even at its lowest speed, the page said just "slower", a word meant for the program. Now: "The arm cannot follow that
  way: try another direction".
- **After:** the same 110 sessions on the final code: all right, and the arm folded every time.
- **Test:** `test_manual.py::test_the_arm_folds_with_the_hand_twisted_at_the_edge_of_the_counter`.

## H52: visitors that never pinged

- **What:** the web demo's gate against the final container (sentences from 145000, commit `9daa2e5`): within 90 s the server had closed 9 of the 10 pages as
  "silent". The gate was stopped there.
- **Why:** the page in the browser pings the server every 20 s, and the server closes a page it has not heard from for 60 s. The scripted visitors of
  `demo_gate.py` never pinged, so in every command longer than that they were cut off. The robots and the server did what they should.
- **Fix:** the visitors ping like the page. The gate also names the stage of a failure now and writes its report like the other gates.
- **Why it was found so late:** nothing in CI ran this script. Now a short run does.
- **Test:** `test_web.py::test_the_scripted_visitor_pings_like_the_page`, and 4 commands from 2 pages in real time in CI.

## H53: a sentence that was no request

- **What:** the draft of Plan Spec v3 sent the robot off for "don’t bring the red block from the kitchen" (with the curly apostrophe phones type), "is the red
  block in the kitchen?" and "cancel the red block from the kitchen". "The red coloured block" was read as any block, so the wrong one could be brought.
- **Why:** the rules took every sentence with a block and a room for a fetch unless a listed word stopped it. No list is complete.
- **Why the tests missed it:** the shared cases and our own generator hold only sentences somebody meant as a fetch, or refusals from the six agreed kinds.
- **Fix:** turned round. A verb must ask for the block, or the sentence holds nothing but a block and a room. Everything else is refused, and colours and unknown
  words are never dropped (spec section 4.3). Made in `Robot_Brain_project`, approved, copied here.
- **Test:** 37 new shared cases, run here by `test_spec.py` and over HTTP by `test_joint.py`; 99 more in the planner's `tests_v3/`.

## H54: words nobody looked at

- **What:** on 717 sentences that people typed or said to home robots (public research collections, with our blocks and rooms put in), the approved rules
  sent the robot off wrongly 33 times. "Take the red block from the kitchen to Taylor" brought it to the drop table, and nobody heard that Taylor was skipped.
  "Dnt bring the red block from the kitchen" fetched it.
- **Why:** the reader took the words it knew (a verb, a block, a room) and skipped the others without saying so.
- **Why the tests missed it:** the shared cases and our own generator use only words that the spec lists.
- **Fix:** every word must have a job, before and after the request; a word without one is a reason to refuse. Where a block stands ("on the second shelf from
  the top"), the way there and polite forms are read, because people say them. Made in `Robot_Brain_project` (revision 3), copied here.
- **Test:** there, in CI: all 717 sentences, 1,629 of our own, and 347,581 sentences that must never move the robot. Here: the same 100 shared cases as before.

## H55: one failure that looked like two

- **What:** a rehearsal of the Azure setup, two containers side by side with a stand-in planner that knows only the shared cases (28 December 2026): after a
  command that was refused at once, `demo_gate.py` reported "no 'world' within 20 s" and that page was over. Its other commands were never sent.
- **Why:** after a failure the script presses Reset at once. The server takes one command or reset in 2 s, so it answered "One moment, please" and set up no new
  house. Until then every failure had come late in a long command, so it never happened.
- **Fix:** the script waits those 2 s before every Reset. The server did what it should.
- **Test:** `test_web.py::test_the_scripted_visitor_goes_on_after_a_quick_failure`.

## H56: read right, but not sure enough

- **What:** the first run of gate J3 (30 December 2026, robot `9ed4dec`, planner `c420a9a`): 1,442 of 1,444. Two good sentences were refused with
  `PLAN_NOT_POSSIBLE`: "please whatever cube you find from the main bedroom" (seed 114002) and "hey robot, whatever cube you find from the second bedroom
  please" (seed 114198). The robot made no mistake.
- **Why:** the trained model read both right, but was only 56% and 90% sure, just below the limit of 0.90. Neither has a verb, and in its training
  "whatever ... you find" only came after one. A model that has learnt from examples is always a little unsure somewhere.
- **Fix (in the planner):** a safety net. What the model is less than 90% sure of, the rules read. This differs from the plan, which wanted a refusal there;
  Rishi decided it on 30 December 2026. The limit of 0.90 stays. J3 then started again from 0 with new sentences and
  new seeds, and passed: 1,444 of 1,444 ([results](results.md#the-joint-test-with-the-trained-planner-j3)).
- **Test (in `Robot_Brain_project`):** `test_model_reader_v3.py::test_the_two_sentences_that_failed_the_joint_test`, and the 100 shared cases with a model
  that is never sure.

## H57: a trip for nothing

- **What:** the user's test of the live demo (30 December 2026). In the kitchen the robot went to one place, looked, went to the other, looked, and came
  home with nothing. It also always began at the same place, even when the block lay at the other one.
- **Why:** its only camera for blocks was on the wrist. To know what is in a room it had to drive there and look at one place after the other, the nearest
  first. The page did not show which rooms still had a block.
- **That run:** most likely the kitchen was already empty. Asked for the same room twice without Reset, the robot did exactly this, 24 times out of 24. With a
  block in the room it brought it in 240 of 240 practice runs (seeds from 45000). The run itself can't be looked at any more: the page had been closed.
- **Why the tests missed it:** they followed the plan, where "drives there, looks, drives home" is right for an empty room. None asked whether the way was
  worth it.
- **Fix:** a camera on the ceiling of each room. The robot looks at its picture before it sets off, drives only to the place with the block and stops right in
  front of it. If the block is not there, it says so at once, without moving, and says where it is. This replaces the search in the plan (R30); Rishi decided
  it on 30 December 2026. The page marks which block lies in which room.
- **After:** the same 240 seeds again: 240 of 240, one place each time, 68 s on average instead of 83 s.
- **Test:** `test_fetch.py::test_a_room_it_has_emptied_is_known_to_be_empty`, `::test_straight_to_the_block_wherever_it_lies`,
  `test_perception.py::test_the_camera_above_sees_a_block_at_every_place`, and in gate S3 15 places in each room.

## H58: it gave up although it knew its place again

- **What:** the first practice with the faster robot, 239 of 240. On the way to bedroom 1 it stopped safely in the hall: "sure of its place only to 27 cm
  here: no floor marker seen for 3 m".
- **Why, the speed:** at 0.8 m/s it needs 64 cm to brake, at 0.5 m/s it was 25 cm. The robot looks that far ahead, so it brakes sooner. The way to bedroom 1
  leads through the middle of the hall's opening, and the markers on both sides of it lie at the edge of the picture: this time neither was read.
- **Why, the program:** once it had begun to brake it never asked again. 0.04 s later it read the next marker and knew its place to 1 cm, and it still
  braked to the end and gave up. The slower robot had the same gap, but never came near it.
- **Fix:** it asks again at every step. When going slower is enough, it goes slower; when it reads a marker, it goes on. Without a marker it stops where it
  did before. It also looks for a marker as often per metre as the slower robot did, not only as often per second.
- **After:** the same 240 seeds again: 240 of 240, 60 s on average. The robot of before took 68 s for them.
- **Test:** `test_where.py::test_a_marker_read_while_it_brakes_lets_it_go_on`.

## H59: past a marker without seeing it

- **What:** 72 practice drives of the faster robot, there and back. All arrived, but on the way home from bedroom 2 it drove up to 3.8 m without reading a
  marker; the slower robot never more than 2.8 m. After 3 m it creeps, and after 6 m it stops.
- **Why:** with a block it turns at most 30° a second. It leaves a table backwards and turns on the way. Now that it goes 0.5 instead of 0.3 m/s, it passed the
  marker of the room still half turned: the marker lay beside the picture.
- **Fix:** as long as it faces more than 30° away from where it goes, it goes no faster than before: 0.5 m/s, and 0.3 m/s with a block.
- **After:** 96 of 96 drives, again never more than 2.8 m without a marker. A trip there and back takes 36 s instead of 43 s.
- **Test:** `test_where.py::test_it_goes_no_faster_before_it_faces_its_way`.

## H60: no place to stand at the corner of the bedside table

- **What:** the block lay at the outermost corner of bedside table 1. The robot was 6 mm wrong about its own place and saw the block 1 cm further out
  than it was. It found "no place to stand from which the block can be picked" and stopped safely.
- **Why:** the bed lets the robot slide only 5 cm to that side. The arm does the rest, at most the 12 cm of the plan. This corner needs 11 cm, so 1 cm was
  left for being wrong. In 32 drives there the block seemed to lie up to 9.5 mm off. Every other surface leaves 5 cm or more. Speed has nothing to do
  with it: the version before had the same weak point and never met it.
- **Fix:** when it chooses where to stand, the arm may go 3 cm further to the side: as far as a block may seem to lie outside its area. The distances to
  everything, the reach and the check of the whole way are as strict as before. Where blocks may lie is still planned with 12 cm.
- **After:** the failed run fetches its block, and so did 64 of 64 practice trips to this corner. A block may now seem to lie 12 mm outside at the corners of all
  six surfaces. The next one to give up would be the floor beside the bed: at 12 mm it still works, at 15 mm not always.
- **Test:** `test_fetch.py::test_a_block_that_seems_to_lie_outside_its_area_is_picked_too`.

## H61: a person who did not think of driving back

- **What:** the first release run of the faster robot, two takeovers. With its lens covered the robot had stopped safely in front of bedside table 1, 11 cm
  unsure of its place. The lens was free again, but the scripted person "did not get to the bedside_1" without touching a key.
- **Why:** this unsure, a person first shows the robot a floor marker. The script chose a spot around the marker with room to turn in. The robot stood right
  on the marker, between the bed and the wall: no such spot is free there, and the script had no other idea. A mistake in the test, not in the robot.
- **Fix:** then the person drives straight back, the way the robot came, until the camera sees the marker. That takes 3 s.
- **After:** practice with more takeovers found two more gaps of the same kind, both with a robot 8 cm unsure. At the button for a trip the page said "I lost my
  place and see no floor marker from here", and the script pressed the button again (seed 21505). Beside a bed it said "No room to turn here: drive away a little
  first", and the script went 10 cm along the bed (seed 32224). Now it does what the page says, turns where there is also room for what the robot does not know,
  and waits a moment at the marker, as the robot's camera looks once a second at a standstill.
- **Test:** `test_data.py::test_takeovers_that_once_failed`.

## H62: right, but no help

- **What:** the user asked what the page says when a room or a colour was fetched already. The robot stayed where it was and answered at once, but with "No
  block found in the kitchen", which sounds like a failure. On a phone the answer stood below the picture, the buttons and the plan, out of sight, and the
  Reset button it pointed to was further down still. Pressed within 2 s after a command, Reset was turned away with "One moment, please".
- **Why:** the robot knew what lies where now, not what it had fetched from where. The page showed the result where the plan ends.
- **Fix:** the robot remembers from which room each block on the drop table came, also those a person carried. It says so and what is left to choose. The answer
  stands right under the text field with a Reset button beside it, and the button of an emptied room turns grey, with a tick and "fetched". A double click
  counts once, and the pause between two commands is 0.4 s.
- **Test:** gate T, 300 sessions of a difficult visitor (`tester.py`), `browser_answers_check.cjs` on a laptop and two phones,
  `test_fetch.py::test_what_it_fetched_already_it_says_and_stays` and `test_web.py::test_a_fourth_block_needs_a_reset`.

## H63: a standstill that was none

- **What:** the visitor of gate T took the controls right after a trip. "0.622 m/s2, more than 0.500", said the referee at the first step.
- **Why:** a trip ends a few millimetres from home, at up to 1 cm/s. The referee of a turn by hand took that for a standstill. The robot had kept its limits:
  from its real speed on, the step was within them.
- **Fix:** the referee starts from the robot's real speed.
- **Test:** `test_manual.py::test_the_controls_may_be_taken_while_the_robot_still_rolls`.

## H64: keys that cancel each other out

- **What:** the wandering person of gate M happened to hold three opposite pairs in a row: twist left and right, back and forward, left and right. "Did nothing for
  5 s and the page did not say why" (seed 33280).
- **Why:** opposite keys together ask for nothing, and nothing moved, which is right. The test counted them as keys that the robot does not react to.
- **Fix:** only a key without its opposite asks for something.
- **Test:** `test_manual.py::test_opposite_keys_together_ask_for_nothing`.

## H65: silence taken for the end of a drive

- **What:** the check of driving in a real browser, third run, on the phone. "Go to bedroom 1" was over after half a second, and the robot had said nothing.
- **Why:** the robot plans its whole way before it says "driving to bedroom 1". Pressed 80 more times, the button was heard and answered every time: after up to
  0.35 s for bedroom 1, and up to 0.76 s for bedroom 2, the longest way. The check waited 0.35 s and took "not busy" for "arrived". A mistake in the test, not
  in the robot.
- **Fix:** the check waits for the robot's answer to the button, at most 2 s. A button without an answer is still a failure. The trip now begins with bedroom 2, the
  way that takes longest to plan. Then all three runs started again from 0.
- **Not changed:** a person, too, waits up to 0.8 s for this answer. The robot could speak first and plan then, but that is a new version of the robot, with every
  test by hand again.
- **Test:** `test_browser_check.py::test_it_waits_for_the_answer_to_a_button_and_misses_a_lost_one`.
