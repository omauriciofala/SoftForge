import asyncio
import json
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db, release_db_connection
from src.core.errors import ForbiddenException, NotFoundException
from src.core.ratelimit import check_rate_limit
from src.slices.audit.service import log_audit_event
from src.slices.auth.dependencies import get_current_user, get_optional_current_user
from src.slices.auth.models import User
from src.slices.storage.models import StorageFileModuleLink, StoredFile
from src.slices.storage.schemas import (
    AvatarUploadResponse,
    StorageBatchActionRequest,
    StorageBatchActionResponse,
    StorageCloudActionSummary,
    StorageCloudPolicyResponse,
    StorageCloudPolicyUpdateRequest,
    StorageCloudStatusResponse,
    StorageExplorerResponse,
    StorageFileModuleLinkCreateRequest,
    StorageFilePersonLinkInput,
    StorageFilePersonsReplaceRequest,
    StorageFilePinRequest,
    StorageFolderCreateRequest,
    StorageFolderResponse,
    StorageFolderUpdateRequest,
    StoragePublicShareInfoResponse,
    StorageQuickShareResponse,
    StorageQuickShareTextRequest,
    StorageRepoCreateFolderRequest,
    StorageRepoExplorerResponse,
    StorageRepoFileItem,
    StorageRepoFolderItem,
    StorageRepoRenameItemRequest,
    StorageRepoTextResponse,
    StorageRepoTextSaveRequest,
    StorageRepoZipRequest,
    StorageShareAccessRequest,
    StorageShareLinkCreateRequest,
    StorageShareLinkResponse,
    StorageShareLinkUpdateRequest,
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
    build_efficient_file_response,
    build_server_repo_zip_bytes,
    build_zip_archive_bytes,
    copy_workspace_file,
    count_workspace_files,
    create_server_repo_folder,
    create_share_link,
    create_storage_folder,
    create_text_file,
    delete_server_repo_item,
    delete_workspace_file,
    empty_storage_trash,
    ensure_file_local_hydrated,
    ensure_file_module_link,
    ensure_pdf_thumbnail_on_demand,
    execute_storage_batch_action,
    get_cloud_status,
    get_public_share_info,
    get_server_repo_explorer,
    get_storage_explorer,
    get_stored_file,
    get_workspace_file_by_code,
    is_pdf_file,
    list_person_linked_files,
    list_share_links,
    list_workspace_files,
    map_file_to_response,
    migrate_workspace_files_to_canonical_layout,
    offload_inactive_workspace_files,
    parse_spreadsheet_bytes,
    quick_share_text_snippet,
    quick_share_uploaded_file,
    read_server_repo_spreadsheet,
    read_server_repo_text,
    read_spreadsheet_preview,
    read_text_file_content,
    remove_file_module_link,
    remove_workspace_file_person_link,
    rename_server_repo_item,
    render_public_short_share,
    replace_server_repo_file_content,
    replace_workspace_file_content,
    resolve_public_share_download,
    resolve_server_repo_target,
    resolve_storage_public_origin,
    revoke_share_link,
    save_server_repo_text,
    set_file_pin_local,
    set_workspace_file_persons,
    sync_pending_workspace_files,
    update_cloud_policy,
    update_share_link,
    update_storage_folder,
    update_text_file_content,
    update_workspace_file_metadata,
    upload_server_repo_file,
    upload_user_avatar,
    upload_workspace_file,
    upsert_workspace_file_person_link,
)
from src.slices.storage.vault_api import vault_router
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


def _module_token_allowed(raw_key: str | None, norm_allowed: set[str]) -> bool:
    token = str(raw_key or "").strip().lower()
    if not token:
        return False
    hyphen = token.replace("_", "-")
    if token in norm_allowed or hyphen in norm_allowed:
        return True
    prefix = hyphen.split("-", 1)[0]
    return bool(prefix and prefix in norm_allowed)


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
        if current_user.is_superuser:
            return
        membership_stmt = select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == file.workspace_id,
            WorkspaceMember.user_id == current_user.id,
        )
        res = await session.execute(membership_stmt)
        member = res.scalar_one_or_none()
        if not member:
            raise ForbiddenException(message="Você não possui autorização para baixar este arquivo.")

        if member.role != WorkspaceRole.OWNER:
            try:
                from src.slices.pessoas.models import PessoasPerson
            except ImportError:
                PessoasPerson = None  # type: ignore[assignment,misc]

            if PessoasPerson is not None:
                person_row = (
                    await session.execute(
                        select(PessoasPerson.status, PessoasPerson.is_trashed).where(
                            PessoasPerson.workspace_id == file.workspace_id,
                            PessoasPerson.user_id == current_user.id,
                        )
                    )
                ).first()
                if person_row is not None:
                    p_status, p_trashed = person_row
                    if p_trashed or p_status in ("blocked", "inactive"):
                        raise ForbiddenException(
                            message="Seu acesso a este workspace está suspenso pois o cadastro em Pessoas encontra-se inativo ou bloqueado."
                        )

            from src.slices.workspaces.dependencies import normalize_allowed_modules

            allowed_modules = normalize_allowed_modules(member.allowed_modules)
            if allowed_modules is not None:
                norm_allowed = {m.replace("_", "-") for m in allowed_modules} | set(allowed_modules)
                has_storage_access = bool({"storage", "arquivos"} & norm_allowed)
                is_uploader = file.uploaded_by_user_id == current_user.id
                if not has_storage_access and not is_uploader:
                    entity_ok = _module_token_allowed(file.entity_type, norm_allowed)
                    if not entity_ok:
                        link_keys = (
                            await session.execute(
                                select(StorageFileModuleLink.module_key).where(
                                    StorageFileModuleLink.file_id == file.id,
                                    StorageFileModuleLink.workspace_id == file.workspace_id,
                                )
                            )
                        ).scalars().all()
                        if not any(_module_token_allowed(mk, norm_allowed) for mk in link_keys):
                            raise ForbiddenException(
                                message="Acesso restrito aos módulos autorizados neste workspace."
                            )

        if (
            file.scope == "personal"
            and file.uploaded_by_user_id != current_user.id
            and member.role not in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN)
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    scope: str = Query(default="shared", description="Escopo: shared, personal, module, trash, all"),
    folder_id: str | None = Query(default=None, description="ID (UUID) ou slug da pasta atual"),
    module_key: str | None = Query(default=None, description="Chave do módulo quando scope=module"),
    context_group: str | None = Query(default=None, description="Grupo de contexto do módulo (ex: direct, groups)"),
    context_id: str | None = Query(default=None, description="ID do contato, grupo ou entidade dentro do módulo"),
    search: str | None = Query(default=None, description="Busca textual em arquivos e pastas"),
    media_group: str | None = Query(default=None, description="Filtro de mídia (image, document, audio, video)"),
    person_id: uuid.UUID | None = Query(default=None, description="Filtrar arquivos vinculados a uma Pessoa específica"),
    storage_tier: str | None = Query(default=None, description="Filtrar por camada de armazenamento (local, synced, cloud_only)"),
    pin_local: bool | None = Query(default=None, description="Filtrar por arquivos fixados localmente"),
) -> StorageExplorerResponse:
    return await get_storage_explorer(
        session=session,
        workspace_id=workspace_id,
        user=current_user,
        membership=membership,
        scope=scope,
        folder_id=folder_id,
        module_key=module_key,
        context_group=context_group,
        context_id=context_id,
        search=search,
        media_group=media_group,
        person_id=person_id,
        storage_tier=storage_tier,
        pin_local=pin_local,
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    max_rows: int = Query(default=500, ge=1, le=2000, description="Limite máximo de linhas retornadas por aba"),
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
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    file: UploadFile = File(...),
    max_rows: int = Query(default=500, ge=1, le=2000),
) -> StorageSpreadsheetPreviewResponse:
    _ = workspace_id, membership
    raw = await file.read()
    fname = file.filename or "planilha.xlsx"
    sheets = await asyncio.to_thread(parse_spreadsheet_bytes, raw, fname, max_rows)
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    target_folder_id: uuid.UUID | None = Query(default=None),
    target_scope: str | None = Query(default=None),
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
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
    description="Remove definitivamente todos os arquivos e pastas que estão na lixeira (preservando itens do Acervo Protegido salvo force_purge_vault pelo Owner).",
)
async def empty_trash_endpoint(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
    force_purge: bool = Query(
        default=False,
        description="Somente Owner: autoriza expurgo definitivo de itens do Acervo Protegido",
    ),
    force_purge_vault: bool = Query(
        default=False,
        description="Alias retrocompatível para force_purge",
    ),
) -> StorageBatchActionResponse:
    res = await empty_storage_trash(
        session=session,
        workspace_id=workspace_id,
        user=current_user,
        membership=membership,
        force_purge_vault=bool(force_purge or force_purge_vault),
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
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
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
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[StorageShareLinkResponse]:
    _ = membership
    base_url = resolve_storage_public_origin(request)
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> StorageShareLinkResponse:
    _ = membership
    base_url = resolve_storage_public_origin(request)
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


@router.patch(
    "/workspaces/{workspace_id}/storage/shares/{share_id}",
    response_model=StorageShareLinkResponse,
    summary="Atualizar título, validade ou senha de um link curto existente sem alterar o token",
)
async def update_share_endpoint(
    workspace_id: uuid.UUID,
    share_id: uuid.UUID,
    req: StorageShareLinkUpdateRequest,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> StorageShareLinkResponse:
    _ = membership
    base_url = resolve_storage_public_origin(request)
    share = await update_share_link(
        session=session,
        workspace_id=workspace_id,
        share_id=share_id,
        req=req,
        base_url=base_url,
    )
    await log_audit_event(
        action="storage.share_updated",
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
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
    dependencies=[
        Depends(check_rate_limit(requests=60, window_seconds=60, by="ip", action="storage_public_share"))
    ],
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
    dependencies=[
        Depends(check_rate_limit(requests=60, window_seconds=60, by="ip", action="storage_public_share_download"))
    ],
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
    dependencies=[
        Depends(check_rate_limit(requests=30, window_seconds=60, by="ip", action="storage_public_share_post"))
    ],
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
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    entity_type: str | None = Query(default=None, description="Filtrar por módulo ou tipo de entidade"),
    entity_id: str | None = Query(default=None, description="Filtrar pelo ID da entidade vinculada"),
    category: str | None = Query(default=None, description="Filtrar por categoria funcional"),
    media_group: str | None = Query(default=None, description="Filtrar por grupo de mídia (image, document, audio, video)"),
    search: str | None = Query(default=None, description="Busca textual em nome, descrição ou categoria"),
    person_id: uuid.UUID | None = Query(default=None, description="Filtrar arquivos vinculados a uma Pessoa"),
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
        viewer_user_id=membership.user_id if membership else None,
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
        viewer_user_id=membership.user_id if membership else None,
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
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
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
    file: UploadFile = File(...),
) -> StoredFileResponse:
    content = await file.read()
    updated = await replace_workspace_file_content(
        session=session,
        workspace_id=workspace_id,
        file_id=file_id,
        data=content,
        content_type=file.content_type,
        filename=file.filename,
        user=current_user,
        membership=membership,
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


@router.post(
    "/workspaces/{workspace_id}/storage/files/{file_id}/module-links",
    response_model=StoredFileResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Vincular arquivo existente (ARQ-XXXX) a módulo OmniChannel sem copiar bytes",
    description=(
        "Associa de forma zero-cópia um arquivo já existente a Negócios, Tickets, Agendamentos, "
        "Projetos ou qualquer entidade de módulo, fazendo-o aparecer imediatamente em ambos os contextos."
    ),
)
async def add_file_module_link_endpoint(
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    req: StorageFileModuleLinkCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> StoredFileResponse:
    _ = membership
    stored = await get_stored_file(session, file_id)
    if stored.workspace_id != workspace_id:
        raise ForbiddenException(message="Arquivo não pertence a este workspace.")
    if stored.is_trashed:
        raise NotFoundException(message="Arquivo está na lixeira; restaure-o antes de vincular.")
    await _authorize_file_read(session=session, file=stored, current_user=current_user)
    if stored.scope == "personal":
        raise ForbiddenException(
            message="Mova o arquivo de 'Meus Arquivos' para 'Compartilhados' antes de vinculá-lo a módulos da equipe."
        )

    await ensure_file_module_link(
        session=session,
        workspace_id=workspace_id,
        file_id=stored.id,
        module_key=req.module_key,
        context_group=req.context_group,
        context_id=req.context_id,
        context_label=req.context_label,
        target_route=req.target_route,
        external_ref=req.external_ref,
        sender_name=current_user.full_name or current_user.email,
        caption=req.caption,
    )
    await session.commit()
    refreshed = await get_stored_file(session, stored.id)
    await log_audit_event(
        action="storage.module_link_added",
        resource_type="stored_file",
        resource_id=str(stored.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return map_file_to_response(refreshed)


@router.delete(
    "/workspaces/{workspace_id}/storage/files/{file_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir arquivo do workspace",
    description="Exclui a cópia local e o registro do banco de dados (respeitando proteção por vínculos ativos e nunca apagando no Drive).",
)
async def delete_file(
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
    force_purge: bool = Query(default=False, description="Exclusão forçada pelo Proprietário ignorando vínculos ativos"),
) -> None:
    file = await delete_workspace_file(
        session,
        workspace_id,
        file_id,
        user=current_user,
        membership=membership,
        force_purge=force_purge,
    )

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
    description="Faz streaming do arquivo solicitado com suporte a HTTP Range (206) e ETag SHA-256.",
)
async def download_file(
    file_id: uuid.UUID,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_optional_current_user)] = None,
    thumb: bool = Query(default=False, description="Se True, serve a miniatura WebP quando disponível"),
) -> Response:
    file = await get_stored_file(session, file_id)
    await _authorize_file_read(session, file, current_user)
    if not thumb:
        file = await ensure_file_local_hydrated(session, file, touch_access=True)
    response = build_efficient_file_response(request, file, thumb=thumb)
    await release_db_connection(session)
    return response


@router.get(
    "/storage/files/{file_id}/thumbnail",
    summary="Visualizar miniatura WebP de imagem ou PDF",
    description=(
        "Retorna a miniatura WebP gerada para uma imagem ou 1ª página de PDF "
        "(com geração sob demanda para PDFs legados e HTTP 404 se indisponível)."
    ),
)
async def download_thumbnail(
    file_id: uuid.UUID,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_optional_current_user)] = None,
) -> Response:
    file = await get_stored_file(session, file_id)
    await _authorize_file_read(session, file, current_user)
    if is_pdf_file(file.filename, file.content_type):
        ok = await ensure_pdf_thumbnail_on_demand(session, file)
        if not ok or not file.thumbnail_path:
            raise NotFoundException(message="Miniatura indisponível para este PDF.")
    elif not file.thumbnail_path and not (file.content_type or "").lower().startswith("image/"):
        raise NotFoundException(message="Miniatura indisponível para este arquivo.")
    response = build_efficient_file_response(request, file, thumb=True)
    await release_db_connection(session)
    return response


@router.post(
    "/users/me/avatar",
    response_model=AvatarUploadResponse,
    summary="Atualizar avatar do usuário",
    description="Faz upload de uma imagem de perfil, persiste como arquivo público e atualiza o campo avatar_url do usuário.",
)
async def upload_avatar(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
    file: UploadFile = File(...),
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


# =============================================================================
# SERVIDOR (REPO) — NAVEGADOR E GESTÃO DIRETA DE REPO_ROOT (ADMIN / OWNER)
# =============================================================================


async def _authorize_repo_admin(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    current_user: User | None,
) -> None:
    _ = session, workspace_id
    if not current_user:
        raise ForbiddenException(
            message="Autenticação obrigatória para acessar o diretório de servidor (REPO_ROOT)."
        )
    if not current_user.is_superuser:
        raise ForbiddenException(
            message="Acesso ao diretório de servidor (REPO_ROOT) é restrito exclusivamente a Superadministradores."
        )


def _require_repo_superuser(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    if not current_user.is_superuser:
        raise ForbiddenException(
            message="Acesso ao diretório de servidor (REPO_ROOT) é restrito exclusivamente a Superadministradores."
        )
    return current_user


@router.get(
    "/workspaces/{workspace_id}/storage/repo/explorer",
    response_model=StorageRepoExplorerResponse,
    summary="Navegador de Diretórios e Arquivos de REPO_ROOT (Servidor)",
    description=(
        "Lista a árvore de pastas do diretório raiz configurado (`REPO_ROOT`, padrão `/var/repo`), "
        "breadcrumbs, subpastas e arquivos do diretório selecionado. "
        "Restrito exclusivamente a Superadministradores da plataforma."
    ),
)
async def get_repo_explorer_endpoint(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(_require_repo_superuser)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    path: str = Query(default="", description="Caminho relativo dentro de REPO_ROOT"),
    search: str | None = Query(default=None, description="Filtro de busca em pastas e arquivos"),
    media_group: str | None = Query(default=None, description="Filtro de mídia (image, document, audio, video)"),
) -> StorageRepoExplorerResponse:
    _ = current_user, membership
    return get_server_repo_explorer(
        workspace_id=workspace_id,
        path=path,
        search=search,
        media_group=media_group,
    )


@router.get(
    "/workspaces/{workspace_id}/storage/repo/download",
    summary="Baixar ou visualizar arquivo físico de REPO_ROOT",
    description="Faz streaming do arquivo físico localizado em `{REPO_ROOT}/{path}` exclusivamente para Superadministradores.",
)
async def download_repo_file_endpoint(
    workspace_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_db)],
    path: str = Query(..., description="Caminho relativo do arquivo dentro de REPO_ROOT"),
    current_user: Annotated[User | None, Depends(get_optional_current_user)] = None,
) -> Response:
    await _authorize_repo_admin(session, workspace_id, current_user)
    import mimetypes

    _, target_file, _ = resolve_server_repo_target(path, must_exist=True)
    if not target_file.is_file():
        raise ForbiddenException(message="O caminho solicitado não é um arquivo.")
    media_type = mimetypes.guess_type(target_file.name)[0] or "application/octet-stream"
    return FileResponse(
        path=target_file,
        media_type=media_type,
        headers={"Content-Disposition": f'inline; filename="{target_file.name}"'},
    )


@router.get(
    "/workspaces/{workspace_id}/storage/repo/text",
    response_model=StorageRepoTextResponse,
    summary="Ler arquivo de texto ou código em REPO_ROOT",
)
async def read_repo_text_endpoint(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(_require_repo_superuser)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    path: str = Query(..., description="Caminho relativo do arquivo em REPO_ROOT"),
) -> StorageRepoTextResponse:
    _ = workspace_id, current_user, membership
    return read_server_repo_text(path=path)


@router.put(
    "/workspaces/{workspace_id}/storage/repo/text",
    response_model=StorageRepoTextResponse,
    summary="Criar ou atualizar arquivo de texto/código em REPO_ROOT",
)
async def save_repo_text_endpoint(
    workspace_id: uuid.UUID,
    req: StorageRepoTextSaveRequest,
    current_user: Annotated[User, Depends(_require_repo_superuser)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    request: Request,
) -> StorageRepoTextResponse:
    _ = membership
    saved = save_server_repo_text(req=req)
    await log_audit_event(
        action="storage.repo_text_saved",
        resource_type="server_repo_file",
        resource_id=saved.path,
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return saved


@router.get(
    "/workspaces/{workspace_id}/storage/repo/spreadsheet",
    response_model=StorageSpreadsheetPreviewResponse,
    summary="Preview tabular de planilha (.xlsx, .xlsm, .ods, .xls) em REPO_ROOT",
)
async def read_repo_spreadsheet_endpoint(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(_require_repo_superuser)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    path: str = Query(..., description="Caminho relativo da planilha em REPO_ROOT"),
    max_rows: int = Query(default=500, ge=1, le=2000),
) -> StorageSpreadsheetPreviewResponse:
    _ = workspace_id, current_user, membership
    return await asyncio.to_thread(read_server_repo_spreadsheet, path, max_rows)


@router.post(
    "/workspaces/{workspace_id}/storage/repo/folders",
    response_model=StorageRepoFolderItem,
    status_code=status.HTTP_201_CREATED,
    summary="Criar nova pasta física em REPO_ROOT",
)
async def create_repo_folder_endpoint(
    workspace_id: uuid.UUID,
    req: StorageRepoCreateFolderRequest,
    current_user: Annotated[User, Depends(_require_repo_superuser)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    request: Request,
) -> StorageRepoFolderItem:
    _ = membership
    created = create_server_repo_folder(req=req)
    await log_audit_event(
        action="storage.repo_folder_created",
        resource_type="server_repo_folder",
        resource_id=created.path,
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return created


@router.post(
    "/workspaces/{workspace_id}/storage/repo/upload",
    response_model=StorageRepoFileItem,
    status_code=status.HTTP_201_CREATED,
    summary="Fazer upload de arquivo diretamente para REPO_ROOT",
)
async def upload_repo_file_endpoint(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(_require_repo_superuser)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    request: Request,
    file: UploadFile = File(...),
    path: str = Form(default=""),
    filename: str | None = Form(default=None),
) -> StorageRepoFileItem:
    _ = membership
    data = await file.read()
    effective_name = (filename or "").strip() or file.filename or "arquivo"
    uploaded = upload_server_repo_file(
        workspace_id=workspace_id,
        folder_path=path,
        filename=effective_name,
        data=data,
    )
    await log_audit_event(
        action="storage.repo_file_uploaded",
        resource_type="server_repo_file",
        resource_id=uploaded.path,
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return uploaded


@router.put(
    "/workspaces/{workspace_id}/storage/repo/content",
    response_model=StorageRepoFileItem,
    summary="Substituir conteúdo binário de arquivo em REPO_ROOT",
)
async def replace_repo_file_content_endpoint(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(_require_repo_superuser)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    request: Request,
    file: UploadFile = File(...),
    path: str = Form(...),
    filename: str | None = Form(default=None),
) -> StorageRepoFileItem:
    _ = membership
    data = await file.read()
    updated = replace_server_repo_file_content(
        workspace_id=workspace_id,
        file_path=path,
        data=data,
        new_filename=filename or file.filename,
    )
    await log_audit_event(
        action="storage.repo_file_replaced",
        resource_type="server_repo_file",
        resource_id=updated.path,
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return updated


@router.patch(
    "/workspaces/{workspace_id}/storage/repo/item",
    summary="Renomear arquivo ou pasta em REPO_ROOT",
)
async def rename_repo_item_endpoint(
    workspace_id: uuid.UUID,
    req: StorageRepoRenameItemRequest,
    current_user: Annotated[User, Depends(_require_repo_superuser)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    request: Request,
) -> dict[str, str]:
    _ = membership
    result = rename_server_repo_item(req=req)
    await log_audit_event(
        action="storage.repo_item_renamed",
        resource_type="server_repo_item",
        resource_id=result["new_path"],
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return result


@router.delete(
    "/workspaces/{workspace_id}/storage/repo/item",
    summary="Excluir arquivo ou pasta física em REPO_ROOT",
)
async def delete_repo_item_endpoint(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(_require_repo_superuser)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    request: Request,
    path: str = Query(..., description="Caminho relativo em REPO_ROOT a ser excluído"),
) -> dict[str, str]:
    _ = membership
    result = delete_server_repo_item(path=path)
    await log_audit_event(
        action="storage.repo_item_deleted",
        resource_type="server_repo_item",
        resource_id=result["deleted_path"],
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return result


@router.post(
    "/workspaces/{workspace_id}/storage/repo/zip",
    summary="Baixar arquivos e pastas de REPO_ROOT compactados em .ZIP",
)
async def download_repo_zip_endpoint(
    workspace_id: uuid.UUID,
    req: StorageRepoZipRequest,
    current_user: Annotated[User, Depends(_require_repo_superuser)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
) -> Response:
    _ = workspace_id, current_user, membership
    zip_bytes, archive_name = build_server_repo_zip_bytes(req=req)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{archive_name}"'},
    )


@router.post(
    "/workspaces/{workspace_id}/storage/quick-share/file",
    response_model=StorageQuickShareResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Envio rápido de imagem ou arquivo para gerar link curto /s/{token}",
    description="Salva o arquivo em Compartilhados > Envios Rápidos e cria um link curto /s/{token} pronto para cópia.",
)
async def quick_share_file_endpoint(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    password: str | None = Form(default=None),
    expires_in_hours: int | None = Form(default=None, ge=1, le=8760),
    max_downloads: int | None = Form(default=None, ge=1, le=100000),
) -> StorageQuickShareResponse:
    content = await file.read()
    base_url = resolve_storage_public_origin(request)
    res = await quick_share_uploaded_file(
        session=session,
        workspace_id=workspace_id,
        user=current_user,
        membership=membership,
        filename=file.filename,
        content_type=file.content_type or "application/octet-stream",
        data=content,
        title=title,
        password=password,
        expires_in_hours=expires_in_hours,
        max_downloads=max_downloads,
        base_url=base_url,
    )
    await log_audit_event(
        action="storage.quick_share_file_created",
        resource_type="storage_share_link",
        resource_id=str(res.share.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return res


@router.post(
    "/workspaces/{workspace_id}/storage/quick-share/text",
    response_model=StorageQuickShareResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Envio rápido de texto ou Markdown para gerar link curto /s/{token}",
    description="Salva o texto/Markdown em Compartilhados > Envios Rápidos e cria um link curto /s/{token}.",
)
async def quick_share_text_endpoint(
    workspace_id: uuid.UUID,
    req: StorageQuickShareTextRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> StorageQuickShareResponse:
    base_url = resolve_storage_public_origin(request)
    res = await quick_share_text_snippet(
        session=session,
        workspace_id=workspace_id,
        user=current_user,
        membership=membership,
        req=req,
        base_url=base_url,
    )
    await log_audit_event(
        action="storage.quick_share_text_created",
        resource_type="storage_share_link",
        resource_id=str(res.share.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        request=request,
    )
    return res


public_short_share_router = APIRouter(tags=["Compartilhamento Rápido Público (/s)"])


@public_short_share_router.get(
    "/s/{token}",
    summary="Servir link curto público (/s/{token}) inline, como leitor Markdown/texto ou download",
    dependencies=[
        Depends(check_rate_limit(requests=60, window_seconds=60, by="ip", action="storage_short_share"))
    ],
)
async def get_public_short_share_endpoint(
    token: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    password: str | None = Query(default=None),
    raw: bool = Query(default=False),
    download: bool = Query(default=False),
    thumb: bool = Query(default=False),
) -> Response:
    return await render_public_short_share(
        session=session,
        token=token,
        request=request,
        password=password,
        raw=raw,
        download=download,
        thumb=thumb,
    )


@public_short_share_router.post(
    "/s/{token}",
    summary="Validar senha via formulário HTML do link curto público (/s/{token})",
    dependencies=[
        Depends(check_rate_limit(requests=20, window_seconds=60, by="ip", action="storage_short_share_post"))
    ],
)
async def post_public_short_share_password_endpoint(
    token: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    password: str | None = Form(default=None),
) -> Response:
    return await render_public_short_share(
        session=session,
        token=token,
        request=request,
        password=password,
    )


@public_short_share_router.get(
    "/s/{token}/raw",
    summary="Servir texto/Markdown puro (text/plain) de um link curto público",
    dependencies=[
        Depends(check_rate_limit(requests=60, window_seconds=60, by="ip", action="storage_short_share_raw"))
    ],
)
async def get_public_short_share_raw_endpoint(
    token: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    password: str | None = Query(default=None),
) -> Response:
    return await render_public_short_share(
        session=session,
        token=token,
        request=request,
        password=password,
        raw=True,
    )


@router.delete(
    "/workspaces/{workspace_id}/storage/files/{file_id}/module-links/{link_id}",
    response_model=StoredFileResponse,
    summary="Desvincular um sistema/registro de um arquivo sem apagar o binário",
)
async def remove_module_link_endpoint(
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    link_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> StoredFileResponse:
    _ = current_user, membership
    stored = await get_stored_file(session, file_id)
    if stored.workspace_id != workspace_id:
        raise NotFoundException(message="Arquivo não encontrado neste workspace.")
    removed = await remove_file_module_link(session, workspace_id, file_id, link_id)
    if not removed:
        raise NotFoundException(message="Vínculo não encontrado para este arquivo.")
    await session.commit()
    refreshed = await get_stored_file(session, file_id)
    return map_file_to_response(refreshed)


@router.patch(
    "/workspaces/{workspace_id}/storage/files/{file_id}/pin",
    response_model=StoredFileResponse,
    summary="Fixar ou desfixar arquivo localmente (impede offload após 60 dias)",
)
async def pin_file_local_endpoint(
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    req: StorageFilePinRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> StoredFileResponse:
    _ = current_user, membership
    updated = await set_file_pin_local(session, workspace_id, file_id, req.pin_local)
    return map_file_to_response(updated)


@router.post(
    "/workspaces/{workspace_id}/storage/files/{file_id}/hydrate",
    response_model=StoredFileResponse,
    summary="Trazer cópia do arquivo do Google Drive de volta para o disco local",
)
async def hydrate_file_local_endpoint(
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> StoredFileResponse:
    _ = current_user, membership
    stored = await get_stored_file(session, file_id)
    if stored.workspace_id != workspace_id:
        raise NotFoundException(message="Arquivo não encontrado neste workspace.")
    await ensure_file_local_hydrated(session, stored, touch_access=True)
    refreshed = await get_stored_file(session, file_id)
    return map_file_to_response(refreshed)


@router.get(
    "/workspaces/{workspace_id}/storage/cloud/status",
    response_model=StorageCloudStatusResponse,
    summary="Consultar status da integração Google Drive e política de retenção",
)
async def get_cloud_status_endpoint(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> StorageCloudStatusResponse:
    _ = current_user, membership
    return await get_cloud_status(session, workspace_id)


@router.put(
    "/workspaces/{workspace_id}/storage/cloud/policy",
    response_model=StorageCloudPolicyResponse,
    summary="Atualizar política de sincronização Google Drive e retenção local",
)
async def update_cloud_policy_endpoint(
    workspace_id: uuid.UUID,
    req: StorageCloudPolicyUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> StorageCloudPolicyResponse:
    _ = current_user, membership
    return await update_cloud_policy(session, workspace_id, req)


@router.post(
    "/workspaces/{workspace_id}/storage/cloud/sync",
    response_model=StorageCloudActionSummary,
    summary="Sincronizar imediatamente arquivos pendentes para o Google Drive (aditivo)",
)
async def sync_cloud_now_endpoint(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(default=100, ge=1, le=500),
) -> StorageCloudActionSummary:
    _ = current_user, membership
    return await sync_pending_workspace_files(session, workspace_id, limit=limit)


@router.post(
    "/workspaces/{workspace_id}/storage/cloud/offload",
    response_model=StorageCloudActionSummary,
    summary="Executar ou simular offload de arquivos inativos (> N dias) já confirmados no Drive",
)
async def offload_cloud_now_endpoint(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    dry_run: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
) -> StorageCloudActionSummary:
    _ = current_user, membership
    return await offload_inactive_workspace_files(
        session,
        workspace_id,
        dry_run=dry_run,
        limit=limit,
    )


@router.post(
    "/workspaces/{workspace_id}/storage/cloud/migrate-layout",
    response_model=StorageCloudActionSummary,
    summary="Migrar arquivos com caminhos antigos para o layout canônico AAAA/MM",
)
async def migrate_canonical_layout_endpoint(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
    dry_run: bool = Query(default=False),
    limit: int = Query(default=200, ge=1, le=500),
) -> StorageCloudActionSummary:
    _ = current_user, membership
    return await migrate_workspace_files_to_canonical_layout(
        session,
        workspace_id,
        dry_run=dry_run,
        limit=limit,
    )


extra_routers: list[tuple[str, APIRouter]] = [
    ("", public_short_share_router),
    ("/api/arq", vault_router),
    ("/api/v1/arq", vault_router),
]


