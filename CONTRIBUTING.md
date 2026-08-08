# 贡献指南

欢迎参与共建！Agents Universe 的理念是**开源共建、技术平权**——每个人贡献一份能力，所有人共享一份便利。

## 可以贡献什么

| 方向 | 位置 | 说明 |
|---|---|---|
| 技能 | `agents/skills/**/*.md` | 四类技能：`guidance`（指令）、`template`（模板）、`executable`（可执行代码块）、`composite`（技能链） |
| 工作流 | `workflows/*.workflow.md` | 把一套完整工作方法沉淀为可复用的步骤 |
| 知识 | `knowledge/` | 系统文档、技术文档、新项目模板 |
| Agent 定义 | `agents/*.agent.md` | 定义新角色（前端工程师、QA、分析师……）的行为与边界 |
| 代码 | `packages/` | agent-core（Python 库）、api（FastAPI）、web（Vue 3） |

**不熟悉代码也没关系**——技能、工作流、知识都是 Markdown 文件，写 Markdown 就是贡献。

## 开发环境

### Docker 一键启动

```bash
cp .env.example .env
cp docker-compose.example.yml docker-compose.yml
docker compose up --build
```

Web UI: http://localhost:5173 · API: http://localhost:8000 · Docs: http://localhost:8000/docs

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

# 数据库迁移 (packages/api/)
alembic upgrade head
```

## 提交规范

- **分支**：从 `main` 新建分支，命名如 `feat/skill-java-qa`、`fix/knowledge-overflow`
- **提交信息**：`<type>: <简述>`，type 取 `feat` / `fix` / `docs` / `refactor` / `test` / `chore`
- **测试**：代码改动需通过对应包的测试（`pytest` / `npm test -- --run`），CI 会自动运行
- **PR 描述**：说明改动目的与验证方式；UI 改动附截图

## 硬性准则

1. **不提交任何秘密** — API Key、令牌、域名、内部路径只进 `.env`（已被 gitignore），提交前检查 diff
2. **知识文件用 `[[slug]]` 交叉引用**，不要复制粘贴内容
3. **DB 主键始终 `UNIQUEIDENTIFIER`**，不用 `IDENTITY`
4. **SQL Server 驱动用 `mssql+aioodbc`**，不用 `pymssql`
5. **项目隔离** — 所有知识查询限定 `project_id` 作用域，禁止跨项目访问
