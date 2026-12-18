# The ABCD web demo image: the ABCD robot (PyBullet, camera mode, release switches on), its web page, the live
# project's package and 3D viewer (imported and served, never edited), and the planner side's Plan Spec v2.1 service
# (release planner-v2.1.0) running inside the same container on 127.0.0.1.
#
# The build context is a staged folder, not the repository: deploy/deploy_abcd.sh stage <dir> copies in exactly
# what the image needs (layout below), so nothing else is uploaded to the registry builder.
#   live/     config, src, models/sac_picklift.npz, web/{viewer3d.js, vendor/three, models/panda.glb}
#   abcd/     config, src, web
#   planner/  spec_v2 runtime files from the planner side's tagged release (empty: the robot's rule planner answers)
#   requirements.txt   this folder's hash-locked list
# Same base, wheels-only and hash-checked install, stripping and non-root user as the live image
# (projects/vision-rl-pickplace/deploy/Dockerfile).

# ---- build: a virtualenv with every dependency, from prebuilt wheels only
FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34 AS build
RUN apt-get update && apt-get install -y --no-install-recommends binutils \
    && rm -rf /var/lib/apt/lists/*
RUN python -m venv /opt/venv && /opt/venv/bin/pip uninstall -y -q setuptools
ENV PATH=/opt/venv/bin:$PATH
COPY requirements.txt /tmp/requirements.txt
ARG EXTRA_CA_PEM=""
RUN if [ -n "$EXTRA_CA_PEM" ]; then { cat /etc/ssl/certs/ca-certificates.crt; printf '%s\n' "$EXTRA_CA_PEM"; } \
        > /tmp/ca-all.pem && export PIP_CERT=/tmp/ca-all.pem; fi \
    && pip install --no-cache-dir --only-binary=:all: --require-hashes -r /tmp/requirements.txt \
    && cd /opt/venv/lib/python3.*/site-packages && strip --strip-debug pybullet.*.so eglRenderer.*.so \
    && cd "$(python -c 'import pybullet_data; print(pybullet_data.getDataPath())')" \
    && find . -mindepth 1 -maxdepth 1 ! -name '__init__.py' ! -name 'plane*' ! -name 'checker_blue.png' \
        ! -name 'cube.tga' ! -name 'franka_panda' -exec rm -rf {} +

# ---- runtime
FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y \
    && apt-get install -y --no-install-recommends libegl1 libegl-mesa0 libgl1-mesa-dri \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip uninstall -y -q setuptools wheel
COPY --from=build /opt/venv /opt/venv
RUN useradd --create-home --uid 10001 app
WORKDIR /app
# Code stays root-owned: the server runs as "app" and cannot modify it.
COPY live live
COPY abcd abcd
COPY planner planner
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/app/live/src:/app/abcd/src \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PLANNER_DIR=/app/planner/spec_v2
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status != 200)"]
# Requires ABCD_TOKEN (or ABCD_PUBLIC=1). One uvicorn worker: the simulation is its own process. Proxy headers are
# trusted only from FORWARDED_ALLOW_IPS (deploy_abcd.sh sets the ingress's private ranges).
CMD ["uvicorn", "--factory", "pickplace_abcd.web.server:serve", "--host", "0.0.0.0", "--port", "8000", \
     "--workers", "1", "--ws-max-size", "65536", "--no-access-log", "--proxy-headers"]
