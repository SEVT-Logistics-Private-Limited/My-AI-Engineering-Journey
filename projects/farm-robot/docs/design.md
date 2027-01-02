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

## Found while building

| # | What | What we do | Task |
|---|---|---|---|
| B1 | The plan calls the robot's base 49 cm high. It is 32.5 cm high and 48 cm wide | nothing changes: the labels hang at 62 cm, above it in both cases | R1 |
| B2 | One photo of the full field takes 0.83 s. The plan's answer is to draw only the plants within 3 m, but not before R8 | done already in R1, for both field sizes: 0.19 s. The floor camera in R2 needs many pictures, and the robot now sees the same in both fields | R1, R8 |
| B3 | The plan gives the QR code 5 cm, but says nothing about the white rim it needs | the code is 5 cm wide, the label with its rim 6.9 cm | R1 |

## Still to be measured

- **Real okra may be wider than here.** With leaves of 18 cm the robot has 3 cm of room on each side. With 25 cm it doesn't fit between rows of 90 cm. The width is a setting. R8 tries wider leaves, and the first real photos show how wide they are.
