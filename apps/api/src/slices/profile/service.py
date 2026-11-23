from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.core.errors import AppException, ForbiddenException, NotFoundException
from src.slices.audit.models import AuditLog
from src.slices.audit.service import log_audit_event
from src.slices.auth.models import User
from src.slices.profile.models import (
    ProfileFeedAttachment,
    ProfileFeedComment,
    ProfileFeedLike,
    ProfileFeedPost,
)
from src.slices.profile.schemas import (
    ProfileFeedActivityResponse,
    ProfileFeedAttachmentResponse,
    ProfileFeedAttachmentUploadResponse,
    ProfileFeedAuthorResponse,
    ProfileFeedCommentCreateRequest,
    ProfileFeedCommentResponse,
    ProfileFeedEntryResponse,
    ProfileFeedLikeToggleResponse,
    ProfileFeedPostCreateRequest,
    ProfileFeedPostResponse,
    ProfileFeedPostUpdateRequest,
    ProfileFeedResponse,
)
from src.slices.storage.models import StoredFile
from src.slices.storage.service import ensure_file_module_link, upload_workspace_file
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

MAX_FEED_ATTACHMENT_BYTES = 10 * 1024 * 1024  # 10 MB

ALLOWED_FEED_IMAGE_MIMES: frozenset[str] = frozenset(
    {
        "image/png",
        "image/jpeg",
        "image/jpg",
        "image/webp",
        "image/gif",
    }
)

ALLOWED_FEED_DOC_MIMES: frozenset[str] = frozenset(
    {
        "application/pdf",
        "text/plain",
        "text/csv",
        "application/msword",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/zip",
    }
)

ALLOWED_FEED_ATTACHMENT_MIMES: frozenset[str] = (
    ALLOWED_FEED_IMAGE_MIMES | ALLOWED_FEED_DOC_MIMES
)

EXTENSION_MIME_FALLBACK: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".csv": "text/csv",
    ".doc": "application/msword",
    ".xls": "application/vnd.ms-excel",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".zip": "application/zip",
}

BLOCKED_FEED_EXTENSIONS: frozenset[str] = frozenset(
    {".svg", ".svgz", ".html", ".htm", ".js", ".mjs", ".exe", ".bat", ".sh", ".ps1"}
)

AUDIT_ACTION_LABELS: dict[str, str] = {
    "auth.profile_update": "Atualizou informações do perfil",
    "auth.password_change": "Alterou a senha de acesso",
    "auth.sessions_revoke_others": "Encerrou outras sessões ativas",
    "auth.login": "Iniciou sessão na plataforma",
    "project.created": "Criou um projeto no workspace",
    "project.updated": "Atualizou um projeto",
    "dev_task.created": "Registrou uma tarefa autônoma",
    "storage.file_uploaded": "Enviou um arquivo ao Storage",
    "pessoas.created": "Cadastrou um registro em Pessoas",
    "pessoas.updated": "Atualizou um cadastro em Pessoas",
    "billing.checkout_created": "Gerou um checkout de assinatura",
}


def _is_moderator(member: WorkspaceMember) -> bool:
    return member.role in (WorkspaceRole.OWNER.value, WorkspaceRole.ADMIN.value)


def _format_audit_action_label(action: str, resource_type: str) -> str:
    clean_action = (action or "").strip()
    if clean_action in AUDIT_ACTION_LABELS:
        return AUDIT_ACTION_LABELS[clean_action]
    clean_res = (resource_type or "").strip()
    if clean_res:
        return f"Executou {clean_action} em {clean_res}"
    return f"Executou {clean_action or 'ação no sistema'}"


def _serialize_author(user: User) -> ProfileFeedAuthorResponse:
    return ProfileFeedAuthorResponse.model_validate(user)


def _serialize_comment(
    comment: ProfileFeedComment,
    *,
    current_user_id: uuid.UUID,
    post_author_id: uuid.UUID,
    is_moderator: bool,
) -> ProfileFeedCommentResponse:
    can_delete = (
        comment.author_user_id == current_user_id
        or post_author_id == current_user_id
        or is_moderator
    )
    return ProfileFeedCommentResponse(
        id=comment.id,
        post_id=comment.post_id,
        content=comment.content,
        author=_serialize_author(comment.author),
        can_delete=can_delete,
        created_at=comment.created_at,
        updated_at=comment.updated_at,
    )


def _serialize_post(
    post: ProfileFeedPost,
    *,
    current_user_id: uuid.UUID,
    is_moderator: bool,
) -> ProfileFeedPostResponse:
    vis: Literal["workspace", "private"] = (
        "private" if post.visibility == "private" else "workspace"
    )
    liked_by_me = any(like.user_id == current_user_id for like in post.likes)
    comments_sorted = sorted(post.comments, key=lambda c: c.created_at)
    serialized_comments = [
        _serialize_comment(
            comment,
            current_user_id=current_user_id,
            post_author_id=post.author_user_id,
            is_moderator=is_moderator,
        )
        for comment in comments_sorted
    ]
    return ProfileFeedPostResponse(
        id=post.id,
        workspace_id=post.workspace_id,
        author=_serialize_author(post.author),
        content=post.content,
        visibility=vis,
        attachments=[
            ProfileFeedAttachmentResponse.model_validate(att)
            for att in sorted(post.attachments, key=lambda a: a.sort_order)
        ],
        likes_count=len(post.likes),
        liked_by_me=liked_by_me,
        comments_count=len(serialized_comments),
        comments=serialized_comments,
        can_edit=post.author_user_id == current_user_id,
        can_delete=post.author_user_id == current_user_id or is_moderator,
        created_at=post.created_at,
        updated_at=post.updated_at,
    )


async def _load_post_or_404(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    *,
    viewer_user_id: uuid.UUID,
) -> ProfileFeedPost:
    stmt = (
        select(ProfileFeedPost)
        .options(
            selectinload(ProfileFeedPost.author),
            selectinload(ProfileFeedPost.attachments),
            selectinload(ProfileFeedPost.likes),
            selectinload(ProfileFeedPost.comments).selectinload(ProfileFeedComment.author),
        )
        .where(
            ProfileFeedPost.id == post_id,
            ProfileFeedPost.workspace_id == workspace_id,
        )
    )
    post = (await session.execute(stmt)).scalar_one_or_none()
    if post is None:
        raise NotFoundException(message="Publicação não encontrada neste workspace.")
    if post.visibility == "private" and post.author_user_id != viewer_user_id:
        raise NotFoundException(message="Publicação não encontrada neste workspace.")
    return post


async def upload_feed_attachment(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    current_user: User,
    file: UploadFile,
) -> ProfileFeedAttachmentUploadResponse:
    """Valida tipo seguro (bloqueando SVG/executáveis) e grava anexo no Storage (/var/repo/)."""
    raw_name = Path(file.filename or "anexo").name.strip() or "anexo"
    ext = Path(raw_name).suffix.lower()
    raw_mime = (file.content_type or "").split(";")[0].strip().lower()

    if ext in BLOCKED_FEED_EXTENSIONS or raw_mime == "image/svg+xml":
        raise AppException(
            message="Formato de arquivo não permitido por segurança no feed (SVG/HTML/executáveis bloqueados).",
            status_code=400,
            code="UNSUPPORTED_FEED_ATTACHMENT_TYPE",
        )

    effective_mime = raw_mime
    if not effective_mime or effective_mime in ("application/octet-stream", "binary/octet-stream"):
        effective_mime = EXTENSION_MIME_FALLBACK.get(ext, "")

    if effective_mime not in ALLOWED_FEED_ATTACHMENT_MIMES:
        raise AppException(
            message=f"Tipo de arquivo não suportado para anexo no feed ({raw_mime or ext or 'desconhecido'}).",
            status_code=400,
            code="UNSUPPORTED_FEED_ATTACHMENT_TYPE",
        )

    raw_bytes = await file.read(MAX_FEED_ATTACHMENT_BYTES + 1)
    if not raw_bytes:
        raise AppException(
            message="O arquivo enviado está vazio.",
            status_code=400,
            code="EMPTY_FEED_ATTACHMENT",
        )
    if len(raw_bytes) > MAX_FEED_ATTACHMENT_BYTES:
        raise AppException(
            message="O arquivo excede o limite de 10 MB para anexos do Meu Feed.",
            status_code=400,
            code="FEED_ATTACHMENT_TOO_LARGE",
        )

    stored = await upload_workspace_file(
        session=session,
        workspace_id=workspace_id,
        user_id=current_user.id,
        filename=raw_name,
        content_type=effective_mime,
        data=raw_bytes,
        is_public=False,
        entity_type="profile_feed",
        scope="module",
        deduplicate_module_checksum=False,
    )
    return ProfileFeedAttachmentUploadResponse(
        storage_file_id=stored.id,
        file_name=stored.filename,
        mime_type=stored.content_type,
        size_bytes=stored.file_size_bytes,
        file_url=f"/api/v1/storage/files/{stored.id}/download",
    )


async def create_feed_post(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    current_user: User,
    member: WorkspaceMember,
    req: ProfileFeedPostCreateRequest,
) -> ProfileFeedPostResponse:
    clean_content = (req.content or "").strip()
    unique_file_ids = list(dict.fromkeys(req.attachment_file_ids or []))
    if not clean_content and not unique_file_ids:
        raise AppException(
            message="Informe um texto ou adicione ao menos um anexo para publicar no Meu Feed.",
            status_code=400,
            code="EMPTY_FEED_POST",
        )

    stored_files_by_id: dict[uuid.UUID, StoredFile] = {}
    if unique_file_ids:
        rows = (
            await session.scalars(
                select(StoredFile).where(
                    StoredFile.workspace_id == workspace_id,
                    StoredFile.id.in_(unique_file_ids),
                    StoredFile.is_trashed.is_(False),
                )
            )
        ).all()
        stored_files_by_id = {sf.id: sf for sf in rows}
        if len(stored_files_by_id) != len(unique_file_ids):
            raise AppException(
                message="Um ou mais anexos informados não pertencem a este workspace ou estão indisponíveis.",
                status_code=400,
                code="INVALID_FEED_ATTACHMENT",
            )
        for sf in stored_files_by_id.values():
            sf_mime = (sf.content_type or "").split(";")[0].strip().lower()
            if sf_mime not in ALLOWED_FEED_ATTACHMENT_MIMES:
                raise AppException(
                    message=f"Tipo de anexo não permitido no feed: {sf.content_type}.",
                    status_code=400,
                    code="UNSUPPORTED_FEED_ATTACHMENT_TYPE",
                )
            if sf.uploaded_by_user_id != current_user.id and not _is_moderator(member):
                raise ForbiddenException(
                    message="Você só pode anexar arquivos enviados por sua própria conta."
                )

    post = ProfileFeedPost(
        workspace_id=workspace_id,
        author_user_id=current_user.id,
        content=clean_content,
        visibility=req.visibility,
    )
    session.add(post)
    await session.flush()

    for idx, file_id in enumerate(unique_file_ids):
        sf = stored_files_by_id[file_id]
        sf.entity_id = str(post.id)
        file_url = f"/api/v1/storage/files/{sf.id}/download"
        session.add(
            ProfileFeedAttachment(
                workspace_id=workspace_id,
                post_id=post.id,
                storage_file_id=sf.id,
                file_name=sf.filename,
                mime_type=sf.content_type,
                size_bytes=sf.file_size_bytes,
                file_url=file_url,
                sort_order=idx,
            )
        )
        await ensure_file_module_link(
            session=session,
            workspace_id=workspace_id,
            file_id=sf.id,
            module_key="profile",
            context_group="feed_post",
            context_id=str(post.id),
            context_label=f"Post no Meu Feed ({current_user.full_name})",
            target_route="/conta/feed",
            sender_name=current_user.full_name,
            caption=clean_content[:200] or None,
        )

    await session.commit()
    await log_audit_event(
        action="profile.feed_post_created",
        resource_type="profile_feed_post",
        resource_id=str(post.id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
    )

    loaded = await _load_post_or_404(
        session, workspace_id, post.id, viewer_user_id=current_user.id
    )
    return _serialize_post(
        loaded,
        current_user_id=current_user.id,
        is_moderator=_is_moderator(member),
    )


async def list_profile_feed(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    current_user: User,
    viewer_member: WorkspaceMember,
    source: Literal["all", "posts", "activity"] = "all",
    target_user_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 20,
) -> ProfileFeedResponse:
    effective_user_id = target_user_id or current_user.id
    if effective_user_id == current_user.id:
        target_user = current_user
    else:
        target_member = await session.scalar(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == effective_user_id,
            )
        )
        if target_member is None:
            raise NotFoundException(message="Usuário não pertence a este workspace.")
        loaded_user = await session.get(User, effective_user_id)
        if loaded_user is None:
            raise NotFoundException(message="Usuário não encontrado.")
        target_user = loaded_user

    is_self = target_user.id == current_user.id
    is_mod = _is_moderator(viewer_member)

    post_filters = [
        ProfileFeedPost.workspace_id == workspace_id,
        ProfileFeedPost.author_user_id == target_user.id,
    ]
    if not is_self:
        post_filters.append(ProfileFeedPost.visibility == "workspace")

    total_posts = int(
        (
            await session.scalar(
                select(func.count(ProfileFeedPost.id)).where(*post_filters)
            )
        )
        or 0
    )

    activity_filters = [
        AuditLog.workspace_id == workspace_id,
        AuditLog.user_id == current_user.id,
        AuditLog.action.not_in(["profile.feed_post_created", "profile.feed_post_deleted"]),
    ]
    total_activities = (
        int(
            (
                await session.scalar(
                    select(func.count(AuditLog.id)).where(*activity_filters)
                )
            )
            or 0
        )
        if is_self
        else 0
    )

    entries: list[tuple[datetime, str, ProfileFeedEntryResponse]] = []
    offset = (page - 1) * page_size
    fetch_window = offset + page_size

    if source in ("all", "posts"):
        posts_stmt = (
            select(ProfileFeedPost)
            .options(
                selectinload(ProfileFeedPost.author),
                selectinload(ProfileFeedPost.attachments),
                selectinload(ProfileFeedPost.likes),
                selectinload(ProfileFeedPost.comments).selectinload(ProfileFeedComment.author),
            )
            .where(*post_filters)
            .order_by(ProfileFeedPost.created_at.desc(), ProfileFeedPost.id.desc())
        )
        if source == "posts":
            posts_stmt = posts_stmt.offset(offset).limit(page_size)
        else:
            posts_stmt = posts_stmt.limit(fetch_window)

        posts = list((await session.execute(posts_stmt)).scalars().all())
        for post in posts:
            serialized = _serialize_post(
                post,
                current_user_id=current_user.id,
                is_moderator=is_mod,
            )
            entry = ProfileFeedEntryResponse(
                kind="post",
                id=f"post:{post.id}",
                created_at=post.created_at,
                post=serialized,
            )
            entries.append((post.created_at, str(post.id), entry))

    if is_self and source in ("all", "activity"):
        act_stmt = (
            select(AuditLog)
            .where(*activity_filters)
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        )
        if source == "activity":
            act_stmt = act_stmt.offset(offset).limit(page_size)
        else:
            act_stmt = act_stmt.limit(fetch_window)

        activities = list((await session.execute(act_stmt)).scalars().all())
        for log in activities:
            act_dto = ProfileFeedActivityResponse(
                id=log.id,
                action=log.action,
                action_label=_format_audit_action_label(log.action, log.resource_type),
                resource_type=log.resource_type,
                resource_id=log.resource_id,
                created_at=log.created_at,
            )
            entry = ProfileFeedEntryResponse(
                kind="activity",
                id=f"activity:{log.id}",
                created_at=log.created_at,
                activity=act_dto,
            )
            entries.append((log.created_at, str(log.id), entry))

    if source == "all":
        entries.sort(key=lambda item: (item[0], item[1]), reverse=True)
        paged_entries = [item[2] for item in entries[offset : offset + page_size]]
        total = total_posts + total_activities
    elif source == "posts":
        paged_entries = [item[2] for item in entries]
        total = total_posts
    else:
        paged_entries = [item[2] for item in entries]
        total = total_activities

    return ProfileFeedResponse(
        items=paged_entries,
        total=total,
        total_posts=total_posts,
        total_activities=total_activities,
        page=page,
        page_size=page_size,
        target_user=_serialize_author(target_user),
    )


async def update_feed_post(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    current_user: User,
    member: WorkspaceMember,
    req: ProfileFeedPostUpdateRequest,
) -> ProfileFeedPostResponse:
    post = await _load_post_or_404(
        session, workspace_id, post_id, viewer_user_id=current_user.id
    )
    if post.author_user_id != current_user.id:
        raise ForbiddenException(message="Apenas o autor pode editar esta publicação.")

    if req.content is not None:
        cleaned = req.content.strip()
        if not cleaned and not post.attachments:
            raise AppException(
                message="A publicação precisa manter texto ou ao menos um anexo.",
                status_code=400,
                code="EMPTY_FEED_POST",
            )
        post.content = cleaned

    if req.visibility is not None:
        post.visibility = req.visibility

    session.add(post)
    await session.commit()
    loaded = await _load_post_or_404(
        session, workspace_id, post.id, viewer_user_id=current_user.id
    )
    return _serialize_post(
        loaded,
        current_user_id=current_user.id,
        is_moderator=_is_moderator(member),
    )


async def delete_feed_post(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    current_user: User,
    member: WorkspaceMember,
) -> None:
    post = await _load_post_or_404(
        session, workspace_id, post_id, viewer_user_id=current_user.id
    )
    is_mod = _is_moderator(member)
    if post.author_user_id != current_user.id and not is_mod:
        raise ForbiddenException(message="Você não tem permissão para excluir esta publicação.")

    await session.delete(post)
    await session.commit()
    await log_audit_event(
        action="profile.feed_post_deleted",
        resource_type="profile_feed_post",
        resource_id=str(post_id),
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
    )


async def toggle_feed_post_like(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    current_user: User,
) -> ProfileFeedLikeToggleResponse:
    post = await _load_post_or_404(
        session, workspace_id, post_id, viewer_user_id=current_user.id
    )
    existing = await session.scalar(
        select(ProfileFeedLike).where(
            ProfileFeedLike.workspace_id == workspace_id,
            ProfileFeedLike.post_id == post.id,
            ProfileFeedLike.user_id == current_user.id,
        )
    )
    if existing is not None:
        await session.delete(existing)
        liked = False
    else:
        session.add(
            ProfileFeedLike(
                workspace_id=workspace_id,
                post_id=post.id,
                user_id=current_user.id,
            )
        )
        liked = True

    await session.commit()
    likes_count = int(
        (
            await session.scalar(
                select(func.count(ProfileFeedLike.id)).where(
                    ProfileFeedLike.workspace_id == workspace_id,
                    ProfileFeedLike.post_id == post.id,
                )
            )
        )
        or 0
    )
    return ProfileFeedLikeToggleResponse(
        post_id=post.id,
        liked=liked,
        likes_count=likes_count,
    )


async def list_feed_post_comments(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    current_user: User,
    member: WorkspaceMember,
) -> list[ProfileFeedCommentResponse]:
    post = await _load_post_or_404(
        session, workspace_id, post_id, viewer_user_id=current_user.id
    )
    is_mod = _is_moderator(member)
    return [
        _serialize_comment(
            comment,
            current_user_id=current_user.id,
            post_author_id=post.author_user_id,
            is_moderator=is_mod,
        )
        for comment in sorted(post.comments, key=lambda c: c.created_at)
    ]


async def create_feed_post_comment(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    current_user: User,
    member: WorkspaceMember,
    req: ProfileFeedCommentCreateRequest,
) -> ProfileFeedCommentResponse:
    post = await _load_post_or_404(
        session, workspace_id, post_id, viewer_user_id=current_user.id
    )
    cleaned = req.content.strip()
    if not cleaned:
        raise AppException(
            message="O comentário não pode ficar em branco.",
            status_code=400,
            code="EMPTY_COMMENT",
        )
    comment = ProfileFeedComment(
        workspace_id=workspace_id,
        post_id=post.id,
        author_user_id=current_user.id,
        content=cleaned,
    )
    session.add(comment)
    await session.commit()
    await session.refresh(comment)
    loaded = await session.scalar(
        select(ProfileFeedComment)
        .options(selectinload(ProfileFeedComment.author))
        .where(ProfileFeedComment.id == comment.id)
    )
    assert loaded is not None
    return _serialize_comment(
        loaded,
        current_user_id=current_user.id,
        post_author_id=post.author_user_id,
        is_moderator=_is_moderator(member),
    )


async def delete_feed_post_comment(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    comment_id: uuid.UUID,
    current_user: User,
    member: WorkspaceMember,
) -> None:
    post = await _load_post_or_404(
        session, workspace_id, post_id, viewer_user_id=current_user.id
    )
    comment = await session.scalar(
        select(ProfileFeedComment).where(
            ProfileFeedComment.id == comment_id,
            ProfileFeedComment.post_id == post.id,
            ProfileFeedComment.workspace_id == workspace_id,
        )
    )
    if comment is None:
        raise NotFoundException(message="Comentário não encontrado.")

    is_mod = _is_moderator(member)
    can_del = (
        comment.author_user_id == current_user.id
        or post.author_user_id == current_user.id
        or is_mod
    )
    if not can_del:
        raise ForbiddenException(message="Sem permissão para excluir este comentário.")

    await session.delete(comment)
    await session.commit()
