# Farm Robot

[![CI](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/farm-robot.yml/badge.svg?branch=main)](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/workflows/farm-robot.yml)

**Type "score rows 1 to 5 of the okra F2": a robot on wheels drives through the field, photographs and scores every plant, and sends the results to Farmora, our web app for farms. Robot: Stanford TidyBot, as in [House Fetch](../house-fetch). Simulation: MuJoCo.**

> **In development.** The project is set up: the agreement with the planner is in place, and House Fetch's robot can be driven from here. There is no field yet, so there is nothing to see. What is done and what comes next is in the [roadmap](ROADMAP.md).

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

Without a screen, for example in the cloud, install this first:

```bash
sudo apt-get install -y libegl1 libgl1-mesa-dri libegl-mesa0
```

## Learn more

[Plan](docs/PLAN.md) · [What the review changed](docs/design.md) · [Roadmap and gates](ROADMAP.md) · [Terms](CONTEXT.md) · [Agreement with the planner](src/farm_robot/planning/spec_v4/PLAN_SPEC_V4.md) · [Failures](docs/failures.md)
