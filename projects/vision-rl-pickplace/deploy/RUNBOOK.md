# Remote control runbook

How to run, share, deploy and operate the browser remote control. Commands run from
`projects/vision-rl-pickplace`.

| Where | How | Who can drive |
|---|---|---|
| This computer | `python scripts/serve_remote.py --task place` | you (localhost only) |
| Phone on the same Wi-Fi | `--host 0.0.0.0` + `TELEOP_TOKEN` | anyone with the link |
| A friend elsewhere | a tunnel in front of the local server, token required | anyone with the link |
| Azure Container Apps | `deploy/deploy_aca.sh deploy` | link with token, or public mode |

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

**Phone on the same Wi-Fi.** Bind to every interface; the server refuses to do that without a token:

```bash
export TELEOP_TOKEN=$(python -c "import secrets; print(secrets.token_urlsafe(24))")
python scripts/serve_remote.py --task place --host 0.0.0.0
```

It prints `http://<your-LAN-IP>:8000/#token=...`. Open that on the phone (allow
port 8000 if your firewall asks). Landscape gives the biggest picture.

**A friend on another network (no cloud server).** Put a tunnel in front of the
local server. A tunnel makes a localhost server public, so set `TELEOP_TOKEN`
first. Without one, the server refuses every connection that arrives through a
proxy or tunnel (error `token_required`).

- Cloudflare quick tunnel (temporary HTTPS link, no account, no router ports):
  `cloudflared tunnel --url http://localhost:8000`, then share
  `https://<random>.trycloudflare.com/#token=...`.
- Tailscale (private network of your devices and invited people):
  `tailscale serve 8000`, then share `https://<machine>.<tailnet>.ts.net/#token=...`.

Done when a friend on a different network completes a pick-and-place through the link.

## 2. The Docker image

The image serves plain HTTP on port 8000; HTTPS comes from Azure's ingress. To try it locally:

```bash
docker build -f deploy/Dockerfile -t pickplace-remote .
docker run -p 8000:8000 -e TELEOP_TOKEN=<16+ characters> pickplace-remote      # http://127.0.0.1:8000/#token=...
TELEOP_TOKEN=<same> python scripts/remote_smoke.py --url ws://127.0.0.1:8000/ws
```

In the container the server listens on every interface, so it refuses to start
without `TELEOP_TOKEN` (or `TELEOP_PUBLIC=1`). It runs as a non-root user, renders
with EGL (Mesa's CPU rasterizer), and starts with
`uvicorn pickplace.remote.server:app --proxy-headers`. The image is about 0.9 GB.
Behind a TLS-inspecting corporate proxy, add
`--build-arg EXTRA_CA_PEM="$(cat proxy-ca.crt)" --build-arg HTTPS_PROXY=$HTTPS_PROXY`.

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
| Container app | `teleop`: 2 vCPU / 4 GiB, external HTTPS ingress to port 8000 (WebSockets included), automatic `*.azurecontainerapps.io` address |
| Scaling | 0 to 1 replicas: scales to zero when idle; never more than one, because sessions live in the container's memory |
| Session affinity | sticky |
| Secret | `teleop-token`, passed in as `TELEOP_TOKEN` |
| Budget | monthly, e-mail at 80% spent and at 100% forecast (optional) |

**Deploy** (the quick path, with the Azure CLI):

```bash
az login
export ACR_NAME=teleop$RANDOM$RANDOM         # globally unique, 5-50 letters and digits; keep it
BUDGET_AMOUNT=10 BUDGET_EMAIL=you@example.com deploy/deploy_aca.sh deploy
```

It creates everything above, builds the image in the registry with `az acr build`
(no local Docker needed; the first build compiles PyBullet, a few minutes), and
prints the link with a newly generated token. Set `TELEOP_TOKEN` to choose your
own, or `TELEOP_PUBLIC=1` for public mode. Re-running it is safe: existing
resources are reused.

**The repeatable path.** `deploy/aca.bicep` declares the same resources plus HTTP
health probes on `/healthz` (the quick path uses Container Apps' default TCP probes):
`deploy/deploy_aca.sh bicep`, or
`az deployment group create -g rg-robot-teleop -f deploy/aca.bicep -p acrName=$ACR_NAME teleopToken=... budgetAmount=10 budgetEmail=...`.
The image must already be in the registry. `az bicep build --file deploy/aca.bicep`
checks the template without deploying (CI runs it on every change).

**Tests right after the first deploy:**

1. Open the link on your phone using mobile data, and complete a pick-and-place.
2. A 5-minute session: `TELEOP_TOKEN=... python scripts/remote_smoke.py --url wss://<app-url>/ws --hold 330`.
   Container Apps documents a 240-second request timeout for HTTP ingress; this shows
   whether it cuts an open WebSocket. If it does, the page reconnects by itself within
   a second, and the driver keeps control: a dropped driver's tab keeps the seat for
   `remote.resume_grace_s` (5 s) before the next person in line takes over.
3. Cold start: run the same check after at least 10 minutes with nobody connected.
   It reports "first frame after N s". If that is too slow for a demo, keep one
   replica warm while demoing: `MIN_REPLICAS=1 deploy/deploy_aca.sh scale`, then
   `MIN_REPLICAS=0 deploy/deploy_aca.sh scale` afterwards.

Done when the link works from a phone on mobile data, a 5-minute session stays
stable, and `deploy/deploy_aca.sh delete` (it deletes the resource group) removes everything.

**Access modes.** Private: a token, with links sent to chosen people. Public
(`TELEOP_PUBLIC=1`): no token, but one driver per simulation, a waiting room,
3-minute turns while anyone waits (`remote.session_limit_s`), at most
`remote.max_sessions` simulations, and `remote.max_viewers` spectators each.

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
| Rotate the token | `deploy/deploy_aca.sh rotate-token` (new secret, restart: everyone is disconnected and old links stop working) |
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
| `episode_end` | `outcome` (SUCCESS, TOPPLED, ...), `seconds`, `episode` |
| `refused` | `reason`: origin, bad_token, token_required, hello_timeout, server_full, room_full, bad_room, version_mismatch |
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
  needs about one vCPU, so 2 vCPU fits one simulation with room for the server.
- Video: about 10 KB per frame at 12 fps, roughly 1 Mbit/s per viewer.
- Delay from key press to frame: about 85-100 ms on the same machine; about 300 ms
  over a 1.6 Mbit/s link with 150 ms round trip; about 710 ms at 6 fps over
  0.4 Mbit/s with 300 ms. On every link it stays bounded: the server keeps at most
  three frames in flight per viewer.

### Troubleshooting

| Symptom | Cause and fix |
|---|---|
| "Wrong or missing token" | open the full link including `#token=...`; after a rotation, use the new one |
| "This server has no token, so it refuses connections through a tunnel" | restart the local server with `TELEOP_TOKEN` set |
| "All simulations are busy" | `max_sessions` reached; the page retries by itself |
| Watching only | someone else is driving; you take over when they leave (or when their turn ends in public mode) |
| The first visit takes long | a cold start after scale to zero: keep one replica warm while demoing |
| The connection drops every few minutes | the ingress request timeout; the page reconnects by itself and the driver keeps the seat (see the 5-minute test) |
| "This page was opened again in another tab" | the same tab's link opened twice (e.g. a duplicated tab); reload the one you want to drive from |
| `refused` with `reason: origin` | something in front of the app rewrote the `Host` header; it must pass it through |
| `frame_size` warnings, high `render_ms` | CPU too slow or shared: check `renderer: egl` in `worker_ready`, or lower `remote.stream_fps` |
| High `client_delay_ms` | slow link: the server already sends fewer frames rather than lag; lower `jpeg_quality` or `frame_size` |
| The app won't start | `deploy/deploy_aca.sh logs`: a token shorter than 16 characters, or neither a token nor `TELEOP_PUBLIC=1` |
