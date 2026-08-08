# Agents Universe

Enterprise AI Agent Framework — 全栈企业级 AI Agent 平台，运行于 Linux 容器，提供自主规划能力、多 LLM 分级路由、按需知识加载和 Codex 风格 Web UI。

## 系统架构

```
┌─────────────────────────────────────────────────────────────────┐
│                        Browser (Vue 3)                          │
│            Codex-style 三栏布局 + WebSocket 实时流               │
└────────────────────────────┬────────────────────────────────────┘
                             │ HTTP / WebSocket
┌────────────────────────────▼────────────────────────────────────┐
│                     FastAPI (Python 3.12)                        │
│         REST API · OAuth · JWT · Alembic Migrations             │
├─────────────────────────────────────────────────────────────────┤
│                    Agent Core (Python 3.12)                      │
│    LLM Orchestration · Agentic Loop · Knowledge Loader          │
│    Skills Engine · Workflow Runner · Tool System                 │
└──────┬──────────────────┬──────────────────┬────────────────────┘
       │                  │                  │
┌──────▼──────┐   ┌──────▼──────┐   ┌──────▼──────┐
│  SQL Server │   │    Redis    │   │  LLM APIs   │
│  (数据持久化) │   │ (会话/缓存)  │   │ (多模型路由) │
└─────────────┘   └─────────────┘   └─────────────┘
```

## 技术栈

| 层 | 技术 |
|---|---|
| Frontend | Vue 3.5 + TypeScript + Vite + TailwindCSS + CodeMirror 6 + Pinia |
| API | Python 3.12 + FastAPI + SQLAlchemy 2.x + Alembic + aioodbc |
| Agent Core | Python 3.12 — LLM 编排引擎（纯库，无 HTTP） |
| Database | SQL Server 2019 (ODBC Driver 17) |
| Cache/Session | Redis 7 |
| Browser Automation | Playwright (Chromium) |
| Container | Docker multi-stage build, docker-compose |

## Monorepo 结构

```
agents-universe/
├── packages/
│   ├── agent-core/       # LLM 编排引擎 (纯 Python 库)
│   │   └── src/agent_core/
│   │       ├── agent.py          # Agent 主循环
│   │       ├── complexity.py     # 三级复杂度路由
│   │       ├── compressor.py     # 上下文压缩
│   │       ├── session.py        # 会话管理
│   │       ├── providers/        # LLM 提供商适配器
│   │       ├── knowledge/        # 知识加载与索引
│   │       ├── skills/           # 技能引擎
│   │       ├── tools/            # Agent 工具系统
│   │       └── workflows/        # 工作流执行器
│   │
│   ├── api/              # FastAPI Web 服务
│   │   └── src/api/
│   │       ├── main.py           # 应用入口
│   │       ├── config.py         # 配置管理
│   │       ├── database.py       # DB 连接 (mssql+aioodbc)
│   │       ├── routers/          # REST 路由
│   │       ├── models/           # SQLAlchemy ORM 模型
│   │       ├── schemas/          # Pydantic 模型
│   │       ├── services/         # 业务逻辑
│   │       ├── middleware/       # Auth、CORS 等中间件
│   │       ├── websocket/        # WebSocket 实时通信
│   │       └── dependencies/     # FastAPI 依赖注入
│   │
│   └── web/              # Codex-style Browser UI
│       └── src/
│           ├── components/       # Vue 组件
│           ├── stores/           # Pinia 状态管理
│           ├── composables/      # WebSocket、路由等组合式函数
│           └── router/           # Vue Router 路由定义
│
├── agents/               # Agent 定义 (*.agent.md)
├── workflows/            # 工作流定义 (*.workflow.md)
├── knowledge/            # 全局知识库
│   ├── system/           # 系统级知识
│   ├── technical/        # 技术知识
│   └── _template/        # 新项目知识模板
├── docker-compose.yml    # 完整容器编排
└── Dockerfile            # Multi-stage 构建
```

## 核心设计

### 多 LLM 分级路由

Agent 定义中配置三个模型层级：

- **model_low** — 简单任务（分类、格式化、快速问答）
- **model_mid** — 中等任务（代码生成、分析、规划）
- **model_high** — 复杂任务（架构设计、多步推理、关键决策）

`complexity.py` 根据任务复杂度自动选择合适的模型层级。

### 知识系统

- **无嵌入模型** — 项目选中时全量加载知识文件，无向量搜索
- **交叉引用** — Markdown 文件中使用 `[[slug]]` 语法互相引用
- **项目隔离** — 知识查询始终限定 `project_id = :current OR project_id IS NULL`
- **溢出机制** — 超出 token budget 时，列出未加载文件供 Agent 按需读取

### Agentic Loop

- `plan_task` 工具触发结构化任务规划
- 任务追踪在 `agent_tasks` 数据表
- WebSocket 实时推送思考过程和工具调用

### 技能与工作流

- **技能类型**: `guidance`（LLM 指令）、`template`（代码模板）、`executable`（可执行代码块）、`composite`（技能链）
- **工作流**: Markdown 格式定义，Agent 读取并按步执行，无 YAML 引擎

## 快速开始

### 环境要求

- Docker & Docker Compose
- Node.js 20+（本地开发前端）
- Python 3.12+（本地开发后端）
- SQL Server ODBC Driver 17

### Docker 一键启动

```bash
# 复制环境变量
cp .env.example .env
# 编辑 .env 填入 LLM API Key 等配置

# 启动全部服务
docker compose up --build
```

服务地址：
- Web UI: http://localhost:5173
- API: http://localhost:8000
- API Docs: http://localhost:8000/docs

### 本地开发

```bash
# API (packages/api/)
cd packages/api
python -m venv .venv && source .venv/bin/activate
pip install -e ../agent-core -e .
PYTHONPATH=src python -m uvicorn api.main:app --port 8000 --reload

# Frontend (packages/web/)
cd packages/web
npm install
npm run dev

# 数据库迁移
cd packages/api
alembic upgrade head
```

## 子项目工作区

通过 `POST /api/projects` 创建的每个子项目拥有隔离的工作区：

```
{PROJECTS_ROOT}/{slug}/
├── knowledge/      ← 从 knowledge/_template/ 初始化
├── tests/          ← QA Agent 生成测试脚本
└── .tmp/
    ├── media/{conversation_id}/   ← 截图和生成的图片
    └── work/                      ← 临时工作文件
```

`PROJECTS_ROOT` 是必需的环境变量，指向仓库外部的目录。

## 安全设计

- **Token 加密** — AES-256-GCM 加密存储，永不记录日志或输出到错误信息
- **JWT 认证** — API 和媒体端点统一 JWT 鉴权
- **OAuth 会话** — Redis 存储，键 `session:{session_id}`，TTL=24h
- **项目隔离** — 所有查询强制 project_id 作用域，禁止跨项目访问

## 测试

```bash
# Agent Core — pytest + pytest-asyncio, Mock LLM via VCR cassettes
cd packages/agent-core && pytest

# API — pytest + httpx AsyncClient, SQLite in-memory test DB
cd packages/api && pytest

# Web — Vitest + Vue Test Utils
cd packages/web && npm test
```
