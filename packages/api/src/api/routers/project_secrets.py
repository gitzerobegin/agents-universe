"""Project-level secrets management — secrets belong to a project, not a user."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.database import get_db
from api.dependencies.auth import UserInfo, authorize_project, get_current_user
from api.models.project import Project
from api.models.project_secret import ProjectSecret
from api.services.token_vault import encrypt_project_secret, key_hint

router = APIRouter()


class SecretCreate(BaseModel):
    service_key: str
    environment: str | None = None
    secret_name: str = "default"
    display_name: str | None = None
    value: str


class SecretUpdate(BaseModel):
    display_name: str | None = None
    value: str | None = None


@router.get("")
async def list_secrets(
    project: Project = Depends(authorize_project),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(ProjectSecret).where(
            ProjectSecret.project_id == project.project_id,
            ProjectSecret.is_active == True,  # noqa: E712
        )
    )
    secrets = result.scalars().all()
    return [
        {
            "secret_id": s.secret_id,
            "service_key": s.service_key,
            "environment": s.environment,
            "secret_name": s.secret_name,
            "display_name": s.display_name,
            "key_hint": s.key_hint,
            "created_by": s.created_by,
            "updated_at": s.updated_at.isoformat() if s.updated_at else s.created_at.isoformat() if s.created_at else None,
        }
        for s in secrets
    ]


@router.post("", status_code=201)
async def create_secret(
    body: SecretCreate,
    project: Project = Depends(authorize_project),
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
):
    existing = await db.execute(
        select(ProjectSecret).where(
            ProjectSecret.project_id == project.project_id,
            ProjectSecret.service_key == body.service_key,
            ProjectSecret.environment == body.environment,
            ProjectSecret.secret_name == body.secret_name,
        ).with_for_update()
    )
    secret = existing.scalar_one_or_none()

    encrypted = encrypt_project_secret(body.value, project.project_id)
    hint = key_hint(body.value)

    if secret:
        secret.display_name = body.display_name
        secret.encrypted_value = encrypted
        secret.key_hint = hint
        secret.updated_by = current_user.user_id
        secret.updated_at = datetime.now(timezone.utc)
        secret.is_active = True
    else:
        secret = ProjectSecret(
            project_id=project.project_id,
            service_key=body.service_key,
            environment=body.environment,
            secret_name=body.secret_name,
            display_name=body.display_name,
            encrypted_value=encrypted,
            key_hint=hint,
            created_by=current_user.user_id,
        )
        db.add(secret)
    await db.commit()
    await db.refresh(secret)
    return {
        "secret_id": secret.secret_id,
        "service_key": secret.service_key,
        "environment": secret.environment,
        "secret_name": secret.secret_name,
        "key_hint": hint,
    }


@router.put("/{secret_id}")
async def update_secret(
    secret_id: str,
    body: SecretUpdate,
    project: Project = Depends(authorize_project),
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
):
    result = await db.execute(
        select(ProjectSecret).where(
            ProjectSecret.secret_id == secret_id,
            ProjectSecret.project_id == project.project_id,
            ProjectSecret.is_active == True,  # noqa: E712
        ).with_for_update()
    )
    secret = result.scalar_one_or_none()
    if not secret:
        raise HTTPException(status_code=404, detail="Secret not found")

    if body.value is not None:
        secret.encrypted_value = encrypt_project_secret(body.value, project.project_id)
        secret.key_hint = key_hint(body.value)
    if body.display_name is not None:
        secret.display_name = body.display_name
    secret.updated_by = current_user.user_id
    secret.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return {
        "secret_id": secret.secret_id,
        "service_key": secret.service_key,
        "key_hint": secret.key_hint,
    }


@router.delete("/{secret_id}")
async def delete_secret(
    secret_id: str,
    project: Project = Depends(authorize_project),
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
):
    result = await db.execute(
        select(ProjectSecret).where(
            ProjectSecret.secret_id == secret_id,
            ProjectSecret.project_id == project.project_id,
            ProjectSecret.is_active == True,  # noqa: E712
        ).with_for_update()
    )
    secret = result.scalar_one_or_none()
    if not secret:
        raise HTTPException(status_code=404, detail="Secret not found")

    await db.delete(secret)
    await db.commit()
    return {"deleted": secret_id}


@router.post("/{secret_id}/test")
async def test_secret(
    secret_id: str,
    project: Project = Depends(authorize_project),
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
):
    """Run the same live connectivity check as /api/tokens/{key}/test, but
    against a project-scoped secret (agent-configured integrations)."""
    from api.services.token_tests import test_service_token
    from api.services.token_vault import decrypt_project_secret

    result = await db.execute(
        select(ProjectSecret).where(
            ProjectSecret.secret_id == secret_id,
            ProjectSecret.project_id == project.project_id,
            ProjectSecret.is_active == True,  # noqa: E712
        )
    )
    secret = result.scalar_one_or_none()
    if not secret:
        raise HTTPException(status_code=404, detail="Secret not found")

    plain = decrypt_project_secret(secret.encrypted_value, project.project_id)
    return await test_service_token(
        secret.service_key,
        plain,
        None,
        db,
        current_user.user_id,
        project_id=str(project.project_id),
    )
