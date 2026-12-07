# Concepts and libraries

[← Project README](../README.md) · [Results](results.md) · [How it works](how-it-works.md) · [Engineering challenges](engineering-challenges.md) · [Remote control](remote-control.md)

## Concept notes this project applies

This project applies topics explained in the repository's [concept notes](../../../docs/README.md). Each note has an **"In our project"** section with the details.

| # | Topic | Used | How it is used here |
|---|---|---|---|
| 11 | [VLA](../../../docs/11-vla.md#vision-rl-pick-and-place) | Partly | Vision and action are built: camera → learned policy → arm. The language part is a planner behind a fixed [plan format](instructions.md): instructions become `FIND`/`PICK`/`PLACE` plans that the learned skills carry out. Live, the planner is a trained [551M-parameter Transformer](https://github.com/SEVT-Logistics-Private-Limited/Robot_Planner_v2-500M-Parameter-Version) (a rule-based stand-in answers if it is down), attached through the same API |
| 13 | [ROS](../../../docs/13-ros.md#vision-rl-pick-and-place) | Not yet | Runs as one Python program in simulation; each part maps to a ROS 2 node, the planned step toward a real robot |
| 21 | [Reinforcement Learning](../../../docs/21-reinforcement-learning.md#vision-rl-pick-and-place) | Yes | The core of the pick: a SAC policy learns to reach, grasp and lift the cube by trial and error, guided by rewards and penalties |

Related notes: [Image](../../../docs/04-image.md) · [Image Resolution](../../../docs/05-image-resolution.md).

## Built with

[PyBullet](https://pybullet.org) physics and its Franka Panda model · [OpenCV](https://opencv.org) · [Gymnasium](https://gymnasium.farama.org) · [Stable-Baselines3](https://stable-baselines3.readthedocs.io) with [PyTorch](https://pytorch.org) · [matplotlib](https://matplotlib.org) · [FastAPI](https://fastapi.tiangolo.com) and [uvicorn](https://www.uvicorn.org) · [three.js](https://threejs.org) · [Docker](https://www.docker.com) · [Azure Container Apps](https://learn.microsoft.com/azure/container-apps/)

Project layout, file by file: [Code map](how-it-works.md#code-map).
