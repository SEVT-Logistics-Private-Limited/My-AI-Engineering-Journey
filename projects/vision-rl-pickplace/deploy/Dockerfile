# The remote-control server image: PyBullet simulation + FastAPI. HTTPS comes from the host
# platform's ingress (Azure Container Apps), so the container serves plain HTTP on port 8000.
#   docker build -f deploy/Dockerfile -t pickplace-remote .          # from projects/vision-rl-pickplace
#   docker run -p 8000:8000 -e TELEOP_TOKEN=<16+ chars> pickplace-remote
# Plain multi-stage build, no BuildKit-only features, so `az acr build` and any builder work.
ARG PYTHON=3.12

# ---- build: a virtualenv with every dependency; PyBullet compiles here (no wheel for this Python)
FROM python:${PYTHON}-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY deploy/requirements.txt /tmp/requirements.txt
# Behind a TLS-inspecting proxy, pass its CA certificate (public, used only in this discarded stage):
#   docker build --build-arg EXTRA_CA_PEM="$(cat proxy-ca.crt)" --build-arg HTTPS_PROXY=... ...
ARG EXTRA_CA_PEM=""
# LDFLAGS=-s: PyBullet without debug symbols (107 MB unstripped). pybullet_data ships 140 MB of
# models; the scene loads only the floor and the Panda (config: robot.urdf), so the rest goes.
RUN if [ -n "$EXTRA_CA_PEM" ]; then { cat /etc/ssl/certs/ca-certificates.crt; printf '%s\n' "$EXTRA_CA_PEM"; } \
        > /tmp/ca-all.pem && export PIP_CERT=/tmp/ca-all.pem; fi \
    && LDFLAGS=-s pip install --no-cache-dir -r /tmp/requirements.txt \
    && cd "$(python -c 'import pybullet_data; print(pybullet_data.getDataPath())')" \
    && find . -mindepth 1 -maxdepth 1 ! -name '__init__.py' ! -name 'plane*' ! -name 'checker_blue.png' \
        ! -name 'cube.tga' ! -name 'franka_panda' -exec rm -rf {} +

# ---- runtime: slim image, the virtualenv, the app, a non-root user
FROM python:${PYTHON}-slim
# Mesa's EGL with its CPU rasterizer: PyBullet's EGL renderer draws ~2x faster than TinyRenderer.
RUN apt-get update && apt-get install -y --no-install-recommends libegl1 libegl-mesa0 libgl1-mesa-dri \
    && rm -rf /var/lib/apt/lists/*
COPY --from=build /opt/venv /opt/venv
RUN useradd --create-home --uid 10001 app
WORKDIR /app
# Code stays root-owned: the server runs as "app" and cannot modify it.
COPY config config
COPY src src
COPY web web
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/app/src \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
USER app
EXPOSE 8000
# For `docker run`; Azure Container Apps uses its own probes on the same /healthz.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status != 200)"]
# Listens on 0.0.0.0, so the server requires TELEOP_TOKEN (or TELEOP_PUBLIC=1). One uvicorn
# worker: every simulation is already its own process. --proxy-headers: behind the platform's
# ingress the app sees the client's address and the https scheme.
CMD ["uvicorn", "pickplace.remote.server:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", \
     "--ws-max-size", "65536", "--no-access-log", "--proxy-headers", "--forwarded-allow-ips", "*"]
