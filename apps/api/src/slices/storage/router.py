import json
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.errors import ForbiddenException
from src.slices.audit.service import log_audit_event
from src.slices.auth.dependencies import get_current_user, get_optional_current_user
from src.slices.auth.models import User
from src.slices.storage.models import StoredFile
from src.slices.storage.schemas import (
    AvatarUploadResponse,
    StoredFileListResponse,
    StoredFileResponse,
    StoredFileUpdateRequest,
)
from src.slices.storage.service import (
    build_download_url,
    build_thumbnail_url,
    count_workspace_files,
    delete_workspace_file,
    get_stored_file,
    list_workspace_files,
    read_bytes,
    replace_workspace_file_content,
    update_workspace_file_metadata,
    upload_user_avatar,
    upload_workspace_file,
)
from src.slices.webhooks.service import trigger_webhook_event
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(tags=["Armazenamento & Storage de Arquivos"])


def map_file_to_response(f: StoredFile) -> StoredFileResponse:
    """Converte a entidade StoredFile para o schema público incluindo download_url e thumbnail_url."""
    return StoredFileResponse(
        id=f.id,
        workspace_id=f.workspace_id,
        uploaded_by_user_id=f.uploaded_by_user_id,
        filename=f.filename,
        content_type=f.content_type,
        file_size_bytes=f.file_size_bytes,
        storage_backend=f.storage_backend,
        is_public=f.is_public,
        entity_type=f.entity_type,
        entity_id=f.entity_id,
        category=f.category,
        description=f.description,
        tags=f.tags if isinstance(f.tags, list) else [],
        metadata_json=f.metadata_json if isinstance(f.metadata_json, dict) else {},
        checksum_sha256=f.checksum_sha256,
        width=f.width,
        height=f.height,
        download_url=build_download_url(f.id, f.checksum_sha256),
        thumbnail_url=build_thumbnail_url(f),
        created_at=f.created_at,
        updated_at=f.updated_at,
    )


def _parse_tags_form(raw_tags: str | None) -> list[str]:
    if not raw_tags:
        return []
    raw = raw_tags.strip()
    if not raw:
        return []
    if raw.startswith("["):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(t).strip() for t in parsed if str(t).strip()]
        except Exception:
            pass
    return [t.strip() for t in raw.split(",") if t.strip()]


def _parse_metadata_form(raw_meta: str | None) -> dict[str, Any]:
    if not raw_meta:
        return {}
    try:
        parsed = json.loads(raw_meta)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


async def _authorize_file_read(
    session: AsyncSession,
    file: StoredFile,
    current_user: User | None,
) -> None:
    """Valida se o usuário atual possui permissão de leitura para arquivos privados."""
    if file.is_public:
        return
    if not current_user:
        raise ForbiddenException(message="Acesso restrito a membros autorizados.")
    if file.workspace_id:
        membership_stmt = select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == file.workspace_id,
            WorkspaceMember.user_id == current_user.id,
        )
        res = await session.execute(membership_stmt)
        if not res.scalar_one_or_none():
            raise ForbiddenException(message="Você não possui autorização para baixar este arquivo.")
    elif file.uploaded_by_user_id != current_user.id:
        raise ForbiddenException(message="Você não possui autorização para baixar este arquivo pessoal.")


@router.post(
    "/workspaces/{workspace_id}/storage/upload",
    response_model=StoredFileResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Fazer upload de arquivo ou mídia no workspace",
    description=(
        "Armazena um anexo, imagem ou documento associado ao workspace e opcionalmente vinculado "
        "a qualquer módulo (`entity_type` + `entity_id`). Para imagens, gera miniatura WebP e extrai dimensões."
    ),
)
async def upload_file(
    workspace_id: uuid.UUID,
    file: UploadFile = File(...),
    is_public: bool = Form(default=False),
    entity_type: str | None = Form(default=None),
    entity_id: str | None = Form(default=None),
    category: str | None = Form(default=None),
    description: str | None = Form(default=None),
    tags: str | None = Form(default=None),
    metadata_json: str | None = Form(default=None),
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
    request: Request = None,
) -> StoredFileResponse:
    _ = membership
    content = await file.read()
    stored_file = await upload_workspace_file(
        session=session,
        workspace_id=workspace_id,
        user_id=current_user.id,
        filename=file.filename or "arquivo_anexo",
        content_type=file.content_type or "application/octet-stream",
        data=content,
        is_public=is_public,
        entity_type=entity_type,
        entity_id=entity_id,
        category=category,
        description=description,
        tags=_parse_tags_form(tags),
        metadata_json=_parse_metadata_form(metadata_json),
    )

    await log_audit_event(
        action="file.uploaded",
        resource_type="stored_file",
        resource_id=str(stored_file.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )

    await trigger_webhook_event(
        session=session,
        workspace_id=workspace_id,
        event_type="file.uploaded",
        payload={
            "file_id": str(stored_file.id),
            "filename": stored_file.filename,
            "file_size_bytes": stored_file.file_size_bytes,
            "content_type": stored_file.content_type,
            "entity_type": stored_file.entity_type,
            "entity_id": stored_file.entity_id,
            "category": stored_file.category,
            "uploaded_by": str(current_user.id),
        },
    )

    return map_file_to_response(stored_file)


@router.get(
    "/workspaces/{workspace_id}/storage/files",
    response_model=StoredFileListResponse,
    summary="Listar e filtrar arquivos do workspace",
    description=(
        "Retorna o catálogo de arquivos anexados ao workspace com suporte a filtros por módulo "
        "(`entity_type`, `entity_id`), `category`, `media_group` (`image`, `document`, `audio`, `video`) e `search`."
    ),
)
async def list_files(
    workspace_id: uuid.UUID,
    entity_type: str | None = Query(default=None, description="Filtrar por módulo ou tipo de entidade"),
    entity_id: str | None = Query(default=None, description="Filtrar pelo ID da entidade vinculada"),
    category: str | None = Query(default=None, description="Filtrar por categoria funcional"),
    media_group: str | None = Query(default=None, description="Filtrar por grupo de mídia (image, document, audio, video)"),
    search: str | None = Query(default=None, description="Busca textual em nome, descrição ou categoria"),
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
) -> StoredFileListResponse:
    _ = membership
    files = await list_workspace_files(
        session=session,
        workspace_id=workspace_id,
        entity_type=entity_type,
        entity_id=entity_id,
        category=category,
        media_group=media_group,
        search=search,
    )
    total, total_bytes = await count_workspace_files(
        session=session,
        workspace_id=workspace_id,
        entity_type=entity_type,
        entity_id=entity_id,
        category=category,
        media_group=media_group,
        search=search,
    )
    return StoredFileListResponse(
        items=[map_file_to_response(f) for f in files],
        total=total,
        total_bytes=total_bytes,
    )


@router.patch(
    "/workspaces/{workspace_id}/storage/files/{file_id}",
    response_model=StoredFileResponse,
    summary="Atualizar metadados e classificação do arquivo",
    description="Atualiza nome, visibilidade (`is_public`), vínculo (`entity_type`, `entity_id`), categoria, descrição e tags.",
)
async def update_file(
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    req: StoredFileUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
    request: Request = None,
) -> StoredFileResponse:
    _ = membership
    updated = await update_workspace_file_metadata(session, workspace_id, file_id, req)

    await log_audit_event(
        action="file.updated",
        resource_type="stored_file",
        resource_id=str(updated.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return map_file_to_response(updated)


@router.put(
    "/workspaces/{workspace_id}/storage/files/{file_id}/content",
    response_model=StoredFileResponse,
    summary="Substituir conteúdo de arquivo ou imagem (Crop / Rotação)",
    description=(
        "Substitui de forma atômica os bytes de um arquivo existente (ex: após recorte/crop ou rotação de imagem), "
        "recalculando SHA-256, dimensões e miniatura WebP com cache-busting."
    ),
)
async def replace_file_content(
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    file: UploadFile = File(...),
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
    request: Request = None,
) -> StoredFileResponse:
    _ = membership
    content = await file.read()
    updated = await replace_workspace_file_content(
        session=session,
        workspace_id=workspace_id,
        file_id=file_id,
        data=content,
        content_type=file.content_type,
        filename=file.filename,
    )

    await log_audit_event(
        action="file.content_replaced",
        resource_type="stored_file",
        resource_id=str(updated.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )

    await trigger_webhook_event(
        session=session,
        workspace_id=workspace_id,
        event_type="file.updated",
        payload={
            "file_id": str(updated.id),
            "filename": updated.filename,
            "file_size_bytes": updated.file_size_bytes,
            "checksum_sha256": updated.checksum_sha256,
            "width": updated.width,
            "height": updated.height,
            "updated_by": str(current_user.id),
        },
    )

    return map_file_to_response(updated)


@router.delete(
    "/workspaces/{workspace_id}/storage/files/{file_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir arquivo do workspace",
    description="Exclui o arquivo do disco/storage e apaga o registro do banco de dados. Requer permissão de Membro.",
)
async def delete_file(
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
    request: Request = None,
) -> None:
    _ = membership
    file = await delete_workspace_file(session, workspace_id, file_id)

    await log_audit_event(
        action="file.deleted",
        resource_type="stored_file",
        resource_id=str(file.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )

    await trigger_webhook_event(
        session=session,
        workspace_id=workspace_id,
        event_type="file.deleted",
        payload={
            "file_id": str(file.id),
            "filename": file.filename,
            "deleted_by": str(current_user.id),
        },
    )


@router.get(
    "/storage/files/{file_id}/download",
    summary="Baixar ou visualizar arquivo",
    description="Faz streaming do arquivo solicitado. Arquivos públicos (como avatares) não exigem autenticação.",
)
async def download_file(
    file_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_optional_current_user)] = None,
) -> Response:
    file = await get_stored_file(session, file_id)
    await _authorize_file_read(session, file, current_user)

    data = read_bytes(file.storage_path)
    return Response(
        content=data,
        media_type=file.content_type,
        headers={"Content-Disposition": f'inline; filename="{file.filename}"'},
    )


@router.get(
    "/storage/files/{file_id}/thumbnail",
    summary="Visualizar miniatura WebP de imagem",
    description="Retorna a miniatura WebP gerada para uma imagem (ou fallback para a imagem original).",
)
async def download_thumbnail(
    file_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_optional_current_user)] = None,
) -> Response:
    file = await get_stored_file(session, file_id)
    await _authorize_file_read(session, file, current_user)

    target_path = file.thumbnail_path or file.storage_path
    media_type = "image/webp" if file.thumbnail_path else file.content_type
    try:
        data = read_bytes(target_path)
    except Exception:
        data = read_bytes(file.storage_path)
        media_type = file.content_type

    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'inline; filename="thumb_{file.filename}"'},
    )


@router.post(
    "/users/me/avatar",
    response_model=AvatarUploadResponse,
    summary="Atualizar avatar do usuário",
    description="Faz upload de uma imagem de perfil, persiste como arquivo público e atualiza o campo avatar_url do usuário.",
)
async def upload_avatar(
    file: UploadFile = File(...),
    current_user: Annotated[User, Depends(get_current_user)] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
    request: Request = None,
) -> AvatarUploadResponse:
    content = await file.read()
    stored_file, avatar_url = await upload_user_avatar(
        session=session,
        user=current_user,
        filename=file.filename or "avatar.png",
        content_type=file.content_type or "image/png",
        data=content,
    )

    await log_audit_event(
        action="user.avatar_updated",
        resource_type="user",
        resource_id=str(current_user.id),
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )

    return AvatarUploadResponse(avatar_url=avatar_url, file_id=stored_file.id)
