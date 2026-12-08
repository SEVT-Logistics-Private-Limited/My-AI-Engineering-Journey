#!/usr/bin/env bash
# Regenerate deploy/requirements.txt, the hash-locked list the server image installs, from the
# direct pins in deploy/requirements.in. Runs pip-compile inside the image's own base (Python 3.11,
# the same digest as deploy/Dockerfile), so it resolves exactly the wheels the image will get.
#   deploy/lock.sh                       # from projects/vision-rl-pickplace, after editing requirements.in
# Needs Docker. Behind a TLS-inspecting proxy, set CA_BUNDLE=<path to its CA bundle> (and HTTPS_PROXY).
set -euo pipefail
cd "$(dirname "$0")"
BASE=$(awk '/^FROM python:/{print $2; exit}' Dockerfile)
extra=()
if [ -n "${CA_BUNDLE:-}" ]; then
  extra+=(-v "$CA_BUNDLE:/ca.crt:ro" -e PIP_CERT=/ca.crt -e SSL_CERT_FILE=/ca.crt)
fi
docker run --rm --network host -e HTTPS_PROXY="${HTTPS_PROXY:-}" ${extra[@]+"${extra[@]}"} \
  -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD":/w -w /w "$BASE" sh -c '
    pip install -q --user pip-tools==7.5.2 &&
    CUSTOM_COMPILE_COMMAND="deploy/lock.sh" python -m piptools compile -q --generate-hashes \
      --allow-unsafe --strip-extras --no-emit-index-url --pip-args "--only-binary=:all:" \
      -o requirements.txt requirements.in'
echo "deploy/requirements.txt regenerated from requirements.in"
