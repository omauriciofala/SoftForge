import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.ai_chat.schemas import (
    AiConversationCreateRequest,
    AiConversationDetailResponse,
    AiConversationSummaryResponse,
    AiConversationUpdateRequest,
    AiMessageResponse,
    AiProviderConfigUpsertRequest,
    AiSendMessageRequest,
    AiSendMessageResponse,
    AiSettingsOverviewResponse,
    AiTestConnectionRequest,
    AiTestConnectionResponse,
)
from src.slices.ai_chat.service import (
    create_conversation,
    delete_conversation,
    delete_user_ai_override,
    get_ai_settings_overview,
    get_conversation_detail,
    list_conversations,
    prepare_stream_chat,
    send_chat_message,
    stream_chat_message,
    test_ai_provider_connection,
    update_conversation_title,
    upsert_ai_provider_config,
)
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(
    prefix="/workspaces/{workspace_id}/ai-chat",
    tags=["Dashboard de Produtividade & Chat de IA"],
)


@router.get(
    "/settings",
    response_model=AiSettingsOverviewResponse,
    summary="Obter configuração de conexão de IA (Workspace + Override Pessoal)",
    description="Retorna o estado da Chave de API Global do Workspace e da Chave Pessoal do Usuário (mascaradas).",
)
async def get_settings(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiSettingsOverviewResponse:
    return await get_ai_settings_overview(
        session=session,
        workspace_id=workspace_id,
        user_id=current_user.id,
    )


@router.put(
    "/settings/workspace",
    response_model=AiSettingsOverviewResponse,
    summary="Salvar conexão de IA Global do Workspace",
    description="Configura o provedor, modelo e Chave de API compartilhados com todo o Workspace. Requer Admin.",
)
async def update_workspace_settings(
    workspace_id: uuid.UUID,
    req: AiProviderConfigUpsertRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiSettingsOverviewResponse:
    await upsert_ai_provider_config(
        session=session,
        workspace_id=workspace_id,
        target_user_id=None,
        req=req,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
    )
    return await get_ai_settings_overview(
        session=session,
        workspace_id=workspace_id,
        user_id=current_user.id,
    )


@router.put(
    "/settings/me",
    response_model=AiSettingsOverviewResponse,
    summary="Salvar conexão de IA Pessoal do Usuário (Override da Sessão)",
    description="Configura uma Chave de API/modelo individual que sobrescreve o padrão do Workspace apenas para o usuário autenticado.",
)
async def update_user_settings(
    workspace_id: uuid.UUID,
    req: AiProviderConfigUpsertRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiSettingsOverviewResponse:
    await upsert_ai_provider_config(
        session=session,
        workspace_id=workspace_id,
        target_user_id=current_user.id,
        req=req,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
    )
    return await get_ai_settings_overview(
        session=session,
        workspace_id=workspace_id,
        user_id=current_user.id,
    )


@router.delete(
    "/settings/me",
    response_model=AiSettingsOverviewResponse,
    summary="Remover override pessoal de IA e voltar ao padrão do Workspace",
    description="Exclui a configuração individual de IA do usuário para que sua sessão volte a herdar a conexão Global do Workspace.",
)
async def clear_user_settings(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiSettingsOverviewResponse:
    await delete_user_ai_override(
        session=session,
        workspace_id=workspace_id,
        user_id=current_user.id,
    )
    return await get_ai_settings_overview(
        session=session,
        workspace_id=workspace_id,
        user_id=current_user.id,
    )


@router.post(
    "/test-connection",
    response_model=AiTestConnectionResponse,
    summary="Testar conectividade com o provedor de IA",
    description="Valida em tempo real a Chave de API e o modelo informados (ou já salvos no banco).",
)
async def test_connection(
    workspace_id: uuid.UUID,
    req: AiTestConnectionRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiTestConnectionResponse:
    return await test_ai_provider_connection(
        session=session,
        workspace_id=workspace_id,
        user_id=current_user.id,
        req=req,
    )


@router.get(
    "/conversations",
    response_model=list[AiConversationSummaryResponse],
    summary="Listar conversas de IA do usuário no Workspace",
)
async def get_conversations(
    workspace_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    dev_task_id: uuid.UUID | None = Query(default=None, description="Filtrar conversas vinculadas a uma DevTask"),
    include_task_conversations: bool = Query(default=False, description="Incluir conversas de entrevistas de tarefas na listagem geral"),
) -> list[AiConversationSummaryResponse]:
    items = await list_conversations(
        session=session,
        workspace_id=workspace_id,
        user_id=current_user.id,
        dev_task_id=dev_task_id,
        include_task_conversations=include_task_conversations,
    )
    return [AiConversationSummaryResponse.model_validate(i) for i in items]


@router.post(
    "/conversations",
    response_model=AiConversationDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar nova conversa de IA",
)
async def create_new_conversation(
    workspace_id: uuid.UUID,
    req: AiConversationCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiConversationDetailResponse:
    conv = await create_conversation(
        session=session,
        workspace_id=workspace_id,
        user_id=current_user.id,
        title=req.title,
        dev_task_id=req.dev_task_id,
        assistant_id=req.assistant_id,
        provider_connection_id=req.provider_connection_id,
        model=req.model,
    )
    return AiConversationDetailResponse(
        id=conv.id,
        workspace_id=conv.workspace_id,
        user_id=conv.user_id,
        title=conv.title,
        dev_task_id=conv.dev_task_id,
        assistant_id=conv.assistant_id,
        provider_connection_id=conv.provider_connection_id,
        provider=conv.provider,
        model=conv.model,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[],
    )


@router.get(
    "/conversations/{conversation_id}",
    response_model=AiConversationDetailResponse,
    summary="Obter conversa e histórico de mensagens",
)
async def get_conversation(
    workspace_id: uuid.UUID,
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiConversationDetailResponse:
    conv = await get_conversation_detail(
        session=session,
        conversation_id=conversation_id,
        workspace_id=workspace_id,
        user_id=current_user.id,
    )
    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversa não encontrada.",
        )
    return AiConversationDetailResponse.model_validate(conv)


@router.patch(
    "/conversations/{conversation_id}",
    response_model=AiConversationSummaryResponse,
    summary="Renomear conversa de IA",
)
async def rename_conversation(
    workspace_id: uuid.UUID,
    conversation_id: uuid.UUID,
    req: AiConversationUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiConversationSummaryResponse:
    conv = await update_conversation_title(
        session=session,
        conversation_id=conversation_id,
        workspace_id=workspace_id,
        user_id=current_user.id,
        title=req.title,
    )
    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversa não encontrada.",
        )
    return AiConversationSummaryResponse.model_validate(conv)


@router.delete(
    "/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir conversa de IA",
)
async def remove_conversation(
    workspace_id: uuid.UUID,
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    deleted = await delete_conversation(
        session=session,
        conversation_id=conversation_id,
        workspace_id=workspace_id,
        user_id=current_user.id,
    )
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversa não encontrada.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=AiSendMessageResponse,
    summary="Enviar mensagem ao Chat de IA e receber resposta do modelo configurado",
)
async def post_message(
    workspace_id: uuid.UUID,
    conversation_id: uuid.UUID,
    req: AiSendMessageRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AiSendMessageResponse:
    conv, user_msg, assistant_msg, active_source, sources = await send_chat_message(
        session=session,
        conversation_id=conversation_id,
        workspace_id=workspace_id,
        user_id=current_user.id,
        content=req.content,
        use_knowledge_rag=req.use_knowledge_rag,
        assistant_id=req.assistant_id,
        provider_connection_id=req.provider_connection_id,
        model_override=req.model_override,
    )
    return AiSendMessageResponse(
        conversation=AiConversationSummaryResponse.model_validate(conv),
        user_message=AiMessageResponse.model_validate(user_msg),
        assistant_message=AiMessageResponse.model_validate(assistant_msg),
        active_source=active_source,
        knowledge_sources=sources,
    )


@router.post(
    "/conversations/{conversation_id}/messages/stream",
    summary="Enviar mensagem ao Chat de IA com streaming em tempo real (SSE)",
)
async def post_message_stream(
    workspace_id: uuid.UUID,
    conversation_id: uuid.UUID,
    req: AiSendMessageRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    _member: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> StreamingResponse:
    prepared = await prepare_stream_chat(
        session=session,
        conversation_id=conversation_id,
        workspace_id=workspace_id,
        user_id=current_user.id,
        content=req.content,
        use_knowledge_rag=req.use_knowledge_rag,
        assistant_id=req.assistant_id,
        provider_connection_id=req.provider_connection_id,
        model_override=req.model_override,
    )
    return StreamingResponse(
        stream_chat_message(
            session=session,
            workspace_id=workspace_id,
            user_id=current_user.id,
            prepared=prepared,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
