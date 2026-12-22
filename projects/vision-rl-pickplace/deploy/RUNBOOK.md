# Remote control runbook

[← Project README](../README.md) · [Remote control](../docs/remote-control.md) · [Instructions](../docs/instructions.md)

How to run, share, deploy and operate the browser remote control. Commands run from
`projects/vision-rl-pickplace`.

| Where | How | Who can drive |
|---|---|---|
| This computer | `python scripts/serve_remote.py --task place` | you (localhost only) |
| Phone on the same Wi-Fi | `--host 0.0.0.0` + `TELEOP_TOKEN` | anyone with the link |
| A friend elsewhere | a tunnel in front of the local server, token required | anyone with the link |
| Azure Container Apps | `deploy/deploy_aca.sh deploy`; live (public): https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/ | link with token, or anyone in public mode |

A token is a random string of at least 16 characters, read only from the
`TELEOP_TOKEN` environment variable (never a flag or a committed file):

```bash
python -c "import secrets; print(secrets.token_urlsafe(24))"
```

Share links as `http(s)://HOST/#token=TOKEN`. The part after `#` is never sent to
a server, so it doesn't end up in a log, and the page removes it from the address bar.

## 1. On your computer (plan 2a)

```bash
pip install -e ".[remote]"
python scripts/serve_remote.py --task place          # open http://127.0.0.1:8000/
```

**On Windows, use WSL2.** PyBullet 3.2.5-3.2.7 has no Windows wheels, so a native
install has to compile it with the MSVC Build Tools. Under WSL2 it installs from a
prebuilt Linux wheel (Python 3.10 or 3.11). Tested: Ubuntu 22.04, Python 3.10, renderer `egl`.

1. In PowerShell: `wsl --install -d Ubuntu-22.04`, then open Ubuntu.
2. `sudo apt-get update && sudo apt-get install -y python3-venv build-essential git`
3. `git clone https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey.git`,
   `cd My-AI-Engineering-Journey/projects/vision-rl-pickplace`,
   `python3 -m venv .venv && source .venv/bin/activate`, `pip install -e ".[remote]"`.
4. `python scripts/serve_remote.py --task place`, then open http://127.0.0.1:8000 in the
   Windows browser: WSL forwards localhost.

**Phone on the same Wi-Fi.** Bind to every interface; the server refuses to do that without a token:

```bash
export TELEOP_TOKEN=$(python -c "import secrets; print(secrets.token_urlsafe(24))")
python scripts/serve_remote.py --task place --host 0.0.0.0
```

It prints `http://<your-LAN-IP>:8000/#token=...`. Open that on the phone (allow
port 8000 if your firewall asks). Landscape gives the biggest picture. Not from WSL:
its `172.x` address is private to the computer (the server says so), so use a tunnel
for the phone too, as below.

**A friend on another network (no cloud server).** Put a tunnel in front of the
local server. A tunnel makes a localhost server public, so set `TELEOP_TOKEN`
first. Without one, the server refuses every connection that arrives through a
proxy or tunnel (error `token_required`).

- Cloudflare quick tunnel (temporary HTTPS link, no account, no router ports): start
  the server first, then in a second terminal
  `cloudflared tunnel --protocol http2 --url http://localhost:8000`, and share
  `https://<random>.trycloudflare.com/#token=...`. Run the two in separate terminals:
  with no server answering, Cloudflare shows error 1033. `--protocol http2` avoids
  QUIC (UDP), which many networks block; it was needed here.
- Tailscale (private network of your devices and invited people):
  `tailscale serve 8000`, then share `https://<machine>.<tailnet>.ts.net/#token=...`.

Done when a friend on a different network completes a pick-and-place through the link.
Tested: from WSL2, a phone on 5G drove the arm through a Cloudflare quick tunnel.

## 2. The Docker image

The image serves plain HTTP on port 8000; HTTPS comes from Azure's ingress. To try it locally:

```bash
docker build -f deploy/Dockerfile -t pickplace-remote .
docker run -p 8000:8000 -e TELEOP_TOKEN=<16+ characters> pickplace-remote      # http://127.0.0.1:8000/#token=...
TELEOP_TOKEN=<same> python scripts/remote_smoke.py --url ws://127.0.0.1:8000/ws
TELEOP_TOKEN=<same> python scripts/remote_smoke.py --url ws://127.0.0.1:8000/ws --view 3d --ai   # the AI drives, its camera works
```

In the container the server listens on every interface, so it refuses to start
without `TELEOP_TOKEN` (or `TELEOP_PUBLIC=1`). It runs as a non-root user, renders
with EGL (Mesa's CPU rasterizer), and starts with
`uvicorn pickplace.remote.server:app --proxy-headers`. The image is about 0.9 GB and
builds in about a minute: it runs Python 3.11, the newest Python with a prebuilt PyBullet
wheel, so nothing compiles (`--only-binary` makes a pin without one fail fast instead).
Behind a TLS-inspecting corporate proxy, add
`--build-arg EXTRA_CA_PEM="$(cat proxy-ca.crt)" --build-arg HTTPS_PROXY=$HTTPS_PROXY`.

**Dependencies are locked.** The base image is pinned by digest, and the server's packages
are installed with `--require-hashes` from `deploy/requirements.txt`, a lock of every package
and its hashes. To change a version, edit the direct pins in `deploy/requirements.in`, then
regenerate the lock (needs Docker; it resolves inside the image's own Python):

```bash
deploy/lock.sh
```

Dependabot proposes these updates weekly, and its pull requests rebuild, scan and smoke-test the image.

## 3. Azure Container Apps (plan 2b)

**Before you start:** an Azure subscription (a free account works), the
[Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) with `az login`
done on your machine, and a budget amount for the cost alert. Azure credentials
never go into chat or into the repository: the script uses your own login.

| Resource | Setting |
|---|---|
| Resource group | `rg-robot-teleop`, Central India (the script checks that Container Apps is offered there) |
| Container Registry | Basic; no admin user: the app pulls with its managed identity |
| Container Apps environment | `cae-teleop`, Consumption plan, logs to a Log Analytics workspace |
| Container app | `teleop`: 4 vCPU / 8 GiB (`CPU` / `MEMORY` in `deploy_aca.sh`; every `deploy`, `update` and `rollback` sets it), external HTTPS ingress to port 8000 (WebSockets included), automatic `*.azurecontainerapps.io` address |
| Scaling | 0 to 1 replicas: scales to zero when idle; never more than one, because sessions live in the container's memory |
| Session affinity | sticky |
| Secret | `teleop-token`, passed in as `TELEOP_TOKEN` |
| Proxy trust | `FORWARDED_ALLOW_IPS` = the private ranges the ingress connects from, set by every `deploy`, `update` and `rollback` (and `aca.bicep`) |
| Budget | monthly, e-mail at 80% spent and at 100% forecast (optional) |

**Client addresses.** The server limits each address to 12 open pages (an office's 10 visitors often share one address), and behind the ingress it
must see the visitor's address, not the ingress's. uvicorn takes it from `X-Forwarded-For`, but only
from the proxies in `FORWARDED_ALLOW_IPS` (the image trusts only localhost), and then it uses the entry
the ingress appended, not one the visitor wrote. If a deploy ever runs without it, the logs show one
`proxy_untrusted` warning and the per-address limit switches off rather than applying to everyone at
once; roll out again with `deploy_aca.sh update` to set it.

**The live deployment** (public mode: no token, anyone can drive): https://teleop.yellowsea-1b2af215.centralindia.azurecontainerapps.io/

| | |
|---|---|
| Names | resource group `rg-robot-teleop` (Central India), environment `cae-teleop`, app `teleop` |
| Image | registry `teleop1172532610`, image `teleop:v12` (v12: on a device without a GPU the 3D view drops at once to a picture it draws smoothly, so held keys keep flowing; v11: a private room per browser tab, up to 10 at once, on 4 vCPU / 8 GiB; v10 turned on the five reliability enhancements: supervised pick and place in Watch the AI, wrist alignment, the occlusion check and grasp recovery, all in `config/default.yaml`; v9: v8's security hardening with Dependabot's server updates: fastapi 0.165.2, pydantic 2.14.4, PyYAML 6.0.4, uvicorn 0.55.0; v8 added the security hardening: hash-locked dependencies on a digest-pinned base, per-address connection cap, proxy trust, security headers; v7 added the full-width 3D view, v6 the instruction box, planner wake-up and studio 3D view), active revision `teleop--0000014` at 100% of traffic, `PLANNER_URL=http://planner`, `FORWARDED_ALLOW_IPS` set to the private ranges |
| Planner | app `planner` in the same environment: image `planner:v1` (the trained 551M model from the planner's repository), 4 vCPU / 8 GiB, **internal ingress only** with plain HTTP allowed inside the environment, 0-1 replicas (scales to zero; see [section 5](#5-instructions-plan-b) for the first instruction after idle) |
| Size | 4 vCPU / 8 GiB from v11 (10 visitors, a simulation each; 2 vCPU / 4 GiB up to v10), 0-1 replicas (scales to zero), sticky sessions, monthly budget alert |
| Build | `teleop:v10`: `az acr build` 1 min 37 s; `teleop:v9`: 1 min 39 s; `teleop:v8`: 1 min 52 s with every package checked against the lock's hashes; `teleop:v4`: 1 min 34 s, prebuilt wheels on Python 3.11 (`v1`: 6 min 46 s, about 5 of them compiling PyBullet); `deploy_aca.sh update` 2 min 57 s in all |
| Checked (v12) | `teleop:v12`, 21 December 2026, revision `teleop--0000014` (right after the rollout `teleop--0000013` was still listed as active with one replica; 10 of 10 requests served the v12 viewer, 3 of 3 the v12 page). `/healthz` OK. [`slow_view_check.js`](../scripts/slow_view_check.js) against the live link, in headless Chromium (no GPU): **3/3 checks in 3 of 3 runs**, the first held key 3-64 ms after W, held keys at most 199 ms apart (v11: first held key 3.7-4.4 s after the view appeared, one gap of 974 ms). 9 rooms with the AI driving plus one visitor already on the site (10 sessions), 200 s: **215 of 215 AI episodes `SUCCESS`**, 15.2-15.8 states/s per page, no errors; the 11th-visitor hand-on was not repeated so as not to take a real visitor's room (unchanged since v11). |
| Checked (v11) | `teleop:v11`, 21 December 2026, revision `teleop--0000013` (4 vCPU / 8 GiB). 10 pages at once on the live link, each in its own room with the AI driving, 200 s: **220 of 220 AI episodes `SUCCESS`**, 14.8-15.2 states/s per page. An 11th page arriving took over the room unused longest (closed with 4410) and drove at once. Found on a device without a GPU (headless Chromium): the first held key reached the server 3.7-4.4 s after the 3D view appeared, and one gap between held keys was 974 ms, past the arm's 300 ms dead-man; fixed for v12 (the view drops at once to a picture it draws smoothly, [remote-control.md](../docs/remote-control.md)). |
| Checked (v10) | `teleop:v10`, 9 December 2026: `az containerapp revision list` shows only `teleop--0000012` active, at 100% of traffic. `/healthz` OK. `remote_smoke.py --view 3d --ai`: the AI driving, handed back, its camera works. Two instructions (blue zone, green zone) carried out end to end, both planned by the built-in rules: the planner was asleep after the rollout (it takes ~35 s to wake, the server waits 5 s); a visitor's session then logged `planner_wake` `ready: true` in 18 ms. Held 140 s without a drop. **Watch the AI with the supervisors on: 38 of 38 AI episodes ended in `SUCCESS`** (that session: 43 of 43 outcomes `SUCCESS`, no failure). |
| Checked (v9) | `teleop:v9`, 8 December 2026: `az containerapp revision list` shows only `teleop--0000011` active, at 100% of traffic. Headers as in v8 (HSTS present, so the ingress is still trusted with uvicorn 0.55), no `proxy_untrusted` warning. `remote_smoke.py --view 3d --ai`: the AI driving, handed back, its camera works. Right after the rollout the planner was asleep: the first instructions got the built-in rules (`no answer within 5 s`), then `planner_wake` `ready: true` after 35.3 s and keep-warm wakes in 14-19 ms. |
| Checked (v8) | `teleop:v8`, 8 December 2026: `az containerapp revision list` shows only `teleop--0000010` active, at 100% of traffic. The page carries HSTS, Permissions-Policy, COOP and CORP (HSTS shows the ingress is trusted). `connect` events show each visitor's public address and there is no `proxy_untrusted` warning. `remote_smoke.py --view 3d --ai`: the AI driving, handed back, its camera sees the cube; `--instruct "place the block in the green zone"`: planned by the model in 0.8 s and carried out in 1.4 s of robot time. |
| Checked (v7) | `teleop:v7`, 7 December 2026: `az containerapp revision list` shows only `teleop--0000009` active, at 100% of traffic. In a browser on a laptop: the 3D view fills the page's width with the instruction box below it. |
| Checked (v6) | `teleop:v6`, 7 December 2026: opening the page woke the planner from zero, `planner_wake` `ready: true` after 38.6 s; 2 minutes later the keep-warm wake answered in 13 ms. On a phone: an instruction planned and carried out. |
| Checked (v5) | `teleop:v5` with `planner:v1`, 7 December 2026: the 35 shared cases against the deployed planner 35/35, median 497 ms, slowest 627 ms. In Chrome on a Windows laptop: *"pick the red block and keep it in the green zone"*, *"drop the red cube in the purple area"* and the blue zone were planned by the model (no *fallback* label; planner log `200`) and carried out, 1.2-1.3 s of robot time each; *"make me tea"* → *"I can only move the block into a coloured zone."* and *"put the blue block in the green zone"* → *"That object or place is not in this scene."* (planner log `422` for both, the arm did not move). The planner loads its weights in 4 s once its container runs. |
| Checked (v4) | `teleop:v4`: `remote_smoke.py --view 3d --ai --hold 60`: the AI driving (0.5×) on arrival, its camera's 320 × 240 frames (5.7 KB), handed back, the gripper responds, 21.4 states/s for 60 s without a drop (the AI drives again 30 s into the hold); `--view 3d --hold 60`: 21.0 states/s. In a browser on a laptop: the AI drives on open, the camera inset shows, a key press takes over, a pick-and-place by hand, the AI back after 30 s; on a phone on mobile data: the AI drives, a touch takes over. Scales to zero: no replica 15 min after the last tab closed. (`teleop:v3`: 23.7 states/s in 3D, 11.4 fps video; Chrome on a Windows laptop: delay 102 ms, 143 fps) |

**Deploy** (the quick path, with the Azure CLI):

```bash
az login
export ACR_NAME=teleop$RANDOM$RANDOM         # globally unique, 5-50 letters and digits; keep it
BUDGET_AMOUNT=10 BUDGET_EMAIL=you@example.com deploy/deploy_aca.sh deploy
```

It creates everything above, builds the image in the registry with `az acr build`
(no local Docker needed; a couple of minutes, nothing compiles), and
prints the link with a newly generated token. Set `TELEOP_TOKEN` to choose your
own, or `TELEOP_PUBLIC=1` for public mode. Re-running it is safe: existing
resources are reused.

**The repeatable path.** `deploy/aca.bicep` declares the same resources plus HTTP
health probes on `/healthz` (the quick path uses Container Apps' default TCP probes):
`deploy/deploy_aca.sh bicep`, or
`az deployment group create -g rg-robot-teleop -f deploy/aca.bicep -p acrName=$ACR_NAME teleopToken=... budgetAmount=10 budgetEmail=...`.
The image must already be in the registry. `az bicep build --file deploy/aca.bicep`
checks the template without deploying (CI runs it on every change).

**Tests right after the first deploy**, with the live deployment's results:

1. Open the link on your phone using mobile data, and complete a pick-and-place.
   Result: works. From a laptop: ping 26 ms, key press to frame 136 ms, 13 fps.
2. A 5-minute session: `TELEOP_TOKEN=... python scripts/remote_smoke.py --url wss://<app-url>/ws --hold 330`
   (no token in public mode). Container Apps documents a 240-second request timeout for
   HTTP ingress; this shows whether it cuts an open WebSocket. Result: held 330 s without
   a drop at 11.1 fps, so it doesn't. (A dropped driver's tab keeps the seat for
   `remote.resume_grace_s`, 5 s, anyway: that covers reloads and phone network switches.)
3. Cold start: run the same check after at least 10 minutes with nobody connected
   (the replica list is empty). Result: first frame after 23.0 s; warm, 0.2 s. If that is
   too slow for a demo, keep one replica warm while demoing:
   `MIN_REPLICAS=1 deploy/deploy_aca.sh scale`, then `MIN_REPLICAS=0 deploy/deploy_aca.sh scale` afterwards.

Done when the link works from a phone on mobile data, a 5-minute session stays
stable, and `deploy/deploy_aca.sh delete` (it deletes the resource group) removes everything.

**Switch modes on a running app.** `deploy` sets the mode only when it creates the app;
afterwards, switch with:

```bash
deploy/deploy_aca.sh public            # no token; the teleop-token secret stays stored, unused
deploy/deploy_aca.sh private           # a new token (or TELEOP_TOKEN=...); prints the link
```

`private` stores the new token first and then switches, so the app restarts once; the
link works once the new revision is up, about 1-2 minutes. With the Azure CLI directly:

```bash
az containerapp update -n teleop -g rg-robot-teleop --set-env-vars TELEOP_PUBLIC=1 --remove-env-vars TELEOP_TOKEN
az containerapp secret set -n teleop -g rg-robot-teleop --secrets teleop-token=<new token>
az containerapp update -n teleop -g rg-robot-teleop --set-env-vars TELEOP_PUBLIC=0 TELEOP_TOKEN=secretref:teleop-token
```

The first line switches to public; the last two switch back to private with a new token.

**Access modes.** Private: a token, with links sent to chosen people. Public
(`TELEOP_PUBLIC=1`, the live deployment): no token. **Every browser tab gets its own robot:**
the page asks for a private room for the tab (kept across a reload), so up to `remote.max_sessions`
(10) people drive their own simulations at once on the same link. With all 10 in use, a new
visitor gets the robot of a room nobody is in, else of one nobody has moved, gripped or
instructed for `remote.reclaim_s` (2 minutes; the AI driving on its own does not count): that
page says its robot was handed on and stays closed until reloaded. Otherwise the newcomer sees
"All robots are in use" and the page retries by itself. A link with `#room=<name>` still shares
one room on purpose: one driver at a time, the others watch and wait in line, and while anyone
waits the driver's turn lasts 3 minutes (`remote.session_limit_s`), with `remote.max_viewers`
spectators.

**Cost.** Idle cost is close to zero: the app scales to zero. An active replica is
billed per vCPU-second and GiB-second. The registry (Basic) has a small fixed daily
charge, and Log Analytics charges per GB of logs (a few lines per minute here).
Check current prices; the budget alert catches surprises.

Optional, later: deploy from GitHub Actions on every push to main (OIDC login,
`az acr build`, `az containerapp update`), and a custom domain with a free managed
certificate.

## 4. Operations

| Task | Command |
|---|---|
| Deploy a new version | `TAG=v2 deploy/deploy_aca.sh update` (builds `teleop:v2`, rolls it out) |
| Roll back | `TAG=v1 deploy/deploy_aca.sh rollback` (any tag still in the registry) |
| Rotate the token | `deploy/deploy_aca.sh rotate-token` (new secret, restart: everyone is disconnected; the new token works once the restart finishes, about 1-2 minutes, and old links stop working) |
| Switch to public / private | `deploy/deploy_aca.sh public` / `deploy/deploy_aca.sh private` (a new token; prints the link) |
| Live logs | `deploy/deploy_aca.sh logs` |
| State, image, revisions | `deploy/deploy_aca.sh status` |
| Keep it warm or let it sleep | `MIN_REPLICAS=1 deploy/deploy_aca.sh scale` / `MIN_REPLICAS=0 ...` |
| Remove everything | `deploy/deploy_aca.sh delete` |

**Logs** are JSON lines in the Log Analytics workspace. Per-session numbers, in
Logs (KQL); newer environments name the table `ContainerAppConsoleLogs` and the column `Log`:

```kusto
ContainerAppConsoleLogs_CL
| where ContainerAppName_s == "teleop"
| extend e = parse_json(Log_s)
| where tostring(e.event) == "metrics"
| project TimeGenerated, fps = toreal(e.fps), overrun_pct = toreal(e.overrun_pct),
          render_p95_ms = toreal(e.render_ms.p95), delay_ms = toreal(e.client_delay_ms)
```

**Health.** `GET /healthz` returns `{"ok": true, "sessions": n, "clients": m}`, or
503 if the housekeeping loop died. It backs the Container Apps probes.

### Log events

| Event | Meaning |
|---|---|
| `server_start` / `server_stop` | with `task`, `public`, `token` (present or not, never its value), `renderer` |
| `session_start` / `session_end` | a room's simulation starts / stops (`reason`: idle, evicted, shutdown; `outcomes` count) |
| `worker_start` / `worker_ready` | a simulation process starts (`startup_s`, `renderer`, `frame_size`) |
| `worker_crashed` / `worker_error` | it died (`exitcode`, traceback); connected pages reconnect to a new one |
| `connect` / `disconnect` | a page (`peer`, `role`) leaves with `reason`, `frames_sent`, `frames_skipped`, `dropped`, `bad_messages` |
| `controller` / `turn_over` | control changes hands (including a dropped driver's tab taking its seat back) / a public-mode turn ended |
| `episode_end` | `outcome` (SUCCESS, TOPPLED, ...), `seconds`, `episode`, `driver`; for a failed AI or plan episode, `stage` (`plan`, `perception`, `grasp` or `place`) |
| `refused` | `reason`: origin, bad_token, token_required, hello_timeout, server_full, room_full, too_many_connections, bad_room, version_mismatch |
| `proxy_untrusted` (warning, once) | connections come through a proxy the server does not trust (`FORWARDED_ALLOW_IPS` unset), so the per-address cap is off; roll out again with `deploy_aca.sh update` |
| `bad_message` | a rejected message (first 5 per connection); the connection stays open |
| `frame_size` (warning) | rendering exceeded its budget, so frames got smaller |
| `metrics` (every 10 s per simulation) | see below |

`metrics` fields: `fps` rendered, `sent_fps` to the driver, `frames_skipped`
(frames a slow link didn't get), `overrun_pct` (ticks lost; should be 0), `late_pct`
(ticks that started late but caught up), `step_ms` / `render_ms` / `encode_ms`
(p50, p95), and the page's own `client_delay_ms` (key press to frame), `client_rtt_ms`
and `client_fps`.

### Sizing (measured)

- Rendering dominates. Operator view at 480x360: about 45 ms per frame with the EGL
  renderer (in the image) or 80 ms with TinyRenderer (frames then shrink to about
  344x258 to keep 12 fps). Physics: about 2.5 ms per 24 Hz tick. One simulation
  needs about one vCPU when it renders video, so video viewers are the expensive case.
- 10 visitors at once (21 Dec 2026, a 4-core machine, the server and config of v11), each in
  their own room with the 3D view (the default page) and the AI driving, the heaviest 3D case:
  3.15 cores and 6.65 GiB (resident memory of the server and its simulations added up) over
  105 s, 16.6-21.4 states/s per page, 260 of 260 AI episodes `SUCCESS`. At 150 s an 11th visitor
  arrived: the room unused longest (the AI had driven it alone since its first second) was handed
  on with 4410, and the newcomer was driving at once. So the app runs at 4 vCPU / 8 GiB with
  `max_sessions: 10`; manual driving and typed instructions cost less than the AI's camera. A browser without WebGL 2 falls back
  to video, which renders frames on the server (above): a few such visitors at once slow
  everyone's simulation down; the 3D view is what the sizing assumes.
- Video: about 10 KB per frame at 12 fps, roughly 1 Mbit/s per viewer.
- "Watch the AI": the AI's camera takes a picture every control step (about 40 ms on a
  CPU), so while it drives at 0.5× it costs half to three quarters of a core; the
  simulation keeps 24 ticks/s (measured in the image on a 4-core machine). Its camera
  inset adds about 16 KB/s per viewer who opens it. It runs only while someone has the
  page open: the simulation still stops 60 s after the last visitor leaves, and the app
  still scales to zero (live, `teleop:v4`: no replica 15 minutes after the last tab closed).
- Delay from key press to frame: about 85-100 ms on the same machine; about 300 ms
  over a 1.6 Mbit/s link with 150 ms round trip; about 710 ms at 6 fps over
  0.4 Mbit/s with 300 ms. On every link it stays bounded: the server keeps at most
  three frames in flight per viewer.
- On Azure (Central India, 2 vCPU), from a laptop: ping 26 ms, key press to frame
  136 ms, 13 fps. A 330 s session held at 11 fps; a cold start takes 23 s to the first frame.

### Troubleshooting

| Symptom | Cause and fix |
|---|---|
| "Wrong or missing token" | open the full link including `#token=...`; after a rotation, use the new one |
| "This server has no token, so it refuses connections through a tunnel" | restart the local server with `TELEOP_TOKEN` set |
| "All robots are in use. Yours starts as soon as one is free." | all `max_sessions` (10) rooms are in use and none has been unused for 2 minutes; the page retries by itself |
| "Your robot was handed to a new visitor after 2 minutes unused" | all 10 robots were in use and this tab had not moved, gripped or instructed for `remote.reclaim_s`; reload for a new robot |
| "Too many pages open from your network" | one address has `remote.max_conns_per_ip` (12) pages open, e.g. a classroom behind one router: close some; the page retries by itself. Raise the limit in the config if a shared network needs more |
| Watching only | someone else is driving; you take over when they leave (or when their turn ends in public mode) |
| The first visit takes long | a cold start after scale to zero, about 23 s: keep one replica warm while demoing |
| The connection drops | a reload or a network switch (Azure's ingress held a 330 s session); the page reconnects by itself and the driver keeps the seat for 5 s |
| "Watching · #1 in line" | this tab shares a room with another that is driving: a `#room=` link, or a duplicated tab (browsers copy the tab's room). Open the plain link in a new tab for a robot of your own |
| The arm moves by itself ("AI driving") | "Watch the AI": a new simulation starts with the trained policies driving, and they drive again after 30 s without anyone pressing anything. Move or grip to take over. To turn it off: `autopilot.on_start: false` and `autopilot.resume_after_s: 0` in the config |
| `autopilot_unavailable` in the logs | the AI's policy files didn't load (an image built without `models/*.npz`): people drive as before; rebuild the image from the current Dockerfile |
| The new token is refused right after `rotate-token` or `private` | the restart takes about 1-2 minutes; try again then |
| Cloudflare error 1033 | the tunnel has no server to reach: start the server first, in its own terminal |
| `cloudflared` never connects | add `--protocol http2`: the default QUIC (UDP) is blocked on many networks |
| A phone can't open `http://172.x...` | that is a WSL address, private to the computer: use a tunnel |
| `pip install` fails building PyBullet on Windows | no Windows wheels: use WSL2 (section 1) |
| The 3D view doesn't load, or looks wrong on some device | open the link with `?view=video` (the server's video stream) or `?quality=low`; the page also falls back to video by itself when 3D fails |
| "This page was opened again in another tab" | the same tab's link opened twice (e.g. a duplicated tab); reload the one you want to drive from |
| `refused` with `reason: origin` | something in front of the app rewrote the `Host` header; it must pass it through |
| `frame_size` warnings, high `render_ms` | CPU too slow or shared: check `renderer: egl` in `worker_ready`, or lower `remote.stream_fps` |
| High `client_delay_ms` | slow link: the server already sends fewer frames rather than lag; lower `jpeg_quality` or `frame_size` |
| The app won't start | `deploy/deploy_aca.sh logs`: a token shorter than 16 characters, or neither a token nor `TELEOP_PUBLIC=1` |

## 5. Instructions (Plan B)

Instructions need a planner: a service with the plan API ([spec v1](../tests/fixtures/plan_spec_v1/PLAN_SPEC.md)) at `PLANNER_URL`.
Without one, the server's built-in rule planner answers (the page labels those plans "fallback planner used"), so the
feature always works. The URL is read from the environment (`planning.url_env` in the config), never from a file.

| Stage | Where the planner runs | `PLANNER_URL` |
|---|---|---|
| Early | the rules, as a service: `python scripts/fake_planner_server.py` | `http://localhost:8100` |
| First integration (M1) | the planner's Colab notebook (GPU), shared by a Cloudflare tunnel | `https://<random>.trycloudflare.com` |
| Local full test | the planner service on a laptop (CPU) | `http://localhost:8100` |
| Live | a second Container App, `planner`, **internal ingress only** | its internal address, e.g. `http://planner` |

```bash
python scripts/run_plan_fixtures.py --url $PLANNER_URL --markdown mismatches.md   # the 35 shared cases against the planner
python scripts/run_plan_fixtures.py --url $PLANNER_URL --cases tests/fixtures/plan_heldout_v1/plan_cases.jsonl --markdown heldout-mismatches.md --out heldout.json   # 300 held-out cases
python scripts/evaluate_instructions.py --planner-url $PLANNER_URL --n 200 --plan-only --out plans.json                  # 200 instructions, plans only
PLANNER_URL=$PLANNER_URL python scripts/serve_remote.py --task place               # the page, with that planner
PLANNER_URL=$PLANNER_URL python scripts/evaluate_instructions.py --workers 4       # the 100-instruction evaluation
```

File any mismatch as an issue on the planner's repository (`--markdown` writes it ready to paste): the contract is the
two repositories' shared fixtures, and a planner problem is fixed there.

**Deploy (with the planner's team).** The planner app is theirs (its image and its size); the teleop app only needs
to know where it is. This is how the live one was deployed:

1. Build the planner's image in the same registry, from the planner's repository with its weights downloaded
   (`scripts/fetch_weights.sh` there): `az acr build -r <registry> -t planner:v1 .`
2. Create the `planner` app in the same environment (`cae-teleop`), internal-only, with plain HTTP allowed inside the
   environment:
   ```bash
   az containerapp create -n planner -g rg-robot-teleop --environment cae-teleop \
     --image <registry>.azurecr.io/planner:v1 --registry-server <registry>.azurecr.io --registry-identity system \
     --ingress internal --target-port 8000 --cpu 4 --memory 8Gi --min-replicas 0 --max-replicas 1
   az containerapp ingress update -n planner -g rg-robot-teleop --type internal --allow-insecure true
   ```
   **`--allow-insecure` is required:** without it the environment answers `http://planner` with a redirect to HTTPS,
   the teleop server's planner client does not follow redirects, and every instruction falls back to the rules. The
   traffic never leaves the environment, and nothing outside it can reach the planner.
   To run the 35 shared cases against it from outside first, create it with `--ingress external`, run
   `scripts/run_plan_fixtures.py --url https://<its fqdn>`, then switch to internal as above.
3. `PLANNER_URL=http://planner ACR_NAME=<registry> deploy/deploy_aca.sh planner-url` sets it on the teleop app (a new
   revision starts). Empty `PLANNER_URL=` removes it again: back to the built-in rules. For a first deploy, set
   `PLANNER_URL` when running `deploy_aca.sh deploy` or `bicep` (the Bicep parameter is `plannerUrl`).
4. Build and roll out the image that has the instruction code: `TAG=v5 deploy/deploy_aca.sh update`
   (the image now also installs `httpx`, the planner client).
5. Check it end to end, on the live link: `python scripts/remote_smoke.py --url wss://<teleop-app>/ws --instruct "place the block in the green zone" --timeout 120`.
   It passes only if a plan arrives, every step reports running then done and the episode ends in success.
   Then `az containerapp logs show -n planner -g rg-robot-teleop --tail 10 --format text` must show one
   `POST /plan ... 200` per instruction: the rules give the same plans for simple wording, so this is what proves the
   model answered.
6. **Choose how the planner idles.** Its image is 3.4 GB, so a cold start takes longer than the 5 s the server waits:
   - *Always on* (`--min-replicas 1`): every instruction gets the model, billed all the time (about 4× the size of the
     teleop app, around the clock).
   - *Scale to zero* (`--min-replicas 0`, the live setting): almost free when idle. The teleop server wakes the
     planner as soon as someone opens the page (a `GET /healthz`), and again every `planning.keep_warm_s` (2 min) while
     anyone stays, so the planner is usually up by the first instruction and scales to zero about 5 minutes after the
     last visitor leaves. The log shows each wake-up as `planner_wake` (`ready`, `ms`). An instruction sent before the
     planner is up gets *"Planner waking up…"*, then the built-in rules after 5 s (a label, not a failure).

Done when an instruction typed on a phone, using the live link, ends with the block in the right zone.
*Status: live since 7 December 2026 with the trained 551M planner (`planner:v1`); the results are in the
[live deployment](#3-azure-container-apps-plan-2b) table.*
