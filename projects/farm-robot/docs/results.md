# Results

Measured, not rounded. Each line can be repeated with its command and seed.

## R1: the field

2 January 2027, 4 cores, no graphics card. `python scripts/verify_field.py`, for the full field with `--rows 20 --plants 50`, both with seed 10000. Measured again in R2, after the floor markers had moved closer together ([B4](design.md#found-while-building)).

| Check | 5 x 20 plants | 20 x 50 plants |
|---|---|---|
| plants in the right place, at the right distance | 100 of 100 | 1,000 of 1,000 |
| height and number of pods as the true scores say | 100 of 100 | 1,000 of 1,000 |
| at least 3 cm free between the robot and the leaves | 100 of 100 | 1,000 of 1,000 |
| the robot fits beside the plant, arm folded, both directions | 200 of 200 | 2,000 of 2,000 |
| nothing overlaps: plants, pods, stakes, labels, floor markers | 195 of 195 | 1,900 of 1,900 |
| the label reads right in the low photo | 100 of 100 | 1,000 of 1,000 |

- **More seeds:** 40 more small fields (seeds 10001 to 10040) passed the same checks. Of their labels every fifth was read: 800 of 800.
- **The same seed gives the same field twice.** A test compares the two models number by number.
- **Breeding works as in the plan:** the children of the 40 best of 1,000 plants are better by more than half a point (test).

| Time | 5 x 20 | 20 x 50 |
|---|---|---|
| build the field | 0.8 s | 8 s |
| one photo of 1280 x 960 with shadows, all plants drawn | 0.18 s | 0.83 s |
| the same, only plants within 3 m drawn | 0.14 s | 0.19 s |
| one physics step (0.002 s), robot standing still | | 0.24 ms |

**Not tested yet:** these photos were taken from the place where the robot's camera will be, not by the driving robot. That is R3. All of them have the same light; R3 tests three kinds.

![The small field: 5 rows of 20 plants](images/field.jpg)

![One plant in the low photo, with its label](images/plant.jpg)

## R2: driving the lanes, gate G1

2 January 2027, commit `51c0c79`, seeds from 250000, [20 computers on GitHub at the same time](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/runs/53305598617): `python scripts/verify_lanes.py --first 250000 --part 1/20` to `20/20`. Each drive goes through at least three rows, with up to 30 stops beside plants, and back home.

**1,200 of 1,200 drives passed, 0 failures.** No drive touched a leaf, stem, stake or label.

| Condition | Passed | Safe stops | Furthest off beside a plant | Least room to the leaves |
|---|---|---|---|---|
| (a) all floor markers there | 300 of 300 | 0 | 4.3 mm | 25.1 mm |
| (b) every second one covered | 300 of 300 | 0 | 8.4 mm | 19.4 mm |
| (c) one in four covered at random | 300 of 300 | 109 | 12.1 mm | 11.2 mm |
| (d) something lies in the lane, and goes in half of the runs | 300 of 300 | 151 | 4.1 mm | 24.9 mm |

- **Safe stops are right endings here.** The test works out from the map of the covered markers how a drive must end. In (c) 45 drives had to stop, and did. In 79 more both endings were allowed: 64 stopped, 15 arrived. In (d) the thing stayed in the lane 151 times, and the robot stopped 151 times.
- **Allowed beside a plant:** 10 mm, and 25 mm with covered markers, both 1 degree. The most was 0.74 degrees.
- **Its own estimate** of how unsure it is of its place was never exceeded: the real error was at most 81% of it.
- **Time:** 2.8 minutes for a drive with 16 stops on average (a), and no photos yet. 19 s of it are the check of the wheels.

**Before this run the gate failed three times,** each time on a rare pattern of covered markers. Causes and fixes: [A6, A9 and A10](failures.md). A run from seed 230000 was stopped without a failure, because the code still changed. After each fix everything ran again with new seeds.

**What the last fix costs:** floor markers every 70 cm instead of 1.2 m, and a stop after 1.75 m without one instead of 3 m ([B4, B12](design.md#found-while-building)). By calculation, not by this test, the robot still touches a leaf in about 1 of a million cases with two covered markers in a row, and in about 10 of a million with three in a row or the last two of a lane.

**Not tested yet:** lanes of 50 plants (R8), wider leaves (R8), uneven ground. 0 failures in 300 drives means less than 1% for each condition, not never.
