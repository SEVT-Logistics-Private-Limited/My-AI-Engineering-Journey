# Handoff: where we are

One page for whoever goes on with the work: a new chat, or a person. It says what is true **now**. Results and history are in the linked pages.

**Updated:** 2 January 2027, 09:54 (India)

## 1. Goal

**Now: the farm robot.** In a simulated okra field it photographs and scores every plant that a typed sentence asks for, and sends the results to Farmora, our web app for farms ([plan](projects/farm-robot/docs/PLAN.md), [quality bar](ROADMAP.md#quality-bar-zero-failures)). House Fetch, whose robot it uses, is finished and online. The grocery-store robot comes later, as the user decided on 2 January 2027.

## 2. Where we are

| Work | State |
|---|---|
| **Farm robot** | R0 is done: the project is set up in [`projects/farm-robot`](projects/farm-robot/README.md), with the agreement with the planner, tests, a guard and its own workflow. Next is R1, the field ([status](projects/farm-robot/ROADMAP.md)). We build the robot, Rekha builds the planner side. The plan is shortened [here](projects/farm-robot/docs/PLAN.md) and in full in `docs/farm-robot/` of `Twin-digital-app` (internal) |
| **House Fetch, the robot** | Finished: 24,523 of 24,523 release runs, 0 failures ([results](projects/house-fetch/docs/results.md)). [Online](https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io/) in its newest version (`v3`) since 31 December 2026: it drives straight to the block, faster than before, and gives clear answers when there is nothing to fetch. Tested there: 14 of 14 blocks fetched, and 96 of 96 checks passed in a real browser ([there](projects/house-fetch/docs/results.md#the-live-demo)). No known problem is open |
| **House Fetch, the trained planner** | Released as `planner-v3.1.0` and online since 30 December 2026: House Fetch asks it for every sentence. Tried there three times: 19 of 19, 25 of 25 and 25 of 25 sentences right. It passed its eight release checks and the joint test with the robot (J3), also with every new version of the robot. What it is less than 90% sure of, the rules read |
| **Vision-RL and ABCD** | Finished and online, no known problem open ([Vision-RL](projects/vision-rl-pickplace/README.md), [ABCD](projects/pickplace-abcd/README.md)) |
| **Yodha** | Online. The search in the vehicle manuals is off there until its storage is attached again ([limits](projects/telugu-voice-assistant/README.md#limits-and-next-steps)) |
| **Physical AI** | Stage 2 is done. Stage 1 waits for the lead's answers to [six questions](projects/pickplace-abcd/docs/stage1_decision_record.md). Nothing paid starts before them |
| **Grocery-store robot** | Later, after the farm robot. The user shares the plan first ([note](CLAUDE.md#next-project-after-the-farm-robot)) |

## 3. Files in work

The farm robot, in [`projects/farm-robot`](projects/farm-robot/CLAUDE.md). Where its [design page](projects/farm-robot/docs/design.md) differs from the plan, the design page counts. The finished robot is in [`projects/house-fetch`](projects/house-fetch/README.md). The planner is in the repository `Robot_Brain_project` (internal), which has its own `HANDOFF.md`; if it is not there, attach it.

## 4. What changed last

- **2 January, R0:** the set-up of the farm robot. Its 15 tests pass, one of them drives House Fetch's robot one metre from there. J1: the user approved Plan Spec v4 as it is and decided not to wait for anyone else.
- **2 January, before that:** the user shared the plan of the farm robot. The agreement with the planner (`spec_v4`) passes its checks, and Farmora's own tests pass with the plan's two files. Nine points did not fit the code; they stand at the top of the [plan](projects/farm-robot/docs/PLAN.md). Then seven reviewers checked the design. The idea holds; what changes for the robot is on its [design page](projects/farm-robot/docs/design.md), for Farmora in `docs/farm-robot/concepts_brief.md` of `Twin-digital-app`. The user decided that the order of the plan stays, and that the robot's few calls to Farmora may be visible here. Keys, real photos and everything else of Farmora never.
- **31 December, night:** the user put the newest version of House Fetch online, and it was tested there ([results](projects/house-fetch/docs/results.md#the-live-demo)). Then the user deleted the two Hugging Face tokens. Nothing that runs needs one.
- **31 December, night:** as the user asked, `Robot_Brain_project` got a main page like the one here, and all six Colab notebooks of the training rounds with a guide.
- **30 December, night** ([#145](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pull/145)):
   - The robot drives 0.8 instead of 0.5 m/s, and 0.5 instead of 0.3 with a block. A fetch takes 60 s instead of 68 s.
   - Asked for what it has fetched already, it says so, and what is left, right under the text field, with a Reset button beside it.
   - On the way eight weak points came up, four of the robot or its answers and four of the tests themselves ([H58 to H65](projects/house-fetch/docs/failures.md#h58-it-gave-up-although-it-knew-its-place-again)). All are fixed, and then everything passed from 0 on new seeds.
- **30 December, evening:** the robot got cameras on the ceilings. The user had tried it online, and once it came back from the kitchen with nothing ([why](projects/house-fetch/docs/failures.md#h57-a-trip-for-nothing)).
- **30 December, afternoon:** the user connected House Fetch to the trained planner on Azure. Before that J3 had found 2 failures ([cause](projects/house-fetch/docs/failures.md#h56-read-right-but-not-sure-enough)); the user decided for the safety net, and J3 passed from 0.

## 5. Tried, and it failed: don't repeat it

Every fixed failure and its cause: [House Fetch](projects/house-fetch/docs/failures.md), [ABCD](projects/pickplace-abcd/docs/failures.md). The latest ones:

- **Release tests before the user had tried it:** House Fetch had passed them all when the user tried it online and wanted it to drive straight to the block, then faster, with clear answers. Each time everything ran again. For the farm robot the user was offered to try a small version before the long tests, and decided for the order of the plan.
- **`cd` to the project in a new Cloud Shell session:** there are no files from the last one. Get the project first, with the first command [here](projects/house-fetch/docs/web.md#azure).
- **The trained model without the safety net** (planner commit `c420a9a`): J3 failed on 'please whatever cube you find from the main bedroom' and one more like it. The model reads such sentences right, but is not sure enough.
- **The joint test on a computer without a screen** hangs. It needs `apt-get install -y libegl1 libgl1-mesa-dri libegl-mesa0` and `MUJOCO_GL=egl`.
- **The simulator and the large model on one computer, side by side:** answers took up to 3.7 s, and after 5 s an answer counts as a failure. With lower priority for the simulator it was 1.1 s (`echo 10 > /proc/self/autogroup` in its shell).
- **Training again unchanged** and hoping that it passes. Every round needs a cause and a fix.

## 6. What comes next

**The farm robot**, in this order:

1. R1, the field, after the user's go. One task at a time, in the order of the [roadmap](projects/farm-robot/ROADMAP.md); stop after each and show the result.
2. Rekha needs the same agreement files as `projects/farm-robot/src/farm_robot/planning/spec_v4` here (compare `SHA256SUMS`). Nobody changes them alone.
3. Before any work in Farmora, read `CLAUDE.md` and `docs/farm-robot/README.md` in `Twin-digital-app`; until its pull request 11 is merged, both are only on that branch. Never merge there without the user's OK.

**Can wait:**

- The dependency updates [#104](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pull/104) and [#135](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pull/135), both for the Vision-RL server. The user has not decided about them, so don't merge them. A good moment is just before Vision-RL is deployed again; then test its page once.
- The "Go to" buttons of House Fetch answer after up to 0.8 s, because the robot plans the whole way first ([H65](projects/house-fetch/docs/failures.md#h65-silence-taken-for-the-end-of-a-drive)). An earlier answer would mean all tests by hand again. The user has not decided.
- GitHub's security notice about KaTeX (low). It is a part of the tool that checks our diagrams on GitHub, not of any live page. The fix needs a new major version of Mermaid there.

## 7. Rules of the user

- **Ask first** before anything new starts, and before every merge, deployment or cost.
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
