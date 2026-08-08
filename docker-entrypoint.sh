#!/usr/bin/env bash
set -euo pipefail

# Apply DB migrations before serving traffic (matches the previous api CMD).
echo "[entrypoint] Running database migrations..."
alembic upgrade head

# Serve the web UI with nginx (non-root; pid and cache dirs live under /tmp).
echo "[entrypoint] Starting nginx..."
nginx
for _ in $(seq 1 30); do
    [ -f /tmp/nginx.pid ] && break
    sleep 1
done
if [ ! -f /tmp/nginx.pid ]; then
    echo "[entrypoint] ERROR: nginx failed to start" >&2
    exit 1
fi

# exec so uvicorn receives container signals (PID 1). Bound to loopback only:
# nginx on port 8000 is the public entry point and proxies to this port.
echo "[entrypoint] Starting API server (uvicorn)..."
exec uvicorn api.main:app --host 127.0.0.1 --port 8001
