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
    StorageBatchActionRequest,
    StorageBatchActionResponse,
    StorageExplorerResponse,
    StorageFilePersonLinkInput,
    StorageFilePersonsReplaceRequest,
    StorageFolderCreateRequest,
    StorageFolderResponse,
    StorageFolderUpdateRequest,
    StoragePublicShareInfoResponse,
    StorageShareAccessRequest,
    StorageShareLinkCreateRequest,
    StorageShareLinkResponse,
    StorageSpreadsheetPreviewResponse,
    StorageTextFileContentResponse,
    StorageTextFileCreateRequest,
    StorageTextFileUpdateRequest,
    StorageZipDownloadRequest,
    StoredFileListResponse,
    StoredFileResponse,
    StoredFileUpdateRequest,
)
from src.slices.storage.service import (
    build_zip_archive_bytes,
    copy_workspace_file,
    count_workspace_files,
    create_share_link,
    create_storage_folder,
    create_text_file,
    delete_workspace_file,
    empty_storage_trash,
    execute_storage_batch_action,
    get_public_share_info,
    get_storage_explorer,
    get_stored_file,
    get_workspace_file_by_code,
    list_person_linked_files,
    list_share_links,
    list_workspace_files,
    map_file_to_response,
    parse_spreadsheet_bytes,
    read_bytes,
    read_spreadsheet_preview,
    read_text_file_content,
    remove_workspace_file_person_link,
    replace_workspace_file_content,
    resolve_public_share_download,
    revoke_share_link,
    set_workspace_file_persons,
    update_storage_folder,
    update_text_file_content,
    update_workspace_file_metadata,
    upload_user_avatar,
    upload_workspace_file,
    upsert_workspace_file_person_link,
)
from src.slices.webhooks.service import trigger_webhook_event
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(tags=["Armazenamento & Storage de Arquivos"])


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


def _parse_person_links_form(raw_links: str | None) -> list[StorageFilePersonLinkInput] | None:
    if not raw_links or not raw_links.strip():
        return None
    try:
        parsed = json.loads(raw_links)
        if not isinstance(parsed, list):
            return None
        out: list[StorageFilePersonLinkInput] = []
        for item in parsed:
            if isinstance(item, dict) and item.get("person_id"):
                out.append(StorageFilePersonLinkInput(**item))
            elif isinstance(item, str):
                out.append(StorageFilePersonLinkInput(person_id=uuid.UUID(item)))
        return out
    except Exception:
        return None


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
        member = res.scalar_one_or_none()
        if not member and not current_user.is_superuser:
            raise ForbiddenException(message="Você não possui autorização para baixar este arquivo.")
        if (
            file.scope == "personal"
            and file.uploaded_by_user_id != current_user.id
            and not current_user.is_superuser
            and (not member or member.role not in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN))
        ):
            raise ForbiddenException(message="Este arquivo pertence a uma pasta pessoal privada.")
    elif file.uploaded_by_user_id != current_user.id and not current_user.is_superuser:
        raise ForbiddenException(message="Você não possui autorização para baixar este arquivo pessoal.")


@router.post(
    "/workspaces/{workspace_id}/storage/upload",
    response_model=StoredFileResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Fazer upload de arquivo ou mídia no workspace",
    description=(
        "Armazena um anexo, imagem ou documento associado ao workspace, pasta opcional (`folder_id`), "
        "escopo (`personal`, `shared`, `module`) e opcionalmente vinculado a qualquer módulo (`entity_type` + `entity_id`)."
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
    folder_id: uuid.UUID | None = Form(default=None),
    scope: str | None = Form(default=None),
    person_links_json: str | None = Form(default=None),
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
        folder_id=folder_id,
        scope=scope,
        person_links=_parse_person_links_form(person_links_json),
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
            "folder_id": str(stored_file.folder_id) if stored_file.folder_id else None,
            "scope": stored_file.scope,
            "uploaded_by": str(current_user.id),
        },
    )

    return map_file_to_response(stored_file)


@router.get(
    "/workspaces/{workspace_id}/storage/explorer",
    response_model=StorageExplorerResponse,
    summary="Navegador Hierárquico do Gerenciador de Arquivos (FileBrowser Quantum)",
    description=(
        "Retorna a árvore de diretórios visíveis ao usuário, breadcrumbs, subpastas, arquivos da pasta atual, "
        "permissões efetivas de ACL (`can_view`, `can_upload`, `can_edit`, `can_delete`, `can_share`, `can_manage_acl`), "
        "buckets de módulos e estatísticas de uso por escopo."
    ),
)
async def get_explorer_view(
    workspace_id: uuid.UUID,
    scope: str = Query(default="shared", description="Escopo: shared, personal, module, trash, all"),
    folder_id: uuid.UUID | None = Query(default=None, description="ID da pasta atual"),
    module_key: str | None = Query(default=None, description="Chave do módulo quando scope=module"),
    search: str | None = Query(default=None, description="Busca textual em arquivos e pastas"),
    media_group: str | None = Query(default=None, description="Filtro de mídia (image, document, audio, video)"),
    person_id: uuid.UUID | None = Query(default=None, description="Filtrar arquivos vinculados a uma Pessoa específica"),
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
) -> StorageExplorerResponse:
    return await get_storage_explorer(
        session=session,
        workspace_id=workspace_id,
        user=current_user,
        membership=membership,
        scope=scope,
        folder_id=folder_id,
        module_key=module_key,
        search=search,
        media_group=media_group,
        person_id=person_id,
    )


@router.get(
    "/workspaces/{workspace_id}/storage/by-code/{code}",
    response_model=StoredFileResponse,
    summary="Resolver arquivo pelo Código Curto (ARQ-XXXX) ou UUID",
    description=(
        "Localiza um arquivo do workspace diretamente pelo seu código curto alfanumérico (`ARQ-XXXX` ou `XXXX`), "
        "retornando seus metadados completos, URL de download e o caminho físico absoluto no servidor (`host_file_path`)."
    ),
)
async def get_file_by_code_endpoint(
    workspace_id: uuid.UUID,
    code: str,
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
) -> StoredFileResponse:
    _ = membership
    stored = await get_workspace_file_by_code(
        session=session,
        workspace_id=workspace_id,
        code_or_id=code,
    )
    await _authorize_file_read(session=session, file=stored, current_user=current_user)
    return map_file_to_response(stored)


@router.post(
    "/workspaces/{workspace_id}/storage/folders",
    response_model=StorageFolderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar pasta ou subpasta no Gerenciador de Arquivos",
    description="Cria uma pasta no escopo `shared` (Compartilhados) ou `personal` (Meus Arquivos) com regras opcionais de ACL.",
)
async def create_folder_endpoint(
    workspace_id: uuid.UUID,
    req: StorageFolderCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
    request: Request = None,
) -> StorageFolderResponse:
    folder = await create_storage_folder(
        session=session,
        workspace_id=workspace_id,
        user=current_user,
        membership=membership,
        req=req,
    )
    await log_audit_event(
        action="storage.folder_created",
        resource_type="storage_folder",
        resource_id=str(folder.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return folder


@router.patch(
    "/workspaces/{workspace_id}/storage/folders/{folder_id}",
    response_model=StorageFolderResponse,
    summary="Renomear, mover, configurar ACL ou enviar pasta para lixeira",
    description="Atualiza nome, cor, descrição, pasta pai (`parent_id`), regras de ACL (`acl_rules`) ou status na lixeira (`is_trashed`).",
)
async def update_folder_endpoint(
    workspace_id: uuid.UUID,
    folder_id: uuid.UUID,
    req: StorageFolderUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
    request: Request = None,
) -> StorageFolderResponse:
    updated = await update_storage_folder(
        session=session,
        workspace_id=workspace_id,
        folder_id=folder_id,
        user=current_user,
        membership=membership,
        req=req,
    )
    await log_audit_event(
        action="storage.folder_updated",
        resource_type="storage_folder",
        resource_id=str(updated.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return updated


@router.post(
    "/workspaces/{workspace_id}/storage/files/text",
    response_model=StoredFileResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar novo arquivo de texto, Markdown, JSON ou código pelo navegador",
    description="Cria um arquivo editável diretamente na pasta/escopo selecionados sem necessidade de upload prévio.",
)
async def create_text_file_endpoint(
    workspace_id: uuid.UUID,
    req: StorageTextFileCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
    request: Request = None,
) -> StoredFileResponse:
    created = await create_text_file(
        session=session,
        workspace_id=workspace_id,
        user=current_user,
        membership=membership,
        req=req,
    )
    await log_audit_event(
        action="file.text_created",
        resource_type="stored_file",
        resource_id=str(created.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return created


@router.get(
    "/workspaces/{workspace_id}/storage/files/{file_id}/text",
    response_model=StorageTextFileContentResponse,
    summary="Ler conteúdo textual de um arquivo para o Editor Integrado",
    description="Retorna o texto UTF-8 de arquivos `.md`, `.txt`, `.json`, `.yaml`, `.csv`, `.py`, `.ts`, `.sql`, etc.",
)
async def read_text_file_endpoint(
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
) -> StorageTextFileContentResponse:
    return await read_text_file_content(
        session=session,
        workspace_id=workspace_id,
        file_id=file_id,
        user=current_user,
        membership=membership,
    )


@router.get(
    "/workspaces/{workspace_id}/storage/files/{file_id}/spreadsheet",
    response_model=StorageSpreadsheetPreviewResponse,
    summary="Ler abas e grade tabular de uma planilha (.xlsx, .xlsm, .ods, .xls) para Preview",
    description=(
        "Extrai todas as abas (Sheets) e até `max_rows` linhas por aba (padrão 500) de uma planilha armazenada "
        "no workspace, respeitando permissões de ACL e privacidade de escopo (`personal` vs `shared`)."
    ),
)
async def read_spreadsheet_preview_endpoint(
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    max_rows: int = Query(default=500, ge=1, le=2000, description="Limite máximo de linhas retornadas por aba"),
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
) -> StorageSpreadsheetPreviewResponse:
    return await read_spreadsheet_preview(
        session=session,
        workspace_id=workspace_id,
        file_id=file_id,
        user=current_user,
        membership=membership,
        max_rows=max_rows,
    )


@router.post(
    "/workspaces/{workspace_id}/storage/spreadsheet/preview-upload",
    response_model=StorageSpreadsheetPreviewResponse,
    summary="Gerar preview tabular em memória de um arquivo de planilha antes de salvar",
    description=(
        "Recebe um arquivo `.xlsx`, `.xlsm`, `.ods` ou `.xls` selecionado no palco do AttachmentModal e retorna "
        "suas abas e células para pré-visualização imediata sem exigir persistência prévia."
    ),
)
async def preview_uploaded_spreadsheet_endpoint(
    workspace_id: uuid.UUID,
    file: UploadFile = File(...),
    max_rows: int = Query(default=500, ge=1, le=2000),
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))] = None,
) -> StorageSpreadsheetPreviewResponse:
    _ = workspace_id, membership
    raw = await file.read()
    fname = file.filename or "planilha.xlsx"
    sheets = parse_spreadsheet_bytes(raw, filename=fname, max_rows=max_rows)
    return StorageSpreadsheetPreviewResponse(
        file_id=uuid.UUID(int=0),
        code="PREVIEW",
        filename=fname,
        content_type=file.content_type or "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        file_size_bytes=len(raw),
        max_rows_per_sheet=max_rows,
        sheets=sheets,
    )


@router.put(
    "/workspaces/{workspace_id}/storage/files/{file_id}/text",
    response_model=StoredFileResponse,
    summary="Salvar alterações de arquivo no Editor de Texto/Código Integrado",
    description="Sobrescreve de forma atômica o conteúdo textual do arquivo e recalcula tamanho e SHA-256.",
)
async def update_text_file_endpoint(
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    req: StorageTextFileUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
    request: Request = None,
) -> StoredFileResponse:
    updated = await update_text_file_content(
        session=session,
        workspace_id=workspace_id,
        file_id=file_id,
        user=current_user,
        membership=membership,
        req=req,
    )
    await log_audit_event(
        action="file.text_updated",
        resource_type="stored_file",
        resource_id=str(updated.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return updated


@router.post(
    "/workspaces/{workspace_id}/storage/files/{file_id}/copy",
    response_model=StoredFileResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Duplicar/copiar arquivo no workspace",
    description="Cria uma cópia física e lógica de um arquivo na mesma pasta ou em uma pasta de destino.",
)
async def copy_file_endpoint(
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    target_folder_id: uuid.UUID | None = Query(default=None),
    target_scope: str | None = Query(default=None),
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
) -> StoredFileResponse:
    _ = membership
    return await copy_workspace_file(
        session=session,
        workspace_id=workspace_id,
        file_id=file_id,
        user=current_user,
        target_folder_id=target_folder_id,
        target_scope=target_scope,
    )


@router.post(
    "/workspaces/{workspace_id}/storage/batch",
    response_model=StorageBatchActionResponse,
    summary="Executar ação em lote sobre múltiplos arquivos e pastas",
    description="Suporta `trash` (mover para lixeira), `restore` (restaurar da lixeira), `delete_permanent` e `move`.",
)
async def batch_storage_action_endpoint(
    workspace_id: uuid.UUID,
    req: StorageBatchActionRequest,
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
    request: Request = None,
) -> StorageBatchActionResponse:
    res = await execute_storage_batch_action(
        session=session,
        workspace_id=workspace_id,
        user=current_user,
        membership=membership,
        req=req,
    )
    await log_audit_event(
        action=f"storage.batch_{res.action}",
        resource_type="storage_batch",
        resource_id=f"files:{res.affected_files},folders:{res.affected_folders}",
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return res


@router.post(
    "/workspaces/{workspace_id}/storage/trash/empty",
    response_model=StorageBatchActionResponse,
    summary="Esvaziar lixeira do Gerenciador de Arquivos",
    description="Remove definitivamente todos os arquivos e pastas que estão na lixeira.",
)
async def empty_trash_endpoint(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
    request: Request = None,
) -> StorageBatchActionResponse:
    res = await empty_storage_trash(
        session=session,
        workspace_id=workspace_id,
        user=current_user,
        membership=membership,
    )
    await log_audit_event(
        action="storage.trash_emptied",
        resource_type="storage_trash",
        resource_id=f"files:{res.affected_files},folders:{res.affected_folders}",
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return res


@router.post(
    "/workspaces/{workspace_id}/storage/zip",
    summary="Baixar múltiplos arquivos e pastas compactados em .ZIP",
    description="Empacota recursivamente pastas e arquivos selecionados em um arquivo `.zip` gerado em streaming.",
)
async def download_zip_archive_endpoint(
    workspace_id: uuid.UUID,
    req: StorageZipDownloadRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
) -> Response:
    _ = membership
    zip_bytes = await build_zip_archive_bytes(
        session=session,
        workspace_id=workspace_id,
        file_ids=req.file_ids,
        folder_ids=req.folder_ids,
    )
    archive_name = (req.archive_name or "arquivos-softforge.zip").strip()
    if not archive_name.lower().endswith(".zip"):
        archive_name = f"{archive_name}.zip"
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{archive_name}"'},
    )


@router.get(
    "/workspaces/{workspace_id}/storage/shares",
    response_model=list[StorageShareLinkResponse],
    summary="Listar links públicos de compartilhamento do workspace",
    description="Retorna todos os links externos gerados para arquivos ou pastas do workspace.",
)
async def list_shares_endpoint(
    workspace_id: uuid.UUID,
    request: Request,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
) -> list[StorageShareLinkResponse]:
    _ = membership
    base_url = str(request.base_url).rstrip("/")
    return await list_share_links(session=session, workspace_id=workspace_id, base_url=base_url)


@router.post(
    "/workspaces/{workspace_id}/storage/shares",
    response_model=StorageShareLinkResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar link público de compartilhamento para arquivo ou pasta",
    description="Gera um link externo temporário com suporte a senha opcional, validade em horas e limite de downloads.",
)
async def create_share_endpoint(
    workspace_id: uuid.UUID,
    req: StorageShareLinkCreateRequest,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
) -> StorageShareLinkResponse:
    _ = membership
    base_url = str(request.base_url).rstrip("/")
    share = await create_share_link(
        session=session,
        workspace_id=workspace_id,
        user=current_user,
        req=req,
        base_url=base_url,
    )
    await log_audit_event(
        action="storage.share_created",
        resource_type="storage_share_link",
        resource_id=str(share.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return share


@router.delete(
    "/workspaces/{workspace_id}/storage/shares/{share_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revogar e excluir link de compartilhamento",
    description="Invalida imediatamente o link público de compartilhamento.",
)
async def revoke_share_endpoint(
    workspace_id: uuid.UUID,
    share_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
    request: Request = None,
) -> None:
    _ = membership
    await revoke_share_link(session=session, workspace_id=workspace_id, share_id=share_id)
    await log_audit_event(
        action="storage.share_revoked",
        resource_type="storage_share_link",
        resource_id=str(share_id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )


@router.get(
    "/storage/share/{token}",
    response_model=StoragePublicShareInfoResponse,
    summary="Consultar metadados públicos de um Link de Compartilhamento",
    description="Endpoint público que retorna nome do item, tamanho, validade e se exige senha antes do download.",
)
async def get_public_share_metadata_endpoint(
    token: str,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> StoragePublicShareInfoResponse:
    return await get_public_share_info(session=session, token=token)


@router.get(
    "/storage/share/{token}/download",
    summary="Baixar arquivo ou pasta (.ZIP) através de Link de Compartilhamento Público",
    description="Faz download direto do item compartilhado. Se protegido por senha, informe `?password=...`.",
)
async def download_public_share_get_endpoint(
    token: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    password: str | None = Query(default=None, description="Senha opcional do link compartilhado"),
) -> Response:
    raw, media_type, filename = await resolve_public_share_download(
        session=session, token=token, password=password
    )
    return Response(
        content=raw,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/storage/share/{token}/download",
    summary="Baixar arquivo ou pasta (.ZIP) via POST enviando senha no corpo",
    description="Permite baixar conteúdo de link protegido por senha sem expor a senha na query string.",
)
async def download_public_share_post_endpoint(
    token: str,
    req: StorageShareAccessRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    raw, media_type, filename = await resolve_public_share_download(
        session=session, token=token, password=req.password
    )
    return Response(
        content=raw,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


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
    person_id: uuid.UUID | None = Query(default=None, description="Filtrar arquivos vinculados a uma Pessoa"),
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
        person_id=person_id,
    )
    total, total_bytes = await count_workspace_files(
        session=session,
        workspace_id=workspace_id,
        entity_type=entity_type,
        entity_id=entity_id,
        category=category,
        media_group=media_group,
        search=search,
        person_id=person_id,
    )
    return StoredFileListResponse(
        items=[map_file_to_response(f) for f in files],
        total=total,
        total_bytes=total_bytes,
    )


@router.put(
    "/workspaces/{workspace_id}/storage/files/{file_id}/persons",
    response_model=StoredFileResponse,
    summary="Definir lista de Pessoas vinculadas a um Documento/Arquivo (N:N)",
    description=(
        "Substitui declarativamente a lista de Pessoas vinculadas ao arquivo (com papel no documento e "
        "data de validade opcionais), preservando o escopo (`personal` / `shared`) e a pasta do arquivo."
    ),
)
async def set_file_persons_endpoint(
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    req: StorageFilePersonsReplaceRequest,
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
    request: Request = None,
) -> StoredFileResponse:
    _ = membership
    updated = await set_workspace_file_persons(
        session=session,
        workspace_id=workspace_id,
        file_id=file_id,
        links=req.links,
        user=current_user,
    )
    await log_audit_event(
        action="file.persons_linked",
        resource_type="stored_file",
        resource_id=str(updated.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return map_file_to_response(updated)


@router.post(
    "/workspaces/{workspace_id}/storage/files/{file_id}/persons",
    response_model=StoredFileResponse,
    summary="Vincular ou atualizar uma Pessoa em um Documento/Arquivo",
    description="Adiciona ou atualiza o vínculo de uma Pessoa (`person_id`, `role_label`, `expires_at`, `notes`) em um arquivo.",
)
async def upsert_file_person_link_endpoint(
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    req: StorageFilePersonLinkInput,
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
    request: Request = None,
) -> StoredFileResponse:
    _ = membership
    updated = await upsert_workspace_file_person_link(
        session=session,
        workspace_id=workspace_id,
        file_id=file_id,
        link_in=req,
        user=current_user,
    )
    await log_audit_event(
        action="file.person_linked",
        resource_type="stored_file",
        resource_id=str(updated.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return map_file_to_response(updated)


@router.delete(
    "/workspaces/{workspace_id}/storage/files/{file_id}/persons/{person_id}",
    response_model=StoredFileResponse,
    summary="Desvincular uma Pessoa de um Documento/Arquivo",
    description="Remove o vínculo entre a Pessoa e o arquivo sem excluir o documento.",
)
async def remove_file_person_link_endpoint(
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    person_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
    request: Request = None,
) -> StoredFileResponse:
    _ = membership
    updated = await remove_workspace_file_person_link(
        session=session,
        workspace_id=workspace_id,
        file_id=file_id,
        person_id=person_id,
    )
    await log_audit_event(
        action="file.person_unlinked",
        resource_type="stored_file",
        resource_id=str(updated.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return map_file_to_response(updated)


@router.get(
    "/workspaces/{workspace_id}/storage/persons/{person_id}/files",
    response_model=list[StoredFileResponse],
    summary="Listar documentos e arquivos vinculados a uma Pessoa",
    description=(
        "Retorna todos os arquivos vinculados à Pessoa informada, respeitando estritamente a privacidade "
        "do escopo (`personal` / Meus Arquivos só são visíveis ao dono do arquivo; `shared` / Compartilhados à equipe)."
    ),
)
async def list_person_files_endpoint(
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)] = None,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))] = None,
    session: Annotated[AsyncSession, Depends(get_db)] = None,
) -> list[StoredFileResponse]:
    return await list_person_linked_files(
        session=session,
        workspace_id=workspace_id,
        person_id=person_id,
        user=current_user,
        membership=membership,
    )


@router.patch(
    "/workspaces/{workspace_id}/storage/files/{file_id}",
    response_model=StoredFileResponse,
    summary="Atualizar metadados e classificação do arquivo",
    description="Atualiza nome, pasta (`folder_id`), escopo, visibilidade (`is_public`), vínculo (`entity_type`, `entity_id`), categoria, descrição e tags.",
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
    updated = await update_workspace_file_metadata(session, workspace_id, file_id, req, user=current_user)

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
