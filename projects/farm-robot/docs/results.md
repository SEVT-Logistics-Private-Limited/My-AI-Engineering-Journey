# Results

Measured, not rounded. Each line can be repeated with its command and seed.

## R1: the field

2 January 2027, 4 cores, no graphics card. `python scripts/verify_field.py`, for the full field with `--rows 20 --plants 50`, both with seed 10000.

| Check | 5 x 20 plants | 20 x 50 plants |
|---|---|---|
| plants in the right place, at the right distance | 100 of 100 | 1,000 of 1,000 |
| height and number of pods as the true scores say | 100 of 100 | 1,000 of 1,000 |
| at least 3 cm free between the robot and the leaves | 100 of 100 | 1,000 of 1,000 |
| the robot fits beside the plant, arm folded, both directions | 200 of 200 | 2,000 of 2,000 |
| nothing overlaps: plants, pods, stakes, labels, floor markers | 160 of 160 | 1,540 of 1,540 |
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
