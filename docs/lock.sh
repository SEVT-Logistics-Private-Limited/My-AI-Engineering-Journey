#!/usr/bin/env bash
# Regenerate docs/requirements.txt, the hash-locked packages for the notes' runnable examples, from the
# direct pins in docs/requirements.in. Uses Python 3.13, the version the docs workflow runs the examples on.
#   docs/lock.sh          # from the repository root, after editing docs/requirements.in
set -euo pipefail
cd "$(dirname "$0")"
PY=${PYTHON:-python3.13}
"$PY" -c 'import sys; assert sys.version_info[:2] == (3, 13), "needs Python 3.13"'
venv=$(mktemp -d)
trap 'rm -rf "$venv"' EXIT
"$PY" -m venv "$venv"
"$venv/bin/pip" install -q "pip==25.2" pip-tools==7.5.2
CUSTOM_COMPILE_COMMAND="docs/lock.sh" "$venv/bin/pip-compile" -q --generate-hashes --allow-unsafe \
  --strip-extras --no-emit-index-url --pip-args "--only-binary=:all:" -o requirements.txt requirements.in
echo "docs/requirements.txt regenerated from requirements.in"
