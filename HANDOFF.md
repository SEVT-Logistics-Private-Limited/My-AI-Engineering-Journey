# Handoff: where we are

One page for whoever goes on with the work: a new chat, or a person. It says what is true **now**. Results and history are in the linked pages.

**Updated:** 30 December 2026, 23:43 (India)

## 1. Goal

**Finish House Fetch with a planner we trained ourselves.** A robot on wheels reads "bring the red block from the kitchen" and fetches the block. The planner, our model with 551 million parameters, reads the sentences online since 30 December 2026. What is left: let the robot drive faster ([quality bar](ROADMAP.md#quality-bar-zero-failures)).

## 2. Where we are

| Work | State |
|---|---|
| **House Fetch, the robot** | Finished in simulation, every gate at 100% ([results](projects/house-fetch/docs/results.md)). [Online](https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io/) since 30 December 2026 with cameras on the ceilings: it **drives straight to the block** and says at once when a room is empty ([why](projects/house-fetch/docs/failures.md#h57-a-trip-for-nothing)). Tested there: 12 of 12 blocks fetched. **In work: it drives faster and answers more clearly** ([#145](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pull/145), section 6) |
| **House Fetch, the trained planner** | Released as `planner-v3.1.0` and online since 30 December 2026: House Fetch asks it for every sentence. Tried there twice: 19 of 19 and 25 of 25 sentences right. It passed its eight release checks and the joint test with the robot (J3), also with the new version of the robot. What it is less than 90% sure of, the rules read |
| **Vision-RL and ABCD** | Finished and online, no known problem open ([Vision-RL](projects/vision-rl-pickplace/README.md), [ABCD](projects/pickplace-abcd/README.md)) |
| **Yodha** | Online. The search in the vehicle manuals is off there until its storage is attached again ([limits](projects/telugu-voice-assistant/README.md#limits-and-next-steps)) |
| **Physical AI** | Stage 2 is done. Stage 1 waits for the lead's answers to [six questions](projects/pickplace-abcd/docs/stage1_decision_record.md). Nothing paid starts before them |
| **Grocery-store robot** | Not started. The user shares the plan first ([note](CLAUDE.md#next-project-after-house-fetch)) |

## 3. Files in work

- **Robot:** [`projects/house-fetch`](projects/house-fetch/README.md), branch `claude/charming-cray-krgd36`. The faster driving: `limits.py`, `base.py` and `where.py` in `src/house_fetch/`. The answers: `executor.py` there and `app.js` in `web/`. The difficult visitor: `tester.py`.
- **Planner:** finished and merged in the repository `Robot_Brain_project` (internal), which has its own `HANDOFF.md`. If the repository is not there, attach it.

## 4. What changed last

- **30 December, night:** both READMEs, as the user asked ([#145](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pull/145)). The one of House Fetch is now built like those of Vision-RL and ABCD; the main one has the new values. Both say that our model was [trained in five rounds on Colab](projects/house-fetch/README.md#the-planner-trained-on-colab).
- **30 December, evening:** the robot got cameras on the ceilings. The user had tried it online: once it came back from the kitchen with nothing, and it always looked at one place after the other. Now it knows before it sets off. All gates ran again from 0 on new seeds, with 15 places in each room. The user put it online as `v2`, and it was tested there ([results](projects/house-fetch/docs/results.md#the-live-demo)).
- **30 December, afternoon:** the user connected House Fetch to the trained planner on Azure, and it was tested there ([results](projects/house-fetch/docs/results.md#the-live-demo)). Before that J3 had found 2 failures ([cause](projects/house-fetch/docs/failures.md#h56-read-right-but-not-sure-enough)); the user decided for the safety net, and J3 passed from 0.
- **30 December:** this page, the setup for Matt Pocock's skills ([how](docs/agents/issue-tracker.md)) and three rules for writing code ([rules](CLAUDE.md#before-writing-code)).

## 5. Tried, and it failed: don't repeat it

Every fixed failure and its cause: [House Fetch](projects/house-fetch/docs/failures.md), [ABCD](projects/pickplace-abcd/docs/failures.md). The latest ones:

- **The trained model without the safety net** (planner commit `c420a9a`): J3 failed on 'please whatever cube you find from the main bedroom' and one more like it. The model reads such sentences right, but is not sure enough.
- **The joint test on a computer without a screen** hangs. It needs `apt-get install -y libegl1 libgl1-mesa-dri libegl-mesa0` and `MUJOCO_GL=egl`.
- **The simulator and the large model on one computer, side by side:** answers took up to 3.7 s, and after 5 s an answer counts as a failure. With lower priority for the simulator it was 1.1 s (`echo 10 > /proc/self/autogroup` in its shell).
- **Training again unchanged** and hoping that it passes. Every round needs a cause and a fix.

## 6. What comes next

1. **The robot drives faster** ([#145](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pull/145)), as the user decided on 30 December: 0.8 instead of 0.5 m/s, and 0.5 instead of 0.3 with a block. Built. Three weak points were found and fixed ([H58](projects/house-fetch/docs/failures.md#h58-it-gave-up-although-it-knew-its-place-again) to [H60](projects/house-fetch/docs/failures.md#h60-no-place-to-stand-at-the-corner-of-the-bedside-table)). A fetch takes 60 s instead of 68 s on average.
2. **Clear answers for whoever tests it deeply,** in the same version, as the user approved on 30 December. Built, and checked in a real browser on a laptop and two phones ([what it says](projects/house-fetch/docs/failures.md#h62-right-but-no-help)). New blocks come only with Reset. A scripted difficult visitor plays 300 sessions (`scripts/tester_gate.py`).
3. **All release tests** run again from 0 on commit `51cbdcb`. On GitHub everything has passed, 22,779 of 22,779: Stages 1 to 3 ([run](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/runs/52785243634)), then driving by hand, recorder and takeovers, and the difficult visitor ([run](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/actions/runs/52788712323)). The last step of each job shows its numbers, for `docs/gates/`; `scripts/merge_gate.py` joins the shares. The joint test with the trained planner (1,444 of 1,444) and the web demo (300 of 300) have passed too, and all of this is in the pages. So has the check of the answers in a real browser (96 of 96). Left: the check of driving there (section 8). Its first try failed 1 of 270 checks, a mistake of the check itself ([H65](projects/house-fetch/docs/failures.md#h65-silence-taken-for-the-end-of-a-drive)): fixed, and it runs again from 0. When it has passed, its numbers go into the pages, and [#145](https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pull/145) is **merged, as the user asked** on 30 December.
4. **The user puts it online,** in Azure Cloud Shell: `git pull`, then `TAG=v3 deploy/deploy_house.sh update` ([commands](projects/house-fetch/docs/web.md#azure)). You test it there (first check that nobody is connected) and update the pages. Then the user deletes the two Hugging Face tokens.
5. **The grocery-store robot,** when its plan is there. A good moment for a fresh chat.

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
| The check of driving in a real browser on `51cbdcb`, the last of the release tests | in the chat's own container; gone when the chat ends | about 00:15 on 31 December |
| `planner-house`, the trained planner | Azure, only reachable from our own apps | always; it runs, and costs, only while House Fetch has visitors |

## 9. Check this page before you trust it

It can be one step behind. If a branch in work has a newer `HANDOFF.md`, that one counts.

```bash
git fetch origin && git log --oneline -5 origin/main && git log -1 --format='HANDOFF.md: %cd' origin/main -- HANDOFF.md
```

```bash
gh api "repos/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey/pulls?state=open" --jq '.[] | "\(.number) \(.title) [\(.head.ref)]"'
```
