import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.profile.schemas import (
    ProfileFeedAttachmentUploadResponse,
    ProfileFeedCommentCreateRequest,
    ProfileFeedCommentResponse,
    ProfileFeedLikeToggleResponse,
    ProfileFeedPostCreateRequest,
    ProfileFeedPostResponse,
    ProfileFeedPostUpdateRequest,
    ProfileFeedResponse,
)
from src.slices.profile.service import (
    create_feed_post,
    create_feed_post_comment,
    delete_feed_post,
    delete_feed_post_comment,
    list_feed_post_comments,
    list_profile_feed,
    toggle_feed_post_like,
    update_feed_post,
    upload_feed_attachment,
)
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(
    prefix="/workspaces/{workspace_id}/profile",
    tags=["Minha Conta & Perfil"],
)


@router.get(
    "/feed",
    response_model=ProfileFeedResponse,
    summary="Listar Meu Feed híbrido (publicações e atividades no workspace)",
    description=(
        "Retorna a linha do tempo híbrida de publicações e atividades de auditoria do usuário "
        "autenticado ou publicações visíveis ao workspace de outro membro (para futura Intranet)."
    ),
)
async def get_profile_feed(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    source: Literal["all", "posts", "activity"] = Query("all"),
    user_id: uuid.UUID | None = Query(None, description="Usuário alvo (padrão: usuário autenticado)"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
) -> ProfileFeedResponse:
    return await list_profile_feed(
        session=session,
        workspace_id=workspace_id,
        current_user=current_user,
        viewer_member=member,
        source=source,
        target_user_id=user_id,
        page=page,
        page_size=page_size,
    )


@router.post(
    "/feed/attachments",
    response_model=ProfileFeedAttachmentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Enviar imagem ou anexo seguro para publicação no Meu Feed",
)
async def upload_profile_feed_attachment(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    file: UploadFile = File(...),
) -> ProfileFeedAttachmentUploadResponse:
    return await upload_feed_attachment(
        session=session,
        workspace_id=workspace_id,
        current_user=current_user,
        file=file,
    )


@router.post(
    "/feed/posts",
    response_model=ProfileFeedPostResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar publicação no Meu Feed",
)
async def create_profile_feed_post(
    workspace_id: uuid.UUID,
    req: ProfileFeedPostCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ProfileFeedPostResponse:
    return await create_feed_post(
        session=session,
        workspace_id=workspace_id,
        current_user=current_user,
        member=member,
        req=req,
    )


@router.patch(
    "/feed/posts/{post_id}",
    response_model=ProfileFeedPostResponse,
    summary="Editar publicação própria no Meu Feed",
)
async def patch_profile_feed_post(
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    req: ProfileFeedPostUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ProfileFeedPostResponse:
    return await update_feed_post(
        session=session,
        workspace_id=workspace_id,
        post_id=post_id,
        current_user=current_user,
        member=member,
        req=req,
    )


@router.delete(
    "/feed/posts/{post_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir publicação do Meu Feed",
)
async def remove_profile_feed_post(
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    await delete_feed_post(
        session=session,
        workspace_id=workspace_id,
        post_id=post_id,
        current_user=current_user,
        member=member,
    )


@router.post(
    "/feed/posts/{post_id}/like",
    response_model=ProfileFeedLikeToggleResponse,
    summary="Alternar curtida em uma publicação do Meu Feed",
)
async def toggle_like_profile_feed_post(
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ProfileFeedLikeToggleResponse:
    return await toggle_feed_post_like(
        session=session,
        workspace_id=workspace_id,
        post_id=post_id,
        current_user=current_user,
    )


@router.get(
    "/feed/posts/{post_id}/comments",
    response_model=list[ProfileFeedCommentResponse],
    summary="Listar comentários de uma publicação",
)
async def get_profile_feed_post_comments(
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[ProfileFeedCommentResponse]:
    return await list_feed_post_comments(
        session=session,
        workspace_id=workspace_id,
        post_id=post_id,
        current_user=current_user,
        member=member,
    )


@router.post(
    "/feed/posts/{post_id}/comments",
    response_model=ProfileFeedCommentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Adicionar comentário em uma publicação do Meu Feed",
)
async def add_profile_feed_post_comment(
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    req: ProfileFeedCommentCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ProfileFeedCommentResponse:
    return await create_feed_post_comment(
        session=session,
        workspace_id=workspace_id,
        post_id=post_id,
        current_user=current_user,
        member=member,
        req=req,
    )


@router.delete(
    "/feed/posts/{post_id}/comments/{comment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir comentário de uma publicação",
)
async def remove_profile_feed_post_comment(
    workspace_id: uuid.UUID,
    post_id: uuid.UUID,
    comment_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    await delete_feed_post_comment(
        session=session,
        workspace_id=workspace_id,
        post_id=post_id,
        comment_id=comment_id,
        current_user=current_user,
        member=member,
    )
