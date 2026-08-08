"""OAuth 2.0 Authorization Code flow via OIDC discovery."""
from __future__ import annotations

import base64
import logging
import uuid
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from redis.asyncio import Redis

from api.config import get_settings
from api.dependencies.auth import UserInfo, get_current_user
from api.services.oidc_discovery import discover
from api.services.redis_client import (
    delete_session,
    get_active_users_count,
    get_redis,
    get_session,
    save_oauth_state,
    save_session,
    validate_and_consume_state,
)

router = APIRouter(tags=["auth"])

_log = logging.getLogger("agents_universe.auth")


def _basic_auth(client_id: str, client_secret: str) -> str:
    return base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()


@router.get("/auth/login")
async def login(redis: Redis = Depends(get_redis)):
    """Generate a CSRF-safe state nonce and redirect to the SSO authorize endpoint."""
    settings = get_settings()
    endpoints = await discover(settings.oauth_sso_domain)
    state = str(uuid.uuid4())
    await save_oauth_state(redis, state, ttl=300)

    params = {
        "response_type": "code",
        "client_id": settings.oauth_client_id,
        "redirect_uri": settings.oauth_redirect_uri,
        "scope": settings.oauth_scope,
        "state": state,
    }
    if settings.oauth_acr_values:
        params["acr_values"] = settings.oauth_acr_values

    auth_url = f"{endpoints.authorization_endpoint}?{urlencode(params)}"
    return RedirectResponse(url=auth_url)


@router.get("/auth/callback")
async def auth_callback(
    code: str,
    state: str,
    redis: Redis = Depends(get_redis),
):
    """Exchange the authorization code for tokens, create a Redis session."""
    settings = get_settings()
    endpoints = await discover(settings.oauth_sso_domain)

    if not await validate_and_consume_state(redis, state):
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")

    basic = _basic_auth(settings.oauth_client_id, settings.oauth_client_secret)

    async with httpx.AsyncClient(verify=False, timeout=10.0) as client:
        token_resp = await client.post(
            endpoints.token_endpoint,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": settings.oauth_redirect_uri,
            },
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Authorization": f"Basic {basic}",
            },
        )
        if token_resp.status_code != 200:
            raise HTTPException(status_code=401, detail="Token exchange failed")

        try:
            access_token = token_resp.json().get("access_token")
        except ValueError:
            raise HTTPException(status_code=401, detail="Invalid token response from SSO")
        if not access_token:
            raise HTTPException(status_code=401, detail="No access_token in SSO response")

        userinfo_resp = await client.get(
            endpoints.userinfo_endpoint,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if userinfo_resp.status_code != 200:
            raise HTTPException(status_code=401, detail="Userinfo fetch failed")

    try:
        userinfo = userinfo_resp.json()
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid userinfo response from SSO")
    user_id = (userinfo.get("sub") or "").strip()
    if not user_id:
        raise HTTPException(status_code=401, detail="No sub in userinfo response")

    session_id = str(uuid.uuid4())
    display_name = (
        userinfo.get("display_name")
        or userinfo.get("name")
        or user_id
    )
    await save_session(
        redis,
        session_id,
        {
            "user_id": user_id,
            "display_name": display_name,
            "access_token": access_token,
        },
        ttl=settings.session_ttl,
    )

    response = RedirectResponse(url=settings.web_base_url)
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=session_id,
        max_age=settings.session_ttl,
        httponly=True,
        samesite="lax",
        secure=settings.oauth_secure_cookie,
        path="/",
    )
    return response


@router.get("/auth/logout")
async def logout(request: Request, redis: Redis = Depends(get_redis)):
    """Revoke the SSO token, delete the Redis session, and clear the cookie."""
    settings = get_settings()
    endpoints = await discover(settings.oauth_sso_domain)
    session_id = request.cookies.get(settings.auth_cookie_name)

    if session_id:
        data = await get_session(redis, session_id)
        if data:
            access_token = data.get("access_token")
            if access_token and endpoints.revocation_endpoint:
                basic = _basic_auth(settings.oauth_client_id, settings.oauth_client_secret)
                try:
                    async with httpx.AsyncClient(verify=False, timeout=5.0) as client:
                        await client.post(
                            endpoints.revocation_endpoint,
                            data={"token": access_token, "token_type_hint": "access_token"},
                            headers={
                                "Content-Type": "application/x-www-form-urlencoded",
                                "Authorization": f"Basic {basic}",
                            },
                        )
                except Exception as e:
                    _log.warning("SSO token revocation failed during logout: %s", e)
        await delete_session(redis, session_id)

    if endpoints.end_session_endpoint:
        response = RedirectResponse(url=endpoints.end_session_endpoint)
    else:
        response = RedirectResponse(url=settings.web_base_url)
    response.delete_cookie(key=settings.auth_cookie_name, path="/")
    return response


@router.get("/api/me")
async def me(current_user: UserInfo = Depends(get_current_user)):
    return {"user_id": current_user.user_id, "display_name": current_user.display_name}


@router.get("/api/active-users")
async def active_users(redis: Redis = Depends(get_redis)):
    settings = get_settings()
    count = await get_active_users_count(redis, settings.active_users_window)
    return {"count": count}
