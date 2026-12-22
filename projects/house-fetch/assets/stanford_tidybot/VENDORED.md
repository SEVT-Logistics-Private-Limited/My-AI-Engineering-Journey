# Where this model comes from

Copied unchanged from [google-deepmind/mujoco_menagerie](https://github.com/google-deepmind/mujoco_menagerie), commit
`c78175e250ba36b0c131b8886bdce64eb77bb22a` (tag `v2026.12.0`), folder `stanford_tidybot/`.

Left out: `README.md` ([read it there](https://github.com/google-deepmind/mujoco_menagerie/tree/c78175e250ba36b0c131b8886bdce64eb77bb22a/stanford_tidybot)) and its two pictures,
`base.xml`, the two scene files and `bracelet_no_vision_link.stl`. `tidybot.xml` uses none of them.

| Part | Licence |
|---|---|
| TidyBot base | [MIT](LICENSE) |
| Kinova Gen3 arm | [BSD-3-Clause](LICENSE.kinova_gen3) (from `kinova_gen3/` at the same commit) |
| Robotiq 2F-85 gripper | [BSD-2-Clause](LICENSE.robotiq_2f85) (from `robotiq_2f85/` at the same commit) |

Never edit these files. Changes the simulation needs are made in `src/house_fetch/world.py` when the model is built.

Its authors ask to cite: Wu et al., *TidyBot: Personalized Robot Assistance with Large Language Models*, Autonomous Robots, 2023.
