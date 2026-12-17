# v0.8.9

# Base node image
FROM docker.io/library/node:24.22.3-alpine AS node

RUN apk upgrade --no-cache
RUN apk add --no-cache bash jemalloc
RUN apk add --no-cache python3 py3-pip uv

# Set environment variable to use jemalloc
ENV LD_PRELOAD=/usr/lib/libjemalloc.so.2
# Disable dependency installation analytics before any npm lifecycle scripts run.
ENV SCARF_ANALYTICS=false

# Add `uv` for extended MCP support
COPY --from=ghcr.io/astral-sh/uv:0.9.5-python3.12-alpine /usr/local/bin/uv /usr/local/bin/uvx /bin/
RUN uv --version

# Set configurable max-old-space-size with default
ARG NODE_MAX_OLD_SPACE_SIZE=6144
ARG NPM_CI_TIMEOUT_SECONDS=1500
ARG NPM_CI_ATTEMPTS=2

RUN mkdir -p /app && chown node:node /app
WORKDIR /app

USER node

COPY --chown=node:node package.json package-lock.json ./
COPY --chown=node:node api/package.json ./api/package.json
COPY --chown=node:node client/package.json ./client/package.json
COPY --chown=node:node packages/data-provider/package.json ./packages/data-provider/package.json
COPY --chown=node:node packages/data-schemas/package.json ./packages/data-schemas/package.json
COPY --chown=node:node packages/api/package.json ./packages/api/package.json
COPY --chown=node:node vendor/code ./vendor/code
COPY --chown=node:node packages/chat/package.json ./packages/chat/package.json

RUN \
    # Allow mounting of these files, which have no default
    touch .env ; \
    # Create directories for the volumes to inherit the correct permissions
    mkdir -p /app/client/public/images /app/logs /app/uploads /app/skill /app/data ; \
    chmod 1777 /app/data ; \
    npm config set fetch-retry-maxtimeout 600000 ; \
    npm config set fetch-retries 5 ; \
    npm config set fetch-retry-mintimeout 15000 ; \
    attempt=1 ; \
    until timeout "$NPM_CI_TIMEOUT_SECONDS" npm ci --no-audit ; do \
        status=$? ; \
        if [ "$attempt" -ge "$NPM_CI_ATTEMPTS" ]; then \
            exit "$status" ; \
        fi ; \
        echo "npm ci --no-audit failed with exit code $status; retrying attempt $((attempt + 1))/$NPM_CI_ATTEMPTS" ; \
        attempt=$((attempt + 1)) ; \
        npm cache clean --force || true ; \
        sleep 10 ; \
    done

COPY --chown=node:node . .

RUN python3 ops/canggo/patch_librechat_search.py node_modules/@librechat/agents/dist/cjs/tools/search

ARG VITE_MCP_SANDBOX_URL=
RUN \
    # React client build with configurable memory
    NODE_OPTIONS="--max-old-space-size=${NODE_MAX_OLD_SPACE_SIZE}" npm run frontend && \
    node --test ops/canggo/test-codex-image-repair.cjs ops/canggo/test-hosted-search.cjs && \
    node ops/canggo/test-search-upgrade.cjs && \
    (cd api && ../node_modules/.bin/jest --runInBand --runTestsByPath \
      app/clients/tools/structured/specs/imageTools-agent.spec.js \
      app/clients/tools/structured/specs/GeminiImageGen.spec.js \
      test/app/clients/tools/structured/OpenAIImageTools.test.js) && \
    (cd packages/api && ../../node_modules/.bin/jest --runInBand --runTestsByPath \
      src/agents/validationFeedback.spec.ts src/tools/toolkits/oai.spec.ts && \
      ../../node_modules/.bin/jest --runInBand --runTestsByPath src/agents/__tests__/initialize.test.ts \
        -t 'exposes only the current branch images') && \
    (cd packages/chat && ../../node_modules/.bin/jest --runInBand --runTestsByPath \
      src/components/parts/__tests__/ImageGen.spec.tsx src/components/parts/__tests__/ImageGen.states.spec.tsx) && \
    (cd client && ../node_modules/.bin/jest --runInBand --runTestsByPath \
      src/components/Web/__tests__/reading.test.tsx src/hooks/Endpoint/modelMenu.test.ts && \
      ../node_modules/.bin/jest --runInBand --runTestsByPath \
      src/components/Chat/Messages/Content/__tests__/ContentParts.integration.test.tsx \
      -t 'shows public milestones|keeps read previews') && \
    npm prune --omit=dev --no-audit --no-fund && \
    npm cache clean --force

# Optional build metadata surfaced in Settings -> About for support triage.
# Declared here (after the heavy install/build steps) so that commit/date
# changing on every CI run does not bust the cache for dependency install
# and frontend build layers. When unset, the backend falls back to local
# git resolution (if .git is present), and finally to empty values.
ARG BUILD_COMMIT=
ARG BUILD_BRANCH=
ARG BUILD_DATE=
ENV BUILD_COMMIT=${BUILD_COMMIT}
ENV BUILD_BRANCH=${BUILD_BRANCH}
ENV BUILD_DATE=${BUILD_DATE}
ENV LC_CHAT_INSTRUCTIONS="Take pride in your work and give it your best. Your commitment to excellence sets you apart."

# Node API setup
EXPOSE 3080
ENV HOST=0.0.0.0
CMD ["npm", "run", "backend"]

# Optional: for client with nginx routing
# FROM nginx:stable-alpine AS nginx-client
# WORKDIR /usr/share/nginx/html
# COPY --from=node /app/client/dist /usr/share/nginx/html
# COPY client/nginx.conf /etc/nginx/conf.d/default.conf
# ENTRYPOINT ["nginx", "-g", "daemon off;"]
