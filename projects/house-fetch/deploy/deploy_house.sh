#!/usr/bin/env bash
# Put the House Fetch web demo online as its own Azure Container App, "house-fetch", next to the live apps: same resource
# group, registry and environment. The live apps are never touched. You run it after your own `az login`: Azure
# credentials never leave your machine.
#
#   export ACR_NAME=<the live registry's name>        # deploy/deploy_house.sh registry   prints it
#   TAG=v1 deploy/deploy_house.sh deploy      # build the image in the registry, create the app; prints the link
#   TAG=v2 deploy/deploy_house.sh update      # build and roll out a new version
#   BUDGET_AMOUNT=10 BUDGET_EMAIL=you@example.com deploy/deploy_house.sh budget     # monthly cost alert for this app
#   deploy/deploy_house.sh status | url | logs | delete-app
#   deploy/deploy_house.sh public             # no token: anyone with the plain link can use it (scales to zero when idle)
#   deploy/deploy_house.sh rotate-token       # token mode with a new link; old links stop working (also undoes public)
#   PLANNER_URL=http://planner-house deploy/deploy_house.sh planner     # ask this Plan Spec v3 planner; empty: the built-in rules
#   MIN_REPLICAS=1 deploy/deploy_house.sh scale       # keep it warm while demoing (0 again: scales to zero)
#   deploy/deploy_house.sh stage <empty dir>          # only assemble the build context (local Docker tests)
#
# Settings (environment, defaults in brackets):
#   RESOURCE_GROUP [rg-robot-teleop]  ENV_NAME [cae-teleop]  ACR_NAME (required)  APP_NAME [house-fetch]  TAG (required to build)
#   MIN_REPLICAS [0]  HOUSE_TOKEN [generated]  HOUSE_STAGE [3]  MAX_ROBOTS [10]
# Based on projects/pickplace-abcd/deploy/deploy_abcd.sh at a2a03a3.
set -euo pipefail

RG="${RESOURCE_GROUP:-rg-robot-teleop}"
ENV_NAME="${ENV_NAME:-cae-teleop}"
APP="${APP_NAME:-house-fetch}"
TAG="${TAG:-}"
REPO="house-fetch"
MIN_REPLICAS="${MIN_REPLICAS:-0}"
STAGE="${HOUSE_STAGE:-3}"
MAX_ROBOTS="${MAX_ROBOTS:-10}"
DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOUSE_DIR="$(dirname "$DEPLOY_DIR")"
PROXY_ENV="FORWARDED_ALLOW_IPS=127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10"

die() { echo "error: $*" >&2; exit 1; }
say() { echo "==> $*"; }

# Before anything that talks to Azure: only ever this app.
check_name() {
  [[ "$APP" =~ ^house-fetch(-[a-z0-9]+)*$ ]] || die "APP_NAME must start with 'house-fetch': this script never touches another app"
}
preflight() {
  check_name
  command -v az >/dev/null || die "install the Azure CLI: https://learn.microsoft.com/cli/azure/install-azure-cli"
  az account show -o none 2>/dev/null || die "run 'az login' first"
  [[ "$MIN_REPLICAS" =~ ^[01]$ ]] || die "MIN_REPLICAS is 0 or 1"
  az extension add --name containerapp --upgrade --only-show-errors -o none
  az containerapp env show -n "$ENV_NAME" -g "$RG" -o none 2>/dev/null || die "no Container Apps environment $ENV_NAME in $RG"
}
preflight_build() {
  preflight
  [[ "${ACR_NAME:-}" =~ ^[a-zA-Z0-9]{5,50}$ ]] || die "set ACR_NAME to the live registry's name ('$0 registry' prints it)"
  [[ "$TAG" =~ ^[A-Za-z0-9._-]{1,128}$ ]] || die "set TAG, for example TAG=v1 (letters, digits, '.', '_' and '-')"
  [[ "$STAGE" =~ ^[123]$ ]] || die "HOUSE_STAGE is 1, 2 or 3"
  [[ "$MAX_ROBOTS" =~ ^([1-9]|1[0-9]|20)$ ]] || die "MAX_ROBOTS is 1 to 20"
  az acr show -n "$ACR_NAME" -g "$RG" -o none 2>/dev/null || die "no registry $ACR_NAME in $RG"
}

image() { echo "${ACR_NAME}.azurecr.io/${REPO}:${TAG}"; }
fqdn() { az containerapp show -n "$APP" -g "$RG" --query properties.configuration.ingress.fqdn -o tsv; }
exists() { az "$@" -o none 2>/dev/null; }
new_token() { python3 -c "import secrets; print(secrets.token_urlsafe(24))"; }

# Exactly the files the image needs, in the layout deploy/Dockerfile expects.
cmd_stage() {
  local ctx="$1"
  [[ -n "$ctx" ]] || die "usage: $0 stage <empty dir>"
  mkdir -p "$ctx"
  [[ -z "$(ls -A "$ctx")" ]] || die "$ctx is not empty"
  cp -R "$HOUSE_DIR/config" "$HOUSE_DIR/src" "$HOUSE_DIR/web" "$HOUSE_DIR/assets" "$ctx/"
  find "$ctx" \( -name __pycache__ -o -name '*.egg-info' -o -name 'MUJOCO_LOG.TXT' \) -prune -exec rm -rf {} +
  (cd "$ctx/src/house_fetch/planning/spec_v3" && python3 - <<'PY'
import hashlib, pathlib, sys
for line in pathlib.Path("SHA256SUMS").read_text().splitlines():
    want, name = line.split()
    if hashlib.sha256(pathlib.Path(name.lstrip("*")).read_bytes()).hexdigest() != want:
        sys.exit(f"spec_v3/{name} is not the agreed file")
PY
  ) || die "the planner contract was changed"
  cp "$DEPLOY_DIR/Dockerfile" "$DEPLOY_DIR/requirements.txt" "$ctx/"
  say "build context in $ctx ($(du -sh "$ctx" | cut -f1))"
}

build() {
  local ctx
  ctx="$(mktemp -d)/ctx"
  cmd_stage "$ctx"
  say "building ${REPO}:${TAG} in the registry $ACR_NAME (wheels only: a few minutes)"
  az acr build -r "$ACR_NAME" -t "${REPO}:${TAG}" -f "$ctx/Dockerfile" "$ctx" -o none
  rm -rf "$(dirname "$ctx")"
}

cmd_deploy() {
  preflight_build
  exists containerapp show -n "$APP" -g "$RG" && die "app $APP exists: use '$0 update'"
  local token="${HOUSE_TOKEN:-$(new_token)}"
  [[ "$token" =~ ^[A-Za-z0-9._~-]{16,}$ ]] || die "HOUSE_TOKEN: 16 or more letters, digits and . _ ~ -"
  build
  say "container app $APP: 4 vCPU / 8 GiB, up to $MAX_ROBOTS robots, HTTPS ingress to port 8000, replicas $MIN_REPLICAS-1"
  az containerapp create -n "$APP" -g "$RG" --environment "$ENV_NAME" \
    --image "$(image)" --registry-server "${ACR_NAME}.azurecr.io" --registry-identity system \
    --ingress external --target-port 8000 --cpu 4 --memory 8Gi --min-replicas "$MIN_REPLICAS" --max-replicas 1 \
    --secrets "house-token=$token" \
    --env-vars "HOUSE_TOKEN=secretref:house-token" "HOUSE_STAGE=$STAGE" "HOUSE_MAX_ROBOTS=$MAX_ROBOTS" "HOUSE_MAX_PAGES=30" "$PROXY_ENV" -o none
  az containerapp ingress sticky-sessions set -n "$APP" -g "$RG" --affinity sticky -o none
  say "no budget alert yet: BUDGET_AMOUNT=10 BUDGET_EMAIL=you@example.com $0 budget"
  say "done. Open (keep the link private: it carries the token):"
  echo "https://$(fqdn)/#token=${token}"
}

cmd_update() {
  preflight_build
  exists containerapp show -n "$APP" -g "$RG" || die "no app $APP yet: use '$0 deploy'"
  build
  say "rolling out $(image)"
  az containerapp update -n "$APP" -g "$RG" --image "$(image)" \
    --set-env-vars "HOUSE_STAGE=$STAGE" "HOUSE_MAX_ROBOTS=$MAX_ROBOTS" "$PROXY_ENV" -o none
  cmd_status
}

# The version of the planner House Fetch gets answers from. The app itself is asked: nothing outside its Azure environment can reach planner-house.
planner_version() {
  curl -fsS --max-time 10 "https://$(fqdn)/healthz" 2>/dev/null | python3 -c "
import json, sys
planner = json.load(sys.stdin)['planner']
sys.exit(print(planner['version']) if planner['mode'] == 'service' and planner['healthy'] else 1)" 2>/dev/null
}
cmd_planner() {
  preflight
  local url="${PLANNER_URL:-}" version
  if [[ -z "$url" ]]; then
    say "sentences are read by the built-in rules"
    az containerapp update -n "$APP" -g "$RG" --remove-env-vars PLANNER_URL -o none
    return
  fi
  # Without encryption only to a neighbour, whose name has no dots: never over the internet.
  [[ "$url" =~ ^(https://[A-Za-z0-9.-]+|http://[a-z0-9-]+)$ ]] || die "PLANNER_URL is http://<an app of the same environment>, like http://planner-house, or https://<address>"
  say "sentences go to $url; if it does not answer within 5 seconds the built-in rules do"
  az containerapp update -n "$APP" -g "$RG" --set-env-vars "PLANNER_URL=$url" -o none
  say "waiting until House Fetch reaches it. The planner may have to start first: up to 5 minutes"
  for _ in $(seq 1 60); do
    if version="$(planner_version)"; then
      say "House Fetch now asks $version"
      return
    fi
    sleep 5
  done
  die "House Fetch does not reach $url, so the built-in rules answer. '$0 planner' without PLANNER_URL goes back to them for good"
}

cmd_budget() {
  preflight
  [[ "${BUDGET_AMOUNT:-}" =~ ^[1-9][0-9]*$ ]] || die "set BUDGET_AMOUNT (whole number, monthly, billing currency)"
  [[ "${BUDGET_EMAIL:-}" == *@* ]] || die "set BUDGET_EMAIL for the alerts"
  say "monthly budget ${BUDGET_AMOUNT} for $APP: e-mail at 80% spent and at 100% forecast (an alert, not a stop)"
  az deployment group create -g "$RG" -n "budget-$APP" -f "$DEPLOY_DIR/budget.bicep" -o none \
    -p amount="$BUDGET_AMOUNT" email="$BUDGET_EMAIL" app="$APP"
}

cmd_public() {
  preflight
  say "public mode: no token; a page with no command for 10 minutes is closed, so the app still scales to zero"
  az containerapp update -n "$APP" -g "$RG" --set-env-vars "HOUSE_PUBLIC=1" -o none
  say "link (works once the new revision is up, 1-2 minutes):"
  echo "https://$(fqdn)/"
}
cmd_rotate_token() {
  preflight
  local token="${HOUSE_TOKEN:-$(new_token)}" revision
  [[ "$token" =~ ^[A-Za-z0-9._~-]{16,}$ ]] || die "HOUSE_TOKEN: 16 or more letters, digits and . _ ~ -"
  az containerapp secret set -n "$APP" -g "$RG" --secrets "house-token=$token" -o none
  az containerapp update -n "$APP" -g "$RG" --set-env-vars "HOUSE_PUBLIC=0" -o none
  revision="$(az containerapp revision list -n "$APP" -g "$RG" --query "[?properties.active].name | [0]" -o tsv)"
  az containerapp revision restart -n "$APP" -g "$RG" --revision "$revision" -o none
  say "new link (works once the restart finishes, 1-2 minutes):"
  echo "https://$(fqdn)/#token=${token}"
}

cmd_status() {
  az containerapp show -n "$APP" -g "$RG" -o table \
    --query "{app: name, status: properties.runningStatus, image: properties.template.containers[0].image, url: properties.configuration.ingress.fqdn, minReplicas: properties.template.scale.minReplicas}"
  az containerapp revision list -n "$APP" -g "$RG" -o table \
    --query "[].{revision: name, active: properties.active, replicas: properties.replicas, created: properties.createdTime}"
}

cmd_scale() {
  preflight
  say "minimum replicas: $MIN_REPLICAS (0 scales to zero when idle; 1 keeps it warm, billed while it runs)"
  az containerapp update -n "$APP" -g "$RG" --min-replicas "$MIN_REPLICAS" --max-replicas 1 -o none
}

cmd_delete_app() {
  check_name
  read -r -p "Delete only the container app '$APP' (not the group, registry or live apps)? Type its name: " answer
  [[ "$answer" == "$APP" ]] || die "not deleted"
  az containerapp delete -n "$APP" -g "$RG" --yes -o none
  say "deleted $APP (its images stay in the registry)"
}

case "${1:-}" in
  deploy) cmd_deploy ;;
  update) cmd_update ;;
  stage) cmd_stage "${2:-}" ;;
  budget) cmd_budget ;;
  planner) cmd_planner ;;
  status) cmd_status ;;
  url) echo "https://$(fqdn)/" ;;
  logs) check_name; az containerapp logs show -n "$APP" -g "$RG" --follow --format text ;;
  rotate-token) cmd_rotate_token ;;
  public) cmd_public ;;
  scale) cmd_scale ;;
  delete-app) cmd_delete_app ;;
  registry) az acr list -g "$RG" --query "[].name" -o tsv ;;
  *) sed -n '2,22p' "$0"; exit 2 ;;
esac
