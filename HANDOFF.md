# Handoff: where we are

One page for whoever goes on with the work: a new chat, or a person. It says what is true **now**. Results and history are in the linked pages.

**Updated:** 31 December 2026, 10:46 (India)

## 1. Goal

**House Fetch is finished and online.** A robot on wheels reads "bring the red block from the kitchen" and fetches the block. The planner that reads the sentences is our own model with 551 million parameters. **Next: the grocery-store robot.** The user brings its plan into a fresh chat ([quality bar](ROADMAP.md#quality-bar-zero-failures)).

## 2. Where we are

| Work | State |
|---|---|
| **House Fetch, the robot** | **Project completed.** 24,523 of 24,523 release runs, 0 failures ([results](projects/house-fetch/docs/results.md)). [Online](https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io/) in its newest version (`v3`) since 31 December 2026: it drives straight to the block, faster than before, and gives clear answers when there is nothing to fetch. Tested there: 14 of 14 blocks fetched, and 96 of 96 checks passed in a real browser ([there](projects/house-fetch/docs/results.md#the-live-demo)). No known problem is open |
| **House Fetch, the trained planner** | Released as `planner-v3.1.0` and online since 30 December 2026: House Fetch asks it for every sentence. Tried there three times: 19 of 19, 25 of 25 and 25 of 25 sentences right. It passed its eight release checks and the joint test with the robot (J3), also with every new version of the robot. What it is less than 90% sure of, the rules read |
| **Vision-RL and ABCD** | Finished and online, no known problem open ([Vision-RL](projects/vision-rl-pickplace/README.md), [ABCD](projects/pickplace-abcd/README.md)) |
| **Yodha** | Online. The search in the vehicle manuals is off there until its storage is attached again ([limits](projects/telugu-voice-assistant/README.md#limits-and-next-steps)) |
| **Physical AI** | Stage 2 is done. Stage 1 waits for the lead's answers to [six questions](projects/pickplace-abcd/docs/stage1_decision_record.md). Nothing paid starts before them |
| **Grocery-store robot** | Not started. The user shares the plan first ([note](CLAUDE.md#next-project-after-house-fetch)) |

## 3. Files in work

None. The robot is in [`projects/house-fetch`](projects/house-fetch/README.md). The planner is in the repository `Robot_Brain_project` (internal), which has its own `HANDOFF.md`; if it is not there, attach it.

## 4. What changed last

- **31 December, night:** the user put the newest version of House Fetch online, and it was tested there ([results](projects/house-fetch/docs/results.md#the-live-demo)). Then the user deleted the two Hugging Face tokens. Nothing that runs needs one.
- **31 December, night:** as the user asked, `Robot_Brain_project` got a main page like the one here, and all six Colab notebooks of the training rounds with a guide.
- **30 December, night** ([#145](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pull/145)):
   - The robot drives 0.8 instead of 0.5 m/s, and 0.5 instead of 0.3 with a block. A fetch takes 60 s instead of 68 s.
   - Asked for what it has fetched already, it says so, and what is left, right under the text field, with a Reset button beside it.
   - Both READMEs, as the user asked: the one of House Fetch is built like those of Vision-RL and ABCD, the main one has the new values. Both say that our model was [trained in five rounds on Colab](projects/house-fetch/README.md#the-planner-trained-on-colab).
   - On the way eight weak points came up, four of the robot or its answers and four of the tests themselves ([H58 to H65](projects/house-fetch/docs/failures.md#h58-it-gave-up-although-it-knew-its-place-again)). All are fixed, and then everything passed from 0 on new seeds.
- **30 December, evening:** the robot got cameras on the ceilings. The user had tried it online, and once it came back from the kitchen with nothing ([why](projects/house-fetch/docs/failures.md#h57-a-trip-for-nothing)).
- **30 December, afternoon:** the user connected House Fetch to the trained planner on Azure. Before that J3 had found 2 failures ([cause](projects/house-fetch/docs/failures.md#h56-read-right-but-not-sure-enough)); the user decided for the safety net, and J3 passed from 0.

## 5. Tried, and it failed: don't repeat it

Every fixed failure and its cause: [House Fetch](projects/house-fetch/docs/failures.md), [ABCD](projects/pickplace-abcd/docs/failures.md). The latest ones:

- **Release tests before the user had tried it:** House Fetch had passed them all when the user tried it online and wanted it to drive straight to the block, then faster, with clear answers. Each time everything ran again. Next time the user tries a practice version first.
- **`cd` to the project in a new Cloud Shell session:** there are no files from the last one. Get the project first, with the first command [here](projects/house-fetch/docs/web.md#azure).
- **The trained model without the safety net** (planner commit `c420a9a`): J3 failed on 'please whatever cube you find from the main bedroom' and one more like it. The model reads such sentences right, but is not sure enough.
- **The joint test on a computer without a screen** hangs. It needs `apt-get install -y libegl1 libgl1-mesa-dri libegl-mesa0` and `MUJOCO_GL=egl`.
- **The simulator and the large model on one computer, side by side:** answers took up to 3.7 s, and after 5 s an answer counts as a failure. With lower priority for the simulator it was 1.1 s (`echo 10 > /proc/self/autogroup` in its shell).
- **Training again unchanged** and hoping that it passes. Every round needs a cause and a fix.

## 6. What comes next

**The grocery-store robot.** The user shares the plan in a fresh chat. Then, in this order:

1. Read it, and check it against this repository and the lead's direction. Tell the user about gaps ([rules](CLAUDE.md#new-projects-one-plan-one-folder)).
2. It is a large new design: before any code, suggest that the user runs `/egm:egm-brainstorm` ([rules](CLAUDE.md#before-writing-code)).
3. After the user's go: its own folder in `projects/`, phase by phase, each with its gate.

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
