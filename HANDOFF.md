# Handoff: where we are

One page for whoever goes on with the work: a new chat, or a person. It says what is true **now**. Results and history are in the linked pages.

**Updated:** 30 December 2026, 15:27 (India)

## 1. Goal

**Finish House Fetch with a planner we trained ourselves.** A robot on wheels reads "bring the red block from the kitchen" and fetches the block. Today rules read the sentence. A trained model with 551 million parameters takes over once it has passed every check with 100% ([quality bar](ROADMAP.md#quality-bar-zero-failures)).

## 2. Where we are

| Work | State |
|---|---|
| **House Fetch, the robot** | Finished in simulation, every gate at 100% ([results](projects/house-fetch/docs/results.md)). [Online](https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io/) since 29 December 2026, with the rules. **In work:** the user tried it there; once it came back from the kitchen without a block, and it looks for the block place by place. It gets cameras on top, so it drives straight to the block |
| **House Fetch, the trained planner** | Passed all eight release checks and, with a safety net, **the joint test with the robot (J3): 1,444 of 1,444**. The safety net: what the model is less than 90% sure of, the rules read. **Next: the user connects House Fetch to it on Azure** (section 6) |
| **Vision-RL and ABCD** | Finished and online, no known problem open ([Vision-RL](projects/vision-rl-pickplace/README.md), [ABCD](projects/pickplace-abcd/README.md)) |
| **Yodha** | Online. The search in the vehicle manuals is off there until its storage is attached again ([limits](projects/telugu-voice-assistant/README.md#limits-and-next-steps)) |
| **Physical AI** | Stage 2 is done. Stage 1 waits for the lead's answers to [six questions](projects/pickplace-abcd/docs/stage1_decision_record.md). Nothing paid starts before them |
| **Grocery-store robot** | Not started. The user shares the plan first ([note](CLAUDE.md#next-project-after-house-fetch)) |

## 3. Files in work

- **Planner:** the repository `Robot_Brain_project` (internal), branch `K5-K6-model-reader`. It has its own `HANDOFF.md` with every detail of the training: read that one next. If the repository is not there, attach it.
- **Robot:** the results of J3 are in the pages of [`projects/house-fetch`](projects/house-fetch/README.md). After the switch, its `README.md`, `ROADMAP.md` and `docs/results.md` (the live demo) and the main README say which planner is online.

## 4. What changed last

- **30 December, afternoon:** J3 found 2 failures ([cause](projects/house-fetch/docs/failures.md#h56-read-right-but-not-sure-enough)). The user decided for the safety net, and with it J3 passed from 0 with new sentences ([results](projects/house-fetch/docs/results.md#the-joint-test-with-the-trained-planner-j3)).
- **30 December:** the trained planner passed every release check, and the user uploaded it to Hugging Face (tag `v3`). It runs on Azure as `planner-house`, still without the safety net, and is **not connected to House Fetch**. Also new: this page, the setup for Matt Pocock's skills ([how](docs/agents/issue-tracker.md)) and three rules for writing code ([rules](CLAUDE.md#before-writing-code)).
- **29 December:** House Fetch went online, 12 of 12 commands worked there ([#140](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pull/140)). It can ask a planner that only its neighbours on Azure can reach ([#139](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pull/139)).
- **27 December:** the joint test with the planner that reads with rules passed, 2,888 of 2,888 ([#138](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pull/138)).

## 5. Tried, and it failed: don't repeat it

Every fixed failure and its cause: [House Fetch](projects/house-fetch/docs/failures.md), [ABCD](projects/pickplace-abcd/docs/failures.md). The latest ones:

- **The trained model without the safety net** (planner commit `c420a9a`): J3 failed on 'please whatever cube you find from the main bedroom' and one more like it. The model reads such sentences right, but is not sure enough.
- **The joint test on a computer without a screen** hangs. It needs `apt-get install -y libegl1 libgl1-mesa-dri libegl-mesa0` and `MUJOCO_GL=egl`.
- **The simulator and the large model on one computer, side by side:** answers took up to 3.7 s, and after 5 s an answer counts as a failure. With lower priority for the simulator it was 1.1 s (`echo 10 > /proc/self/autogroup` in its shell).
- **Training again unchanged** and hoping that it passes. Every round needs a cause and a fix.

## 6. What comes next

1. **The robot goes straight to the block,** on the user's request of 30 December: find out why it came back empty, cameras on top, no more searching from place to place, at least 1,000 fetches in a row from 10 to 15 different places in each room. Then merge it (the user has said yes) and put the new version online together with step 2.
2. **The user updates `planner-house` on Azure and connects House Fetch to it** ([commands](projects/house-fetch/docs/web.md#azure)). Say first, again, how the planner reads sentences of real people: 697 of 717 right, and 1 wrong fetch.
3. **You test it online** and update the pages. Then you merge both pull requests with the user's OK: this one, and [Robot_Brain_project 7](https://github.com/SEVT-Logistics-Private-Limited/Robot_Brain_project/pull/7). The user adds the tag `planner-v3.1.0` there and deletes the two Hugging Face tokens.
4. **The grocery-store robot,** when its plan is there. A good moment for a fresh chat.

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
| `planner-house`, the trained planner | Azure, only reachable from our own apps | it stops by itself; nobody uses it yet |

## 9. Check this page before you trust it

It can be one step behind. If a branch in work has a newer `HANDOFF.md`, that one counts.

```bash
git fetch origin && git log --oneline -5 origin/main && git log -1 --format='HANDOFF.md: %cd' origin/main -- HANDOFF.md
```

```bash
gh api "repos/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pulls?state=open" --jq '.[] | "\(.number) \(.title) [\(.head.ref)]"'
```
