#!/usr/bin/env bash
# Guard: pickplace-abcd must never change the live project (projects/vision-rl-pickplace).
#
#   scripts/check_live_untouched.sh              # diff check, then the live project's full test suite
#   scripts/check_live_untouched.sh --diff-only  # diff check only (CI: the live suite has its own workflow,
#                                                # and with no live file changed its result cannot change)
#
# Fails if any file under projects/vision-rl-pickplace differs from BASE_REF (default origin/main), in a
# commit on this branch or in the working tree. Run from anywhere inside the repository.
set -euo pipefail

LIVE=projects/vision-rl-pickplace
BASE_REF="${BASE_REF:-origin/main}"
ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"

git rev-parse --verify --quiet "$BASE_REF" >/dev/null || { echo "FAIL: base ref $BASE_REF not found (git fetch origin main)"; exit 2; }

changed="$( { git diff --name-only "$BASE_REF"...HEAD -- "$LIVE"; git diff --name-only HEAD -- "$LIVE"; \
              git ls-files --others --exclude-standard -- "$LIVE"; } | sort -u )"
if [[ -n "$changed" ]]; then
  echo "FAIL: the live project changed (vs $BASE_REF). pickplace-abcd may only import it:"
  echo "$changed" | sed 's/^/  /'
  exit 1
fi
echo "OK: no file under $LIVE changed (vs $BASE_REF, committed or not)"

if [[ "${1:-}" == "--diff-only" ]]; then
  exit 0
fi
echo "running the live project's test suite..."
cd "$LIVE"
python -m pytest -q -p no:cacheprovider
echo "OK: the live test suite passes"
