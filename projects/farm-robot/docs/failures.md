# Failures

Every failure found while building and testing, with its cause, its fix and the test that keeps it away.

Labels: `plan`, `navigation`, `photo`, `identity`, `arm`, `carry`, `upload`, `limit` ([plan, section 7.2](PLAN.md#72-when-something-fails)).

| # | Where it was seen (seed, plant or sentence) | Label | Cause | Fix | Test |
|---|---|---|---|---|---|
| A1 | practice, seeds 22015 and 22022 (one in four markers covered) | `navigation` | The first two markers were covered. The robot drove up to 3 cm before the first leaves, but knew its start place only to about 6 cm | it stops 8 cm before the leaves until it has read a marker. The markers are at most 1 m apart, so it sees the second one from there | `test_from_where_it_turns_the_robot_reads_the_first_marker_and_before_the_leaves_the_second`, gate G1 (c) |
| A2 | practice, seeds 22028, 22031 and 22035 (the same) | `navigation` | It stood up to 39 mm beside its place at a plant. In its first lane it did not know yet that its wheels are 2% off, and two or three covered markers followed | before its first lane it rolls 20 cm back and forward in front of the first marker, twice | gate G1 (b) and (c): at most 25 mm |
| A3 | test `test_without_a_marker_it_does_not_go_in` | `navigation` | At the third try before a lane the robot stopped with the wrong reason: the 3 m without a marker also counted the way in front of the lane | the limit holds only between the plants | the same test |
| A4 | the same test | `navigation` | After a safe stop the robot still rolled, slower than 1 cm/s | every safe stop waits until the robot stands still | every test of a safe stop checks it |
| A5 | test `test_three_covered_markers_stop_it_in_the_lane` | `navigation` | It stopped after 3.0004 m instead of 3 m: wheels that report 2% too much also make the braking distance longer | it brakes 1 cm earlier | the same test |
