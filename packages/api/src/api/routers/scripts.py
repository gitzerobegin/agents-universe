"""Automation script management router."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.database import get_db
from api.dependencies.auth import UserInfo, authorize_project, get_current_user
from api.models.project import Project
from api.models.script import AutomationScript, ScriptRun

router = APIRouter(prefix="/api")


class ScriptCreate(BaseModel):
    name: str
    description: str | None = None
    script_type: str = "python"
    content: str


@router.get("/projects/{project_id}/scripts")
async def list_scripts(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
    project: Project = Depends(authorize_project),
):
    result = await db.execute(
        select(AutomationScript).where(AutomationScript.project_id == project_id).order_by(AutomationScript.created_at.desc())
    )
    scripts = result.scalars().all()
    return [
        {
            "script_id": str(s.script_id),
            "name": s.name,
            "script_type": s.script_type,
            "description": s.description,
        }
        for s in scripts
    ]


@router.post("/projects/{project_id}/scripts")
async def create_script(
    project_id: str,
    body: ScriptCreate,
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
    project: Project = Depends(authorize_project),
):
    script = AutomationScript(
        project_id=project_id,
        name=body.name,
        description=body.description,
        script_type=body.script_type,
        content=body.content,
    )
    db.add(script)
    await db.commit()
    return {"script_id": str(script.script_id), "name": script.name}


@router.post("/scripts/{script_id}/run")
async def run_script(
    script_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
):
    result = await db.execute(select(AutomationScript).where(AutomationScript.script_id == script_id))
    script = result.scalar_one_or_none()
    if not script:
        raise HTTPException(status_code=404, detail="Script not found")
    # The route has no project_id; derive it from the script before authorizing.
    await authorize_project(str(script.project_id), db, current_user)

    run = ScriptRun(
        script_id=script.script_id,
        triggered_by=current_user.user_id,
        status="pending",
        started_at=datetime.now(timezone.utc),
    )
    db.add(run)
    await db.commit()

    task = asyncio.create_task(
        _execute_script(str(run.run_id), script.content, script.script_type, current_user.user_id)
    )
    task.add_done_callback(_on_script_task_done)
    return {"run_id": str(run.run_id), "status": "pending"}


def _on_script_task_done(task: asyncio.Task) -> None:
    if task.cancelled():
        return
    exc = task.exception()
    if exc:
        import logging
        logging.getLogger("agents_universe.scripts").error("Script execution failed: %s", exc, exc_info=exc)


async def _execute_script(run_id: str, content: str, script_type: str, triggered_by: str = "") -> None:
    from api.database import AsyncSessionLocal
    import sys

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(ScriptRun).where(ScriptRun.run_id == run_id))
        run = result.scalar_one_or_none()
        if not run:
            return

        run.status = "running"
        await db.commit()

        tmp_path = None
        try:
            import tempfile, os
            with tempfile.NamedTemporaryFile(mode="w", suffix=".py" if script_type == "python" else ".sh", delete=False) as f:
                f.write(content)
                tmp_path = f.name

            if script_type == "python":
                cmd = [sys.executable, tmp_path]
            else:
                cmd = ["bash", tmp_path]

            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=300)

            run.stdout_log = stdout.decode(errors="replace")[:8000]
            run.stderr_log = stderr.decode(errors="replace")[:4000]
            run.exit_code = proc.returncode
            run.status = "completed" if proc.returncode == 0 else "failed"
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            run.status = "failed"
            run.stderr_log = "Execution timed out (300s)"
            run.exit_code = -1
        except Exception as e:
            run.status = "failed"
            run.stderr_log = str(e)
            run.exit_code = -1
        finally:
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

        run.completed_at = datetime.now(timezone.utc)
        await db.commit()


@router.get("/scripts/{script_id}/runs")
async def list_runs(
    script_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
):
    script_result = await db.execute(
        select(AutomationScript).where(AutomationScript.script_id == script_id)
    )
    script = script_result.scalar_one_or_none()
    if not script:
        raise HTTPException(status_code=404, detail="Script not found")
    await authorize_project(str(script.project_id), db, current_user)

    result = await db.execute(
        select(ScriptRun)
        .where(ScriptRun.script_id == script.script_id)
        .order_by(ScriptRun.created_at.desc())
        .limit(20)
    )
    runs = result.scalars().all()
    return [
        {
            "run_id": str(r.run_id),
            "status": r.status,
            "exit_code": r.exit_code,
            "started_at": r.started_at.isoformat() if r.started_at else None,
            "completed_at": r.completed_at.isoformat() if r.completed_at else None,
        }
        for r in runs
    ]


@router.websocket("/ws/script-runs/{run_id}")
async def script_run_ws(run_id: str, ws: WebSocket):
    from api.config import get_settings
    from api.services.redis_client import _get_pool, get_session as get_redis_session
    settings = get_settings()
    session_id = ws.cookies.get(settings.auth_cookie_name)
    if not session_id:
        await ws.close(code=4001)
        return
    try:
        redis = _get_pool()
        session_data = await get_redis_session(redis, session_id)
    except Exception:
        await ws.close(code=4001)
        return
    if not session_data:
        await ws.close(code=4001)
        return

    from api.database import AsyncSessionLocal

    # Authenticate the run through its complete ownership chain before
    # accepting the socket. A valid Redis session alone must not expose a run
    # from another user's project.
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(ScriptRun)
            .join(AutomationScript, AutomationScript.script_id == ScriptRun.script_id)
            .join(Project, Project.project_id == AutomationScript.project_id)
            .where(
                ScriptRun.run_id == run_id,
                Project.is_active == True,  # noqa: E712
            )
        )
        if result.scalar_one_or_none() is None:
            await ws.close(code=4003)
            return

    await ws.accept()

    try:
        last_log_len = 0
        for _ in range(60):
            not_found = False
            async with AsyncSessionLocal() as db:
                result = await db.execute(
                    select(ScriptRun)
                    .join(AutomationScript, AutomationScript.script_id == ScriptRun.script_id)
                    .join(Project, Project.project_id == AutomationScript.project_id)
                    .where(
                        ScriptRun.run_id == run_id,
                        Project.is_active == True,  # noqa: E712
                    )
                )
                run = result.scalar_one_or_none()
                if not run:
                    not_found = True
                else:
                    run_status = run.status
                    run_stdout = run.stdout_log or ""
                    run_stderr = run.stderr_log or ""
                    run_exit_code = run.exit_code

            if not_found:
                await ws.send_json({"type": "error", "message": "Run not found"})
                break

            log = run_stdout + run_stderr
            if len(log) > last_log_len:
                new_chunk = log[last_log_len:]
                await ws.send_json({"type": "log", "log": new_chunk})
                last_log_len = len(log)

            if run_status in ("completed", "failed"):
                await ws.send_json({"type": "done", "status": run_status, "exit_code": run_exit_code})
                break

            await asyncio.sleep(2)
    except WebSocketDisconnect:
        pass
    finally:
        await ws.close()
