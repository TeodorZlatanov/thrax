# Local development image: the toolchains that install packages and run the app, so nothing is
# installed on the host. Pinned so the image is reproducible; bump on purpose, never to a release
# younger than five days. Drop what the project doesn't use.
FROM node:24-trixie-slim

# Python through uv. uv downloads the interpreter into the project's .cache/ on first use.
COPY --from=ghcr.io/astral-sh/uv:0.11.12 /uv /uvx /usr/local/bin/

# Node through pnpm (drop this line for npm).
RUN npm install -g pnpm@11.20.0 && rm -rf /root/.npm

# Packages without prebuilt binaries or wheels need a compiler; git dependencies need git:
# RUN apt-get update && apt-get install -y --no-install-recommends build-essential git && rm -rf /var/lib/apt/lists/*

# Everything a tool writes goes to the bind-mounted repo (gitignored) or to /tmp.
ENV HOME=/tmp \
    UV_CACHE_DIR=/app/.cache/uv \
    UV_PYTHON_INSTALL_DIR=/app/.cache/python \
    UV_LINK_MODE=copy \
    PYTHONDONTWRITEBYTECODE=1 \
    pnpm_config_store_dir=/app/.cache/pnpm \
    npm_config_cache=/app/.cache/npm \
    PATH=/app/.venv/bin:/app/node_modules/.bin:$PATH

WORKDIR /app
