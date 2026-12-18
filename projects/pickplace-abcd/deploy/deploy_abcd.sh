#!/usr/bin/env bash
# Deploy the ABCD web demo (Phase 10) as its own Container App, "abcd", in the live project's existing Azure
# environment: same resource group, registry and Container Apps environment. The live app "teleop" and its planner
# app are never touched. You run it after your own `az login`: Azure credentials never leave your machine.
#
#   az login
#   export ACR_NAME=<the live registry's name>        # deploy_abcd.sh registry   prints it
#   deploy/deploy_abcd.sh deploy             # build the image in the registry, create the app; prints the link
#   TAG=v2 deploy/deploy_abcd.sh update      # build and roll out a new version
#   deploy/deploy_abcd.sh status | url | logs | delete-app
#   deploy/deploy_abcd.sh public             # no token: anyone with the plain link can use it (scales to zero when idle)
#   deploy/deploy_abcd.sh rotate-token       # token mode with a new link; old links stop working (also undoes public)
#   MIN_REPLICAS=1 deploy/deploy_abcd.sh scale   # keep it warm while demoing (0 again: scales to zero)
#   deploy/deploy_abcd.sh stage <dir>        # only assemble the build context (local Docker tests)
#
# The planner: the planner side's release planner-v2.1.0 (commit 2d93d7d), cloned with your own git access from
# its repository, checked against that commit, and run inside the container. PLANNER=none builds without it (the
# robot's rule planner reads the sentences; the page says so). PLANNER_SRC=<checkout> uses a local clone instead.
#
# Settings (environment, defaults in brackets):
#   RESOURCE_GROUP [rg-robot-teleop]  ENV_NAME [cae-teleop]  ACR_NAME (required)  APP_NAME [abcd]  TAG [v1]
#   MIN_REPLICAS [0]  ABCD_TOKEN [generated]  PLANNER [v2.1.0 | none]  PLANNER_SRC [clone]
set -euo pipefail

RG="${RESOURCE_GROUP:-rg-robot-teleop}"
ENV_NAME="${ENV_NAME:-cae-teleop}"
APP="${APP_NAME:-abcd}"
TAG="${TAG:-v1}"
REPO="abcd"
MIN_REPLICAS="${MIN_REPLICAS:-0}"
PLANNER="${PLANNER:-v2.1.0}"
PLANNER_REPO="https://github.com/SEVT-Logistics-Private-Limited/robot_brain_project.git"
PLANNER_TAG="planner-v2.1.0"
PLANNER_COMMIT="2d93d7d67f9cf71979485004dd1d53ba864e6c3e"
# The service's runtime files only (no tests, reports or experiments).
PLANNER_FILES=(api_v2.py planner_v2.py instruction_reader_v2.py error_response_v2.py response_validator_v2.py
               scene_validator_v2.py errors_v2.json error_response_schema_v2.json plan_schema_v2.json
               request_schema_v2.json scene_schema_v2.json)
DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ABCD_DIR="$(dirname "$DEPLOY_DIR")"
LIVE_DIR="$(cd "$ABCD_DIR/../vision-rl-pickplace" && pwd)"
PROXY_ENV="FORWARDED_ALLOW_IPS=127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10"

die() { echo "error: $*" >&2; exit 1; }
say() { echo "==> $*"; }

preflight() {
  command -v az >/dev/null || die "install the Azure CLI: https://learn.microsoft.com/cli/azure/install-azure-cli"
  az account show -o none 2>/dev/null || die "run 'az login' first"
  [[ "${ACR_NAME:-}" =~ ^[a-zA-Z0-9]{5,50}$ ]] || die "set ACR_NAME to the live registry's name ('$0 registry' prints it)"
  [[ "$TAG" =~ ^[A-Za-z0-9._-]{1,128}$ ]] || die "TAG may use letters, digits, '.', '_' and '-'"
  [[ "$MIN_REPLICAS" =~ ^[01]$ ]] || die "MIN_REPLICAS is 0 or 1"
  [[ "$APP" != "teleop" && "$APP" != "planner" ]] || die "APP_NAME '$APP' is a live app; this script never touches it"
  az extension add --name containerapp --upgrade --only-show-errors -o none
  az acr show -n "$ACR_NAME" -g "$RG" -o none 2>/dev/null || die "no registry $ACR_NAME in $RG"
  az containerapp env show -n "$ENV_NAME" -g "$RG" -o none 2>/dev/null || die "no Container Apps environment $ENV_NAME in $RG"
}

image() { echo "${ACR_NAME}.azurecr.io/${REPO}:${TAG}"; }
fqdn() { az containerapp show -n "$APP" -g "$RG" --query properties.configuration.ingress.fqdn -o tsv; }
exists() { az "$@" -o none 2>/dev/null; }
new_token() { python3 -c "import secrets; print(secrets.token_urlsafe(24))"; }

# The planner side's release into $1/planner/spec_v2 (runtime files only), checked against the release commit.
stage_planner() {
  local out="$1/planner" src tmp=""
  mkdir -p "$out"
  if [[ "$PLANNER" == none ]]; then
    echo "built without a planner service: the robot's rule planner reads the sentences" > "$out/NONE.txt"
    return
  fi
  [[ "$PLANNER" == v2.1.0 ]] || die "PLANNER is v2.1.0 or none"
  if [[ -n "${PLANNER_SRC:-}" ]]; then
    src="$PLANNER_SRC"
  else
    tmp="$(mktemp -d)"
    say "cloning the planner release $PLANNER_TAG (your git access)"
    git clone -q --depth 1 --branch "$PLANNER_TAG" "$PLANNER_REPO" "$tmp/planner" || die "could not clone $PLANNER_REPO"
    src="$tmp/planner"
  fi
  local commit
  commit="$(git -C "$src" rev-parse "${PLANNER_TAG}^{commit}" 2>/dev/null || true)"
  [[ "$commit" == "$PLANNER_COMMIT" ]] || die "$PLANNER_TAG in $src is '$commit', not the approved release $PLANNER_COMMIT"
  mkdir -p "$out/spec_v2"
  git -C "$src" archive "$PLANNER_TAG" -- "${PLANNER_FILES[@]/#/spec_v2/}" | tar -x -C "$out"
  for f in "${PLANNER_FILES[@]}"; do [[ -f "$out/spec_v2/$f" ]] || die "the planner release has no spec_v2/$f"; done
  [[ -z "$tmp" ]] || rm -rf "$tmp"
  echo "$PLANNER_TAG $PLANNER_COMMIT" > "$out/RELEASE.txt"
}

# Exactly the files the image needs, in the layout deploy/Dockerfile expects.
cmd_stage() {
  local ctx="$1"
  [[ -n "$ctx" ]] || die "usage: $0 stage <empty dir>"
  mkdir -p "$ctx"
  [[ -z "$(ls -A "$ctx")" ]] || die "$ctx is not empty"
  mkdir -p "$ctx/live/models" "$ctx/live/web/models" "$ctx/live/web/vendor" "$ctx/abcd"
  cp -R "$LIVE_DIR/config" "$LIVE_DIR/src" "$ctx/live/"
  cp "$LIVE_DIR/models/sac_picklift.npz" "$ctx/live/models/"
  cp "$LIVE_DIR/web/viewer3d.js" "$ctx/live/web/"
  cp "$LIVE_DIR/web/models/panda.glb" "$ctx/live/web/models/"
  cp -R "$LIVE_DIR/web/vendor/three" "$ctx/live/web/vendor/"
  cp -R "$ABCD_DIR/config" "$ABCD_DIR/src" "$ABCD_DIR/web" "$ctx/abcd/"
  find "$ctx" \( -name __pycache__ -o -name '*.egg-info' -o -name '.pytest_cache' \) -prune -exec rm -rf {} +
  cp "$DEPLOY_DIR/Dockerfile" "$DEPLOY_DIR/requirements.txt" "$ctx/"
  stage_planner "$ctx"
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
  preflight
  exists containerapp show -n "$APP" -g "$RG" && die "app $APP exists: use '$0 update'"
  build
  local token="${ABCD_TOKEN:-$(new_token)}"
  (( ${#token} >= 16 )) || die "ABCD_TOKEN must be at least 16 characters"
  say "container app $APP: 2 vCPU / 4 GiB, HTTPS ingress to port 8000, replicas $MIN_REPLICAS-1"
  az containerapp create -n "$APP" -g "$RG" --environment "$ENV_NAME" \
    --image "$(image)" --registry-server "${ACR_NAME}.azurecr.io" --registry-identity system \
    --ingress external --target-port 8000 --cpu 2 --memory 4Gi --min-replicas "$MIN_REPLICAS" --max-replicas 1 \
    --secrets "abcd-token=$token" --env-vars "ABCD_TOKEN=secretref:abcd-token" "$PROXY_ENV" -o none
  az containerapp ingress sticky-sessions set -n "$APP" -g "$RG" --affinity sticky -o none
  say "done. Open (keep the link private: it carries the token):"
  echo "https://$(fqdn)/#token=${token}"
}

cmd_update() {
  preflight
  build
  say "rolling out $(image)"
  az containerapp update -n "$APP" -g "$RG" --image "$(image)" --set-env-vars "$PROXY_ENV" -o none
  cmd_status
}

cmd_public() {
  preflight
  say "public mode: no token; a page with no command for 10 minutes is paused, so the app still scales to zero"
  az containerapp update -n "$APP" -g "$RG" --set-env-vars "ABCD_PUBLIC=1" -o none
  say "link (works once the new revision is up, 1-2 minutes):"
  echo "https://$(fqdn)/"
}
cmd_rotate_token() {
  preflight
  local token="${ABCD_TOKEN:-$(new_token)}" revision
  az containerapp secret set -n "$APP" -g "$RG" --secrets "abcd-token=$token" -o none
  az containerapp update -n "$APP" -g "$RG" --set-env-vars "ABCD_PUBLIC=0" -o none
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
  read -r -p "Delete only the container app '$APP' (not the group, registry or live apps)? Type its name: " answer
  [[ "$answer" == "$APP" ]] || die "not deleted"
  az containerapp delete -n "$APP" -g "$RG" --yes -o none
  say "deleted $APP (its images stay in the registry)"
}

case "${1:-}" in
  deploy) cmd_deploy ;;
  update) cmd_update ;;
  stage) cmd_stage "${2:-}" ;;
  status) cmd_status ;;
  url) echo "https://$(fqdn)/" ;;
  logs) az containerapp logs show -n "$APP" -g "$RG" --follow --format text ;;
  rotate-token) cmd_rotate_token ;;
  public) cmd_public ;;
  scale) cmd_scale ;;
  delete-app) cmd_delete_app ;;
  registry) az acr list -g "$RG" --query "[].name" -o tsv ;;
  *) sed -n '2,22p' "$0"; exit 2 ;;
esac
