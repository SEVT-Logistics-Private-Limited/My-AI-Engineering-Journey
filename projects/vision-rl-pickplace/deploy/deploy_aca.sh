#!/usr/bin/env bash
# Deploy and operate the browser remote control on Azure Container Apps (plan 2b), with the Azure CLI.
# You run it after your own `az login`: Azure credentials never leave your machine.
#
#   az login
#   export ACR_NAME=teleop$RANDOM$RANDOM      # registry name: globally unique, 5-50 letters and digits
#   deploy/deploy_aca.sh deploy               # first time: registry, image, environment, app; prints the link
#   TAG=v2 deploy/deploy_aca.sh update        # build and roll out a new version
#   TAG=v1 deploy/deploy_aca.sh rollback      # back to an image tag that is already in the registry
#   deploy/deploy_aca.sh rotate-token         # new token; old links stop working
#   deploy/deploy_aca.sh logs                 # live logs (JSON lines)
#   MIN_REPLICAS=1 deploy/deploy_aca.sh scale # keep one replica warm while demoing (0: scale to zero again)
#   deploy/deploy_aca.sh public | private     # switch the running app: no token / a new token (prints the link)
#   PLANNER_URL=http://planner deploy/deploy_aca.sh planner-url   # where instructions are planned (set; empty: the built-in rules)
#   deploy/deploy_aca.sh status | url | budget | bicep | delete
#
# Settings, as environment variables (defaults in brackets):
#   RESOURCE_GROUP [rg-robot-teleop]  LOCATION [centralindia]  ACR_NAME (required)  APP_NAME [teleop]
#   ENV_NAME [cae-teleop]  TAG [v1]  MIN_REPLICAS [0; 1 while demoing: no cold start]
#   CPU [4] MEMORY [8Gi]: 10 visitors, each with their own simulation (remote.max_sessions); create, update
#     and rollback all set it, so an existing app is resized by its next update
#   TELEOP_TOKEN [generated]  TELEOP_PUBLIC [0; 1 = no token, waiting room and turn limits]
#   PLANNER_URL [none: the built-in rule planner answers instructions]  the planner app's internal address
#   BUDGET_AMOUNT and BUDGET_EMAIL [none; a monthly cost budget with e-mail alerts]
set -euo pipefail

RG="${RESOURCE_GROUP:-rg-robot-teleop}"
LOCATION="${LOCATION:-centralindia}"
APP="${APP_NAME:-teleop}"
ENV_NAME="${ENV_NAME:-cae-teleop}"
TAG="${TAG:-v1}"
REPO="teleop"
MIN_REPLICAS="${MIN_REPLICAS:-0}"
CPU="${CPU:-4}"
MEMORY="${MEMORY:-8Gi}"
PUBLIC="${TELEOP_PUBLIC:-0}"
DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$DEPLOY_DIR")"

die() { echo "error: $*" >&2; exit 1; }
say() { echo "==> $*"; }

preflight() {
  command -v az >/dev/null || die "install the Azure CLI: https://learn.microsoft.com/cli/azure/install-azure-cli"
  az account show -o none 2>/dev/null || die "run 'az login' first"
  [[ "${ACR_NAME:-}" =~ ^[a-zA-Z0-9]{5,50}$ ]] || die "set ACR_NAME: 5-50 letters and digits, globally unique"
  [[ "$TAG" =~ ^[A-Za-z0-9._-]{1,128}$ ]] || die "TAG may use letters, digits, '.', '_' and '-'"
  [[ "$MIN_REPLICAS" =~ ^[01]$ ]] || die "MIN_REPLICAS is 0 or 1 (the app runs at most one replica)"
  az extension add --name containerapp --upgrade --only-show-errors -o none
}

image() { echo "${ACR_NAME}.azurecr.io/${REPO}:${TAG}"; }
# Trust X-Forwarded-For from the Container Apps ingress, which reaches the app from a private
# address (the image trusts only localhost by default). Private ranges, not "*": uvicorn then takes
# the address the ingress appended, not one a visitor wrote into the header. Set with every rollout.
PROXY_ENV="FORWARDED_ALLOW_IPS=127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10"
fqdn() { az containerapp show -n "$APP" -g "$RG" --query properties.configuration.ingress.fqdn -o tsv; }
exists() { az "$@" -o none 2>/dev/null; }

new_token() {
  if command -v python3 >/dev/null; then python3 -c "import secrets; print(secrets.token_urlsafe(24))"
  else openssl rand -base64 24 | tr '+/' '-_' | tr -d '='; fi
}

# The access token: TELEOP_TOKEN if set, else a new random one. Empty in public mode.
pick_token() {
  if [[ "$PUBLIC" == 1 ]]; then TOKEN=""; return; fi
  TOKEN="${TELEOP_TOKEN:-$(new_token)}"
  (( ${#TOKEN} >= 16 )) || die "TELEOP_TOKEN must be at least 16 characters"
  [[ "$TOKEN" =~ ^[A-Za-z0-9._~-]+$ ]] || die "TELEOP_TOKEN may use letters, digits and . _ ~ - (it goes in a link)"
}

share_link() {
  local host; host="$(fqdn)"
  if [[ -n "${TOKEN:-}" ]]; then echo "https://${host}/#token=${TOKEN}"; else echo "https://${host}/"; fi
}

build() {
  say "building ${REPO}:${TAG} in the registry (prebuilt wheels only: a couple of minutes)"
  az acr build -r "$ACR_NAME" -t "${REPO}:${TAG}" -f "$PROJECT_DIR/deploy/Dockerfile" "$PROJECT_DIR" -o none
}

cmd_deploy() {
  preflight
  pick_token
  local offered
  offered="$(az provider show -n Microsoft.App --query "resourceTypes[?resourceType=='managedEnvironments'].locations[]" -o tsv | tr -d ' ' | tr 'A-Z' 'a-z')"
  grep -qx "$LOCATION" <<<"$offered" || die "Container Apps is not offered in '$LOCATION'; pick another LOCATION"
  for ns in Microsoft.App Microsoft.OperationalInsights Microsoft.ContainerRegistry; do
    az provider register -n "$ns" --wait -o none
  done
  say "resource group $RG in $LOCATION"
  az group create -n "$RG" -l "$LOCATION" -o none
  if ! exists acr show -n "$ACR_NAME" -g "$RG"; then
    say "container registry $ACR_NAME (Basic, no admin user)"
    az acr create -n "$ACR_NAME" -g "$RG" -l "$LOCATION" --sku Basic --admin-enabled false -o none
  fi
  build
  if ! exists containerapp env show -n "$ENV_NAME" -g "$RG"; then
    say "Container Apps environment $ENV_NAME (Consumption, logs to a new Log Analytics workspace)"
    az containerapp env create -n "$ENV_NAME" -g "$RG" -l "$LOCATION" -o none
  fi
  local secrets=() envs=("TELEOP_PUBLIC=$PUBLIC" "$PROXY_ENV")
  [[ -z "${PLANNER_URL:-}" ]] || envs+=("PLANNER_URL=$PLANNER_URL")
  if [[ -n "$TOKEN" ]]; then
    secrets=(--secrets "teleop-token=$TOKEN")
    envs+=("TELEOP_TOKEN=secretref:teleop-token")
  fi
  if exists containerapp show -n "$APP" -g "$RG"; then
    say "app $APP exists: rolling out $(image) at $CPU vCPU / $MEMORY; its token is unchanged (rotate-token changes it)"
    TOKEN=""
    az containerapp update -n "$APP" -g "$RG" --image "$(image)" --cpu "$CPU" --memory "$MEMORY" \
      --set-env-vars "$PROXY_ENV" -o none
  else
    say "container app $APP: $CPU vCPU / $MEMORY, HTTPS ingress to port 8000, replicas $MIN_REPLICAS-1"
    az containerapp create -n "$APP" -g "$RG" --environment "$ENV_NAME" \
      --image "$(image)" --registry-server "${ACR_NAME}.azurecr.io" --registry-identity system \
      --ingress external --target-port 8000 \
      --cpu "$CPU" --memory "$MEMORY" --min-replicas "$MIN_REPLICAS" --max-replicas 1 \
      ${secrets[@]+"${secrets[@]}"} --env-vars "${envs[@]}" -o none     # (bash 3.2-safe empty array)
    az containerapp ingress sticky-sessions set -n "$APP" -g "$RG" --affinity sticky -o none
  fi
  cmd_budget_if_set
  say "done. Open (keep the link private: it carries the token):"
  share_link
  echo "Check it from here: TELEOP_TOKEN=<token> python scripts/remote_smoke.py --url wss://$(fqdn)/ws --hold 330"
}

cmd_update() {
  preflight
  build
  say "rolling out $(image) at $CPU vCPU / $MEMORY"
  az containerapp update -n "$APP" -g "$RG" --image "$(image)" --cpu "$CPU" --memory "$MEMORY" \
    --set-env-vars "$PROXY_ENV" -o none
  cmd_status
}

cmd_rollback() {
  preflight
  az acr repository show-tags -n "$ACR_NAME" --repository "$REPO" -o tsv | grep -qx "$TAG" \
    || die "no image tag '$TAG' in $ACR_NAME (tags: $(az acr repository show-tags -n "$ACR_NAME" --repository "$REPO" -o tsv | tr '\n' ' '))"
  say "rolling back to $(image)"
  az containerapp update -n "$APP" -g "$RG" --image "$(image)" --cpu "$CPU" --memory "$MEMORY" \
    --set-env-vars "$PROXY_ENV" -o none
  cmd_status
}

cmd_rotate_token() {
  preflight
  [[ "$PUBLIC" != 1 ]] || die "public mode has no token"
  pick_token
  say "new token in the secret; restarting the app (everyone is disconnected, old links stop working)"
  az containerapp secret set -n "$APP" -g "$RG" --secrets "teleop-token=$TOKEN" -o none
  local revision
  revision="$(az containerapp revision list -n "$APP" -g "$RG" --query "[?properties.active].name | [0]" -o tsv)"
  az containerapp revision restart -n "$APP" -g "$RG" --revision "$revision" -o none
  echo "(the new token works once the restart finishes, about 1-2 minutes; until then it is refused)"
  share_link
}

# Switch the running app to public mode: no token; a waiting line, turn limits and the session cap.
cmd_public() {
  preflight
  say "switching $APP to public mode (the teleop-token secret stays stored, unused)"
  az containerapp update -n "$APP" -g "$RG" --set-env-vars TELEOP_PUBLIC=1 --remove-env-vars TELEOP_TOKEN -o none
  TOKEN=""
  share_link
}

# Switch the running app to private mode with a new token (TELEOP_TOKEN, or a generated one).
cmd_private() {
  preflight
  PUBLIC=0
  pick_token
  say "switching $APP to private mode with a new token (a new revision: about 1-2 minutes)"
  az containerapp secret set -n "$APP" -g "$RG" --secrets "teleop-token=$TOKEN" -o none
  az containerapp update -n "$APP" -g "$RG" --set-env-vars TELEOP_PUBLIC=0 TELEOP_TOKEN=secretref:teleop-token -o none
  share_link
}

cmd_logs() {
  az containerapp logs show -n "$APP" -g "$RG" --follow --format text
}

cmd_status() {
  az containerapp show -n "$APP" -g "$RG" -o table \
    --query "{app: name, status: properties.runningStatus, image: properties.template.containers[0].image, url: properties.configuration.ingress.fqdn, minReplicas: properties.template.scale.minReplicas}"
  az containerapp revision list -n "$APP" -g "$RG" -o table \
    --query "[].{revision: name, active: properties.active, replicas: properties.replicas, created: properties.createdTime}"
}

cmd_url() { echo "https://$(fqdn)/"; }

cmd_scale() {
  preflight
  say "minimum replicas: $MIN_REPLICAS (0 scales to zero when idle; 1 keeps it warm, billed while it runs)"
  az containerapp update -n "$APP" -g "$RG" --min-replicas "$MIN_REPLICAS" --max-replicas 1 -o none
}

cmd_budget_if_set() {
  [[ -n "${BUDGET_AMOUNT:-}" ]] || { echo "(no BUDGET_AMOUNT: set one with 'BUDGET_AMOUNT=10 BUDGET_EMAIL=you@example.com $0 budget')"; return; }
  cmd_budget
}

cmd_budget() {
  [[ "${BUDGET_AMOUNT:-}" =~ ^[1-9][0-9]*$ ]] || die "set BUDGET_AMOUNT (whole number, monthly, billing currency)"
  [[ "${BUDGET_EMAIL:-}" == *@* ]] || die "set BUDGET_EMAIL for the alerts"
  say "monthly budget ${BUDGET_AMOUNT} for $RG: e-mail at 80% spent and at 100% forecast"
  az deployment group create -g "$RG" -n budget -f "$DEPLOY_DIR/budget.bicep" -o none \
    -p amount="$BUDGET_AMOUNT" email="$BUDGET_EMAIL" name="budget-$APP"
}

# The repeatable path: the same resources from aca.bicep (the image must be in the registry).
cmd_bicep() {
  preflight
  pick_token
  PARAMS_FILE="$(umask 077 && mktemp)"            # holds the token: private, and removed on exit
  trap 'rm -f -- "${PARAMS_FILE:-}"' EXIT
  TOKEN="$TOKEN" python3 - "$PARAMS_FILE" <<'PY'
import json, os, sys
env = os.environ
p = {"acrName": env["ACR_NAME"], "appName": env.get("APP_NAME", "teleop"),
     "environmentName": env.get("ENV_NAME", "cae-teleop"), "imageTag": env.get("TAG", "v1"),
     "teleopToken": env.get("TOKEN", ""), "publicMode": env.get("TELEOP_PUBLIC", "0") == "1",
     "plannerUrl": env.get("PLANNER_URL", ""), "minReplicas": int(env.get("MIN_REPLICAS", "0")), "budgetAmount": int(env.get("BUDGET_AMOUNT") or 0),
     "budgetEmail": env.get("BUDGET_EMAIL", "")}
json.dump({"$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#",
           "contentVersion": "1.0.0.0", "parameters": {k: {"value": v} for k, v in p.items()}}, open(sys.argv[1], "w"))
PY
  az group create -n "$RG" -l "$LOCATION" -o none
  say "deploying aca.bicep to $RG"
  az deployment group create -g "$RG" -n teleop -f "$DEPLOY_DIR/aca.bicep" -p "@$PARAMS_FILE" -o none
  share_link
}

# Point a running app at the planner service (or, with PLANNER_URL empty or unset, back at the built-in rules).
cmd_planner_url() {
  preflight
  if [[ -n "${PLANNER_URL:-}" ]]; then
    [[ "$PLANNER_URL" =~ ^https?://[A-Za-z0-9._:-]+(/.*)?$ ]] || die "PLANNER_URL must look like http://planner"
    az containerapp update -n "$APP" -g "$RG" --set-env-vars "PLANNER_URL=$PLANNER_URL" -o none
    say "$APP now asks the planner at $PLANNER_URL (a new revision starts; sessions restart)"
  else
    az containerapp update -n "$APP" -g "$RG" --remove-env-vars PLANNER_URL -o none
    say "$APP uses the built-in rule planner"
  fi
}

cmd_delete() {
  read -r -p "Delete resource group '$RG' and everything in it? Type its name to confirm: " answer
  [[ "$answer" == "$RG" ]] || die "not deleted"
  az group delete -n "$RG" --yes
  say "deleted $RG"
}

case "${1:-}" in
  deploy) cmd_deploy ;;
  update) cmd_update ;;
  rollback) cmd_rollback ;;
  rotate-token) cmd_rotate_token ;;
  logs) cmd_logs ;;
  status) cmd_status ;;
  url) cmd_url ;;
  scale) cmd_scale ;;
  public) cmd_public ;;
  private) cmd_private ;;
  budget) cmd_budget ;;
  planner-url) cmd_planner_url ;;
  bicep) cmd_bicep ;;
  delete) cmd_delete ;;
  *) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 1 ;;
esac
