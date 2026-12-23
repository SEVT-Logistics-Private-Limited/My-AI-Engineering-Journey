# Joining the planner and the robot (J1, J2, J3)

The robot is ready to talk to a real planner. Until Rekha's release arrives it uses the reference planner from the spec. Switching is one setting: `PLANNER_URL`.

## What the robot needs from the planner

| | |
|---|---|
| `POST /plan` | [Plan Spec v3](../src/house_fetch/planning/spec_v3/PLAN_SPEC_V3.md): a plan of six steps, or one of the four error codes |
| `GET /healthz` | `{"status": "ok", "spec_version": "3", "planner_version": "…", "reader": "rules" or "model"}` |
| Time | an answer within 5 s, the start-up of a sleeping service included. The test wakes it first |
| Release | a tag and its full commit. The commit is the key for the test sentences |

## Step by step

1. **J1, once:** read `spec_v3/PLAN_SPEC_V3.md` together, settle the [open points](#open-points-for-j1), tag it `spec-v3.0`. Copy the agreed files into both repositories; `sha256sum -c SHA256SUMS` passes in both.
2. **Rekha** freezes `planner-v3.0.0`, starts it, and sends the address, the commit and the sentences already used for development (one per line, or JSON lines with an `instruction` field).
3. **Rishi** tries one sentence:

   ```bash
   python scripts/run_task.py --planner <address> --say "bring the blue block from the kitchen"
   ```

4. **Rishi** runs J2: 63 shared cases, 1,200 fetches, 144 refusals.

   ```bash
   python scripts/planner_gate.py --url <address> --key <commit> --exclude dev_sentences.txt --out j2.json
   ```

5. A mismatch prints the sentence, the answer and the expected answer. The side that caused it fixes it. The gate starts again with a new release and new sentences.
6. J3 is the same with `--test J3`, against the model reader. At the end of Stage 3, J2 runs once more: `--stage 3 --first 153000`.

## What a pass means

- **Fetch:** the plan came from the planner service, not from the robot's own rules. It is the right plan. The right block lies on the drop table and the robot is home.
- **Refusal:** the right code from the service, and nothing moved.
- The expected answer comes from how the sentence was built. No planner is asked.

## Rehearsal without a planner

This starts the reference planner as a real HTTP service on this computer and runs the same test, smaller and on tuning seeds:

```bash
python scripts/planner_gate.py --rehearse --per-pair 2 --per-kind 2
```

## Open points for J1

| Point | Now | Suggestion |
|---|---|---|
| "bedroom three" | the spec's table says `INVALID_LOCATION`, the reference planner answers `INVALID_REQUEST` ([H1](failures.md#h1-bedroom-three)) | remove the room's number before counting blocks, as for "bedroom two" |
| "the red one" | "please fetch the red one from bedroom 1" is refused: `UNSUPPORTED_OBJECT`, "No supported object is named." People will type this | read "the red one" as the red block, in both planners |
| Texts for people | the plan's examples are shorter than the planner's messages, for example "Which bedroom: 1 or 2?" | the page shows the planner's text; agree on one set |
| Proposed decisions D1 to D6 | built as proposed | confirm |
