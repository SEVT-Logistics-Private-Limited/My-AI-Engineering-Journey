# Handoff: where we are

One page for whoever goes on with the work: a new chat, or a person. It says what is true **now**. Results and history are in the linked pages.

**Updated:** 30 December 2026, 17:29 (India)

## 1. Goal

**Finish House Fetch with a planner we trained ourselves.** A robot on wheels reads "bring the red block from the kitchen" and fetches the block. The planner, our model with 551 million parameters, reads the sentences online since 30 December 2026. What is left: test the newest version of the robot, merge it and put it online, and merge the planner ([quality bar](ROADMAP.md#quality-bar-zero-failures)).

## 2. Where we are

| Work | State |
|---|---|
| **House Fetch, the robot** | Finished in simulation, every gate at 100% ([results](projects/house-fetch/docs/results.md)). New on 30 December 2026, on the user's request: cameras on the ceilings, so it **drives straight to the block** and says at once when a room is empty ([why](projects/house-fetch/docs/failures.md#h57-a-trip-for-nothing)). **In work:** all its release tests run again (section 6). [Online](https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io/) is still the version before it |
| **House Fetch, the trained planner** | Online since 30 December 2026, House Fetch asks it for every sentence. Tried there: 19 of 19 sentences right. It passed its eight release checks and the joint test with the robot (J3), also with the new version of the robot. What it is less than 90% sure of, the rules read |
| **Vision-RL and ABCD** | Finished and online, no known problem open ([Vision-RL](projects/vision-rl-pickplace/README.md), [ABCD](projects/pickplace-abcd/README.md)) |
| **Yodha** | Online. The search in the vehicle manuals is off there until its storage is attached again ([limits](projects/telugu-voice-assistant/README.md#limits-and-next-steps)) |
| **Physical AI** | Stage 2 is done. Stage 1 waits for the lead's answers to [six questions](projects/pickplace-abcd/docs/stage1_decision_record.md). Nothing paid starts before them |
| **Grocery-store robot** | Not started. The user shares the plan first ([note](CLAUDE.md#next-project-after-house-fetch)) |

## 3. Files in work

- **Robot:** [`projects/house-fetch`](projects/house-fetch/README.md). How it finds a block: `src/house_fetch/find.py` (`from_above`), `src/house_fetch/executor.py`.
- **Planner:** the repository `Robot_Brain_project` (internal), branch `K5-K6-model-reader`. It has its own `HANDOFF.md`. If the repository is not there, attach it.

## 4. What changed last

- **30 December, evening:** the robot got cameras on the ceilings (commit `7ad9a36`). The user had tried it online: once it came back from the kitchen with nothing, and it always looked at one place after the other. Now it knows before it sets off.
- **30 December, afternoon:** the user connected House Fetch to the trained planner on Azure, and it was tested there ([results](projects/house-fetch/docs/results.md#the-live-demo)). Before that J3 had found 2 failures ([cause](projects/house-fetch/docs/failures.md#h56-read-right-but-not-sure-enough)); the user decided for the safety net, and J3 passed from 0.
- **30 December:** this page, the setup for Matt Pocock's skills ([how](docs/agents/issue-tracker.md)) and three rules for writing code ([rules](CLAUDE.md#before-writing-code)).

## 5. Tried, and it failed: don't repeat it

Every fixed failure and its cause: [House Fetch](projects/house-fetch/docs/failures.md), [ABCD](projects/pickplace-abcd/docs/failures.md). The latest ones:

- **The trained model without the safety net** (planner commit `c420a9a`): J3 failed on 'please whatever cube you find from the main bedroom' and one more like it. The model reads such sentences right, but is not sure enough.
- **The joint test on a computer without a screen** hangs. It needs `apt-get install -y libegl1 libgl1-mesa-dri libegl-mesa0` and `MUJOCO_GL=egl`.
- **The simulator and the large model on one computer, side by side:** answers took up to 3.7 s, and after 5 s an answer counts as a failure. With lower priority for the simulator it was 1.1 s (`echo 10 > /proc/self/autogroup` in its shell).
- **Training again unchanged** and hoping that it passes. Every round needs a cause and a fix.

## 6. What comes next

1. **Merge [pull request 144](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pull/144)** when every test has passed: the user has said yes. All gates (22,479 runs) and J3 with the new robot (1,444 runs) have passed, without a failure. The web demo with 10 visitors runs in the chat's own computer; its numbers go into `docs/results.md` first.
2. **The user puts the new robot online,** in Azure Cloud Shell: `git pull`, then `TAG=v2 deploy/deploy_house.sh update` ([commands](projects/house-fetch/docs/web.md#azure)). The link to the planner stays.
3. **You test it online** (first check that nobody is connected) and update the pages.
4. **Merge the planner's pull request,** [Robot_Brain_project 7](https://github.com/SEVT-Logistics-Private-Limited/Robot_Brain_project/pull/7), with a merge commit, as soon as its checks are green: J3 with the new robot has passed, and the user has said yes. Then the user adds the tag `planner-v3.1.0` there and deletes the two Hugging Face tokens.
5. **The robot drives faster,** as the user decided on 30 December: 0.8 instead of 0.5 m/s, and 0.5 instead of 0.3 with a block (`limits.py`). A pull request of its own, once the version with the cameras is online. It changes limits of the plan, so every gate runs again. In 60 practice runs all were right, 60 s instead of 68 s on average.
6. **The grocery-store robot,** when its plan is there. A good moment for a fresh chat.

**Can wait:**

- The dependency updates [#104](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pull/104), [#135](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pull/135) and [#136](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pull/136). The user has not decided about them, so don't merge them.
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
