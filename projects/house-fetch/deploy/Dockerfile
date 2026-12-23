# The House Fetch web demo: the robot in its house (MuJoCo), its web page and the rule planner, in one container.
#
# The build context is a staged folder, not the repository: deploy/deploy_house.sh stage <dir> copies in exactly what the
# image needs (config, src, web, assets, requirements.txt). Same shape as the ABCD image
# (projects/pickplace-abcd/deploy/Dockerfile at a2a03a3): wheels only, hash-checked, stripped, not run as root.

# ---- build: a virtualenv with every dependency, from prebuilt wheels only
FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14 AS build
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY requirements.txt /tmp/requirements.txt
ARG EXTRA_CA_PEM=""
RUN if [ -n "$EXTRA_CA_PEM" ]; then { cat /etc/ssl/certs/ca-certificates.crt; printf '%s\n' "$EXTRA_CA_PEM"; } \
        > /tmp/ca-all.pem && export PIP_CERT=/tmp/ca-all.pem; fi \
    && pip install --no-cache-dir --only-binary=:all: --require-hashes -r /tmp/requirements.txt

# ---- runtime
FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y \
    && apt-get install -y --no-install-recommends libegl1 libegl-mesa0 libgl1-mesa-dri \
    && rm -rf /var/lib/apt/lists/*
COPY --from=build /opt/venv /opt/venv
RUN useradd --create-home --uid 10001 app
WORKDIR /app
# Code stays root-owned: the server runs as "app" and cannot change it.
COPY config config
COPY assets assets
COPY web web
COPY src src
# OMP and LP: one thread per robot, the robots share the processors.
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/app/src \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MUJOCO_GL=egl \
    OMP_NUM_THREADS=1 \
    LP_NUM_THREADS=1
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status != 200)"]
# Requires HOUSE_TOKEN (or HOUSE_PUBLIC=1). One uvicorn worker: every robot is its own process. Proxy headers are trusted
# only from FORWARDED_ALLOW_IPS (deploy_house.sh sets the ingress's private ranges).
CMD ["uvicorn", "--factory", "house_fetch.web.server:serve", "--host", "0.0.0.0", "--port", "8000", \
     "--workers", "1", "--ws-max-size", "65536", "--no-access-log", "--proxy-headers"]
