# syntax=docker/dockerfile:1
# AgriSignal web (Next.js). Build context is the repository root:
#   docker build -f infrastructure/docker/web.Dockerfile .
#
# Deliberately simple: `next start` on the full install instead of the
# standalone trace output. Standalone symlinks work in Linux builds but the
# same config must stay buildable on Windows dev machines (see
# apps/web/next.config.ts); slimming the image is a later optimization.

FROM node:22-alpine AS runtime
WORKDIR /repo
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1
RUN corepack enable

COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY packages/api_client ./packages/api_client
COPY apps/web ./apps/web
RUN pnpm install --frozen-lockfile

ARG NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_BASE_URL=$NEXT_PUBLIC_API_BASE_URL
RUN pnpm --filter @agrisignal/web build

# Run as the image's unprivileged `node` user (audit M2).
RUN chown -R node:node /repo
USER node

EXPOSE 3000
CMD ["pnpm", "--filter", "@agrisignal/web", "start"]
