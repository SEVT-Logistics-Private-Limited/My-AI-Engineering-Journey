# Concepts and libraries

[← Project README](../README.md) · [Results](results.md) · [How it works](how-it-works.md) · [Engineering challenges](engineering-challenges.md) · [Remote control](remote-control.md)

## Concept notes this project applies

This project applies **16 of the 34 topics** in the repository's [concept notes](../../../docs/README.md) (VLA partly). Each note has a **"Vision-RL Pick-and-Place"** part in its "In our project" section, with the numbers and links to the code. Topics not listed here (text, RAG, classic ML algorithms, prompting, tokenization) are not used by this project.

| # | Topic | Used | How it is used here |
|---|---|---|---|
| 1 | [CPU](../../../docs/01-cpu.md#vision-rl-pick-and-place) | Yes | Everything runs on CPUs, with no GPU anywhere: physics at 240 Hz, the pick policy trains in 18 minutes on a 4-core CPU, and the live demo runs the policies as small numpy networks |
| 2 | [GPU](../../../docs/02-gpu.md#vision-rl-pick-and-place) | Not needed | The policies are small and SAC learns from few simulated steps, so a GPU would not speed anything up |
| 4 | [Image](../../../docs/04-image.md#vision-rl-pick-and-place) | Yes | An overhead RGB-D camera (320×240) gives a colour and a depth image every control step; OpenCV finds the red cube by colour and the depth image turns its pixel into a 3D position (1.8 mm error) |
| 5 | [Image Resolution](../../../docs/05-image-resolution.md#vision-rl-pick-and-place) | Yes | Each resolution is a detail-vs-speed choice: 320×240 for perception (about 2.3 mm per pixel, the cube is about 17 px wide), 480×360 for the video fallback |
| 6 | [Video](../../../docs/06-video.md#vision-rl-pick-and-place) | Yes | The live page shows the simulation as a 3D scene drawn in the browser (about 21 KB/s), or as a JPEG video stream when WebGL is not available (about 119 KB/s) |
| 7 | [Frame](../../../docs/07-frame.md#vision-rl-pick-and-place) | Yes | Perception works on one camera frame per control step; the state estimator carries the cube's position across frames when the arm hides it |
| 8 | [FPS](../../../docs/08-fps.md#vision-rl-pick-and-place) | Yes | Several rates, each chosen for its job: physics 240 Hz, control and state messages 24 Hz, video fallback 12 fps, camera inset up to 6 fps |
| 9 | [NLP](../../../docs/09-nlp.md#vision-rl-pick-and-place) | Yes | Typed instructions become a plan in a tiny fixed language (`FIND → PICK → PLACE → END`) that the arm carries out |
| 10 | [VLM](../../../docs/10-vlm.md#vision-rl-pick-and-place) | Not yet | A colour rule finds one red cube under fixed lighting; learned detection for cluttered scenes is on the roadmap |
| 11 | [VLA](../../../docs/11-vla.md#vision-rl-pick-and-place) | Partly | Vision and action are built: camera → learned policy → arm. The language part is a planner behind a fixed [plan format](instructions.md): instructions become `FIND`/`PICK`/`PLACE` plans that the learned skills carry out. Live, the planner is a trained [551M-parameter Transformer](https://github.com/SEVT-Logistics-Private-Limited/Robot_Planner_v2-500M-Parameter-Version) (a rule-based stand-in answers if it is down), attached through the same API |
| 12 | [LLM](../../../docs/12-llm.md#vision-rl-pick-and-place) | Yes | The planner is a trained 551M-parameter language model running as its own service; a built-in rule planner answers if it does not reply within 5 s |
| 13 | [ROS](../../../docs/13-ros.md#vision-rl-pick-and-place) | Not yet | Runs as one Python program in simulation; each part maps to a ROS 2 node, the planned step toward a real robot |
| 15 | [API](../../../docs/15-api.md#vision-rl-pick-and-place) | Yes | A WebSocket API streams states to the live page and takes controls back; a REST call (`POST /plan`) asks the planner for a plan |
| 16 | [FastAPI](../../../docs/16-fastapi.md#vision-rl-pick-and-place) | Yes | The live server is a FastAPI app under uvicorn in Docker on Azure: `/healthz`, the `/ws` WebSocket and the static page |
| 17 | [ML](../../../docs/17-ml.md#vision-rl-pick-and-place) | Yes | Rule-based and learned controllers side by side on the same 100 held-out tests: baseline 100% (3.2 mm), learned pick + planned place 100% (4.4 mm), fully learned 98% (12.8 mm) |
| 21 | [Reinforcement Learning](../../../docs/21-reinforcement-learning.md#vision-rl-pick-and-place) | Yes | The core of the pick: a SAC policy learns to reach, grasp and lift the cube by trial and error, guided by rewards and penalties |
| 30 | [DL](../../../docs/30-dl.md#vision-rl-pick-and-place) | Yes | The policies are small neural networks (two layers of 256) trained in batches of 256 with backpropagation and the Adam optimizer |
| 31 | [Transformers](../../../docs/31-transformers.md#vision-rl-pick-and-place) | Yes | The planner is a 551M-parameter Transformer, built in its own repository and attached as a service |
| 33 | [Hallucination](../../../docs/33-hallucination.md#vision-rl-pick-and-place) | Yes | A plan from the planner model is never trusted blindly: a closed vocabulary, a schema check, and scene and step-order checks run before the arm moves; a failed plan falls back to the rule planner or gives a clear error |

## Built with

[PyBullet](https://pybullet.org) physics and its Franka Panda model · [OpenCV](https://opencv.org) · [Gymnasium](https://gymnasium.farama.org) · [Stable-Baselines3](https://stable-baselines3.readthedocs.io) with [PyTorch](https://pytorch.org) · [matplotlib](https://matplotlib.org) · [FastAPI](https://fastapi.tiangolo.com) and [uvicorn](https://www.uvicorn.org) · [three.js](https://threejs.org) · [Docker](https://www.docker.com) · [Azure Container Apps](https://learn.microsoft.com/azure/container-apps/)

Project layout, file by file: [Code map](how-it-works.md#code-map).
