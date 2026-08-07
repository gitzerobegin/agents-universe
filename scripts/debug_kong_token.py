"""Debug script — run inside API container to inspect kong token decryption.

Usage:
    python /app/scripts/debug_kong_token.py

Requires: DATABASE_URL and SECRET_KEY env vars (already set in the container).
"""
import asyncio
import base64
import hashlib
import os
import sys

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_ITERATIONS = 100_000
_KEY_LEN = 32


def _derive_project_key(secret_key: str, project_id: str) -> bytes:
    return hashlib.pbkdf2_hmac(
        "sha256",
        secret_key.encode(),
        f"project:{project_id}".encode(),
        _ITERATIONS,
        dklen=_KEY_LEN,
    )


def _derive_user_key(secret_key: str, user_id: str) -> bytes:
    return hashlib.pbkdf2_hmac(
        "sha256",
        secret_key.encode(),
        user_id.encode(),
        _ITERATIONS,
        dklen=_KEY_LEN,
    )


def decrypt_project_secret(ciphertext: str, project_id: str, secret_key: str) -> str:
    key = _derive_project_key(secret_key, project_id)
    aesgcm = AESGCM(key)
    blob = base64.b64decode(ciphertext)
    nonce = blob[:12]
    ct = blob[12:]
    return aesgcm.decrypt(nonce, ct, None).decode()


def decrypt_user_token(ciphertext: str, user_id: str, secret_key: str) -> str:
    key = _derive_user_key(secret_key, user_id)
    aesgcm = AESGCM(key)
    blob = base64.b64decode(ciphertext)
    nonce = blob[:12]
    ct = blob[12:]
    return aesgcm.decrypt(nonce, ct, None).decode()


async def main():
    secret_key = os.environ.get("SECRET_KEY", "")
    db_url = os.environ.get("DATABASE_URL", "")

    if not secret_key:
        print("ERROR: SECRET_KEY env var not set")
        sys.exit(1)
    if not db_url:
        print("ERROR: DATABASE_URL env var not set")
        sys.exit(1)

    print(f"SECRET_KEY length: {len(secret_key)}")
    print(f"SECRET_KEY hint: {secret_key[:4]}...{secret_key[-4:]}")
    print(f"DATABASE_URL: {db_url[:50]}...")
    print()

    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy import text

    engine = create_async_engine(db_url, echo=False)

    async with engine.begin() as conn:
        # 1. List all projects
        print("=" * 60)
        print("ALL PROJECTS:")
        print("=" * 60)
        rows = await conn.execute(text(
            "SELECT project_id, name, slug FROM projects WHERE is_active = 1"
        ))
        projects = rows.fetchall()
        for p in projects:
            print(f"  {p[0]}  {p[1]} ({p[2]})")
        print()

        # 2. List all project_secrets with kong
        print("=" * 60)
        print("PROJECT_SECRETS (service_key LIKE 'kong%'):")
        print("=" * 60)
        rows = await conn.execute(text(
            "SELECT ps.secret_id, ps.project_id, ps.service_key, ps.environment, "
            "ps.secret_name, ps.is_active, ps.encrypted_value, ps.key_hint, "
            "p.name as project_name "
            "FROM project_secrets ps "
            "JOIN projects p ON p.project_id = ps.project_id "
            "WHERE ps.service_key LIKE 'kong%' "
            "ORDER BY ps.project_id, ps.service_key"
        ))
        secrets = rows.fetchall()
        if not secrets:
            print("  (none found)")
        for s in secrets:
            secret_id, project_id, service_key, environment, secret_name, is_active, encrypted_value, key_hint_val, project_name = s
            print(f"\n  project: {project_name} ({project_id})")
            print(f"  service_key: {service_key}")
            print(f"  environment: {environment!r}")
            print(f"  secret_name: {secret_name}")
            print(f"  is_active: {is_active}")
            print(f"  key_hint: {key_hint_val}")
            print(f"  encrypted_value length: {len(encrypted_value)}")
            try:
                plain = decrypt_project_secret(encrypted_value, project_id, secret_key)
                print(f"  DECRYPTED OK: [{plain}]")
                print(f"  (length={len(plain)}, repr={repr(plain)})")
            except Exception as e:
                print(f"  DECRYPT FAILED: {e}")
        print()

        # 3. List user_tokens with kong
        print("=" * 60)
        print("USER_TOKENS (service_key LIKE 'kong%'):")
        print("=" * 60)
        rows = await conn.execute(text(
            "SELECT user_id, service_key, encrypted_value, key_hint, display_name "
            "FROM user_tokens "
            "WHERE service_key LIKE 'kong%' "
            "ORDER BY user_id, service_key"
        ))
        tokens = rows.fetchall()
        if not tokens:
            print("  (none found)")
        for t in tokens:
            user_id, service_key, encrypted_value, key_hint_val, display_name = t
            print(f"\n  user_id: {user_id}")
            print(f"  service_key: {service_key}")
            print(f"  key_hint: {key_hint_val}")
            print(f"  display_name: {display_name}")
            print(f"  encrypted_value length: {len(encrypted_value)}")
            try:
                plain = decrypt_user_token(encrypted_value, user_id, secret_key)
                print(f"  DECRYPTED OK: [{plain}]")
                print(f"  (length={len(plain)}, repr={repr(plain)})")
            except Exception as e:
                print(f"  DECRYPT FAILED: {e}")
        print()

        # 4. Simulate what _auth.get_secret does for kong:dev
        print("=" * 60)
        print("SIMULATING get_secret('kong:dev', environment='dev'):")
        print("=" * 60)
        for project_id, project_name, _ in projects:
            print(f"\n  --- Project: {project_name} ({project_id}) ---")

            # Candidate 1: environment = 'dev'
            rows = await conn.execute(text(
                "SELECT encrypted_value FROM project_secrets "
                "WHERE project_id = :pid AND service_key = :skey "
                "AND environment = :env AND is_active = 1 AND secret_name = 'default'"
            ), {"pid": project_id, "skey": "kong:dev", "env": "dev"})
            row = rows.first()
            if row:
                try:
                    plain = decrypt_project_secret(row[0], project_id, secret_key)
                    print(f"  HIT (environment='dev'): [{plain}]")
                except Exception as e:
                    print(f"  HIT (environment='dev') but DECRYPT FAILED: {e}")
                continue

            # Candidate 2: environment IS NULL
            rows = await conn.execute(text(
                "SELECT encrypted_value FROM project_secrets "
                "WHERE project_id = :pid AND service_key = :skey "
                "AND environment IS NULL AND is_active = 1 AND secret_name = 'default'"
            ), {"pid": project_id, "skey": "kong:dev"})
            row = rows.first()
            if row:
                try:
                    plain = decrypt_project_secret(row[0], project_id, secret_key)
                    print(f"  HIT (environment IS NULL): [{plain}]")
                except Exception as e:
                    print(f"  HIT (environment IS NULL) but DECRYPT FAILED: {e}")
                continue

            print("  MISS — no project_secrets found for kong:dev")

    await engine.dispose()
    print("\n\nDone.")


if __name__ == "__main__":
    asyncio.run(main())
