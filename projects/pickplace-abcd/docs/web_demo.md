# Phase 10: the web demo and its own Azure app

Type an instruction in a browser and watch the ABCD robot carry it out in 3D: *"move the block to the back-left
corner"*, *"put it in the purple zone"*. One shared robot: anyone with the link watches it; one command runs at a
time. The planner side's service (release `planner-v2.1.0`) reads the sentences, as in Phase 9.

![The demo in a laptop browser](images/web_demo.png)

## What runs

| Part | Where | What |
|---|---|---|
| Page | `web/` (`index.html`, `app.js`, `style.css`) | The command panel (instruction box, A–D shortcuts, the plan's FIND → PICK → PLACE → END as it runs, the result with its stage label, the session's history) and the 3D view |
| 3D view | the live project's `web/viewer3d.js`, `vendor/three`, `models/panda.glb` | Served read-only from the live checkout (`/live/...`, an allowlist of those files), never copied or edited. The page adds the four stations (boxes, drop zones, letters) to the viewer's world |
| Server | `src/pickplace_abcd/web/server.py` | FastAPI: the page, `/healthz`, one WebSocket. Token in the link (`#token=`), constant-time check; 200 characters per instruction, one every 3 s per page, one command at a time; 20 pages (4 per address); the live server's security headers (CSP `'self'` only) |
| Simulation | `src/pickplace_abcd/web/sim.py`, `worker.py` | Its own process: `StationPickPlaceEnv` + `ABCDExecutor` exactly as the gates run them (camera mode, release switches on, block at any yaw, block kept between commands). Poses at 24 Hz, paced to real time. A stop after the arm moved resets the world and says so; a crash restarts the process |
| Planner | `planner/spec_v2` in the image | `planner-v2.1.0` (commit `2d93d7d`), its runtime files only, on 127.0.0.1:8100 inside the container. Down or slow: the robot's rule planner answers and the page labels it "fallback" |

The pick policy runs on the numpy runtime the live demo uses (`agent.MlpActor`: no PyTorch in the image). That is
not the runtime the Phase 2–9 gates used (SB3), so the demo path has its own gate below.

## Phase 10 gate (18 Dec 2026): PASS

`scripts/demo_gate.py` runs the demo's own code path (`DemoSim`, numpy runtime, the planner service reading every
sentence) unpaced: 4 chains of 75 commands in a row, one per worker, the block kept between commands, as visitors
would. Held-out sentences from `planning.wordings` (key `phase10-demo-gate`). A move passes only if the planner
answered (no fallback), the command succeeded and the block ends in b's box only and is seen at b only; a refusal
only if the planner gives the expected code, nothing moves and the block shifts < 1 mm.

```bash
python scripts/demo_gate.py --planner-url http://127.0.0.1:8100 --seeds 88544-88843 --json docs/data/phase10_demo_gate.json
```

| Test | Result |
|---|---|
| Commands in a row | **300/300** (4 chains × 75) |
| Moves (all 12 pairs) | 252/252, every plan from the planner (0 fallbacks) |
| Refusals (6 categories) | 48/48 (8 each), nothing moved |
| Failures by stage | none |

Seeds 88544–88843 (gate range, unused before). 132 s on 4 workers; 17–27 s of robot time per move when paced.
**What this supports:** failure rate below 1% (95% confidence) for the deployed configuration, in simulation.
Data: [data/phase10_demo_gate.json](data/phase10_demo_gate.json).

Also checked on the container image itself (`docker build` from the staged context, run with 2 CPUs / 4 GB, as in
Azure): the planner inside it answers the 60 shared v2 cases 60/60 (on the image's library versions); in Chromium,
four typed commands (three moves, one refusal) end as expected; the page loads on a phone viewport; the security
headers are present; files outside the allowlist return 404. Unit tests: `tests/test_web.py`.

## Run it locally

```bash
ABCD_PUBLIC=1 uvicorn --factory pickplace_abcd.web.server:serve --port 8000
```

Open http://127.0.0.1:8000/. Add `PLANNER_DIR=<planner checkout>/spec_v2` to run the planner service too (else
the robot's rule planner reads the sentences, and the page says so).

## Deploy to Azure (you run these; they cost money)

A new Container App, `abcd`, in the live project's resource group (`rg-robot-teleop`), registry and Container
Apps environment (`cae-teleop`). The live apps `teleop` and `planner` are not touched (the script refuses those
names). 2 vCPU / 4 GiB, 0–1 replicas: it scales to zero when nobody has it open, so it costs nothing while idle
and about as much as the live app while in use. The first visit after idle waits for a cold start (~30 s).

```bash
az login
```

```bash
export ACR_NAME=$(projects/pickplace-abcd/deploy/deploy_abcd.sh registry)
```

```bash
projects/pickplace-abcd/deploy/deploy_abcd.sh deploy
```

`deploy` clones the planner release with your own git access, checks it is commit `2d93d7d`, stages only the
files the image needs, builds the image in the registry (`az acr build`), creates the app and prints the link
(keep it private: it carries the token). GitHub refuses account passwords for git; in Cloud Shell, sign in first
with `gh auth login -h github.com -p https -w` (browser code, no token to type) and `gh auth setup-git`, and
`gh auth logout -h github.com` afterwards. Don't paste the printed link anywhere you would not paste a password;
if it leaks, `rotate-token`. Then:

| Command | What |
|---|---|
| `deploy_abcd.sh status` / `url` / `logs` | Revision, link without the token, live logs (one JSON line per command result) |
| `TAG=v2 deploy_abcd.sh update` | Build and roll out a new version |
| `MIN_REPLICAS=1 deploy_abcd.sh scale` | Keep it warm while demoing (billed while it runs); `MIN_REPLICAS=0` to scale to zero again |
| `deploy_abcd.sh public` | No token: the plain link works for anyone (what the README links to) |
| `deploy_abcd.sh rotate-token` | Token mode with a new link; old links stop working (also undoes `public`) |
| `deploy_abcd.sh delete-app` | Removes only `abcd` |

**Smoke test after deploying:** open the link; the status reads "Ready"; the footer says the planner service
v2.1.0 reads sentences; send "move the block to station C" (it ends "Done: the block is at C") and "make me tea"
(refused, nothing moves); `deploy_abcd.sh logs` shows `answer_source: planner` for both.

## Public link and cost

The demo's link is **https://abcd.yellowsea-1b2af215.centralindia.azurecontainerapps.io/** (in public mode; in token mode the plain link says "Link not valid").

- **It runs only while used.** Minimum replicas 0: with no page open the app scales to zero after Azure's cool-down
  (5 minutes by default) and costs nothing. The first visit after that waits for the container to start.
- **A forgotten tab can't keep it running.** A page with no command for 10 minutes (`ABCD_IDLE_S`, 600) is closed by
  the server; the page shows "Paused while idle" and a Resume button and does not reconnect on its own. Pings do not
  count as activity, and a page is never paused while the robot is moving.
- **It can't grow.** At most 1 replica (2 vCPU / 4 GiB); 20 pages at once, 4 per address; one command at a time,
  one every 3 s per page, 200 characters. Public mode only drops the token; these limits stay.

Switch an existing deploy to the public link (after `git pull`, with the GitHub sign-in above for the planner):

```bash
TAG=v2 projects/pickplace-abcd/deploy/deploy_abcd.sh update
```

```bash
projects/pickplace-abcd/deploy/deploy_abcd.sh public
```

## Deployed (18 Dec 2026)

Deployed by the user from Azure Cloud Shell with `deploy_abcd.sh deploy` from `main` at `fe42440`: image `abcd:v1`
(digest `sha256:cbaac345…`) built in the registry in 1 min 39 s; app `abcd` in `cae-teleop` (Central India),
revision `abcd--0000001`. The live apps `teleop` and `planner` were not touched.

- `/healthz`: `ok`, planner `mode: service`, `healthy: true`, `version: 2.1.0`; the page loaded in 0.96 s (warm).
- Cold start, after the public-mode update (`abcd:v2`): after 21 minutes with no traffic, the first page load took 24.3 s (measured once); later requests about 0.9 s.
- Browser smoke test, from the app's own log (one line per command):

| # | Result | Answer source | Robot time |
|---|---|---|---|
| 1 | Refused, `INVALID_REQUEST` (no station named); block did not move | planner | – |
| 2 | Done, C → A | planner | 22.9 s |
| 3 | Done, A → B | planner | 13.6 s |
| 4 | Done, B → D | planner | 17.6 s |
| 5 | Refused, `INVALID_REQUEST` (no station named); block did not move | planner | – |

3/3 moves and 2/2 refusals as expected; 0 fallbacks, 0 errors. This is a smoke test, not a gate: the release claim
stays the 300/300 Phase 10 gate above. The token was rotated after the deploy.
