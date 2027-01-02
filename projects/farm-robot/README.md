# Farm Robot

[![CI](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/farm-robot.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/farm-robot.yml)

**Type "score rows 1 to 5 of the okra F2": a robot on wheels drives through the field, photographs and scores every plant, and sends the results to Farmora, our web app for farms. Robot: Stanford TidyBot, as in [House Fetch](../house-fetch). Simulation: MuJoCo.**

> **In development.** The simulated field is ready: every plant has its own height, pods and label. The robot drives through the lanes, stops beside every plant and comes home. It doesn't take photos yet; that comes next. What is done and what follows is in the [roadmap](ROADMAP.md).

![The robot in the first lane of the simulated okra field, between plants with labels](docs/images/robot_in_lane.jpg)

## What it will do

1. You type a sentence in Farmora. The planner turns it into a plan, and you press Start.
2. The robot drives between the rows. At each plant it takes a photo and reads the label on the stake.
3. It sends one result for each plant to Farmora. A person looks at it and accepts it or not.
4. The best plants are chosen from the scores and become the parents of the next generation.

**What is simulated:** the field, the robot and the photos. Height and pods are measured in the photos; the score for disease is made up and will be marked as such. The results go only to a demo farm, never to a real one.

## Run it

Python 3.12. Run everything inside this folder.

```bash
pip install -r requirements.txt
```

```bash
pytest -q -n auto
```

Check the small field, or the full one with 1,000 plants (about 2 minutes with 4 cores):

```bash
python scripts/verify_field.py
```

```bash
python scripts/verify_field.py --rows 20 --plants 50
```

Gate G1, driving the lanes, in a small version (about 2 minutes with 4 cores):

```bash
python scripts/verify_lanes.py --runs 3 --first 30000
```

The full gate takes 4 hours with 4 cores. On GitHub it runs in 20 parts at the same time: Actions, farm-robot, "Run workflow", with a list like `["verify_lanes.py --first 260000 --part 1/20", ...]` and fresh seeds.

Without a screen, for example in the cloud, install this first:

```bash
sudo apt-get install -y libegl1 libgl1-mesa-dri libegl-mesa0
```

## Learn more

[Plan](docs/PLAN.md) · [What the review changed](docs/design.md) · [Roadmap and gates](ROADMAP.md) · [Terms](CONTEXT.md) · [Agreement with the planner](src/farm_robot/planning/spec_v4/PLAN_SPEC_V4.md) · [Results](docs/results.md) · [Failures](docs/failures.md)
