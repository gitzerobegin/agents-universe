#!/usr/bin/env bash
# 本地非 Docker 启动脚本
# 依赖：Python 3.12+、Node 20+、ODBC Driver 17 for SQL Server
# 运行前确保 SQL Server 和 Redis 容器已启动

set -e
ROOT="$(cd "$(dirname "$0")" && pwd)"

# 强制终止已有进程
lsof -ti:8000 | xargs kill -9 2>/dev/null || true
lsof -ti:5173 | xargs kill -9 2>/dev/null || true

echo "==> Starting API on :8000"
cd "$ROOT/packages/api"
python -m uvicorn api.main:app --reload --port 8000 &
API_PID=$!

# 等 API 就绪
for i in $(seq 1 20); do
  sleep 1
  if curl -s --noproxy '*' http://127.0.0.1:8000/health >/dev/null 2>&1; then
    echo "    API ready"
    break
  fi
done

echo "==> Starting Web on :5173"
cd "$ROOT/packages/web"
npm run dev -- --host 0.0.0.0 &
WEB_PID=$!

echo ""
echo "  API:  http://localhost:8000"
echo "  Docs: http://localhost:8000/docs"
echo "  Web:  http://localhost:5173"
echo ""
echo "Press Ctrl+C to stop all services."

trap "kill $API_PID $WEB_PID 2>/dev/null; exit" INT TERM
wait
