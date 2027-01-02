#!/usr/bin/env bash
# Guard: work on the farm robot must never change the live projects. Fails if this branch or the working tree touches
# projects/farm-robot and also a file of a live project, compared with BASE_REF (default origin/main).
# A pull request of a live project alone passes: this workflow also runs there, because the farm robot uses House Fetch's code.
# From projects/house-fetch/scripts/check_live_untouched.sh at 1de8e63, for three folders.
set -euo pipefail

LIVE=(projects/vision-rl-pickplace projects/pickplace-abcd projects/house-fetch)
OURS=(projects/farm-robot)
BASE_REF="${BASE_REF:-origin/main}"
cd "$(git rev-parse --show-toplevel)"

git rev-parse --verify --quiet "$BASE_REF" >/dev/null || { echo "FAIL: base ref $BASE_REF not found (git fetch origin main)"; exit 2; }

changed() {
  { git diff --name-only "$BASE_REF"...HEAD -- "$@"; git diff --name-only HEAD -- "$@"; \
    git ls-files --others --exclude-standard -- "$@"; } | sort -u
}
if [[ -z "$(changed "${OURS[@]}")" ]]; then
  echo "OK: nothing under ${OURS[*]} changed, so there is nothing to guard (vs $BASE_REF)"
  exit 0
fi
live="$(changed "${LIVE[@]}")"
if [[ -n "$live" ]]; then
  echo "FAIL: a live project changed together with the farm robot (vs $BASE_REF):"
  echo "$live" | sed 's/^/  /'
  exit 1
fi
echo "OK: nothing under ${LIVE[*]} changed (vs $BASE_REF, committed or not)"
