# ── Stage 1: (empty stage — mermaid is in web build context) ─────────────────
# mermaid.min.js is already in packages/web/node_modules after npm install locally
FROM scratch AS mermaid-bundle
COPY packages/web/node_modules/mermaid/dist/mermaid.min.js /mermaid.min.js

# ── Stage 2: Python base with ODBC + Playwright ──────────────────────────
# Pin to bookworm (Debian 12) — Microsoft ODBC packages support bookworm;
# the untagged python:3.12-slim has moved to trixie (Debian 13).
FROM python:3.12-slim-bookworm AS python-base

# Accept proxy build args — used by apt and curl inside this layer.
ARG http_proxy
ARG https_proxy
ARG HTTP_PROXY
ARG HTTPS_PROXY

ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

# Install ODBC Driver 17 for SQL Server
# Corporate SSL-inspection proxy presents self-signed certs — disable verification for both
# curl and apt so the Microsoft package repo can be fetched inside the build network.
RUN if [ -n "$http_proxy" ]; then \
        echo "Acquire::http::Proxy \"$http_proxy\";" > /etc/apt/apt.conf.d/99proxy; \
        echo "Acquire::https::Proxy \"$http_proxy\";" >> /etc/apt/apt.conf.d/99proxy; \
    elif [ -n "$HTTP_PROXY" ]; then \
        echo "Acquire::http::Proxy \"$HTTP_PROXY\";" > /etc/apt/apt.conf.d/99proxy; \
        echo "Acquire::https::Proxy \"$HTTP_PROXY\";" >> /etc/apt/apt.conf.d/99proxy; \
    fi
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    set -eu \
    && echo 'Acquire::https::Verify-Peer "false";\nAcquire::https::Verify-Host "false";' \
        > /etc/apt/apt.conf.d/99no-verify \
    && apt-get update && apt-get install -y --no-install-recommends \
        bash curl git gnupg jq nodejs npm unixodbc-dev maven \
    && curl -fsSLk https://packages.microsoft.com/keys/microsoft.asc \
        | gpg --dearmor -o /usr/share/keyrings/microsoft-prod.gpg \
    && curl -fsSLk https://packages.microsoft.com/config/debian/12/prod.list \
        | sed 's|^deb |deb [signed-by=/usr/share/keyrings/microsoft-prod.gpg] |' \
        > /etc/apt/sources.list.d/mssql-release.list \
    && apt-get update \
    && ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql17 msopenjdk-21 \
    && rm -f /etc/apt/apt.conf.d/99no-verify

# Install Playwright system dependencies
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends \
        fonts-liberation libasound2 libatk-bridge2.0-0 libatk1.0-0 \
        libcairo2 libcups2 libdbus-1-3 libdrm2 libfontconfig1 \
        libfreetype6 libgbm1 libglib2.0-0 libgtk-3-0 libnspr4 \
        libnss3 libpango-1.0-0 libx11-6 libx11-xcb1 libxcb1 \
        libxcomposite1 libxdamage1 libxext6 libxfixes3 libxkbcommon0 \
        libxrandr2 libxshmfence1

# ── Stage 2: Install Python deps ─────────────────────────────────────────
FROM python-base AS python-deps
WORKDIR /app

COPY packages/agent-core/pyproject.toml /tmp/agent-core/
COPY packages/api/pyproject.toml /tmp/api/

# Hatchling needs at least __init__.py to build a valid (possibly empty) wheel.
# Real source is copied in stage 4; this layer is only for dep caching.
RUN mkdir -p /tmp/agent-core/src/agent_core /tmp/api/src/api \
    && touch /tmp/agent-core/src/agent_core/__init__.py \
             /tmp/api/src/api/__init__.py

RUN pip install --no-cache-dir \
    /tmp/agent-core \
    /tmp/api \
    && python -m playwright install chromium

# ── Stage 3: Final API image ──────────────────────────────────────────────
FROM python-base AS api
RUN groupadd -r appuser && useradd -r -m -d /home/appuser -g appuser appuser
WORKDIR /app

COPY --from=python-deps /usr/local/lib/python3.12 /usr/local/lib/python3.12
COPY --from=python-deps /usr/local/bin /usr/local/bin
COPY --from=python-deps /ms-playwright /ms-playwright
COPY --from=mermaid-bundle /mermaid.min.js /app/vendor/mermaid/mermaid.min.js

COPY packages/agent-core/src ./src
COPY packages/api/src ./src
COPY packages/api/alembic ./alembic
COPY packages/api/alembic.ini .

# Bundle agents, workflows, and knowledge templates
COPY agents/ ./agents/
COPY workflows/ ./workflows/
COPY knowledge/ ./knowledge/

# Fail during the image build if the tools used by agents and healthchecks are
# missing from the final API runtime (not just from python-base).
RUN set -eux; \
    command -v bash git jq node npm curl java javac mvn; \
    bash --version; \
    git --version; \
    jq --version; \
    node --version; \
    npm --version; \
    curl --version >/dev/null; \
    java --version; \
    javac --version; \
    mvn --version; \
    test -x /ms-playwright/chromium-*/chrome-linux/chrome

RUN mkdir -p /home/appuser/.m2 /home/appuser/.gradle \
    && chown -R appuser:appuser /app /ms-playwright /home/appuser

ENV JAVA_HOME=/usr/lib/jvm/msopenjdk-21-amd64 \
    HOME=/home/appuser \
    MAVEN_USER_HOME=/home/appuser/.m2 \
    GRADLE_USER_HOME=/home/appuser/.gradle \
    PYTHONPATH=/app/src \
    PATH="/usr/lib/jvm/msopenjdk-21-amd64/bin:${PATH}"

EXPOSE 8000
USER appuser
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn api.main:app --host 0.0.0.0 --port 8000"]

# ── Stage 4: Web production build ───────────────────────────────────────────
FROM node:20-slim AS web-build
WORKDIR /app
COPY packages/web/package*.json ./
RUN npm ci
COPY packages/web/ ./
ARG VITE_BASE_PATH=./
ARG VITE_API_BASE_PATH=
ENV VITE_BASE_PATH=$VITE_BASE_PATH
ENV VITE_API_BASE_PATH=$VITE_API_BASE_PATH
RUN npm run build

# ── Stage 5: Web production server ───────────────────────────────────────────
FROM nginx:1.25-alpine AS web
# wget is provided by the BusyBox base image and is used by the compose
# healthcheck. Avoid apk here so the build-push production image stays offline-safe.
COPY --from=web-build /app/dist /usr/share/nginx/html
COPY packages/web/nginx.conf /etc/nginx/conf.d/default.conf
RUN sed -i \
        -e 's|^user .*;|# user directive is unnecessary for non-root nginx|' \
        -e 's|^pid .*;|pid /tmp/nginx.pid;|' \
        /etc/nginx/nginx.conf \
    && mkdir -p /tmp/nginx /var/cache/nginx \
    && chown -R 101:101 /tmp/nginx /var/cache/nginx /usr/share/nginx/html
USER 101:101
ENTRYPOINT []
EXPOSE 8080
CMD ["nginx", "-g", "daemon off;"]

# ── Stage 6: Web dev server (local dev only) ──────────────────────────────
FROM node:20-slim AS web-dev
WORKDIR /app
COPY packages/web/package*.json ./
RUN npm ci
COPY packages/web/ ./
EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
