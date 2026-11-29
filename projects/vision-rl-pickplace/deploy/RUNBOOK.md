# Remote control runbook

How to run, share, deploy and operate the browser remote control. Commands assume
`projects/vision-rl-pickplace` as the working directory unless they `cd deploy`.

| Where | How | Who can drive |
|---|---|---|
| This computer | `python scripts/serve_remote.py --task place` | you (localhost only) |
| Phone on the same Wi-Fi | `--host 0.0.0.0` + `TELEOP_TOKEN` | anyone with the link |
| A friend elsewhere | a tunnel in front of the local server, token required | anyone with the link |
| A server (AWS EC2) | Docker Compose: app + Caddy (HTTPS) | link with token, or public mode |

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

## 2. Docker on your computer

```bash
cd deploy
cp .env.example .env        # set TELEOP_TOKEN (or TELEOP_PUBLIC=1); DOMAIN=localhost
docker compose up -d --build
```

Open `https://localhost/#token=...`. Caddy signs `localhost` with its own local
CA, so the browser warns once; to trust it instead:
`docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt .` and import that file.
The app container is reachable only by Caddy; only ports 80 and 443 are published.

Check it from a terminal (it takes control, waits for frames, toggles the gripper):

```bash
TELEOP_TOKEN=... SSL_CERT_FILE=root.crt python ../scripts/remote_smoke.py --url wss://localhost/ws
```

Behind a TLS-inspecting corporate proxy, pass its CA to the build (it is used for
the download step only and never stored in the image):
`docker build --secret id=ca,src=/path/to/ca.crt --build-arg HTTPS_PROXY=$HTTPS_PROXY -f deploy/Dockerfile .`

## 3. AWS EC2 (plan 2b)

1. **Instance.** x86 with 2 vCPU and 4 GiB, e.g. compute-optimised (c7i.large) or
   burstable in unlimited mode (t3.medium); check current pricing first. Avoid ARM
   (Graviton): PyBullet would have to be compiled for aarch64. One simulation needs
   about one vCPU (see Sizing), so keep `remote.max_sessions: 1` on 2 vCPU.
   AMI: Ubuntu 24.04 LTS, 20 GB disk.
2. **Network.** Allocate an Elastic IP and attach it. The security group allows
   inbound TCP 80 and 443 only: no SSH.
3. **Access.** An IAM instance profile with `AmazonSSMManagedInstanceCore` (Session
   Manager instead of SSH) plus `logs:CreateLogGroup`, `logs:CreateLogStream` and
   `logs:PutLogEvents` (CloudWatch logs). Connect with
   `aws ssm start-session --target <instance-id>` or from the EC2 console.
4. **DNS.** An A record `demo.example.com -> <Elastic IP>`. Caddy then gets a
   Let's Encrypt certificate on its own. HTTPS is needed anyway: the Gamepad API
   and screen wake lock only work on secure pages.
5. **Install and deploy** (in the Session Manager shell):

   ```bash
   sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2 git
   sudo systemctl enable --now docker
   git clone https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey.git
   cd My-AI-Engineering-Journey/projects/vision-rl-pickplace/deploy
   cp .env.example .env && nano .env   # DOMAIN, TELEOP_TOKEN or TELEOP_PUBLIC=1, AWS_REGION, TAG=v1
   sudo docker compose -f docker-compose.yml -f docker-compose.aws.yml up -d --build
   ```

   For a private repository, clone with a read-only deploy key, or build the image
   elsewhere, push it to ECR, and point `image:` at it. The first build compiles
   PyBullet (a few minutes).
6. **Survives a reboot.** Both services use `restart: unless-stopped` and Docker
   starts at boot: `sudo reboot`, then load the page again.
7. **Cost control.** Create an AWS Budgets alarm. Stop the instance when you aren't
   demoing (or schedule start/stop). A stopped instance still pays for its disk
   and its Elastic IP.

Done when `https://demo.example.com` works from a phone on mobile data and comes
back by itself after a reboot.

**Access modes.** Private: a token, links sent to chosen people. Public
(`TELEOP_PUBLIC=1`): no token, but one controller per simulation, a waiting room,
3-minute turns while anyone waits (`remote.session_limit_s`), and at most
`remote.max_sessions` simulations and `remote.max_viewers` spectators each.

## 4. Operations

**Deploy a new version.** Build with a new tag, keeping the old image for rollback:

```bash
git pull
sudo TAG=v2 docker compose -f docker-compose.yml -f docker-compose.aws.yml up -d --build
```

**Roll back.** Start the previous tag; its image is still on the host:
`sudo TAG=v1 docker compose -f docker-compose.yml -f docker-compose.aws.yml up -d`
(and set `TAG=v1` in `.env`). Prune old images only after a version has proved itself.

**Rotate the token** (leaked, or a demo is over): generate a new one, put it in
`.env`, then `sudo docker compose up -d`. The app container restarts with it,
everyone is disconnected, and old links stop working.

**Read the logs.** One JSON object per line:

```bash
sudo docker compose logs -f --no-log-prefix app | grep '^{' | jq -c .
sudo docker compose logs --no-log-prefix app | grep '"event":"metrics"' | jq -c '{ts, fps, overrun_pct, render_ms, client_delay_ms}'
```

On AWS they are in CloudWatch, log group `pickplace-remote`. A Logs Insights query:
`fields @timestamp, event, room, client_delay_ms, overrun_pct | filter event = "metrics" | sort @timestamp desc`.

**Health.** `GET /healthz` returns `{"ok": true, "sessions": n, "clients": m}`, or
503 if the housekeeping loop died. Docker's healthcheck polls it every 30 s.

### Log events

| Event | Meaning |
|---|---|
| `server_start` / `server_stop` | with `task`, `public`, `token` (present or not, never its value), `renderer` |
| `session_start` / `session_end` | a room's simulation starts / stops (`reason`: idle, evicted, shutdown; `outcomes` count) |
| `worker_start` / `worker_ready` | a simulation process starts (`startup_s`, `renderer`, `frame_size`) |
| `worker_crashed` / `worker_error` | it died (`exitcode`, traceback); connected pages reconnect to a new one |
| `connect` / `disconnect` | a page (`peer`, `role`) leaves with `reason`, `frames_sent`, `frames_skipped`, `dropped`, `bad_messages` |
| `controller` / `turn_over` | control changes hands / a public-mode turn ended |
| `episode_end` | `outcome` (SUCCESS, TOPPLED, ...), `seconds`, `episode` |
| `refused` | `reason`: origin, bad_token, token_required, hello_timeout, server_full, room_full, bad_room, version_mismatch |
| `bad_message` | a rejected message (first 5 per connection); the connection stays open |
| `frame_size` (warning) | rendering exceeded its budget, so frames got smaller |
| `metrics` (every 10 s per simulation) | see below |

`metrics` fields: `fps` rendered, `sent_fps` to the controller, `frames_skipped`
(frames a slow link didn't get), `overrun_pct` (ticks lost; should be 0), `late_pct`
(ticks that started late but caught up), `step_ms` / `render_ms` / `encode_ms`
(p50, p95), and the page's own `client_delay_ms` (key press to frame), `client_rtt_ms`
and `client_fps`.

### Sizing (measured)

- Rendering dominates. Operator view at 480x360: about 45 ms per frame with the EGL
  renderer (in the image) or 80 ms with TinyRenderer (frames then shrink to about
  344x258 to keep 12 fps). Physics: about 2.5 ms per 24 Hz tick. That makes one
  simulation about one vCPU.
- Video: about 10 KB per frame at 12 fps, roughly 1 Mbit/s per viewer.
- Delay from key press to frame: about 85-100 ms on the same machine; about 300 ms
  over a 1.6 Mbit/s link with 150 ms round trip; about 710 ms at 6 fps over
  0.4 Mbit/s with 300 ms. On every link it stays bounded: the server keeps at most
  three frames in flight per viewer.
- Image: about 0.9 GB.

### Troubleshooting

| Symptom | Cause and fix |
|---|---|
| "Wrong or missing token" | open the full link including `#token=...`; after a rotation, use the new one |
| "This server has no token, so it refuses connections through a tunnel" | restart with `TELEOP_TOKEN` set |
| "All simulations are busy" | `max_sessions` reached; the page retries by itself. Raise it on a bigger instance |
| Watching only | someone else is in control; you take over when they leave (or when their turn ends in public mode) |
| `refused` with `reason: origin` | a proxy rewrote the `Host` header; pass it through unchanged (Caddy does) |
| `frame_size` warnings, high `render_ms` | CPU too slow or shared: check `renderer: egl` in `worker_ready`, use a bigger instance, or lower `remote.stream_fps` |
| High `client_delay_ms` | slow link: the server already drops to fewer frames rather than lag; lower `jpeg_quality` or `frame_size` |
