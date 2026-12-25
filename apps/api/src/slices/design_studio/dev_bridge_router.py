"""Rotas exclusivas de desenvolvimento do Modo Design na Tela (`/api/v1/design-mode/*`)."""

from __future__ import annotations

import asyncio
import json
import os
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.database import get_db
from src.core.errors import ForbiddenException
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.design_studio.schemas import (
    DesignApplyResponse,
    DesignBatchRequest,
    DesignCodemodSwapRequest,
    DesignCodemodSwapResponse,
    DesignComponentSourceResponse,
    DesignComponentSourceUpdateRequest,
    DesignComponentSourceUpdateResponse,
    DesignMaterializeBlueprintRequest,
    DesignMaterializeBlueprintResponse,
    DesignPreviewResponse,
    DesignRegistryPresetRequest,
    DesignRegistryPresetResponse,
    DesignRevertResponse,
    DesignStatusResponse,
)
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

dev_bridge_router = APIRouter(prefix="/design-mode", tags=["Design Mode (Dev)"])

DEFAULT_BRIDGE_SOCKET = "/run/sf-design-bridge/design.sock"


def _ensure_dev_environment() -> None:
    """Bloqueia integralmente qualquer rota do Modo Design em ambiente de produção."""
    if settings.is_production:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")


async def _require_design_mode_admin(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    _ensure_dev_environment()
    if current_user.is_superuser:
        return current_user

    stmt = (
        select(WorkspaceMember.id)
        .where(
            WorkspaceMember.user_id == current_user.id,
            WorkspaceMember.role.in_((WorkspaceRole.OWNER, WorkspaceRole.ADMIN)),
        )
        .limit(1)
    )
    res = await session.execute(stmt)
    if res.scalar_one_or_none() is None:
        raise ForbiddenException(
            message="Modo Design disponível apenas para administradores do ambiente dev."
        )
    return current_user


def _design_bridge_settings() -> tuple[str, str]:
    sock_path = os.environ.get("SOFTFORGE_DESIGN_BRIDGE_SOCKET", DEFAULT_BRIDGE_SOCKET).strip()
    token = (
        os.environ.get("SOFTFORGE_DESIGN_BRIDGE_TOKEN", "").strip()
        or os.environ.get("SOFTFORGE_PTY_BRIDGE_TOKEN", "").strip()
    )
    return sock_path or DEFAULT_BRIDGE_SOCKET, token


async def call_design_bridge(payload: dict[str, Any], timeout: float = 15.0) -> dict[str, Any]:
    """Envia comando NDJSON autenticado para `sf-design-bridge.py` via Unix Domain Socket."""
    sock_path, token = _design_bridge_settings()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Token da ponte de design não configurado no ambiente dev.",
        )

    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_unix_connection(sock_path, limit=8 * 1024 * 1024),
            timeout=min(timeout, 5.0),
        )
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Ponte sf-design-bridge indisponível em '{sock_path}': {exc}",
        ) from exc

    try:
        req = dict(payload)
        req["auth"] = token
        writer.write((json.dumps(req, ensure_ascii=False) + "\n").encode("utf-8"))
        await writer.drain()
        raw_line = await asyncio.wait_for(reader.readline(), timeout=timeout)
        if not raw_line:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Ponte sf-design-bridge encerrou conexão sem resposta.",
            )
        parsed = json.loads(raw_line.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Resposta inválida recebida da ponte sf-design-bridge.",
            )
        return parsed
    except TimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Tempo limite excedido aguardando resposta da ponte sf-design-bridge.",
        ) from exc
    finally:
        writer.close()


@dev_bridge_router.get("/status", response_model=DesignStatusResponse)
async def get_design_mode_status(
    _admin: Annotated[User, Depends(_require_design_mode_admin)],
) -> DesignStatusResponse:
    try:
        res = await call_design_bridge({"action": "status"}, timeout=8.0)
    except HTTPException as exc:
        return DesignStatusResponse(
            enabled=True,
            bridge_online=False,
            can_revert=False,
            error=str(exc.detail),
        )
    if not res.get("ok"):
        return DesignStatusResponse(
            enabled=True,
            bridge_online=False,
            can_revert=False,
            error=str(res.get("error") or "Ponte retornou erro"),
        )
    return DesignStatusResponse(
        enabled=True,
        bridge_online=True,
        head_sha=res.get("head_sha"),
        head_subject=res.get("head_subject"),
        can_revert=bool(res.get("can_revert")),
    )


@dev_bridge_router.post("/preview-diff", response_model=DesignPreviewResponse)
async def preview_design_mode_diff(
    body: DesignBatchRequest,
    _admin: Annotated[User, Depends(_require_design_mode_admin)],
) -> DesignPreviewResponse:
    res = await call_design_bridge(
        {
            "action": "preview_diff",
            "mutations": [m.model_dump() for m in body.mutations],
        },
        timeout=25.0,
    )
    if not res.get("ok"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(res.get("error") or "Falha ao gerar diff AST."),
        )
    return DesignPreviewResponse(
        ok=True,
        diff=str(res.get("diff") or ""),
        touched_files=list(res.get("touched_files") or []),
        applied_count=int(res.get("applied_count") or len(body.mutations)),
    )


@dev_bridge_router.post("/apply-batch", response_model=DesignApplyResponse)
async def apply_design_mode_batch(
    body: DesignBatchRequest,
    _admin: Annotated[User, Depends(_require_design_mode_admin)],
) -> DesignApplyResponse:
    res = await call_design_bridge(
        {
            "action": "apply_batch",
            "mutations": [m.model_dump() for m in body.mutations],
            "summary": body.summary,
        },
        timeout=300.0,
    )
    if not res.get("ok"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(res.get("error") or "Falha ao aplicar lote AST no dev."),
        )
    return DesignApplyResponse(
        ok=True,
        commit_sha=res.get("commit_sha"),
        commit_subject=res.get("commit_subject"),
        touched_files=list(res.get("touched_files") or []),
        diff=str(res.get("diff") or ""),
        pushed=bool(res.get("pushed")),
        push_warning=str(res.get("push_warning") or ""),
        can_revert=bool(res.get("can_revert", True)),
    )


@dev_bridge_router.post("/revert-last", response_model=DesignRevertResponse)
async def revert_last_design_batch(
    _admin: Annotated[User, Depends(_require_design_mode_admin)],
) -> DesignRevertResponse:
    res = await call_design_bridge({"action": "revert_last"}, timeout=300.0)
    if not res.get("ok"):
        err = str(res.get("error") or "Falha ao reverter último lote.")
        code = (
            status.HTTP_409_CONFLICT
            if "não é um lote ui(design)" in err
            else status.HTTP_422_UNPROCESSABLE_ENTITY
        )
        raise HTTPException(status_code=code, detail=err)
    return DesignRevertResponse(
        ok=True,
        reverted_sha=res.get("reverted_sha"),
        commit_sha=res.get("commit_sha"),
        commit_subject=res.get("commit_subject"),
        pushed=bool(res.get("pushed")),
        can_revert=bool(res.get("can_revert")),
    )


@dev_bridge_router.get("/xray")
async def get_design_xray_report(
    _admin: Annotated[User, Depends(_require_design_mode_admin)],
) -> dict[str, Any]:
    res = await call_design_bridge({"action": "xray_scan"}, timeout=65.0)
    if not res.get("ok"):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(res.get("error") or "Falha ao executar Raio-X AST."),
        )
    return res


@dev_bridge_router.post("/codemod-swap", response_model=DesignCodemodSwapResponse)
async def run_design_codemod_swap(
    body: DesignCodemodSwapRequest,
    _admin: Annotated[User, Depends(_require_design_mode_admin)],
) -> DesignCodemodSwapResponse:
    res = await call_design_bridge(
        {
            "action": "codemod_swap",
            "items": [item.model_dump() for item in body.items],
            "dry_run": body.dry_run,
            "summary": body.summary,
        },
        timeout=90.0,
    )
    if not res.get("ok"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(res.get("error") or "Falha ao executar codemod AST."),
        )
    return DesignCodemodSwapResponse(
        ok=True,
        dry_run=bool(res.get("dry_run", body.dry_run)),
        diff=str(res.get("diff") or ""),
        touched_files=list(res.get("touched_files") or []),
        swapped_count=int(res.get("swapped_count") or len(body.items)),
        commit_sha=res.get("commit_sha"),
        commit_subject=res.get("commit_subject"),
        can_revert=bool(res.get("can_revert", not body.dry_run)),
    )


@dev_bridge_router.post("/registry-preset", response_model=DesignRegistryPresetResponse)
async def save_design_registry_preset(
    body: DesignRegistryPresetRequest,
    _admin: Annotated[User, Depends(_require_design_mode_admin)],
) -> DesignRegistryPresetResponse:
    res = await call_design_bridge(
        {
            "action": "save_registry_preset",
            **body.model_dump(),
        },
        timeout=45.0,
    )
    if not res.get("ok"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(res.get("error") or "Falha ao salvar preset no registry."),
        )
    return DesignRegistryPresetResponse(
        ok=True,
        kind=str(res.get("kind") or body.kind),
        slug=str(res.get("slug") or ""),
        commit_sha=res.get("commit_sha"),
        commit_subject=res.get("commit_subject"),
    )


@dev_bridge_router.get("/component-source", response_model=DesignComponentSourceResponse)
async def read_design_component_source(
    file: str,
    _admin: Annotated[User, Depends(_require_design_mode_admin)],
) -> DesignComponentSourceResponse:
    res = await call_design_bridge(
        {"action": "read_component_source", "file": file},
        timeout=15.0,
    )
    if not res.get("ok"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(res.get("error") or "Componente não encontrado."),
        )
    return DesignComponentSourceResponse(
        ok=True,
        file=str(res.get("file") or file),
        content=str(res.get("content") or ""),
        sha256=str(res.get("sha256") or ""),
    )


@dev_bridge_router.post("/component-source", response_model=DesignComponentSourceUpdateResponse)
async def update_design_component_source(
    body: DesignComponentSourceUpdateRequest,
    _admin: Annotated[User, Depends(_require_design_mode_admin)],
) -> DesignComponentSourceUpdateResponse:
    res = await call_design_bridge(
        {
            "action": "write_component_source",
            "file": body.file,
            "content": body.content,
            "summary": body.summary,
        },
        timeout=45.0,
    )
    if not res.get("ok"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(res.get("error") or "Falha ao atualizar código do componente."),
        )
    return DesignComponentSourceUpdateResponse(
        ok=True,
        file=str(res.get("file") or body.file),
        sha256=str(res.get("sha256") or ""),
        version=res.get("version"),
        commit_sha=res.get("commit_sha"),
        commit_subject=res.get("commit_subject"),
    )


@dev_bridge_router.post("/materialize-blueprint", response_model=DesignMaterializeBlueprintResponse)
async def materialize_design_blueprint(
    body: DesignMaterializeBlueprintRequest,
    _admin: Annotated[User, Depends(_require_design_mode_admin)],
) -> DesignMaterializeBlueprintResponse:
    res = await call_design_bridge(
        {
            "action": "materialize_blueprint",
            "blueprint_code": body.blueprint_code,
            "feature_slug": body.feature_slug,
            "component_name": body.component_name,
            "tsx_content": body.tsx_content,
        },
        timeout=45.0,
    )
    if not res.get("ok"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(res.get("error") or "Falha ao materializar tela esqueleto em dev."),
        )
    return DesignMaterializeBlueprintResponse(
        ok=True,
        file=str(res.get("file") or ""),
        commit_sha=res.get("commit_sha"),
        commit_subject=res.get("commit_subject"),
    )
