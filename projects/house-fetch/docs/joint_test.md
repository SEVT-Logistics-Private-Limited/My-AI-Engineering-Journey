# Joining the planner and the robot (J1, J2, J3)

Two planners have passed the joint test: `planner-v3.0.0`, which reads with rules ([J2](results.md#the-joint-test-with-the-planner-j2)), and the trained planner, `planner-v3.1.0` ([J3](results.md#the-joint-test-with-the-trained-planner-j3)). One setting connects them: `PLANNER_URL`. Without it the robot reads sentences with its own copy of the same rules.

## What the robot needs from the planner

| | |
|---|---|
| `POST /plan` | [Plan Spec v3](../src/house_fetch/planning/spec_v3/PLAN_SPEC_V3.md): a plan of six steps, or one of the four error codes |
| `GET /healthz` | `{"status": "ok", "spec_version": "3", "planner_version": "…", "reader": "rules" or "model"}` |
| Time | an answer within 5 s, the start-up of a sleeping service included. The test wakes it first |
| Release | a tag and its full commit. The commit is the key for the test sentences |

## Step by step

1. **J1 (done, 26 December 2026):** Plan Spec v3 is approved. Both repositories hold the same files; `sha256sum -c SHA256SUMS` passes in both.
2. Freeze a release in `Robot_Brain_project` and start it. For J2 that was `planner-v3.0.0`, commit `fd579bb526a1ffdb1a2f07e4fb7595241813de3a` (27 December 2026). The test needs its address, its commit and the sentences already used for development (one per line, or JSON lines with an `instruction` field).
3. Try one sentence:

   ```bash
   python scripts/run_task.py --planner <address> --say "bring the blue block from the kitchen"
   ```

4. Run J2 (passed, 27 December 2026): 100 shared cases, 1,200 fetches, 144 refusals.

   ```bash
   python scripts/planner_gate.py --url <address> --key <commit> --exclude dev_sentences.txt --out j2.json
   ```

5. A mismatch prints the sentence, the answer and the expected answer. The side that caused it fixes it. The gate starts again with a new release and new sentences.
6. J3 is the same with `--test J3`, against the model reader (passed on 30 December 2026 in its second run, `--first 155000`, with the cameras above, `--stage 3 --first 470000`, and with the faster driving, `--stage 3 --first 770000`). At the end of Stage 3, J2 runs once more: `--stage 3 --first 153000` (passed the same day).

## What a pass means

- **Fetch:** the plan came from the planner service, not from the robot's own rules. It is the right plan. The right block lies on the drop table and the robot is home.
- **Refusal:** the right code from the service, and nothing moved.
- The expected answer comes from how the sentence was built. No planner is asked.

## Rehearsal without a planner

This starts the reference planner as a real HTTP service on this computer and runs the same test, smaller and on tuning seeds:

```bash
python scripts/planner_gate.py --rehearse --per-pair 2 --per-kind 2
```

## Settled in J1

Plan Spec v3 was approved on 26 December 2026 (revision 2). The proposed decisions D1 to D7 stand as built.

| Point | Settled |
|---|---|
| "bedroom three" ([H1](failures.md#h1-bedroom-three)) | an unknown room, `INVALID_LOCATION` |
| "the red one" | the red block |
| Texts for people | the page shows the planner's text, now with the plan's wording ("Which bedroom: 1 or 2?") |
| Sentences that ask for nothing ([H53](failures.md#h53-a-sentence-that-was-no-request)) | refused: a sentence must clearly ask for a fetch |

## Revision 3 (approved on 27 December 2026)

It changes only how sentences are read ([H54](failures.md#h54-words-nobody-looked-at)): every word must have a job, or the sentence is refused. Requests, plans, error codes and all 100 shared cases stay the same, so nothing changes in the robot's code.
