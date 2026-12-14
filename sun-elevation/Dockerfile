# https://contributors.home-assistant.io/apps/guides/dockerfile/
# The Supervisor no longer passes BUILD_FROM, so the default is the real base.
# Renovate bumps both digests.
ARG BUILD_FROM=ghcr.io/home-assistant/base-python:3.14-alpine3.24@sha256:46e6dcc59946421e1b6e3736cde545dab88d53f72654824230a38cbbaf0088ab

# uv installs uv.lock in the build stage and stays out of the final image.
FROM ghcr.io/astral-sh/uv:0.13.15@sha256:9e1afff0fa28872489c48436636abdb8b81f1a7cb4ad2052e73cb28b834f0027 AS uv

# hadolint ignore=DL3006
FROM ${BUILD_FROM} AS build
COPY --from=uv /uv /usr/local/bin/uv
# uv.lock holds PyPI's hashes, so the base's Home Assistant wheel index (whose
# builds hash differently) stays out of this install.
ENV UV_EXTRA_INDEX_URL="" UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# Exactly the versions and hashes in uv.lock, without the dev group, under
# /deps; --locked fails the build when uv.lock is out of date.
COPY pyproject.toml uv.lock ./
RUN uv export --locked --no-dev --no-emit-project --format requirements-txt \
        --output-file /tmp/requirements.txt \
    && uv pip install --system --prefix /deps --require-hashes --no-cache \
        --compile-bytecode --requirement /tmp/requirements.txt
# The app itself, under /project.
COPY src ./src
RUN uv pip install --system --prefix /project --no-deps --no-cache --compile-bytecode .

# hadolint ignore=DL3006
FROM ${BUILD_FROM}
COPY --from=build /deps /usr/local
COPY --from=build /project /usr/local
COPY rootfs /

LABEL \
    io.hass.type="app" \
    org.opencontainers.image.title="Sun elevation" \
    org.opencontainers.image.description="Publishes the sun's elevation to Home Assistant over MQTT." \
    org.opencontainers.image.source="https://github.com/JDDNet/sun-elevation"
