#!/usr/bin/env bash
# Guard: house-fetch must never change the live projects. Fails if any file under their folders differs from
# BASE_REF (default origin/main), in a commit on this branch or in the working tree. Run it anywhere in the repository.
# From projects/pickplace-abcd/scripts/check_live_untouched.sh at a2a03a3, for two folders.
set -euo pipefail

LIVE=(projects/vision-rl-pickplace projects/pickplace-abcd)
BASE_REF="${BASE_REF:-origin/main}"
cd "$(git rev-parse --show-toplevel)"

git rev-parse --verify --quiet "$BASE_REF" >/dev/null || { echo "FAIL: base ref $BASE_REF not found (git fetch origin main)"; exit 2; }

changed="$( { git diff --name-only "$BASE_REF"...HEAD -- "${LIVE[@]}"; git diff --name-only HEAD -- "${LIVE[@]}"; \
              git ls-files --others --exclude-standard -- "${LIVE[@]}"; } | sort -u )"
if [[ -n "$changed" ]]; then
  echo "FAIL: a live project changed (vs $BASE_REF):"
  echo "$changed" | sed 's/^/  /'
  exit 1
fi
echo "OK: nothing under ${LIVE[*]} changed (vs $BASE_REF, committed or not)"
