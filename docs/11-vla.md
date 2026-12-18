# 11. VLA (Vision Language Action)

> A VLA helps AI-powered robots understand their surroundings, follow instructions and perform physical actions. It sees, understands and acts.

## Introduction

A [VLM](10-vlm.md) can describe what it sees, but it can't do anything about it. A VLA goes one step further: it **acts**.

## What is it?

**VLA (Vision Language Action)** helps **AI-powered robots** to:
- understand their surroundings
- follow instructions
- perform physical actions

> **Sees → Understands → Acts**
>
> Vision + Language + Action

## Why is it needed?

Robots need to turn an instruction in human language into real movement in the physical world.

## How does it work?

Example: you tell a robot **"Pick up the red bottle."**

The VLA:
1. **Sees** the bottle using a camera
2. **Understands** the instruction
3. **Determines** the required movement
4. **Generates** the action

### VLM vs VLA

| VLM | VLA |
|---|---|
| Vision Language Model | Vision Language Action |
| Understands images and language | Connects vision and language to action |
| Describes images and answers questions | Helps control physical actions |
| Image question answering | Robotic manipulation |
| Shown a red bottle: "I can see a red bottle on the table." | Sees the red bottle, understands "pick it up", generates actions and picks it up |
| Only says what it sees; no action | Sees, understands and acts |
| **VLM = sees and understands** | **VLA = sees, understands and acts** |

## Flow diagram

```mermaid
flowchart LR
    A["Instruction:<br/>“Pick up the red bottle”"] --> B["Sees the bottle<br/>(camera)"] --> C["Understands<br/>the instruction"] --> D["Determines the<br/>required movement"] --> E["Generates<br/>the action"] --> F["Robot picks up<br/>the bottle"]
```

## Runnable example

VLA models such as RT-2 and OpenVLA output actions as tokens. This turns one of our robot's actions into 256-bin tokens and back, and measures what the rounding costs.

Needs NumPy · [how to run the examples](README.md#running-the-examples)

```python
import numpy as np

# One action of our robot: move the hand by (dx, dy, dz) metres and set the gripper (1 = close).
action = np.array([0.012, -0.004, -0.021, 1.0])
limit = np.array([0.03, 0.03, 0.03, 1.0])              # up to 3 cm per step, as our robot's policy moves

# VLA models such as RT-2 and OpenVLA output actions as tokens: 256 bins per dimension.
bins = 256
normalised = np.clip(action / limit, -1, 1)             # each dimension scaled to [-1, 1]
tokens = np.round((normalised + 1) / 2 * (bins - 1)).astype(int)
print("action tokens:", tokens.tolist())

decoded = (tokens / (bins - 1) * 2 - 1) * limit        # the robot turns the tokens back into a move
print("decoded action:", np.round(decoded, 4).tolist())
print(f"largest position error: {np.abs(decoded - action)[:3].max() * 1000:.2f} mm")
```

Output:

```text
action tokens: [178, 110, 38, 255]
decoded action: [0.0119, -0.0041, -0.0211, 1.0]
largest position error: 0.12 mm
```

With 256 bins over ±3 cm, the rounding error is at most half a bin, about 0.12 mm.

## Real-world use cases

- Warehouse robots picking items
- Household robots
- Robotic arms in factories

## In our project

### Vision-RL Pick-and-Place

**Partly used: our robot has all three parts, Vision, Language and Action, but as separate parts rather than one model.** It finds a cube with a camera, picks it up and sets it down. Its page takes an instruction ("place the block in the green zone"): a separate planner, a trained 551M-parameter [Transformer](31-transformers.md#vision-rl-pick-and-place), turns the words into a plan of named steps, and the robot carries the plan out with its learned skills. So it is a modular vision-language-action system, not a single VLA model. [Project page →](../projects/vision-rl-pickplace/README.md) · [Instructions →](../projects/vision-rl-pickplace/docs/instructions.md)

| VLA step | In our robot | Built? |
|---|---|---|
| **Sees** the object with a camera | An overhead depth camera. Computer vision (OpenCV) finds the red cube and works out its 3D position, to within 1.8 mm on average | Yes |
| **Understands** the instruction | A planner turns the words into a plan (`FIND RED_BLOCK → PICK RED_BLOCK → PLACE GREEN_ZONE → END`) through a fixed interface; the robot checks the plan, finds the places it names and runs it. Live, the planner is a trained 551M-parameter Transformer running as its own service; a rule-based stand-in answers if it is down | Yes |
| **Determines** the required movement | A state estimator keeps track of the cube, even when the arm hides it; a policy trained with [reinforcement learning](21-reinforcement-learning.md#vision-rl-pick-and-place) chooses each hand move of the pick, and a planned carry takes the cube to the goal | Yes |
| **Generates** the action | Each hand move is converted into commands for the arm's 7 joints (inverse kinematics), plus open or close for the gripper | Yes |

How it differs from a real VLA model, such as Google DeepMind's RT-2 or the open-source OpenVLA:

| | Real VLA model | Our robot |
|---|---|---|
| **Input** | Camera image + an instruction in words | Camera image (colour and depth), and an instruction that a separate planner turns into steps |
| **Design** | One large neural network: image and words in, actions out | Separate parts: computer vision → state estimator → small learned pick policy → planned carry and place → inverse kinematics |
| **Training** | Large collections of robot demonstrations, on GPUs | 18 minutes of trial and error in simulation, on a standard CPU |
| **New task** | Give a new instruction: "pick up the blue cup" | A new instruction that fits the plan format works at once ("put the block in the blue zone"); a different kind of task needs new code and retraining |
| **Finding faults** | Hard: one model does everything | Easier: each part is measured and tested on its own |

```text
Real VLA:
"Put the red cube on the green spot" + camera image → one large model → arm actions

Our robot ("place the block in the green zone" → planner → a plan of steps):
Camera image → computer vision → state estimator → learned pick policy → learned place skill (goal = the zone's centre) → inverse kinematics → arm actions
```

Why we built it this way: separate parts train in minutes on a CPU, and each one can be measured on its own (for example, the 1.8 mm vision error). A VLA model needs far more data and computing power.

Next steps toward a full VLA:
1. **Give the goal to the policy:** train one goal-conditioned policy that follows many instructions, instead of one fixed task.
2. **Learn vision too:** replace the colour detector with a learned image model (visual RL from pixels, on the [roadmap](../ROADMAP.md#planned)), then compare against an open VLA model fine-tuned on demonstrations from our simulator.

### Telugu Voice AI Assistant

**Not used yet.** The voice assistant is not a robot: it answers questions but doesn't perform physical actions. It does have a speech part (Telugu speech to text and back) that the robot lacks: spoken instructions to the robot, through the same planner, would join the two projects.

---

**Previous:** [← VLM](10-vlm.md) · [Home](../README.md) · **Next:** [LLM →](12-llm.md)
