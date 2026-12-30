# The page

Type a command, or drive the robot yourself. It runs on your own computer without Azure and without internet.

```bash
uvicorn --factory house_fetch.web.server:serve --port 8000
```

Then open `http://localhost:8000`.

| Setting | Meaning | Default |
|---|---|---|
| `HOUSE_STAGE` | which surfaces blocks may be on: 1, 2 or 3 (any surface of the room, and slipping wheels) | 3 |
| `PLANNER_URL` | a Plan Spec v3 planner | the robot's own rules |
| `HOUSE_TOKEN` | pages from other computers must send it: `https://<address>/#token=<token>` | only this computer may connect |
| `HOUSE_PUBLIC` | `1`: anyone who can reach the server may use it | off |
| `HOUSE_MAX_ROBOTS`, `HOUSE_MAX_PAGES` | robots at once; pages at once, waiting line included | 4, 20 |
| `HOUSE_IDLE_S` | a page that did nothing for this long is closed and offers Resume | 600 |

## How it works

- **One robot per page**, in its own process. When all are in use, a page waits in line and says its place.
- **The server sends poses, not pictures.** The browser draws the house, the robot and the views of its cameras with three.js.
- **The answer stands right under the text field.** When new blocks would help, a Reset button stands beside it. A room that was emptied gets a grey button with a tick and "fetched"; it still says what was fetched and what is left. New blocks come only with Reset.
- **You see what the robot sees.** While it drives, the small picture is the camera above the room, with a ring around the block it goes for; then it is the camera on its wrist. The buttons show which block lies in which room.
- **Driving by hand is offered only when the picture runs smoothly**, so nobody drives blind.
- **Dead-man:** the page sends the held keys every 100 ms. Nothing for 300 ms, or the page loses focus: the robot brakes.

## Keys

| | Drive | Arm |
|---|---|---|
| W A S D | forward, left, back, right on the screen | the same for the hand |
| J L | turn | |
| E Q | | up, down |
| Z X | | twist |
| Space | | grip, let go |
| Tab | to Arm mode | fold and drive |
| 1 2 3 | speed | speed |
| Esc | done: hand back | done: hand back |

A phone gets a touch stick and buttons, a gamepad the standard layout.

## Checks

```bash
HOUSE_STAGE=1 uvicorn --factory house_fetch.web.server:serve --port 8000
```

```bash
node scripts/browser_drive_check.cjs http://127.0.0.1:8000/ pictures/
```

It drives, grips and places a block with real key presses, touches and gamepad input in a real browser, then types a command. It needs Playwright.

```bash
node scripts/browser_answers_check.cjs http://127.0.0.1:8000/ pictures/
```

It empties the house on a laptop, a phone and a small phone, and in between asks twice, clicks twice and presses Reset on the way. Every answer must be right and in sight without scrolling.

```bash
python scripts/tester_gate.py
```

Gate T: 300 sessions of a difficult visitor at the robot behind the page. Before every fetch there are two to four commands with nothing to fetch, clicks that come too soon, a sentence no robot can do, and once a turn by hand. What the right answer is comes from the simulation, not from the robot.

```bash
python scripts/demo_gate.py --commands 300 --pages 10
```

It sends typed commands the way ten visitors would, and judges the result from what their pages receive.

## Azure

The demo is live, in public mode: **https://house-fetch.yellowsea-1b2af215.centralindia.azurecontainerapps.io/** (since 29 December 2026; [measured](results.md#the-live-demo)). Since 30 December 2026 the trained planner reads the sentences there. Since 31 December it runs today's version (image `v3`, commit `296433b`).

`deploy/` builds one image with the page, the robot and the rule planner, for its own Container App `house-fetch`. The script refuses any other app name, so it cannot touch the live demos. **It costs money while someone uses it.** You run it after your own `az login`, or in Azure Cloud Shell, where you are signed in already. A new Cloud Shell session often starts without the files of the last one, so get the project first:

```bash
cd ~ && { [ -d My-AI-Engineering-Journey ] || git clone --depth 1 https://github.com/SEVT-Logistics-Private-Limited/My-AI-Engineering-Journey.git; } && cd My-AI-Engineering-Journey/projects/house-fetch && git pull --ff-only
```

```bash
deploy/deploy_house.sh registry
```

```bash
ACR_NAME=<registry> TAG=v1 deploy/deploy_house.sh deploy
```

```bash
BUDGET_AMOUNT=10 BUDGET_EMAIL=<your address> deploy/deploy_house.sh budget
```

```bash
deploy/deploy_house.sh public
```

The last one lets anyone in without a token. A new version goes online with `ACR_NAME=<registry> TAG=v4 deploy/deploy_house.sh update`, each time with a new tag. The app scales to zero when nobody is there. `deploy/lock.sh` regenerates the hash-locked package list.

**Another planner.** Without a planner address the robot's own rules read the sentences. This lets the app `planner-house` of the same Azure environment read them, and
waits until House Fetch reaches it. The same command with an empty `PLANNER_URL` goes back to the rules:

```bash
PLANNER_URL=http://planner-house deploy/deploy_house.sh planner
```
