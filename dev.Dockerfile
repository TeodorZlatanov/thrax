# Local development image: the toolchains that install packages and run Thrax, so nothing is
# installed on the host. Pinned so the image is reproducible; bump on purpose, never to a release
# younger than five days.
FROM node:24-trixie-slim

# Python through uv. uv downloads the interpreter (.python-version) into .cache/ on first use.
COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /uvx /usr/local/bin/

RUN npm install -g pnpm@11.28.8 && rm -rf /root/.npm

# git for the dev container's editor, CA certificates so the services can verify TLS (CelesTrak),
# and libexpat1, which rasterio's wheel needs and doesn't carry.
# Everything else a tool writes goes to the repo or /tmp.
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates git libexpat1 && rm -rf /var/lib/apt/lists/*

# The toolbox's home volume takes this directory's owner (the node user, uid 1000) when created.
RUN mkdir -p /home/dev && chown 1000:1000 /home/dev

# The services' state volumes (sim-state, stations-state, orbit-data, replay-data, ground-pictures)
# take these directories' owner when created.
RUN mkdir -p /var/lib/thrax/sim-state /var/lib/thrax/stations-state /var/lib/thrax/orbit-data \
    /var/lib/thrax/replay-data /var/lib/thrax/ground-pictures \
    && chown -R 1000:1000 /var/lib/thrax

# The same for the package and cache volumes, which compose.yaml mounts over these paths in the repo.
RUN mkdir -p /workspace/.venv /workspace/node_modules /workspace/src/web/node_modules /workspace/.cache \
    && chown -R 1000:1000 /workspace

ENV HOME=/tmp \
    UV_CACHE_DIR=/workspace/.cache/uv \
    UV_PYTHON_INSTALL_DIR=/workspace/.cache/python \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/workspace/.venv \
    PYTHONDONTWRITEBYTECODE=1 \
    pnpm_config_store_dir=/workspace/.cache/pnpm \
    pnpm_config_cache_dir=/workspace/.cache/pnpm-cache \
    npm_config_cache=/workspace/.cache/npm \
    PATH=/workspace/.venv/bin:/workspace/node_modules/.bin:$PATH

WORKDIR /workspace
