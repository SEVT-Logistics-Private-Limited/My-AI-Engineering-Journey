# syntax=docker/dockerfile:1
# The remote-control server: PyBullet simulation + FastAPI, behind Caddy (docker-compose.yml).
#   docker build -f deploy/Dockerfile -t pickplace-remote .        # from projects/vision-rl-pickplace
ARG PYTHON=3.12

# ---- build: wheels for every dependency; PyBullet compiles here if no wheel fits the platform
FROM python:${PYTHON}-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*
COPY deploy/requirements.txt /tmp/requirements.txt
# Behind a TLS-inspecting proxy, hand pip the proxy's CA for this step only (never stored in a layer):
#   docker build --secret id=ca,src=/path/to/ca.crt --build-arg HTTPS_PROXY=... -f deploy/Dockerfile .
# LDFLAGS=-s: no debug symbols in the compiled PyBullet (107 MB unstripped).
RUN --mount=type=secret,id=ca \
    if [ -s /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; \
    LDFLAGS=-s pip wheel --no-cache-dir --wheel-dir /wheels -r /tmp/requirements.txt

# ---- runtime: slim image, the built wheels, the app, a non-root user
FROM python:${PYTHON}-slim
# Mesa's EGL with its CPU rasterizer: PyBullet's EGL renderer draws ~2x faster than TinyRenderer.
RUN apt-get update && apt-get install -y --no-install-recommends libegl1 libegl-mesa0 libgl1-mesa-dri \
    && rm -rf /var/lib/apt/lists/*
# pybullet_data ships 140 MB of models; the scene loads only the floor and the Panda
# (config/default.yaml: robot.urdf), so the rest is dropped in the same layer.
RUN --mount=type=bind,from=build,source=/wheels,target=/wheels \
    --mount=type=bind,source=deploy/requirements.txt,target=/tmp/requirements.txt \
    pip install --no-cache-dir --no-index --find-links /wheels -r /tmp/requirements.txt \
    && cd "$(python -c 'import pybullet_data; print(pybullet_data.getDataPath())')" \
    && find . -mindepth 1 -maxdepth 1 ! -name '__init__.py' ! -name 'plane*' ! -name 'checker_blue.png' \
        ! -name 'cube.tga' ! -name 'franka_panda' -exec rm -rf {} +
RUN useradd --create-home --uid 10001 app
WORKDIR /app
# Code stays root-owned: the server runs as "app" and cannot modify it.
COPY config config
COPY src src
COPY web web
ENV PYTHONPATH=/app/src \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status != 200)"]
# One uvicorn worker: every simulation is already its own process. Only Caddy can reach this
# port (it isn't published), so the client address it forwards can be trusted.
CMD ["uvicorn", "pickplace.remote.server:app_from_env", "--factory", "--host", "0.0.0.0", "--port", "8000", \
     "--workers", "1", "--ws-max-size", "65536", "--no-access-log", "--proxy-headers", "--forwarded-allow-ips", "*"]
