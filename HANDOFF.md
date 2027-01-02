# Handoff: where we are

One page for whoever goes on with the work: a new chat, or a person. It says what is true **now**. Results and history are in the linked pages.

**Updated:** 2 January 2027, 20:05 (India)

## 1. Goal

**Now: the farm robot.** In a simulated okra field it photographs and scores every plant that a typed sentence asks for, and sends the results to Farmora, our web app for farms ([plan](projects/farm-robot/docs/PLAN.md), [quality bar](ROADMAP.md#quality-bar-zero-failures)). House Fetch, whose robot it uses, is finished and online. The grocery-store robot comes later, as the user decided on 2 January 2027.

## 2. Where we are

| Work | State |
|---|---|
| **Farm robot** | R0 to R3 are done: the robot drives through the simulated okra field (1,200 of 1,200 drives without a failure), stops beside every plant that was asked for and takes two good photos of it (1,080 of 1,080 plants) ([results](projects/farm-robot/docs/results.md)). Next is R4, which plant it is: written, its big test comes now. F0 to F2 are merged in Farmora: demo farm, field robot, accept many at once. R6, half of R7 and the calculation of R11 are written and wait for their turn; agents build R5, R9, R10, M1, M2, F3 and F4 ([status](projects/farm-robot/ROADMAP.md)). We build the robot, Rekha builds the planner side. The plan is shortened [here](projects/farm-robot/docs/PLAN.md) and in full in `docs/farm-robot/` of `Twin-digital-app` (internal) |
| **House Fetch, the robot** | Finished: 24,523 of 24,523 release runs, 0 failures ([results](projects/house-fetch/docs/results.md)). [Online](https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io/) in its newest version (`v3`) since 31 December 2026: it drives straight to the block, faster than before, and gives clear answers when there is nothing to fetch. Tested there: 14 of 14 blocks fetched, and 96 of 96 checks passed in a real browser ([there](projects/house-fetch/docs/results.md#the-live-demo)). No known problem is open |
| **House Fetch, the trained planner** | Released as `planner-v3.1.0` and online since 30 December 2026: House Fetch asks it for every sentence. Tried there three times: 19 of 19, 25 of 25 and 25 of 25 sentences right. It passed its eight release checks and the joint test with the robot (J3), also with every new version of the robot. What it is less than 90% sure of, the rules read |
| **Vision-RL and ABCD** | Finished and online, no known problem open ([Vision-RL](projects/vision-rl-pickplace/README.md), [ABCD](projects/pickplace-abcd/README.md)) |
| **Yodha** | Online. The search in the vehicle manuals is off there until its storage is attached again ([limits](projects/telugu-voice-assistant/README.md#limits-and-next-steps)) |
| **Physical AI** | Stage 2 is done. Stage 1 waits for the lead's answers to [six questions](projects/pickplace-abcd/docs/stage1_decision_record.md). Nothing paid starts before them |
| **Grocery-store robot** | Later, after the farm robot. The user shares the plan first ([note](CLAUDE.md#next-project-after-the-farm-robot)) |

## 3. Files in work

The farm robot, in [`projects/farm-robot`](projects/farm-robot/CLAUDE.md). Where its [design page](projects/farm-robot/docs/design.md) differs from the plan, the design page counts. The finished robot is in [`projects/house-fetch`](projects/house-fetch/README.md). The planner is in the repository `Robot_Brain_project` (internal), which has its own `HANDOFF.md`; if it is not there, attach it.

## 4. What changed last

- **2 January, evening:** the user asked to split the work so that it goes faster. Long tests now run on up to 20 GitHub computers at once, and agents prepare the next steps in copies of their own. They never push or merge.
- **2 January, R3:** two photos of every plant, checked and measured, in three kinds of light.
- **2 January, R2:** driving the lanes. Gate G1 failed three times on rare patterns of covered floor markers, and then passed ([failures A6, A9 and A10](projects/farm-robot/docs/failures.md)). Two numbers of the plan changed: floor markers every 70 cm instead of 1.2 m, and a safe stop after 1.75 m without one instead of 3 m ([B12](projects/farm-robot/docs/design.md#found-while-building)). The user knows.
- **2 January, R0 and R1:** the set-up, and the field with plants, labels, floor markers and the tray. J1: the user approved Plan Spec v4 as it is and decided not to wait for anyone else.
- **2 January, before that:** the user shared the plan of the farm robot. The agreement with the planner (`spec_v4`) passes its checks, and Farmora's own tests pass with the plan's two files. Nine points did not fit the code; they stand at the top of the [plan](projects/farm-robot/docs/PLAN.md). Then seven reviewers checked the design. The idea holds; what changes for the robot is on its [design page](projects/farm-robot/docs/design.md), for Farmora in `docs/farm-robot/concepts_brief.md` of `Twin-digital-app`. The user decided that the order of the plan stays, and that the robot's few calls to Farmora may be visible here. Keys, real photos and everything else of Farmora never.
- **31 December, night:** the user put the newest version of House Fetch online, and it was tested there ([results](projects/house-fetch/docs/results.md#the-live-demo)). Then the user deleted the two Hugging Face tokens. Nothing that runs needs one.

## 5. Tried, and it failed: don't repeat it

Every fixed failure and its cause: [House Fetch](projects/house-fetch/docs/failures.md), [ABCD](projects/pickplace-abcd/docs/failures.md). The latest ones:

- **A full gate on one computer:** gate G1 took 4 hours here. In 20 parts on GitHub it takes minutes and costs nothing ([how](projects/farm-robot/README.md#run-it)).
- **Release tests before the user had tried it:** House Fetch had passed them all when the user tried it online and wanted it to drive straight to the block, then faster, with clear answers. Each time everything ran again. For the farm robot the user was offered to try a small version before the long tests, and decided for the order of the plan.
- **`cd` to the project in a new Cloud Shell session:** there are no files from the last one. Get the project first, with the first command [here](projects/house-fetch/docs/web.md#azure).
- **The trained model without the safety net** (planner commit `c420a9a`): J3 failed on 'please whatever cube you find from the main bedroom' and one more like it. The model reads such sentences right, but is not sure enough.
- **The joint test on a computer without a screen** hangs. It needs `apt-get install -y libegl1 libgl1-mesa-dri libegl-mesa0` and `MUJOCO_GL=egl`.
- **The simulator and the large model on one computer, side by side:** answers took up to 3.7 s, and after 5 s an answer counts as a failure. With lower priority for the simulator it was 1.1 s (`echo 10 > /proc/self/autogroup` in its shell).
- **Training again unchanged** and hoping that it passes. Every round needs a cause and a fix.

## 6. What comes next

**The farm robot**, in this order:

1. R4: its part of gate G2 (`scripts/verify_labels.py`), then merge, then R5 and so on. Steps are tested and merged one after the other, in the order of the [roadmap](projects/farm-robot/ROADMAP.md).
2. Rekha needs the same agreement files as `projects/farm-robot/src/farm_robot/planning/spec_v4` here (compare `SHA256SUMS`). Nobody changes them alone.
3. Before any work in Farmora, read `CLAUDE.md` and `docs/farm-robot/README.md` in `Twin-digital-app`. Every merge there goes live at once: new branch from the newest `main`, green tests, and watch the deployment.
4. Real okra photos are only needed for Rekha's image analysis. The user can't take any now and asked for free ones from the web. Found so far: one set of leaf photos with an open licence ([OkraDiseaseNet](https://huggingface.co/datasets/Project-AgML/OkraDiseaseNet_disease_classification), CC BY 4.0), without the yellow vein disease. No photos of whole plants yet.

**Can wait:**

- The dependency updates [#104](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pull/104) and [#135](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pull/135), both for the Vision-RL server. The user has not decided about them, so don't merge them. A good moment is just before Vision-RL is deployed again; then test its page once.
- The "Go to" buttons of House Fetch answer after up to 0.8 s, because the robot plans the whole way first ([H65](projects/house-fetch/docs/failures.md#h65-silence-taken-for-the-end-of-a-drive)). An earlier answer would mean all tests by hand again. The user has not decided.
- GitHub's security notice about KaTeX (low). It is a part of the tool that checks our diagrams on GitHub, not of any live page. The fix needs a new major version of Mermaid there.

## 7. Rules of the user

- **Ask first** before anything new starts, and before every merge, deployment or cost. Exception since 2 January 2027: steps of the farm robot's plan in this repository start without asking, and are merged without asking once their test has passed with 0 failures and GitHub is green. The same holds for the plan's steps in Farmora. Costs and every other deployment always need an OK.
- **Divide the work among agents** wherever it makes things faster, as many as the computer can carry. No need to ask.
- **The user runs everything on Colab and Azure.** You prepare it, check it first and read the result.
- **No tokens or passwords** in the chat, in code or in pull requests.
- **Don't disturb the live pages.** Before a test there, check that nobody is connected.
- **Report as measured.** Never round up, and say openly what was not tested.
- **Short, simple answers.** A list, without extra text.

## 8. Running outside the chat

| What | Where | Until |
|---|---|---|
| Live pages | Azure | always. The robot pages stop by themselves when nobody uses them |
| `planner-house`, the trained planner | Azure, only reachable from our own apps | always; it runs, and costs, only while House Fetch has visitors |

## 9. Check this page before you trust it

It can be one step behind. If a branch in work has a newer `HANDOFF.md`, that one counts.

```bash
git fetch origin && git log --oneline -5 origin/main && git log -1 --format='HANDOFF.md: %cd' origin/main -- HANDOFF.md
```

```bash
gh api "repos/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pulls?state=open" --jq '.[] | "\(.number) \(.title) [\(.head.ref)]"'
```
