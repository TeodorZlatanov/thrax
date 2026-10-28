FROM mcr.microsoft.com/playwright:v1.59.0-jammy

# Playwright MCP server with its browser baked in, so the first request after a fresh
# `docker compose up` does not stall on a 100MB+ download. Coding agents drive the dev UI
# through it (see compose.yaml next to this file).

ENV NODE_ENV=production

# socat forwards a port on the container's localhost to another service (FORWARD_PORTS in
# compose.yaml), for apps whose login only works on a localhost origin.
RUN apt-get update \
    && apt-get install -y --no-install-recommends socat \
    && rm -rf /var/lib/apt/lists/*

# Pinned so the image is reproducible. Bump in lockstep with the playwright base image.
ARG PLAYWRIGHT_MCP_VERSION=0.0.75
RUN npm install -g @playwright/mcp@${PLAYWRIGHT_MCP_VERSION}

# The MCP server bundles its own playwright-core, whose browser revisions differ from the base
# image's, so the browser must be installed through the MCP's own subcommand. The system
# `playwright install` pulls the wrong revision and the server fails at runtime.
RUN playwright-mcp install-browser chrome-for-testing \
    && rm -rf /root/.npm /tmp/*

COPY mcp-playwright-entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

# The server and the browser run as the base image's unprivileged user. The profile mount point
# exists in the image so a fresh profile volume copies its owner.
RUN mkdir -p /profile && chown pwuser:pwuser /profile
USER pwuser

EXPOSE 8931

ENTRYPOINT ["/entrypoint.sh"]
CMD ["--port", "8931", "--host", "0.0.0.0", "--browser", "chromium", "--headless", "--isolated"]
