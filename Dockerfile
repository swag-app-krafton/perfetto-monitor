# The hosted copy of swagperf (SPEC-PAY-0089): served under /swagperf, measuring
# recorded runs; it never captures from a device.
#
# Base images are pinned by digest. Nothing is fetched at run time: the trace
# processor is baked in where the perfetto package looks for it first. The release
# workflow passes its package registries as build secrets (pipconf, npmrc); without
# them a local build uses the public ones.

ARG PYTHON_IMAGE=python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ARG NODE_IMAGE=node:22-bookworm-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070

# The pages, built for /swagperf/ in hosted mode (no capture screens).
FROM ${NODE_IMAGE} AS pages
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=secret,id=npmrc,target=/root/.npmrc npm ci --no-audit --no-fund
COPY frontend/ ./
RUN VITE_SWAGPERF_MODE=hosted npx vite build --base=/swagperf/ --outDir /pages --emptyOutDir

# Flashlight's pinned packages, for summarising recorded audits.
FROM ${NODE_IMAGE} AS flashlight
WORKDIR /src/flashlight
COPY flashlight/package.json flashlight/package-lock.json ./
RUN --mount=type=secret,id=npmrc,target=/root/.npmrc npm ci --omit=dev --no-audit --no-fund

# Python dependencies, exactly as locked (hashes required).
FROM ${PYTHON_IMAGE} AS deps
COPY requirements-hosted.lock /tmp/
RUN --mount=type=secret,id=pipconf,target=/etc/pip.conf \
    python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --require-hashes --no-deps -r /tmp/requirements-hosted.lock

# The trace processor perfetto==0.58.2 pins, from its manifest: URL and SHA-256 for
# each architecture. perfetto looks for it at <name>-<first 16 of the SHA-256>.
# The hosted copy runs on x86-64; arm64 lets the image test run on an Apple laptop.
FROM scratch AS tp-amd64
ADD --checksum=sha256:55ba613fc6d4f71df81eee2dbfc293020063655c241b3e314bff75345b802684 \
    https://commondatastorage.googleapis.com/perfetto-luci-artifacts/v57.2/linux-amd64/trace_processor_shell \
    /tp/trace_processor_shell-55ba613fc6d4f71d
FROM scratch AS tp-arm64
ADD --checksum=sha256:1dcc1d9aaff2eb92e8bc58f1957e4e445600294bd61dbc09345c1018c5ff0868 \
    https://commondatastorage.googleapis.com/perfetto-luci-artifacts/v57.2/linux-arm64/trace_processor_shell \
    /tp/trace_processor_shell-1dcc1d9aaff2eb92
ARG TARGETARCH
FROM tp-${TARGETARCH} AS tp

FROM ${PYTHON_IMAGE}
RUN groupadd --gid 10001 swagperf && useradd --uid 10001 --gid swagperf --create-home --home-dir /home/swagperf swagperf
COPY --from=deps /opt/venv /opt/venv
COPY --from=flashlight /usr/local/bin/node /usr/local/bin/node
COPY --from=tp --chown=swagperf:swagperf --chmod=0755 /tp/ /home/swagperf/.local/share/perfetto/prebuilts/
WORKDIR /app
COPY swagperf/ swagperf/
COPY flashlight/summary.js flashlight/package.json flashlight/
COPY --from=flashlight /src/flashlight/node_modules flashlight/node_modules
COPY web/tokens.html web/
COPY --from=pages /pages web/dist
RUN printf '#!/bin/sh\nexec python -m swagperf.cli "$@"\n' > /usr/local/bin/swagperf \
    && chmod 0755 /usr/local/bin/swagperf \
    && chown -R swagperf:swagperf /home/swagperf/.local
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/app \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/home/swagperf \
    SWAGPERF_MODE=hosted \
    SWAGPERF_BASE_PATH=/swagperf
USER swagperf
EXPOSE 8787
CMD ["swagperf", "dashboard"]
