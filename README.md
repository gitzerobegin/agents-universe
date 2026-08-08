# Agents Universe

[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![CI](https://github.com/agents-universe/agents-universe/actions/workflows/ci.yml/badge.svg)](https://github.com/agents-universe/agents-universe/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/)
[![Vue 3](https://img.shields.io/badge/Vue-3.5-42b883.svg)](https://vuejs.org/)

> **开源共建 · 技术平权 —— 让智能体像人一样学习和工作。**

Agents Universe 是一个开源的企业级 AI Agent 平台。它不是又一个"更聪明的聊天框"，而是要让智能体真正成为能干活的人：入职第一天读懂项目文档，接到任务先拆解规划，用个人身份和权限执行，完成后留下可审计的轨迹——并且，把这一切沉淀为每个人都能复用、共同建设的资产。

## 愿景：技术平权，始于开源

今天，一个智能体好不好用，几乎取决于"是谁调教的"。资深工程师的智能体可以独立交付整个功能，而普通人面对同样的框架，得到的往往是一个"会聊天但干不了活"的助手。智能体的能力被锁在个人的 Prompt 与上下文里：人均而异、无法复制、不可传承。

我们相信，这不应该是一种常态：

- **开源** —— 平台、技能、工作流、知识全部开放，任何人都可以查看、修改、分发；
- **共建** —— 经验沉淀为可共享的资产：一个人写好的技能，一万个人可以直接用；
- **平权** —— 不懂代码的人，也能拥有和资深工程师同等级的智能体。

**我们的使命：让智能体像人一样学习和工作。**

## 为什么做这件事：智能体的"两极困局"

今天的智能体产品站在两个极端。

**一端是开发者框架 —— Claude Code、VS Code AI 等。** 自由度与上限都极高，但：

- **门槛极高**：要懂代码、会写 Prompt、会管理上下文与工具；
- **效果天差地别**：每个人的智能体是不同的智能体——上下文不同、调教不同、结果不可复现；
- **经验无法传承**：调教技巧留在个人对话里，团队无法共建、复用；
- **非技术人员几乎不可用**：门槛把大多数人与智能体的能力隔开。

**另一端是低代码平台 —— Dify 等。** 上手简单，但设计理念从"知识库 + 应用配置"出发：

- **智能体能力是补充而非核心**：自主规划、任务执行、工具使用被简化成配置节点；
- **更像"应用"而不是"员工"**：没有个人身份、最小权限与可审计的执行轨迹；
- **企业落地不适配**：共享权限难以追责，复杂场景触及平台能力边界。

### Agents Universe 的答案：让智能体像人一样

| 像人一样 | Agents Universe 的做法 |
|---|---|
| **学习**：入职第一天读文档 | 项目选中即全量加载知识；`[[slug]]` 显式表达业务结构；模糊决策主动向用户澄清 |
| **工作**：接任务、拆任务、执行、汇报 | `plan_task` 拆解任务树；按上下文选择工具；个人身份与权限执行；WebSocket 实时可见 |
| **传承**：老带新，经验沉淀 | 技能（Skills）与工作流（Workflows）把个人经验变成组织资产；开源共建，人人可用 |

## 核心特性

- **像人一样学习** — 无嵌入模型：项目上下文全量加载，配合 `[[slug]]` 显式交叉引用与按需加载，理解精准、可审计、可更新
- **像人一样规划** — Agentic Loop：`plan_task` 把目标拆成结构化任务树并持久化，Agent 按序执行
- **像人一样工作** — 多 LLM 提供商（Anthropic / OpenAI / Azure OpenAI / Gemini），用户自配模型，AES-256-GCM 加密令牌，个人身份执行
- **像人一样汇报** — WebSocket 实时推送思考、工具调用与结果，执行全程可见可审计
- **像人一样传承** — 四类技能（guidance / template / executable / composite）+ Markdown 工作流，经验即资产
- **企业就绪** — 项目隔离、最小权限、可追责，SQL Server + Redis，Docker 一键部署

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
│  (数据持久化) │   │ (会话/缓存)  │   │ (多提供商)   │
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

### 多 LLM 支持

通过提供商适配器接入多家 LLM（`providers/registry.py` 懒加载，未安装的 SDK 不影响启动）：

- **anthropic** — Claude 系列
- **openai** — GPT 系列及兼容端点
- **azure_openai** — Azure OpenAI（需配置 endpoint + deployment）
- **google_gemini** — Gemini 系列

模型配置与选择机制：

- 用户在 **Settings → AI Models** 配置自己的模型（provider + model + API Key），存于 `user_model_configs` 表，API Key 经 AES-256-GCM 加密
- 每个会话可在 UI 中指定使用的模型；未指定时使用第一个可用配置
- 回退链：用户模型配置 → 系统默认模型（环境变量配置）
- 上下文压缩（`compressor.py`）使用当前会话的同一模型生成历史摘要

### 知识系统

- **无嵌入模型** — 项目选中时全量加载知识文件，无向量搜索
- **两级加载** — primary 文件全量载入上下文；`knowledge_level: detail` 文件仅索引元数据与摘要，Agent 通过 `knowledge_rw` 工具按需加载、任务完成即释放
- **交叉引用** — Markdown 文件中使用 `[[slug]]` 语法互相引用，索引时解析为 `knowledge_id`
- **项目隔离** — 知识查询始终限定 `project_id = :current OR project_id IS NULL`
- **溢出机制** — 超出 token budget 时，列出未加载文件供 Agent 按需读取

### Agentic Loop

- `plan_task` 工具触发结构化任务规划
- 任务追踪在 `agent_tasks` 数据表
- WebSocket 实时推送思考过程和工具调用

### 技能与工作流

- **技能类型**: `guidance`（LLM 指令）、`template`（代码模板）、`executable`（可执行代码块）、`composite`（技能链）
- **工作流**: Markdown 格式定义，Agent 读取并按步执行，无 YAML 引擎
- **记忆分层**: L0 上下文 → L4 会话摘要 → L5 项目知识 → L7 全局系统，逐级沉淀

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

## 参与共建

技术平权的前提是共建。欢迎贡献：

- **技能** — `agents/skills/**/*.md`，四类技能：指引、模板、可执行、复合
- **工作流** — `workflows/*.workflow.md`，把完整工作方法沉淀为可复用的步骤
- **知识** — `knowledge/`，系统文档、技术文档、项目模板
- **Agent 定义** — `agents/*.agent.md`，定义新角色的行为与边界

每个人写下一个技能，就是为所有人解除一份门槛。
