# Production image for a Node server built with pnpm: the build stage holds
# the toolchain and dev dependencies; the runtime stage holds the built app,
# its production dependencies, and nothing else, running as an unprivileged user.

ARG NODE_IMAGE=node:24.21.0-trixie-slim@sha256:173f125896c3b47ddf056734c7ea789d04595a6a08769a8f78e0df642781fb66

FROM ${NODE_IMAGE} AS build

RUN npm install -g pnpm@11.20.0 && rm -rf /root/.npm
ENV CI=true \
    npm_config_store_dir=/pnpm-store
WORKDIR /app

# Lockfiles first, so a source change doesn't reinstall dependencies.
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN --mount=type=cache,target=/pnpm-store pnpm install --frozen-lockfile

COPY . .
RUN pnpm build \
    && pnpm prune --prod


FROM ${NODE_IMAGE} AS runtime

ARG VERSION=0.0.0-dev
ARG REVISION=unknown
LABEL org.opencontainers.image.source="https://github.com/OWNER/REPO" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}"

# The pinned base predates the distribution's latest security updates. The app
# needs only node, so the base image's npm, corepack, and yarn (and everything
# they bundle) only widen what a scanner, or an attacker, finds.
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* \
    && rm -rf /usr/local/lib/node_modules /opt/yarn* \
       /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack /usr/local/bin/yarn /usr/local/bin/yarnpkg

ENV NODE_ENV=production
WORKDIR /app
COPY --from=build /app/package.json ./
COPY --from=build /app/node_modules ./node_modules
COPY --from=build /app/dist ./dist

USER 10001:10001
EXPOSE 8000
CMD ["node", "dist/server.js"]
