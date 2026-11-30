# Remote control: play it in your browser

[← Project README](../README.md) · [Results](results.md) · [How it works](how-it-works.md) · [Engineering challenges](engineering-challenges.md)

> **Live demo: [open it and drive](https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/).** No sign-in. If nobody has used it for a while, the first visit takes about 20–25 seconds while the server wakes up: it scales to zero when idle.

Drive the arm yourself from a laptop or a phone. The simulation runs on a server; the page draws it in 3D at the screen's own resolution and sends keyboard, touch or gamepad input back. To run it yourself, share it from your computer or deploy your own copy, see the [runbook](../deploy/RUNBOOK.md).

**On this page:** [Taking turns](#taking-turns) · [Where to run it](#where-to-run-it) · [Controls](#controls) · [The 3D view](#the-3d-view) · [Architecture](#architecture) · [Measured](#measured) · [How it stays responsive and safe](#how-it-stays-responsive-and-safe)

<img src="../assets/remote_laptop.gif" width="560" alt="Animation of the 3D view on a laptop, driven with the keyboard: the arm reaches the red cube, grips and lifts it, carries it to the green goal, lowers it until the height chip turns green with let go, releases it, and a banner reads Placed on the goal"> <img src="../assets/remote_phone.gif" width="206" alt="Animation of the same 3D view on a phone held upright, driven by touch: the stick, the up and down buttons and the grip button light up as the arm picks up the cube, carries it to the green goal and sets it down">

*Real episodes in the 3D view, in real time: a laptop driven with the keyboard (left) and a phone held upright, driven by touch (right). A scripted player ([`browser_player.js`](../scripts/browser_player.js)) drives the live page like a person would, from only what the page receives, and logs the episode (`--log`); [`render_replay.js`](../scripts/render_replay.js) then plays the log back through the real page on a virtual clock, frame by frame at full quality, so the GIFs are as sharp as the view itself on any machine.*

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

The display shows the gripper state, whether the cube is lifted, its distance to the goal, and the height of whatever the arm holds. The height turns green with "let go" once releasing would count as setting the cube down.

## The 3D view

The browser draws the scene itself ([`viewer3d.js`](../web/viewer3d.js), with [three.js](../web/vendor/three/README.md)), so the picture is as sharp as the screen: 4K on a 4K monitor, and the same on a phone at its native resolution. The server only sends where things are.

- **What arrives:** once per connection, a `scene` message (camera, cube, goal, play area, the robot's link names). Then each state, 24 times a second, carries the world pose of every robot link and of the cube: about 21 KB/s, against about 119 KB/s for video.
- **The robot model:** the same Franka Panda meshes the physics uses, exported by [`scripts/export_web_model.py`](../scripts/export_web_model.py) into one 1.4 MB file (16-bit positions, read natively by three.js), downloaded once and cached. The page serves three.js itself, compressed, so the Content-Security-Policy stays `script-src 'self'`.
- **The look:** studio lighting with soft shadows, which show how high the gripper is above the cube; true-colour tone mapping; anti-aliasing; the camera the controls follow.
- **Smooth and prompt:** motion is interpolated between states, one tick (42 ms) behind the newest. Rendering never takes more than half the page's main thread, and a device that can't keep up steps down in resolution, then drops shadows.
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
│ → control names          │               │  input + dead-man → TeleopSession → env.step  │
│ (video view: JPEG frames │◄── frames ────│  → link poses (3D view)                       │
│  and frame acks instead) │               │  → render (EGL) → JPEG, only for video views  │
└──────────────────────────┘               └──────────────────────────────────────────────┘
```

## Measured

| Measured | |
|---|---|
| Live on Azure (Central India), from a laptop | 3D view: ping 32 ms, key press to picture **102 ms**, **143 fps** (Chrome on Windows). The video view before it: 136 ms, 13 fps |
| Live on Azure, from a phone on mobile data | works, in 3D and in video |
| Held on Azure over a 60 s check | 3D view: 23.7 states/s. Video view: 11.4 fps (11.1 fps before the server image switched to PyBullet's prebuilt build) |
| Session length on Azure | 330 s without a drop: no cut-off for open connections |
| Waking up after scale to zero | 23 s to the first frame; 0.2 s when it is already running |
| Key press to frame, same machine | 85–100 ms median, 12 fps |
| Over a 1.6 Mbit/s link with 150 ms round trip | about 300 ms, 12 fps |
| Over a 0.4 Mbit/s link with 300 ms round trip | about 710 ms, 6 fps, and it stays there |
| 3D view, per viewer | 24 states a second with every link's pose, about 21 KB/s (0.17 Mbit/s); a 1.4 MB model and 170 KB of three.js on the first visit |
| Video view, per viewer | 480 × 360 JPEG at 12 fps, about 10 KB per frame: about 119 KB/s (1 Mbit/s) |
| Server cost | 3D viewers only: about 2 ms of CPU per tick, nothing rendered. With a video viewer: about one core, rendering takes about 34 ms per frame with the EGL renderer, 68 ms with TinyRenderer (`scripts/bench_stream.py`) |

## How it stays responsive and safe

- **Control names, not actions.** The page sends "forward" or "up"; one tested Python function turns them into robot motion, the same for keyboard, touch and gamepad. Directions follow the camera, which faces the robot so the arm never hides the cube.
- **Let go and it stops.** The page resends what is held every 100 ms; if nothing arrives for 300 ms (a dropped connection, a hidden tab) the arm stops and the gripper keeps its grip. The page reconnects by itself, and a dropped driver keeps the seat for 5 seconds, so a network switch doesn't hand control to the next in line.
- **Newest only, end to end.** The simulation keeps only its latest frame and state, the server sends a 3D view at most six states it hasn't acknowledged (a video view: three frames), and the page draws only the newest. On a slow link the update rate drops instead of the delay growing; without the acknowledgements, the 0.4 Mbit/s link's delay grew past 20 seconds within a minute.
- **Each simulation in its own process.** PyBullet's renderer would freeze the web server's event loop; a process keeps it responsive, contains crashes (the page reconnects to a new one), and frames shrink automatically when a slow CPU can't render them in time.
- **Locked down by default.** The server listens on localhost only; on a network it requires a token, and it refuses connections arriving through a tunnel without one. Cross-site pages can't connect, each client is rate-limited, and the protocol carries control names only, with no path to files or the shell.
