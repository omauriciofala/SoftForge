#!/usr/bin/env python3
"""Seed idempotente mínimo para o Sandbox local (`softforge_sandbox`)."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from sqlalchemy import select

from src.config import settings
from src.core.database import AsyncSessionLocal
from src.core.security import get_password_hash
from src.slices.auth.models import User
from src.slices.workspaces.models import Workspace, WorkspaceMember, WorkspaceRole


async def seed_sandbox() -> None:
    if settings.ENVIRONMENT == "production" or settings.POSTGRES_DB == "softforge_db":
        raise RuntimeError(
            "Recusado executar seed_sandbox.py em ambiente de produção ou no banco softforge_db!"
        )

    admin_email = "admin@sandbox.local"
    ws_slug = "sandbox"

    async with AsyncSessionLocal() as db:
        user = (
            await db.execute(select(User).where(User.email == admin_email))
        ).scalar_one_or_none()
        if user is None:
            user = User(
                email=admin_email,
                hashed_password=get_password_hash("Sandbox123!"),
                full_name="Admin Sandbox",
                is_active=True,
                is_superuser=True,
            )
            db.add(user)
            await db.flush()
            print(f"[seed] Usuário criado: {admin_email}")
        else:
            print(f"[seed] Usuário preservado: {admin_email}")

        ws = (
            await db.execute(select(Workspace).where(Workspace.slug == ws_slug))
        ).scalar_one_or_none()
        if ws is None:
            ws = Workspace(
                name="Sandbox Local",
                slug=ws_slug,
                owner_id=user.id,
            )
            db.add(ws)
            await db.flush()
            print(f"[seed] Workspace criado: {ws.name} (slug={ws_slug})")
        else:
            print(f"[seed] Workspace preservado: {ws.name} (slug={ws_slug})")

        member = (
            await db.execute(
                select(WorkspaceMember).where(
                    WorkspaceMember.workspace_id == ws.id,
                    WorkspaceMember.user_id == user.id,
                )
            )
        ).scalar_one_or_none()
        if member is None:
            db.add(
                WorkspaceMember(
                    workspace_id=ws.id,
                    user_id=user.id,
                    role=WorkspaceRole.OWNER,
                )
            )
            print("[seed] Associação OWNER garantida no workspace Sandbox Local")

        await db.commit()

    repo_root = Path(settings.REPO_ROOT or "/app/.sandbox/repo")
    repo_root.mkdir(parents=True, exist_ok=True)
    readme_path = repo_root / "README.md"
    if not readme_path.exists():
        readme_path.write_text(
            "# Sandbox Local (REPO_ROOT)\n\nArquivos descartáveis do ambiente Sandbox.\n",
            encoding="utf-8",
        )

    uploads_dir = Path(settings.STORAGE_LOCAL_DIR or "/app/.sandbox/uploads")
    uploads_dir.mkdir(parents=True, exist_ok=True)
    print(f"[OK] Seed idempotente do Sandbox concluído (REPO_ROOT={repo_root}).")


def main() -> int:
    try:
        asyncio.run(seed_sandbox())
    except Exception as exc:
        print(f"[ERRO] {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
