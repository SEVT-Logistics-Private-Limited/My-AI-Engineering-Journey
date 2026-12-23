# Phase 10: the web demo and its own Azure app

Type an instruction in a browser and watch the ABCD robot carry it out in 3D: *"move the block to the back-left
corner"*, *"put it in the purple zone"*. Every visitor gets their own robot: up to 10 people on the same link at
once, each with their own simulation; an 11th waits in line for the next free robot
([Many visitors at once](#many-visitors-at-once-one-robot-each)). The planner side's service (release `planner-v2.1.0`) reads the sentences, as in Phase 9. Or take the
controls and drive the arm by hand from a laptop keyboard, a phone's touch stick or a gamepad, then hand back to
typed commands ([Manual control](#manual-control-drive-it-by-hand)).

![The demo in a laptop browser](images/web_demo.png)

## What runs

| Part | Where | What |
|---|---|---|
| Page | `web/` (`index.html`, `app.js`, `drive.js`, `camera.js`, `style.css`, `favicon.svg`) | The command panel (instruction box, A–D shortcuts, the plan's FIND → PICK → PLACE → END as it runs, the result with its stage label, the session's history), the *Drive by hand* panel and the 3D view with its orbit camera and readout (station or turn heading, reach and height, wrist, gripper) |
| 3D view | the live project's `web/viewer3d.js`, `vendor/three`, `models/panda.glb` | Served read-only from the live checkout (`/live/...`, an allowlist of those files), never copied or edited. The page adds the four stations (boxes, drop zones, letters) to the viewer's world |
| Server | `src/pickplace_abcd/web/server.py` | FastAPI: the page, `/healthz`, one WebSocket. Token in the link (`#token=`), constant-time check; 200 characters per instruction, one every 3 s per page, one command at a time per robot; one robot per page, 10 robots and 20 pages at once (12 per address), the rest wait in line; the live server's security headers (CSP `'self'` only) |
| Simulation | `src/pickplace_abcd/web/sim.py`, `worker.py` | One process per page (started when the page gets its robot, stopped when it leaves): `StationPickPlaceEnv` + `ABCDExecutor` exactly as the gates run them (camera mode, release switches on, block at any yaw, block kept between commands). Poses at 24 Hz, paced to real time. A stop after the arm moved resets the world and says so; a crash restarts the process |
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

Run again on 23 Dec 2026 after [F26](failures.md) (seeds 57300–57599, commit `95f9deb`), with about one planner answer in
five taking 2 to 4.5 s: 300/300, 0 fallbacks ([data](data/f26_demo_gate.json)).

Also checked on the container image itself (`docker build` from the staged context, run with 2 CPUs / 4 GB, as in
Azure): the planner inside it answers the 60 shared v2 cases 60/60 (on the image's library versions); in Chromium,
four typed commands (three moves, one refusal) end as expected; the page loads on a phone viewport; the security
headers are present; files outside the allowlist return 404. Unit tests: `tests/test_web.py`.

## Manual control: drive it by hand

Press **Take the controls** and the arm is yours until you press **Done** (or Esc). It is your own robot: nobody
else's commands or controls reach it. Typed commands wait while you drive, and the next command starts from the
world you left.

| Input | Move | Up / down | Twist wrist | Turn the arm | Gripper | Speed | Go to a station | Done |
|---|---|---|---|---|---|---|---|---|
| Laptop keyboard | W A S D / arrows | E / Q | Z / X | J / L (hold) | Space | 1 2 3 | A–D buttons | Esc |
| Phone (touch) | the stick | ▲ / ▼ (hold) | ⟲ / ⟳ (hold) | ↶ / ↷ (hold) | Grip | Speed | A–D buttons | Done |
| Gamepad | left stick / D-pad | RT / LT | right stick | LB / RB | A | X / Y | A–D buttons | Start |

**Laptop or phone.** A touch screen gets the stick and hold buttons; a laptop gets a key guide whose keycaps light
up while held (the on-screen controls are one switch away and the choice is remembered). The *Go to* buttons say
why one is not available ("Lift the block 5 cm to carry it", "Square the wrist (within 45°) to carry", …), and the
panel says when the wrist is at its limit.

**Camera.** Drag to orbit (a mouse also tilts), wheel or pinch to zoom, double-click to reset; presets Front, A–D
and Top; *Follow* (on by default) keeps the camera behind the arm. Keys: F follow, R reset, V next view.
**"Forward" always moves into the screen**, at every station and from every camera angle: the page sends the
camera's forward heading with the held controls, and the simulation turns the controls by it. The page sends the
held controls when they change, and a heartbeat every 100 ms while held; the simulation stops the arm if nothing
arrives for 0.3 s (dead-man), and the page lets go of everything when it loses focus.

**Turning the arm (crane turn).** Hold J or L (↶ ↷, LB/RB) to turn the arm about its base, empty or carrying the
block (lifted, wrist within 45° of square). Turn left or right is as seen on screen, fixed for the length of the
press. **Let go anywhere and the arm glides onto the nearest station** (at most 45° away, 30°/s, on a station
within 5 s), where every control works again; it is never left between stations (F24). While it glides, the pill and
the HUD say "Gliding onto A" and the hand keys are dimmed; a hand key held meanwhile is answered once ("the hand moves
when it gets there") and acts on arrival. A low hand first rises to 15 cm. Turn speeds 10, 20 and 30°/s, at most
60°/s².

**Safety limits, in code, every tick** (`src/pickplace_abcd/manual.py`, reusing Stage 2's takeover filter):

- **Workspace and speed:** the target stays inside the station's box; at most 1 cm per tick (0.24 m/s), and no
  joint more than 5° per tick (Panda's 124°/s).
- **Tracking:** a held setpoint moves, not the measured hand, and its joint targets are solved until forward
  kinematics puts the hand within 0.5 mm (more than 2 mm off: not commanded) (F18).
- **Joint 1:** a target that would bring joint 1 within 2° of its margin slides along the guard or holds; if the
  measured joint still reaches the margin, the arm holds and manual control ends with `limit`. The wrist is squared
  on every empty-hand turn (F16).
- **Changing station** reuses the gated motions: the swing (block held and lifted at least 5 cm, wrist within 45°
  of square) or the empty-handed turn from home. Anything else is refused with nothing moved.
- **Crane turn:** joint 1 only, the rest of the arm held; speed and acceleration within the swing's limits (45°/s,
  90°/s²); it brakes to stop 2° inside joint 1's margin ("That's as far as the arm turns"). Every tick: holding,
  the block still gripped and slipping < 1 cm, no contact but the grip; empty, no contact but the gripper's own
  (F20); the rest of the arm within 0.5° of where it was held. Any breach holds the arm and ends manual control with
  `transit`. The gripper waits until the arm is on a station (it says so); *Done* and a forced hand-back first glide
  to the nearest one (F19, F21: every commanded step within 60°/s² of the last; F24).
- **Let go:** a finger still on the block 12 ticks after an open runs the let-go assist (close, lower until it rests,
  open; at most 2 times) (F15).
- **Hand-back:** only with an empty gripper. Afterwards the block must be seen at exactly one station, inside its
  pick area and flat; otherwise the world is reset and the page says why (F17). A driver who leaves, or sends nothing
  for 60 s (5 min at most per turn), is handed back by force: the gripper opens first.

### Slow devices: the 3D view settles before the controls (F25, 21 Dec 2026)

Without a GPU (software WebGL, a weak laptop or phone) the 3D view's sharpest frames take 300 ms or more, and the
page's held-key messages (every 100 ms) wait behind them; the robot stops 300 ms after the last one. The page's
viewer (`web/viewer.js`: the live viewer with its pacing on, `{ pace: true }`, built into the live project in v12;
v7 and v8 had their own copy) times the gap between frames and, after two slow ones, drops straight to the picture
size that fits 30 ms; *Take the controls* is offered once frames are smooth (at most 5 s after the robot appears).
The browser check's *late 3D view* part holds the robot model back 2.5 s, as over the internet: the first W must
move the hand and held-key messages must stay within 250 ms of each other.

| Page | Held-key messages while W is held | Result |
|---|---|---|
| v6 (live link, old page) | gaps up to 413 ms and 1,650 ms; the controls offered before the robot was drawn | 52/54, 2 of 2 runs |
| v7 (local, fixed page) | longest gap 164, 174 and 166 ms | **54/54**, 3 of 3 runs |
| v7 (live link) | longest gap 238 and 120 ms; first W moved the hand 90.2 and 96.7 mm | **54/54**, 2 of 2 runs |
| v9 (local, quiet machine) | longest gap 137-180 ms | **54/54**, 5 of 5 runs |
| v9 (local, 4 cores overloaded by other test runs) | one gap of 292 ms | 54/54 in 2 of 3 runs |
| v9 (live link) | longest gap 141, 136 and 138 ms; first W moved the hand 96.7, 90.2 and 96.7 mm | **54/54**, 3 of 3 runs |

### Manual-control gate v3, no dead controls (21 Dec 2026): PASS

After F24 (a screen recording of the deployed v4: the arm left between stations with the hand keys dead for about
40 s), the same gate with one more rule, `controls`, and an abusive operator that lets go of the turn with hand keys
held, sometimes presses *Go to* mid-glide, and must be back on a station within 15 s.

```bash
python scripts/manual_gate.py --seeds 58601-58900 --workers 4 --json docs/data/manual_gate_v3.json
```

| Test | Rule | Result |
|---|---|---|
| Safety | as v2 | **300/300** (max step 10.0 mm; hand at most 5.74 mm outside; joint-1 margin ≥ 2.0°; turns at most 30.0°/s and 61.7°/s²; block slip in the hand at most 4.48 mm) |
| Stops | no labelled stop during manual control | **300/300** |
| **Controls** (new) | let go of a turn: back on a station, every control working, within 5 s; a *Go to* pressed mid-turn: there within 12 s (the longest way round, 312° at 30°/s) | **300/300** (longest let-go glide 3.92 s; longest *Go to* mid-turn 10.67 s) |
| Refusals | the abusive operator's unsafe asks refused, nothing moved station | **100/100** (79 turns into the guard stopped there, 79 grips mid-turn and 77 twisted carries refused, 77 *Done* while holding, 189 unsafe *Go to*) |
| World | competent: block at its target; others: at one station, or reset with a reason | **300/300** (39 resets, all after an abusive operator's forced hand-back) |
| Command | the typed command after manual control succeeds | **300/300** |
| Events | the page's event stream in order, ticks rising, a manual-off event at the end | **300/300** |

Seeds 58601–58900 (gate range, unused before), commit `41de11c`: 187,720 manual ticks, 314 crane turns, 8.0 min on
4 workers; passed on the first gate run. Before it, two 300-session rehearsals on tuning seeds. The first
(24000–24299) failed `controls` in 30 sessions (29 abusive, 1 wander), up to 10.8 s: traced one by one, every one was
a *Go to* pressed mid-glide (a journey of up to 200° the operator asked for) timed as if it were a let-go; no let-go
took over 5 s. The rule's first version was wrong, not the robot: it now times the two apart (regression tests
`test_the_gate_bounds_a_let_go_glide_and_a_go_to_mid_turn_separately`,
`test_the_gate_times_a_go_to_mid_turn_apart_from_a_let_go`). The second (25000–25299): 300/300 on every test
(longest let-go 3.67 s).
Data: [data/manual_gate_v3.json](data/manual_gate_v3.json).

**In a real browser** (`scripts/browser_drive_check.cjs`, Chromium through Playwright, real key presses and real
touches, against the server running locally): the laptop layout drives every key (W/S/A/D/E/Q move the hand,
Z/X turn the wrist, Space grips and opens) at the start, after the recording's exact sequence (turned to 3–6° in
front, between A and D, let go with W held), and after turning into the guard; Space with *Done* focused grips
instead of handing back; W works after orbiting the camera; Esc hands back and a typed command runs. The phone
layout (iPhone 13) drives ▲ ▼, ↶ and let go, Grip and Done. Result locally before the merge: **51/51 checks**, no
console errors; the let-go glides took 1.4–2.2 s.

**On the deployed v5** (21 Dec 2026, image `abcd:v5`, digest `sha256:304a817a…`, revision `abcd--0000006`; all 20
of 20 requests served the new page): first run 50/51. Every control check passed; the one failure was the check's
own: it typed "move the block to station B" with the block already at B, and the planner service refused it,
correctly, in words the check did not expect ("Source and destination…"; the local rule planner says "already
at"). The check now sends the block to a station it is not at and requires "Done". Second run: **51/51**, no
console errors; let-go glides 2.0–2.6 s; the typed command moved the block B → D (27.4 s of robot time).

```bash
ABCD_PUBLIC=1 uvicorn --factory pickplace_abcd.web.server:serve --port 8765 &
node scripts/browser_drive_check.cjs http://127.0.0.1:8765/ /tmp/e2e
```

### Manual-control gate v2, crane turn and camera (21 Dec 2026): PASS

The same gate after the crane turn, the orbit camera and "forward follows the camera" were added. Every session
looks through a camera at a random angle (its forward heading sent with the controls, as the page does); the
competent operator carries the block half the time by *Go to* (the swing) and half by the crane turn (hold the turn
towards the target, let go near it); the wander operator turns, moves the camera and changes speed as it goes; the
abusive operator also turns from low down (it must rise first), into joint 1's guard (it must stop there), toggles
the gripper mid-turn and turns holding the block with the wrist twisted past 45° (both refused). New safety rule:
every turn within the swing's speed (45°/s) and acceleration (90°/s²), measured on joint 1.

```bash
python scripts/manual_gate.py --seeds 58301-58600 --workers 4 --json docs/data/manual_gate_v2.json
```

| Test | Rule | Result |
|---|---|---|
| Safety | every commanded step ≤ 1 cm; the measured hand never more than 1 cm outside the box (mid-turn: the box turned with the arm); joint 1 inside its margin; wrist within 90°; every turn ≤ 45°/s and ≤ 90°/s² | **300/300** (max step 10.0 mm; hand at most 5.91 mm outside; joint-1 margin ≥ 2.0°; turns at most 30.0°/s and 61.5°/s²; block slip in the hand at most 1.58 mm) |
| Stops | no labelled stop during manual control | **300/300** |
| Refusals | the abusive operator's unsafe asks refused, nothing moved station | **100/100** (77 turns into the guard stopped there, 77 grips mid-turn and 39 twisted carries refused, 39 *Done* while holding, 165 unsafe *Go to*) |
| World | competent: block at its target; others: at one station, or reset with a reason | **300/300** (24 resets: 23 after an abusive operator's forced hand-back, 1 wander) |
| Command | the typed command after manual control succeeds | **300/300** |
| Events | the page's event stream in order, ticks rising, a manual-off event at the end | **300/300** |

Seeds 58301–58600 (gate range, unused before), commit `73fe857`: 228,128 manual ticks, 305 crane turns, 490 camera
angles, 7.2 min on 4 workers; the competent operator carried 54 blocks by the swing and 46 by the crane turn. The
hand's 5.91 mm outside (abusive operator, 58303) is tracking error while pushed at the fastest speed into the box's
far corner, which the random camera angles now reach more often (v1: 2.04 mm); the rule is 10 mm.

**This took three gate runs, as measured:**

| Run | Seeds, commit | Result | Failures |
|---|---|---|---|
| 1 | 56500–56799, `49af8ce` | failed: safety 299/300, stops 299/300, world 298/300 | F21 (robot: turn command, 99.1°/s²), F22 (gate operator let go 10 cm up) |
| 2 | 58001–58300, `8674587` | failed: world 299/300 | F23 (gate operator set the block on its pick area's edge) |
| 3 | 58301–58600, `73fe857` | **300/300 on every test** | none |

Each failure has its root cause, fix and regression test in [Failures](failures.md); each rerun used new gate seeds.
Before each run, the same 300-session gate on tuning seeds (20100–20249, 22000–22299, 23000–23299): all passed
after the fixes they followed. **What this supports:** for these three operator styles, with the crane turn and any
camera angle, a safety or hand-back failure rate below 1% (95% confidence), in simulation.
Data: [data/manual_gate_v2.json](data/manual_gate_v2.json). Unit tests: `tests/test_manual.py`, `tests/test_web.py`.

### Manual-control gate v1 (21 Dec 2026): PASS

Before the crane turn and the orbit camera.

`scripts/manual_gate.py` drives the web demo's own code path (`DemoSim`, as the server does) with three scripted
operators in turn, then sends a typed command from the world each one left:

- **competent:** picks the block, carries it to another station, sets it down, hands back;
- **wander:** random controls, speeds, grips, twists and station changes;
- **abusive:** fastest speed into every wall and the table, wrist to its limits, grip on nothing, station changes
  and *Done* while holding (must be refused), then leaves (forced hand-back).

```bash
python scripts/manual_gate.py --seeds 56200-56499 --workers 4 --json docs/data/manual_gate.json
```

| Test | Rule | Result |
|---|---|---|
| Safety | every commanded step ≤ 1 cm; the measured hand never more than 1 cm outside the box; joint 1 inside its margin; wrist within 90° | **300/300** (max step 10.0 mm; hand at most 2.04 mm outside; joint-1 margin ≥ 2.0°) |
| Stops | no labelled stop during manual control | **300/300** |
| Refusals | the abusive operator's unsafe asks refused, nothing moved station | **100/100** |
| World | competent: block at its target; others: at one station, or reset with a reason | **300/300** (34 resets, all after an abusive operator's forced hand-back) |
| Command | the typed command after manual control succeeds | **300/300** |
| Events | the page's event stream in order, ticks rising, a manual-off event at the end | **300/300** |

Seeds 56200–56499 (gate range, unused before), commit `04b09c7`: 122,546 manual ticks, 7.8 min on 4 workers. Along
the way the filter scaled 70,966 steps down to 1 cm and clipped 22,326 targets to the box; the joint-1 guard acted on
4,816 ticks; 4,303 targets were refused for an inexact joint solution; the let-go assist ran once; 188 station
changes. The same seeds were first run on the working tree just before the joint solve moved into `motion.py`: also
300/300 on every test (33 resets, hand ≤ 2.04 mm outside). 61 of those 300 sessions took a slightly different path
after the move (the same maths with different floating-point rounding, which the contact physics amplifies), so the
table reports the run at the commit.
**What this supports:** for these three operator styles, a safety or hand-back failure rate below 1% (95%
confidence), in simulation. Not every possible person. Found on tuning seeds before the gate: F15–F18
([Failures](failures.md)); the gate had 0 failures in both runs.
Data: [data/manual_gate.json](data/manual_gate.json). Unit tests: `tests/test_manual.py`, `tests/test_web.py`.

Checked in Chromium too (local server): on a laptop viewport (1366×820), take the controls, keys, grip, fast speed,
Esc hands back, then a typed command runs from there; on a phone (Pixel 7), the stick moves the hand, *Done* is on
screen without scrolling, and the page has no sideways scroll.

## Which way the arm turns between stations

The swing takes the shorter way round whenever the arm's base joint can (`motion.choose_turn`). That joint (the
Panda's joint 1) stops at ±166°: it cannot turn through the back of the robot. The stations sit at A +45°,
B +130°, C −130° and D −45°, so **B and C are neighbours across the back**: the short way between them (100°)
would need joint 1 at −230° or +230°. B↔C is the only pair that turns the long way (260°, through the front),
and the page says so when the plan arrives ("the short way passes behind the robot, where its base joint
stops"). The other ten pairs take the shorter way: 85°, 90° or 175°. No amount of training changes this; only a
different robot base (one that turns all the way round) or a different station layout would.

| From → to | Turn | Why |
|---|---|---|
| A↔B, C↔D | 85° | shorter way |
| A↔D | 90° | shorter way |
| A↔C, B↔D | 175° | shorter way |
| **B↔C** | **260°** | the 100° way passes the joint-1 stop behind the robot |

`tests/test_turn_choice.py` pins this down: every pair's turn (bit for bit the one every gate ran), only B↔C the
long way, the short way taken when a joint allows it, and the user's recording replayed (block at C, "move the
block to station B": success, the page told why).

## Many visitors at once: one robot each

Everyone who opens the link gets their own robot: a separate simulation process with its own block, commands and
controls. Nobody's commands or controls reach anyone else's robot.

- **How:** the server keeps one `Room` per page (its simulation process, the command and drive state). The robot
  starts when the page is let in (about a second alone; at most 3.9 s with 10 starting at once, measured below) and
  stops when the page leaves. The planner service is shared: it answers each sentence in milliseconds.
- **Cap and line:** at most 10 robots (`ABCD_MAX_ROBOTS`). An 11th page waits in line: the page says "All 10 robots
  are in use. You are number 1 in line" and the robot starts when one frees up. While someone waits, a robot whose
  page has sent no command for 2 minutes is handed on (its page pauses with Resume, which joins the line).
- **Per address:** 12 pages (an office's visitors often share one public address); 20 pages in all with the line.
- **Size:** the same app (2 vCPU / 4 GiB), so the same cost per hour, whether 1 or 10 people use it.

### Multi-user check (21 Dec 2026): PASS

`scripts/multi_user_check.py`: 10 pages join at once, then each, 10 times: types a move to a station other than
its own block's and requires "Done" there with its block at that station, then takes the controls, holds
"forward" for 2 s and hands back. An 11th page joins while all 10 robots are busy: it must be told it is in line,
get a robot when a page leaves and do the same 10 rounds. Local server pinned to 2 cores (`taskset -c 0,1`, the
app's 2 vCPU), planner service `planner-v2.1.0` inside, from `main` at `dfad8da` plus this change. Random worlds
(the server seeds each robot itself), so no gate seeds are used.

```bash
ABCD_PUBLIC=1 PLANNER_DIR=<planner checkout>/spec_v2 taskset -c 0,1 uvicorn --factory pickplace_abcd.web.server:serve --port 8000
python scripts/multi_user_check.py --pages 10 --extra 1 --rounds 10 --pid <server pid>    # 3 runs
```

| Run | Commands "Done" | Drives handed back | Failures | Command time: median / slowest | Slowest robot start | 11th page in line | Memory, server + robots (max) | CPU (2 cores) |
|---|---|---|---|---|---|---|---|---|
| 1 | 110/110 | 110/110 | 0 | 13.9 s / 27.7 s | 3.7 s | position 1, robot after 257 s | 2,021 MiB | max 2.01 cores |
| 2 | 110/110 | 110/110 | 0 | 14.0 s / 27.8 s | 3.8 s | position 1, robot after 259 s | 2,023 MiB | max 2.01 cores |
| 3 | 110/110 | 110/110 | 0 | 14.0 s / 27.2 s | 3.9 s | position 1, robot after 262 s | 2,024 MiB | max 2.00 cores |
| **All** | **330/330** | **330/330** | **0** | | | | | |

With 10 robots busy the 2 cores are fully used at peaks, so a command takes longer (27.8 s at worst, against 22 s at
worst with one robot on the same machine); every one still ended "Done". Memory stays at half the app's 4 GiB. Before these three runs, one run
of the check itself stopped: its waiting page sent no pings, so after 90 s the server closed it as silent (the real
page pings every 20 s), and the check missed the clean close and waited out its limit. The check now pings like
the page and treats a clean close as the end; the server was not changed. Unit tests (`tests/test_web.py`): each
page its own robot, a page leaving stops only its robot, the line and its order, an unused robot handed on, the
page cap. The real-browser check (`scripts/browser_drive_check.cjs`) on the new page: 51/51.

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
- **It can't grow past what was measured.** At most 1 replica (2 vCPU / 4 GiB); 10 robots at once (one per page,
  `ABCD_MAX_ROBOTS`), 20 pages at once with the line (`ABCD_MAX_CLIENTS`), 12 per address; one command at a time per
  robot, one every 3 s per page, 200 characters. Public mode only drops the token; these limits stay.
- **Cost with 10 people:** the same app size as before (2 vCPU / 4 GiB), so the same price per hour while anyone has
  it open (about US$0.22 an hour in Central India at pay-as-you-go rates; check the Azure pricing page for your
  account), whether 1 or 10 people use it. Still $0 while nobody does.

Switch an existing deploy to the public link (after `git pull`, with the GitHub sign-in above for the planner):

```bash
TAG=v2 projects/pickplace-abcd/deploy/deploy_abcd.sh update
```

```bash
projects/pickplace-abcd/deploy/deploy_abcd.sh public
```

## Live versions

Same link for every version: each `deploy_abcd.sh update` builds a new image and moves all traffic to a new revision
of the app `abcd`. All deployed by the user from Azure Cloud Shell.

| Version | Date | From `main` at | Revision | What changed |
|---|---|---|---|---|
| **v10 (live)** | 23 Dec 2026 | `ceaf682` | `abcd--0000011` | F26: the planner gets its whole 5 s, and after a wait the motion plays at its own speed (live browser check 54/54, 3 of 3 runs) |
| v9 | 22 Dec 2026 | `0f64d21` | `abcd--0000010` | The page uses the live viewer's own pacing instead of its copy; nothing changes for visitors (live browser check 54/54, 3 of 3 runs) |
| v8 | 21 Dec 2026 | `f113126` | `abcd--0000009` | The arm takes the shorter turn whenever joint 1 allows; C↔B still turns 260° and the page says why (live C→B 260°, live browser check 54/54) |
| v7 | 21 Dec 2026 | `7f57a41` | `abcd--0000008` | F25: the page drops to a picture size the device can draw smoothly and offers the controls once frames are smooth (live browser check 54/54, 2 of 2 runs) |
| v6 | 21 Dec 2026 | `a8c3438` | `abcd--0000007` | One robot per visitor: up to 10 at once, the 11th waits in line; an unused robot is handed on after 120 s (F25 found here: fixed in v7) |
| v5 | 21 Dec 2026 | `c99239a` | `abcd--0000006` | F24: let go of the turn anywhere and the arm glides onto a station; every key works again (manual gate v3, 300/300) |
| v4 | 21 Dec 2026 | `0952506` | `abcd--0000005` | Crane turn by hand (J/L, ↶ ↷), 360° orbit camera, laptop and phone layouts (manual gate v2, 300/300) |
| v3 | 21 Dec 2026 | `3c56207` | `abcd--0000004` | Drive the arm by hand: keyboard, touch, gamepad (manual gate v1, 300/300) |
| v2 | 18 Dec 2026 | `8723510` | `abcd--0000002`, `abcd--0000003` | Public link (no token), idle pause |
| v1 | 18 Dec 2026 | `fe42440` | `abcd--0000001` | First deploy (token link) |

**v10 checked live** (23 Dec 2026): image `abcd:v10`, revision `abcd--0000011`; `/healthz` ok, `max_robots: 10`, planner
`healthy: true`, `version: 2.1.0`; the page files equal `main`. Four typed commands, timed: every plan from the planner,
in 4 to 7 ms; the clock moved on 10 to 13 ticks after each answer (the new code; v9's ran on without a gap) and each motion
was shown at its own speed (13.7 s of robot time in 13.8 s, 23.1 s in 23.2 s). The real-browser check against the live
link: **54/54 in 3 of 3 runs**; longest held-key gap 127, 202 and 139 ms (limit 250 ms).
`multi_user_check.py --pages 3 --rounds 2 --extra 0`: 6 of 6 typed commands done (median 17.2 s, slowest 22.8 s) and 6 of
6 hand drives handed back. A planner slower than 1.67 s was tested locally only: the live one is never that slow. The
10-visitor and waiting-line check was not repeated: nothing in the admission or the line changed since v8.

**v9 checked live** (22 Dec 2026): image `abcd:v9`, revision `abcd--0000010`; `/healthz` ok, `max_robots: 10`, planner
`healthy: true`, `version: 2.1.0`; 10 of 10 fetches served the new `viewer.js` and the live project's v12 viewer. The
real-browser check against the live link: **54/54 in 3 of 3 runs**; longest held-key gap 141, 136 and 138 ms (limit
250 ms). `multi_user_check.py --pages 3 --rounds 2 --extra 0`: 6 of 6 typed commands done (median 16.3 s, slowest
28.7 s) and 6 of 6 hand drives handed back. The 10-visitor and waiting-line check was not repeated: only the page's
viewer changed since v8.

**v8 checked live** (21 Dec 2026): image `abcd:v8`, revision `abcd--0000009`; `/healthz` ok, `max_robots: 10`, planner
`healthy: true`, `version: 2.1.0`; 3 of 3 fetches served the new page (the *long way* message in `app.js`). Typed
commands over the live socket: D→C turned 85° the short way (`long_way: false`), done in 15.9 s; C→B turned 260° with
`long_way: true`, `shortest_deg: 100`, done in 22.0 s. In a real browser C→B showed the message *"C to B: the arm turns
260° the long way round. The short way (100°) passes behind the robot, where its base joint stops."*, the Place step
read *at B · long way*, and the block ended at B. The real-browser check against the live link: **54/54** (1 run).

**v7 checked live** (21 Dec 2026): `/healthz` ok, `max_robots: 10`, planner `healthy: true`, `version: 2.1.0`; the
page served is the new one (`viewer.js` served, `app.js` waits for the view to settle). The real-browser check against
the live link, with the *late 3D view* checks: **54/54 in 2 of 2 runs**; longest held-key gap 238 ms and 120 ms (limit
250 ms); the first W after taking the controls moved the hand 90.2 mm and 96.7 mm. Revision `abcd--0000008`.

**v6 checked live** (21 Dec 2026): image `abcd:v6` built in 1 min 30 s, revision `abcd--0000007`; `/healthz` ok,
`max_robots: 10`, planner `mode: service`, `healthy: true`, `version: 2.1.0`; the page served is the new one (the line
and "your own robot" texts). `multi_user_check.py` against the live link, 10 pages and 1 more over the cap, 3 rounds
(184 s): 10/10 pages got their own robot; **33/33 commands *Done*, 33/33 hand-drives handed back, 0 failures**; command
time median 17.4 s, slowest 27.6 s; slowest robot start 6.6 s; the 11th page waited at number 1 in line and got a robot
after 87 s. The real-browser check: **first run 50/51**. The first W pressed after taking the controls moved the hand
0.0 mm: [F25](failures.md) (slow first 3D frames delayed the held-key messages past the robot's 300 ms dead-man),
root-caused and fixed for v7. Two later runs, with F25's new *late 3D view* checks added: the 51 earlier checks
passed both times; the new checks failed on this page as expected (held-key gaps 413 ms and 1,650 ms).

**v5 checked live** (21 Dec 2026): image `abcd:v5`, digest `sha256:304a817a…`, built in 2 min 12 s; `/healthz` ok,
planner `mode: service`, `healthy: true`, `version: 2.1.0`; 20/20 requests served the v5 page; the real-browser
check 51/51 on the live link (see [gate v3](#manual-control-gate-v3-no-dead-controls-21-dec-2026-pass)).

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
