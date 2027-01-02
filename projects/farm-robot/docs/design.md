# Design: what the review changed

On 2 January 2027 seven reviewers compared [the plan](PLAN.md) with House Fetch's code, before any code of this project was written. The idea holds, and the order of the plan stays. The points below count before the text of the plan, together with the nine points at its top.

The points about Farmora are in `docs/farm-robot/concepts_brief.md` of the internal repository `Twin-digital-app`.

## The robot

| # | Where the plan doesn't fit the code | What we do | Task |
|---|---|---|---|
| D1 | With the arm out, House Fetch's robot may not turn at all. In a lane it could not correct its direction | its own driving code for the lanes, with small, slow corrections | R2 |
| D2 | Every camera draws at most 300 shapes, and shadows are always off. The floor camera needs more already in R2, and the light test of R3 would show nothing | an own camera before R2, for both uses, with shadows. The time for each photo is measured again | R1, R2 |
| D3 | Whatever lies on the robot counts as a forbidden touch. The first packet in the tray would stop it | tray, packets and markers are part of the field model from the start | R1 |
| D4 | A label that can't be touched is never seen in a contact, and neither is a leaf | labels are solid. Leaves are counted by distance | R1 |
| D5 | The genes of a plant depend on the running number of its population, so the same seed gives another field next time | genes come from seed, generation, row and plant | R1 |
| D6 | Two fixes for the arm sit inside the function that builds the house | that function is called with an empty house, not written again | R1 |
| D7 | After a crash a mission would refuse itself: the check wants the robot at home and not busy | the full check at the first start, a smaller one when a mission goes on | R7 |
| D8 | The robot's own disk may be empty after a restart online | Farmora remembers what a mission has done. A test deletes the robot's files in the middle | R6, R7 |
| D9 | Farmora's walking order and the robot's can differ | the robot alone decides the order of the plants | R2 |
| D10 | Parts are needed before the task that builds them: the camera in R1, the arm positions in R2, Cancel in R7 | only these parts are built earlier. The tasks stay in their order | R1, R2, R7 |

## The tests

| # | How a bad robot could pass | What we do | Gate |
|---|---|---|---|
| T1 | A plant that was skipped and a safe stop count as passed | the test knows which faults it put in, and so the right ending. Every other skip or stop is a failure. Both are reported separately | all |
| T2 | Two rows test only one of the two kinds of turn | at least three rows | G1 |
| T3 | Always answering "5" is within one point for 84% of the plants, and the limit is 95% | the score for height must be exactly right. Pods get a limit of their own, set in R5 before the gate | G2 |
| T4 | If counting the pods fails, the robot could use the true number, and the test would compare the truth with itself | the robot never gets the truth. A score that was not measured is marked as made up and never counted as right | G2, G3 |
| T5 | Gate G1 does not test the plan's own rule for things in the lane | a fourth condition (d): a small cube in a lane. In half of the runs it goes while the robot waits | G1 |

## Found while building

| # | What | What we do | Task |
|---|---|---|---|
| B1 | The plan calls the robot's base 49 cm high. It is 32.5 cm high and 48 cm wide | nothing changes: the labels hang at 62 cm, above it in both cases | R1 |
| B2 | One photo of the full field takes 0.83 s. The plan's answer is to draw only the plants within 3 m, but not before R8 | done already in R1, for both field sizes: 0.19 s. The floor camera in R2 needs many pictures, and the robot now sees the same in both fields | R1, R8 |
| B3 | The plan gives the QR code 5 cm, but says nothing about the white rim it needs | the code is 5 cm wide, the label with its rim 6.9 cm | R1 |
| B4 | The plan puts a floor marker every 1.2 m. At 12 cm they are read only 44 cm to 1.08 m ahead of the robot, not 40 cm to 1.2 m as House Fetch's larger ones. After a turn the robot then sees none if one is covered | the first and the last marker lie 50 cm outside the plants, and the others at most 70 cm apart (B12). That is 19 instead of 12 in a lane of 20 plants. Now two markers in a row may be missing inside a lane, and one of the first two before it | R2 |
| B5 | The plan puts the camera 57 cm from the stem and says the arm stays over the base. Both together are not possible: the arm would stand out 33 cm to the side, into the leaves, 27 cm from the middle of the lane | the camera is 47.5 cm from the stem and turned upright. The arm stays over the base (22.4 cm), and the two photos show as much as planned, worked out: 22 to 92 cm and 80 cm to 1.28 m. Each photo is then 960 wide and 1280 high. R3 tests this | R2, R3 |
| B6 | The floor camera takes 320 x 240 in House Fetch | 640 x 480 reads the small markers 4 times more exactly (0.2 instead of 0.9 mm) and a little further. Nearly all computing time of a drive goes into these pictures, so they have coarser shadows, and the robot looks every 5 cm instead of every 2 | R2 |
| B7 | "Stop within 4 mm and 0.4 degrees beside the plant" can only hold for what the robot believes. Two metres after a marker, wheels that are 2% off make 40 mm | the robot first checks its wheels in front of the first lane: up to the leaves, back, once around, and up again (19 s for each mission, measured). Then it stops within 2 mm and 0.2 degrees of where it believes the place is. The test allows 10 mm and 1 degree in truth, and 25 mm with covered markers. A label is looked for 3 cm around its place (R4) | R2 |
| B8 | The place at home is checked to 25 mm and 2 degrees | only if one of the three floor markers that can be read from around home is not covered. If all three are, the robot can't know better: then its place must be within what it says itself | R2 |
| B9 | "No score changes by more than 1 point between three kinds of light" needs scores, and they come in R5. The height comes from the depth picture, and in the simulation no light changes that | R3 tests what exists: both photos pass their checks and the height stays the same in every light. The pods, which are counted by colour, get the same test in R5. On the real robot the depth camera can suffer from bright sun: a point for R14 | R3, R5, R14 |
| B10 | With a low sun the robot's own shadow falls across the label, and about a third of them can't be read | no lamp is needed for that: the white in the shade is still much lighter than the black in the sun. R4 reads the label with several limits between black and white | R4 |
| B11 | A short plant (under 80 cm) is not in the high photo at all, so the plan's check "stem visible" can't hold for both photos | it must be seen in the low photo, and in the high one only if it reaches up to there | R3 |
| B12 | The plan lets the robot drive 3 m in a lane without a floor marker. Its own measurement says that it can then be 36 mm beside the middle, and the leaves are 30 mm away. With markers 1 m apart the gate showed the same: two or three covered in a row, and once in some hundred drives it touched a leaf | markers at most 70 cm apart, and a safe stop after 1.75 m without one. Two covered markers inside a lane are still no reason to stop, three always are. Calculated with a million drives for each case: with two covered markers in a row it touches a leaf in about 2,500 of a million cases at 1 m, and in about 1 at 70 cm. With three, or the last two of a lane, it stops in time in all but about 10 of a million | R2 |
| B13 | "If the next label is wrong too: safe stop" can mean the same plant read again, or the next plant | the same plant: the robot goes to a floor marker, comes back and reads again. Still another label, or none: safe stop. So one exchanged label ends the mission, before any result for the wrong plant | R4 |
| B14 | The plan enlarges the label 2, 3 and 4 times before it reads it | it is also read at its own size, which is the fastest, and with four limits between black and white for labels half in the shade (B10). The decision which plant it is has its own file, `identify.py` | R4 |
| B15 | The plan says the robot "corrects its position" when it reads another plant's label | only small errors are corrected. A floor marker more than 50 cm from its place counts as another marker, so a robot that is a whole plant off is not corrected but stops safely (tested with 60 cm) | R4 |

## Still to be measured

- **Real okra may be wider than here.** With leaves of 18 cm the robot has 3 cm of room on each side. With 25 cm it doesn't fit between rows of 90 cm. The width is a setting. R8 tries wider leaves, and the first real photos show how wide they are.
