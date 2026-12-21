# 13. ROS (Robot Operating System)

> ROS is a robotics software framework that provides tools and communication mechanisms to build and control robots.

## Introduction

A robot is many parts working together: cameras, sensors, arms, a microphone. Something has to connect them so they can talk to each other. That's ROS.

## What is it?

**ROS (Robot Operating System)** is a **robotics software framework** that provides **tools and communication mechanisms** to build and control robots.

## Why is it needed?

Imagine you're building a robot. It has:
- a camera
- sensors
- arms
- a microphone

All of these **need to communicate with each other**. ROS helps **connect, communicate between and coordinate** these components.

## How does it work?

ROS acts like the robot's nervous system. Each part (camera, sensor, arm) sends and receives messages through ROS, so information from the camera can reach the AI brain, and commands from the AI brain can reach the arms.

### How it fits with the other AI models

| Name | What it does |
|---|---|
| NLP | Understands human language |
| LLM | Understands and generates language using a trained model |
| VLM | Understands images and text, and generates text responses |
| VLA | Connects vision, language and physical actions |
| **ROS** | **Connects and coordinates robot software and hardware** |

## Flow diagram

```mermaid
flowchart LR
    Camera --> ROS
    Sensors --> ROS
    Arms <--> ROS
    Mic --> ROS
    ROS["ROS<br/>connects, communicates,<br/>coordinates"] <--> AI["AI brain (VLA)"]
```

```mermaid
flowchart LR
    A["Camera sees the bottle"] --> B["ROS"] --> C["VLA decides<br/>“pick it up”"] --> D["ROS"] --> E["Arm moves"]
```

Inside ROS, nodes publish and subscribe to named **topics**; no node calls another directly. The runnable example below builds this graph:

```mermaid
flowchart LR
    CAM["Camera node"] -->|"/camera/image"| PER["Perception node"]
    PER -->|"/cube/pose"| POL["Policy node"]
    POL -->|"/arm/cmd"| ARM["Arm driver node"]
```

## Runnable example

ROS nodes talk through named topics, not to each other directly. This is a tiny in-process version of that idea: camera → perception → policy → arm driver.

Standard library only · [how to run the examples](README.md#running-the-examples)

```python
from collections import defaultdict

class Bus:
    """A tiny message bus: nodes publish to named topics and subscribe to them, as in ROS."""
    def __init__(self):
        self.subscribers = defaultdict(list)

    def subscribe(self, topic, callback):
        self.subscribers[topic].append(callback)

    def publish(self, topic, message):
        print(f"[{topic}] {message}")
        for callback in self.subscribers[topic]:
            callback(message)

bus = Bus()

def perception_node(image):                                  # camera image in, cube position out
    bus.publish("/cube/pose", {"x": 0.62, "y": 0.12, "z": 0.02})

def policy_node(pose):                                       # cube position in, hand move out
    bus.publish("/arm/cmd", {"dx": round(pose["x"] - 0.60, 2), "dy": round(pose["y"] - 0.10, 2), "gripper": "open"})

def arm_driver_node(cmd):
    print("arm driver moves the motors:", cmd)

bus.subscribe("/camera/image", perception_node)              # nodes know topic names, not each other
bus.subscribe("/cube/pose", policy_node)
bus.subscribe("/arm/cmd", arm_driver_node)
bus.publish("/camera/image", "320 x 240 colour + depth frame")
```

Output:

```text
[/camera/image] 320 x 240 colour + depth frame
[/cube/pose] {'x': 0.62, 'y': 0.12, 'z': 0.02}
[/arm/cmd] {'dx': 0.02, 'dy': 0.02, 'gripper': 'open'}
arm driver moves the motors: {'dx': 0.02, 'dy': 0.02, 'gripper': 'open'}
```

Real ROS adds what this leaves out: separate processes, typed messages with timestamps, and transport over the network.

## Real-world use cases

- Research and university robots
- Warehouse and delivery robots
- Drones
- Industrial robotic arms

## In our project

### Vision-RL Pick-and-Place

**Not used yet.** Our robot runs in a simulator as one Python program, so its parts talk through ordinary function calls and don't need ROS. The parts are already split the way ROS splits a robot into nodes, which makes ROS the natural next step when the project moves to a real robot. [Project page →](../projects/vision-rl-pickplace/README.md)

How each part would map to ROS 2:

| Part of our robot | Today, in simulation | With ROS 2, on a real robot |
|---|---|---|
| **Camera** | `RGBDCamera` renders colour and depth images | A camera driver node (for example, for an Intel RealSense) publishes the images and the camera's settings (`sensor_msgs/Image`, `sensor_msgs/CameraInfo`) |
| **Computer vision** | `ColorObjectDetector` finds the cube and its 3D position | A perception node publishes the cube's position (`geometry_msgs/PoseStamped`) |
| **State estimator** | `ObjectStateEstimator` keeps tracking the cube when the arm hides it | An estimator node combines the cube position with the arm's joint readings (`/joint_states`) |
| **Learned policy** | The SAC policy chooses each hand move of the pick, 24 times a second | A policy node publishes hand moves (`geometry_msgs/TwistStamped`) and gripper commands |
| **Carry and place** | `PickPlacePipeline` carries the held cube to the goal in small straight-line steps, sets it down and checks the result with the camera | A place node sends the carry and place targets to MoveIt |
| **Arm control** | `PandaController` turns hand moves into joint commands (inverse kinematics) | MoveIt Servo and the arm's driver move the real motors |

```text
Today: one program, parts call each other directly
Camera → Computer vision → State estimator → Pick policy → Carry and place → Inverse kinematics → Simulated arm

With ROS 2: separate nodes exchange messages
Camera node
    ↓ colour + depth images
Perception node
    ↓ cube position
Estimator node  ←── /joint_states (arm sensors)
    ↓ tracked cube position
Policy node
    ↓ hand moves for the pick, 24 times a second
Place node
    ↓ carry and place targets, once the cube is lifted
MoveIt + arm driver
    ↓
Real robot arm
```

Why not ROS yet:
- **No hardware yet.** In simulation, one program is simpler and faster. ROS earns its place when real cameras and motors need connecting.
- **Exactly repeatable results.** One program steps the simulator in lockstep, so the same seed always gives the same result. Separate ROS nodes run on their own timing, which makes exact repeats harder.
- **Simple setup and testing.** The project installs with `pip` and runs its 772 automated tests on every change, with no ROS installation.

Already ROS-ready:
- The computer vision needs only colour, depth, the camera's intrinsics (`K`), and where the camera is and which way it points (`T_world_cam`): exactly what a ROS camera driver provides (`Image`, `CameraInfo` and a `tf` transform).
- Each part has one job and a small interface, so each can become one node.
- The state estimator uses only signals every real arm reports (joint angles and gripper width), which ROS publishes on `/joint_states`.

Next step: wrap each part as a ROS 2 node, then run the same pipeline on a real arm, after the domain-randomisation step on the [roadmap](../ROADMAP.md#planned).

### Telugu Voice AI Assistant

**Not used yet.** ROS is for robots, and our voice assistant is software only.

---

**Previous:** [← LLM](12-llm.md) · [Home](../README.md) · **Next:** [RAG →](14-rag.md)
