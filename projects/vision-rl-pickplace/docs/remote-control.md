# Remote control: play it in your browser

[← Project README](../README.md) · [Results](results.md) · [How it works](how-it-works.md) · [Engineering challenges](engineering-challenges.md)

> **Live demo: [open it and drive](https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/).** No sign-in. If nobody has used it for a while, the first visit takes about 20–25 seconds while the server wakes up: it scales to zero when idle.

Watch the trained AI pick and place, then drive the arm yourself from a laptop or a phone. The simulation runs on a server; the page draws it in 3D at the screen's own resolution and sends keyboard, touch or gamepad input back. To run it yourself, share it from your computer or deploy your own copy, see the [runbook](../deploy/RUNBOOK.md).

**On this page:** [Watch the AI](#watch-the-ai) · [Give it an instruction](#give-it-an-instruction) · [Taking turns](#taking-turns) · [Where to run it](#where-to-run-it) · [Controls](#controls) · [The 3D view](#the-3d-view) · [Architecture](#architecture) · [Measured](#measured) · [How it stays responsive and safe](#how-it-stays-responsive-and-safe) · [Threat model](#threat-model)

<img src="../assets/remote_laptop.gif" width="560" alt="Animation of the 3D view on a laptop, driven with the keyboard: the arm reaches the red cube, grips and lifts it, carries it to the green goal, lowers it until the height chip turns green with let go, releases it, and a banner reads Placed on the goal"> <img src="../assets/remote_phone.gif" width="206" alt="Animation of the same 3D view on a phone held upright, driven by touch: the stick, the up and down buttons and the grip button light up as the arm picks up the cube, carries it to the green goal and sets it down">

*Real episodes in the 3D view, in real time: a laptop driven with the keyboard (left) and a phone held upright, driven by touch (right). A scripted player ([`browser_player.js`](../scripts/browser_player.js)) drives the live page like a person would, from only what the page receives, and logs the episode (`--log`); [`render_replay.js`](../scripts/render_replay.js) then plays the log back through the real page on a virtual clock, frame by frame at full quality, so the GIFs are as sharp as the view itself on any machine. The [README's demo](../README.md) is made the same way, with the whole page in frame (`--page`): two of the AI's episodes, logged with its camera inset (`browser_player.js ai`), then an instruction (`--instruct`, logged locally with the stand-in planner, [`fake_planner_server.py`](../scripts/fake_planner_server.py), which answers through the real planner's API), then a keyboard episode.*

## Watch the AI

The page opens with the trained policies driving: the fully learned controller from the [results](results.md#pick-and-place) (the learned pick, then the learned place), finding the cube with the overhead camera and its state estimator, under the evaluation's rules and time limit. Every episode is new and random, nothing is recorded, and a bar under the view keeps the tally ("3/3 placed"); now and then it misses, as it does on 2% of the test episodes.

- **Take over at any time:** move or grip and the controls are yours, mid-episode, with the cube still in the hand if the AI was holding it (that first press only takes over). <kbd>I</kbd>, **Watch AI** or the gamepad's Y hands the wheel back with a fresh episode; **New episode** and **Pause** work for the AI too.
- **It comes back by itself:** after 30 seconds with nobody pressing anything, the AI drives again, so whoever opens the page next sees it at work (`autopilot.on_start` and `autopilot.resume_after_s` in the [config](../config/default.yaml)).
- **Slow motion, same physics:** the policies finish a whole pick-and-place in 0.8–1.5 s of robot time, too fast to follow, so the page shows them at 0.5×. Each 1/24 s control step is spread over two display ticks; the physics steps are the same ones in the same order, so the result is bit-identical to running at full speed (tested).
- **What the AI sees:** the inset shows the 320 × 240 frames of the overhead camera, as its detector gets them, a few times a second while the inset is open. On top: the detected cube's outline (solid when the estimate trusts it, dashed when the arm hides part of it) and the estimate itself as a cross-hair. The label says how the AI knows where the cube is: *seen*, *in hand* (held, so the estimate moves with the gripper), or *hidden* (the arm blocks the view and the last estimate holds). In the 3D view, a blue outline drawn through the arm marks the estimate.
- **No PyTorch on the server:** the live demo runs numpy copies of the two SAC actors ([`scripts/export_policy.py`](../scripts/export_policy.py), [`agent.py`](../src/pickplace/agent.py)), about 0.5 MB in all. Their actions match Stable-Baselines3 to within 0.00001 (tested) and take about 15 µs each.
- **Its camera in the live demo:** the server loads PyBullet's EGL renderer for speed, so the AI's camera frames come from it rather than from TinyRenderer as in the evaluation. On the same 100 development episodes, the fully learned controller placed 96 with EGL and 94 with TinyRenderer (placement error 11.7 and 11.8 mm).

## Give it an instruction

Type what the robot should do ("place the block in the green zone") and it plans and does it, step by step, with the same learned skills. The box and the plan panel sit under the view (above the pads on a phone). Any key press or touch stops the plan and hands the controls over. The messages are in the [protocol](../src/pickplace/remote/protocol.py) (`instruct`, `plan`, `step`, `plan_done`, `plan_error`); everything else about it is on its own page: **[Instructions](instructions.md)**.

## Taking turns

One person drives at a time. Anyone else who opens the link watches the same live view and joins a line, and the status shows their place ("Watching · #2 in line"). While someone is waiting, the driver's turn lasts 3 minutes, with a countdown next to the status, then control passes to the next in line and the previous driver goes to the back. With nobody waiting, you can drive as long as you like. If your connection drops, your tab keeps its seat for 5 seconds while it reconnects.

## Where to run it

| Where | Command |
|---|---|
| The live demo (Azure, public) | open https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/ |
| This computer | `python scripts/serve_remote.py --task place`, then open http://127.0.0.1:8000 |
| A phone on the same Wi-Fi | `TELEOP_TOKEN=<secret> python scripts/serve_remote.py --task place --host 0.0.0.0`, then open the printed link |
| Azure Container Apps (your own HTTPS link) | after `az login`: `ACR_NAME=<unique-name> deploy/deploy_aca.sh deploy` ([runbook](../deploy/RUNBOOK.md): tunnels, Docker, Azure, operations) |

On Windows, run it in WSL2: PyBullet has no Windows wheels ([runbook](../deploy/RUNBOOK.md#1-on-your-computer-plan-2a)). From WSL, reach a phone through a tunnel, since WSL's own address is private to the computer.

## Controls

| Action | Keyboard | Touch | Gamepad |
|---|---|---|---|
| Move (forward = into the screen) | <kbd>W</kbd> <kbd>A</kbd> <kbd>S</kbd> <kbd>D</kbd> or arrows | drag the stick | left stick or D-pad |
| Up / down | <kbd>E</kbd> / <kbd>Q</kbd> | ▲ / ▼ | RT / LT |
| Open / close the gripper | <kbd>Space</kbd> | Grip | A |
| Speed: fine, normal, fast (7, 24, 72 cm/s) | <kbd>1</kbd> <kbd>2</kbd> <kbd>3</kbd> | Speed | LB / RB |
| New episode / pause / help | <kbd>N</kbd> / <kbd>P</kbd> / <kbd>H</kbd> | buttons | Back / Start |
| Watch the AI / take over | <kbd>I</kbd> (or just move) | Watch AI / Take over | Y |

The display shows the gripper state, whether the cube is lifted, its distance to the goal, and the height of whatever the arm holds. The height turns green with "let go" once releasing would count as setting the cube down.

## The 3D view

The browser draws the scene itself ([`viewer3d.js`](../web/viewer3d.js), with [three.js](../web/vendor/three/README.md)), so the picture is as sharp as the screen: 4K on a 4K monitor, and the same on a phone at its native resolution. The server only sends where things are.

- **What arrives:** once per connection, a `scene` message (camera, cube, goal, play area, the robot's link names). Then each state, 24 times a second, carries the world pose of every robot link and of the cube: about 21 KB/s, against about 119 KB/s for video.
- **The robot model:** the same Franka Panda meshes the physics uses, exported by [`scripts/export_web_model.py`](../scripts/export_web_model.py) into one 1.4 MB file (16-bit positions, read natively by three.js), downloaded once and cached. The page serves three.js itself, compressed, so the Content-Security-Policy stays `script-src 'self'`.
- **The look:** studio lighting with soft shadows, which show how high the gripper is above the cube; true-colour tone mapping; anti-aliasing; the camera the controls follow.
- **The layout:** on a laptop or desktop the view spans the window's full width and takes all the height above the instruction box, which holds room for a plan from the start, so the view never jumps when one appears. The camera keeps its framing (it just holds the hand's whole reachable box from top to bottom): a wide window shows more of the room at the sides, a tall one more above and below. However big the window, the page draws at most a 4K picture. Phones keep a 4:3 view, with the pads below it or beside it.
- **Smooth and prompt:** motion is interpolated between states, one tick (42 ms) behind the newest. Rendering never takes more than half the page's main thread, and a device that can't keep up steps down in resolution, then drops shadows.
- **Slow devices:** without a GPU (software WebGL, a weak laptop or phone) the sharpest frames take 300 ms or more, and the held keys, resent every 100 ms, wait behind them; the arm stops 300 ms after the last one. So the page times the gap between frames: after two slow ones (over 60 ms) it jumps straight to the picture size that fits, instead of stepping down one level every 2 s, and it shows the view only once frames are smooth (at most 5 s after the first one). [`slow_view_check.js`](../scripts/slow_view_check.js) measures it in headless Chromium, which has no GPU: before (v11) the first held key left 313-326 ms after W and held keys were up to 526-570 ms apart, 0/3 checks; after, 3-99 ms and at most 237 ms apart, at three model delays (0, 2.5 s, 6 s). Live since v12: 3/3 in 3 of 3 runs on the live link, held keys at most 199 ms apart.
- **Video fallback:** browsers without WebGL 2, or a link with `?view=video`, get the server's JPEG stream as before. If the 3D view fails to load, the page switches to video by itself. `?quality=high` or `?quality=low` pins the 3D quality.
- **Server cost:** nothing is rendered for 3D viewers. A session where everyone watches in 3D costs about 2 ms of CPU per tick, against about one core for video.

## Architecture

```text
 Browser (laptop or phone)                         Server
┌──────────────────────────┐   WebSocket   ┌──────────────────────────────────────────────┐
│ 3D view (three.js):      │◄── scene ─────│ FastAPI + uvicorn, asyncio                    │
│ robot, cube, goal drawn  │◄── state ─────│  token, Origin check, rate limit, size cap    │
│ at the screen's own res. │   + poses     │  rooms: one driver, spectators, turn limits   │
│ display: gripper, height,│               │  bridge thread ◄─► worker queues              │
│ goal, delay, fps         │── controls ──►│                   ▲ ▼                         │
│ keyboard, touch, gamepad │── state acks ►│ simulation process, one per room, 24 Hz       │
│ → control names          │               │  driver: a person (input + dead-man) or the   │
│ AI bar, estimate outline,│◄── AI camera ─│  AI (camera → detector → estimate → numpy     │
│ camera inset (if open)   │   frames      │  SAC actors) → TeleopSession → env steps      │
│ (video view: JPEG frames │◄── frames ────│  → link poses (3D view)                       │
│  and frame acks instead) │               │  → render (EGL) → JPEG, only for video views  │
└──────────────────────────┘               └──────────────────────────────────────────────┘
```

## Measured

| Measured | |
|---|---|
| Live on Azure (Central India), from a laptop | 3D view: ping 32 ms, key press to picture **102 ms**, **143 fps** (Chrome on Windows). The video view before it: 136 ms, 13 fps |
| Live on Azure, from a phone on mobile data | works, in 3D and in video |
| Live on Azure, the AI (`teleop:v4`) | Drives on arrival on a laptop and on a phone on mobile data; the camera inset shows; a key press or a touch takes over; a pick-and-place by hand works; the AI drives again after 30 s without input. The check (`remote_smoke.py --ai`): the AI at 0.5×, its camera's frames 5.7 KB each |
| Held on Azure over a 60 s check | 3D view: 21.4 states/s with the AI driving again 30 s in (`teleop:v4`); 23.7 states/s with nobody driving (`teleop:v3`). Video view: 11.4 fps (11.1 fps before the server image switched to PyBullet's prebuilt build) |
| Session length on Azure | 330 s without a drop: no cut-off for open connections |
| Waking up after scale to zero | 23 s to the first frame; 0.2 s when it is already running. With the AI it still scales to zero: no replica 15 min after the last tab closed |
| Key press to frame, same machine | 85–100 ms median, 12 fps |
| Over a 1.6 Mbit/s link with 150 ms round trip | about 300 ms, 12 fps |
| Over a 0.4 Mbit/s link with 300 ms round trip | about 710 ms, 6 fps, and it stays there |
| 3D view, per viewer | 24 states a second with every link's pose, about 21 KB/s (0.17 Mbit/s); a 1.4 MB model and 170 KB of three.js on the first visit |
| Video view, per viewer | 480 × 360 JPEG at 12 fps, about 10 KB per frame: about 119 KB/s (1 Mbit/s) |
| The AI driving, a 3D viewer with the camera inset open (the server's Docker image, 4-core machine) | 24 ticks/s held (0–0.4% overruns), 45–76% of one CPU core, about 500 MB; the inset 2.7 frames/s on average (16 KB/s); 5 of 5 episodes placed in 25 s |
| Server cost | 3D viewers only: about 2 ms of CPU per tick, nothing rendered. With a video viewer: about one core, rendering takes about 34 ms per frame with the EGL renderer, 68 ms with TinyRenderer (`scripts/bench_stream.py`). While the AI drives: its camera's picture, about 40 ms per control step, so half to three quarters of a core at 0.5×; with a video viewer as well, it runs at about 0.45× |

## How it stays responsive and safe

- **Control names, not actions.** The page sends "forward" or "up"; one tested Python function turns them into robot motion, the same for keyboard, touch and gamepad. Directions follow the camera, which faces the robot so the arm never hides the cube.
- **Let go and it stops.** The page resends what is held every 100 ms; if nothing arrives for 300 ms (a dropped connection, a hidden tab) the arm stops and the gripper keeps its grip. The page reconnects by itself, and a dropped driver keeps the seat for 5 seconds, so a network switch doesn't hand control to the next in line.
- **Newest only, end to end.** The simulation keeps only its latest frame and state, the server sends a 3D view at most six states it hasn't acknowledged (a video view: three frames), and the page draws only the newest. On a slow link the update rate drops instead of the delay growing; without the acknowledgements, the 0.4 Mbit/s link's delay grew past 20 seconds within a minute.
- **Each simulation in its own process.** PyBullet's renderer would freeze the web server's event loop; a process keeps it responsive, contains crashes (the page reconnects to a new one), and frames shrink automatically when a slow CPU can't render them in time.
- **Locked down by default.** The server listens on localhost only; on a network it requires a token, and it refuses connections arriving through a tunnel without one. Cross-site pages can't connect, each client is rate-limited, one address can open at most 8 pages, and the protocol carries control names only, with no path to files or the shell. Behind the ingress the server counts the address the ingress saw, not one a visitor writes into a header. The page is served with a strict Content-Security-Policy, HSTS, and cross-origin isolation headers, and with camera, microphone and location switched off (game controllers stay allowed). A planner's reply is read up to 64 KB at most; anything larger, slower or malformed falls back to the built-in rules.

## Threat model

What the live demo protects, from whom, and what is left. It covers the remote-control server and its planner; the repository's CI and supply chain are in [SECURITY.md](../../../SECURITY.md).

**What matters:** the demo staying up and fair to share (a simulation per visitor, at most 10, and one driver per simulation), the server and its container not being taken over, and, in private mode, the token. There are no accounts, no personal data and no stored files: the server keeps sessions in memory only, and its logs hold event names, counters and the visitor's address, never the token.

**Who it defends against:** anyone on the internet who opens the page (public mode lets anyone drive, on purpose), a script that talks to the WebSocket directly, another website trying to use a visitor's browser, and a misbehaving or compromised planner.

| Threat | Defence | In code |
|---|---|---|
| A stranger drives a private server | A token of 16+ characters, compared in constant time; without one the server binds to localhost only, and refuses connections that arrive through a tunnel | `check_exposure`, `_handshake`, `proxied` |
| Another website opens a socket from a visitor's browser | The WebSocket's `Origin` must match the page's own host, checked before the connection is accepted | `origin_allowed` |
| The page is framed, injected into or leaks the token | CSP with `script-src 'self'` and `frame-ancestors 'none'`, `nosniff`, `Referrer-Policy: no-referrer`, COOP and CORP `same-origin`, HSTS, and camera, microphone and location off | `_security_headers` |
| Flooding: many messages, big messages, idle sockets | 50 messages/s per client (cut off past that), 4 KB per message (64 KB per frame at the WebSocket layer), a hello within 3 s, closed after 15 s of silence | `TokenBucket`, `parse_client_message`, `--ws-max-size` |
| One visitor holds every slot (many tabs, a script) | At most 12 open connections per address, counted by the address the ingress saw (a forged `X-Forwarded-For` is ignored); 10 simulations (one per tab), and when all are in use, one nobody has driven for 2 minutes goes to the newcomer; 20 viewers and a 3-minute turn in a shared room | `address_for_limits`, `max_conns_per_ip`, `Room` |
| Commands that reach beyond the robot | The protocol carries control names (`up`, `grip`) and instructions only, validated by a schema; there is no path to files, the shell or the simulation's internals | `protocol.py` |
| Instructions used to abuse the planner | Driver only, 200 characters, one at a time, one every 3 s per person | `_instruct` |
| A bad planner answer moves the arm wrongly | The answer must be valid JSON of at most 64 KB within 5 s, use only the scene's object and zone names, in a legal order, and at most 8 steps, and the zone must be reachable; anything else is refused or replaced by the built-in rules before the arm moves | `PlannerClient`, `validate_plan`, `ground_plan` |
| The planner is reached from outside | It has internal ingress only: reachable from the server inside the Azure environment, not from the internet | `deploy_aca.sh`, [RUNBOOK](../deploy/RUNBOOK.md) |
| A bug in the simulation takes the server down | Each simulation runs in its own process; a crash ends that session and the page reconnects to a new one | `worker.py` |
| The server process is taken over | Runs as a non-root user; its code is root-owned and read-only to it; a slim image without compilers or build tools; the image is scanned for known vulnerabilities on every change and weekly | `Dockerfile`, CI |
| A tampered dependency | Every Python package is installed against a hash lock, the base image by digest, GitHub Actions by commit SHA | [SECURITY.md](../../../SECURITY.md) |

**What is left, on purpose or by limit:**

- **Public mode is public.** Anyone can drive for 3 minutes and watch; that is the demo. Switch to private mode with `deploy_aca.sh private` to require a token.
- **Many addresses at once.** Someone with many IP addresses can still fill the waiting line and the 20 viewer slots. The per-address cap stops one visitor or one script, not a distributed attack; beyond that the server relies on Azure's own network protection, and scaling to zero keeps the cost of an attack bounded by the monthly budget alert.
- **One shared network counts as one address.** A classroom behind one router shares the limit of 8 pages; raise `remote.max_conns_per_ip` if that matters.
- **The token is in the link.** In private mode the link carries it after `#`, which browsers never send to the server or in a `Referer`, but it stays in browser history: share links privately and rotate with `deploy_aca.sh rotate-token`.
- **HSTS starts with the first visit.** It is not on browsers' preload list, so a very first visit by `http://` could be intercepted before the redirect; Azure's ingress redirects HTTP to HTTPS.
