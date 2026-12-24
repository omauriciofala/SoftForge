import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Header, Path, Query, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import src.core.database as core_db
from src.core.database import get_db
from src.core.errors import ForbiddenException
from src.core.ratelimit import check_rate_limit
from src.slices.apikeys.dependencies import get_current_api_key
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.conversa.calls_service import (
    accept_call,
    confirm_call_offer_and_request_handoff,
    create_call_offer,
    end_call,
    exchange_call_sdp,
    get_voice_calls_diagnostics,
    list_calls,
    mute_call,
    reconcile_orphaned_calls,
    reject_call,
    start_outbound_call,
)
from src.slices.conversa.events_bus import subscribe_conversa_events
from src.slices.conversa.schemas import (
    ConversaAgentConfigResponse,
    ConversaAgentConfigUpdate,
    ConversaAutoResolveResponse,
    ConversaBookingCreate,
    ConversaBookingResponse,
    ConversaBookingUpdate,
    ConversaCallAcceptRequest,
    ConversaCallActionResponse,
    ConversaCallDiagnosticsResponse,
    ConversaCallEndRequest,
    ConversaCallMuteRequest,
    ConversaCallOfferConfirmRequest,
    ConversaCallOfferCreateRequest,
    ConversaCallOfferResponse,
    ConversaCallOutboundRequest,
    ConversaCallReconcileResponse,
    ConversaCallResponse,
    ConversaCallSDPRequest,
    ConversaCapiEventCreate,
    ConversaCapiEventResponse,
    ConversaChannelCreate,
    ConversaChannelResponse,
    ConversaChannelUpdate,
    ConversaContactCreate,
    ConversaContactFichaPatch,
    ConversaContactResponse,
    ConversaContactUpdate,
    ConversaFavoriteContactItemResponse,
    ConversaFavoriteFolderAssignItemRequest,
    ConversaFavoriteFolderCreate,
    ConversaFavoriteFolderResponse,
    ConversaFavoriteFolderUpdate,
    ConversaForwardMessagesRequest,
    ConversaForwardMessagesResponse,
    ConversaGroupAddParticipantsRequest,
    ConversaGroupAddParticipantsResponse,
    ConversaGroupCreate,
    ConversaGroupMessageCreate,
    ConversaGroupMessageResponse,
    ConversaGroupOpenDirectChatRequest,
    ConversaGroupParticipantResponse,
    ConversaGroupResponse,
    ConversaGroupUpdate,
    ConversaGroupWhatsAppCreate,
    ConversaInboundMessageIngest,
    ConversaLabRunResponse,
    ConversaLabSimulationRequest,
    ConversaLeadCreate,
    ConversaLeadResponse,
    ConversaLeadStageMoveRequest,
    ConversaLeadUpdate,
    ConversaMessageByRefResponse,
    ConversaMessageDetailsUpdate,
    ConversaMessageReactionRequest,
    ConversaMessageReactionResponse,
    ConversaMessageTemplateCreate,
    ConversaMessageTemplateResponse,
    ConversaMessageTemplateUpdate,
    ConversaMetaDiscoverRequest,
    ConversaPersonLookupItem,
    ConversaResultsSummaryResponse,
    ConversaSidebarSummaryResponse,
    ConversaSocialInteractionCreate,
    ConversaSocialInteractionResponse,
    ConversaSocialPostCreate,
    ConversaSocialPostResponse,
    ConversaSocialReplyRequest,
    ConversaSocialStatusUpdate,
    ConversaStickerFavoriteStateResponse,
    ConversaStickerFromFileCreate,
    ConversaStickerItemResponse,
    ConversaStickerLibraryResponse,
    ConversaStickerPackCreate,
    ConversaStickerPackResponse,
    ConversaStickerPackUpdate,
    ConversaStickerUpdate,
    ConversaTemplateCreate,
    ConversaTemplateResponse,
    ConversaTemplateUpdate,
    ConversaThreadCreate,
    ConversaThreadMessageCreate,
    ConversaThreadMessageResponse,
    ConversaThreadResponse,
    ConversaThreadUpdate,
    ConversaTranscribeAudioRequest,
    WhatsAppNumberCheckRequest,
    WhatsAppNumberCheckResponse,
)
from src.slices.conversa.service import (
    add_group_participants,
    add_stored_file_to_sticker_pack,
    assign_item_to_favorite_folder,
    auto_resolve_inactive_conversations,
    check_whatsapp_numbers,
    clear_inactivity_sweep_cache,
    create_booking,
    create_capi_event,
    create_channel,
    create_contact,
    create_favorite_folder,
    create_group,
    create_group_message,
    create_lead,
    create_message_template,
    create_or_get_thread,
    create_social_interaction,
    create_social_post,
    create_sticker_pack,
    create_template,
    create_whatsapp_group,
    delete_booking,
    delete_channel,
    delete_contact,
    delete_favorite_folder,
    delete_lead,
    delete_message_template,
    delete_sticker,
    delete_sticker_pack,
    delete_template,
    discover_meta_channels,
    forward_conversa_messages,
    get_contact_by_id,
    get_conversa_sidebar_summary,
    get_message_by_ref,
    get_or_create_agent_config,
    get_results_summary,
    get_sticker_library,
    get_thread_by_ref,
    ingest_inbound_message,
    list_bookings,
    list_capi_events,
    list_channels,
    list_contact_threads,
    list_contacts,
    list_favorite_folder_contacts,
    list_favorite_folders,
    list_group_messages,
    list_group_participants,
    list_groups,
    list_lab_runs,
    list_leads,
    list_message_templates,
    list_social_interactions,
    list_social_posts,
    list_sticker_packs,
    list_templates,
    list_thread_messages,
    list_threads,
    move_lead_stage,
    open_direct_chat_from_group,
    patch_contact_ficha,
    react_to_group_message,
    react_to_thread_message,
    remove_item_from_favorite_folder,
    reply_to_social_interaction,
    reset_message_template,
    run_lab_simulation,
    search_persons_for_contact_link,
    send_thread_message,
    set_sticker_favorite,
    sync_channel_connection,
    transcribe_group_audio_message,
    transcribe_thread_audio_message,
    update_agent_config,
    update_booking,
    update_channel,
    update_contact,
    update_favorite_folder,
    update_group,
    update_group_message_details,
    update_lead,
    update_message_template,
    update_social_interaction_status,
    update_sticker,
    update_sticker_pack,
    update_template,
    update_thread,
    update_thread_message_details,
    upload_stickers_to_pack,
)
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(tags=["Conversa CRM"])


# =========================================================================
# 1. Canais & Conexões (`/workspaces/{workspace_id}/conversa/channels`)
# =========================================================================


@router.get(
    "/workspaces/{workspace_id}/conversa/channels",
    response_model=list[ConversaChannelResponse],
    summary="Listar conexões multicanal do App Conversa",
)
async def get_channels_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    channel_type: str | None = Query(default=None),
) -> list[ConversaChannelResponse]:
    _ = membership
    items = await list_channels(session, workspace_id, channel_type)
    return [ConversaChannelResponse.model_validate(i) for i in items]


@router.post(
    "/workspaces/{workspace_id}/conversa/channels",
    response_model=ConversaChannelResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastrar conexão de canal (WhatsApp Gateway, WhatsApp Cloud, IG, Messenger, GBP)",
)
async def create_channel_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaChannelCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaChannelResponse:
    _ = membership
    item = await create_channel(session, workspace_id, req)
    return ConversaChannelResponse.model_validate(item)


@router.patch(
    "/workspaces/{workspace_id}/conversa/channels/{channel_id}",
    response_model=ConversaChannelResponse,
    summary="Atualizar conexão de canal do App Conversa",
)
async def update_channel_endpoint(
    workspace_id: uuid.UUID,
    channel_id: uuid.UUID,
    req: ConversaChannelUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaChannelResponse:
    _ = membership
    item = await update_channel(session, workspace_id, channel_id, req)
    return ConversaChannelResponse.model_validate(item)


@router.delete(
    "/workspaces/{workspace_id}/conversa/channels/{channel_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remover conexão de canal do App Conversa",
)
async def delete_channel_endpoint(
    workspace_id: uuid.UUID,
    channel_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_channel(session, workspace_id, channel_id)


@router.post(
    "/workspaces/{workspace_id}/conversa/channels/meta-discover",
    summary="Descobrir automaticamente Páginas do Facebook e Contas Instagram Business via Meta Graph API",
    status_code=status.HTTP_200_OK,
)
async def discover_meta_channels_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaMetaDiscoverRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, object]:
    _ = membership
    return await discover_meta_channels(
        session,
        workspace_id,
        req.user_access_token,
        req.channel_types,
    )


@router.post(
    "/workspaces/{workspace_id}/conversa/channels/{channel_id}/sync",
    summary="Sincronizar conversas e interações de uma conexão de canal",
    status_code=status.HTTP_200_OK,
)
async def sync_channel_endpoint(
    workspace_id: uuid.UUID,
    channel_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, object]:
    _ = membership
    return await sync_channel_connection(session, workspace_id, channel_id)


# =========================================================================
# 2. Modelos HSM (`/workspaces/{workspace_id}/conversa/templates`)
# =========================================================================


@router.get(
    "/workspaces/{workspace_id}/conversa/templates",
    response_model=list[ConversaTemplateResponse],
    summary="Listar modelos HSM do App Conversa",
)
async def get_templates_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    status_filter: str | None = Query(default=None, alias="status"),
) -> list[ConversaTemplateResponse]:
    _ = membership
    items = await list_templates(session, workspace_id, status_filter)
    return [ConversaTemplateResponse.model_validate(i) for i in items]


@router.post(
    "/workspaces/{workspace_id}/conversa/templates",
    response_model=ConversaTemplateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar modelo HSM para envio fora da janela de 24h",
)
async def create_template_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaTemplateCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaTemplateResponse:
    _ = membership
    item = await create_template(session, workspace_id, req)
    return ConversaTemplateResponse.model_validate(item)


@router.patch(
    "/workspaces/{workspace_id}/conversa/templates/{template_id}",
    response_model=ConversaTemplateResponse,
    summary="Atualizar modelo HSM do App Conversa",
)
async def update_template_endpoint(
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
    req: ConversaTemplateUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaTemplateResponse:
    _ = membership
    item = await update_template(session, workspace_id, template_id, req)
    return ConversaTemplateResponse.model_validate(item)


@router.delete(
    "/workspaces/{workspace_id}/conversa/templates/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir modelo HSM do App Conversa",
)
async def delete_template_endpoint(
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_template(session, workspace_id, template_id)


# =========================================================================
# 3. Contatos (`/workspaces/{workspace_id}/conversa/contacts`)
# =========================================================================


@router.get(
    "/workspaces/{workspace_id}/conversa/contacts",
    response_model=list[ConversaContactResponse],
    summary="Listar contatos omnichannel do App Conversa",
)
async def get_contacts_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    channel: str | None = Query(default=None),
    source: str | None = Query(default=None),
    q: str | None = Query(default=None),
) -> list[ConversaContactResponse]:
    _ = membership
    items = await list_contacts(session, workspace_id, channel, source, q)
    return [ConversaContactResponse.model_validate(i) for i in items]


@router.post(
    "/workspaces/{workspace_id}/conversa/contacts",
    response_model=ConversaContactResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar contato omnichannel no App Conversa",
)
async def create_contact_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaContactCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaContactResponse:
    _ = membership
    item = await create_contact(session, workspace_id, req)
    return ConversaContactResponse.model_validate(item)


@router.get(
    "/workspaces/{workspace_id}/conversa/contacts/person-lookup",
    response_model=list[ConversaPersonLookupItem],
    summary="Buscar pessoas e organizações (/pes) sob demanda para vínculo com contato (mínimo 3 caracteres)",
)
async def search_persons_for_contact_link_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    q: str = Query(default=""),
    person_type: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
) -> list[ConversaPersonLookupItem]:
    _ = membership
    return await search_persons_for_contact_link(
        session, workspace_id, q=q, person_type=person_type, limit=limit
    )


@router.get(
    "/workspaces/{workspace_id}/conversa/contacts/{contact_id}",
    response_model=ConversaContactResponse,
    summary="Obter detalhes de um contato omnichannel pelo ID ou slug",
)
async def get_contact_by_id_endpoint(
    workspace_id: uuid.UUID,
    contact_id: str,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaContactResponse:
    _ = membership
    item = await get_contact_by_id(session, workspace_id, contact_id)
    return ConversaContactResponse.model_validate(item)


@router.get(
    "/workspaces/{workspace_id}/conversa/contacts/{contact_id}/threads",
    response_model=list[ConversaThreadResponse],
    summary="Listar histórico de todas as sessões de conversa (encerradas e em andamento) de um contato",
)
async def get_contact_threads_endpoint(
    workspace_id: uuid.UUID,
    contact_id: str,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[ConversaThreadResponse]:
    _ = membership
    return await list_contact_threads(session, workspace_id, contact_id)


@router.patch(
    "/workspaces/{workspace_id}/conversa/contacts/{contact_id}",
    response_model=ConversaContactResponse,
    summary="Atualizar contato (congela name_source='manual' ao editar nome)",
)
async def update_contact_endpoint(
    workspace_id: uuid.UUID,
    contact_id: uuid.UUID,
    req: ConversaContactUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaContactResponse:
    _ = membership
    item = await update_contact(session, workspace_id, contact_id, req)
    return ConversaContactResponse.model_validate(item)


@router.put(
    "/workspaces/{workspace_id}/conversa/contacts/{contact_id}/ficha",
    response_model=ConversaContactResponse,
    summary="Merge campo a campo na ficha de qualificação do contato (null remove chave)",
)
async def patch_contact_ficha_endpoint(
    workspace_id: uuid.UUID,
    contact_id: uuid.UUID,
    req: ConversaContactFichaPatch,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaContactResponse:
    _ = membership
    item = await patch_contact_ficha(session, workspace_id, contact_id, req)
    return ConversaContactResponse.model_validate(item)


@router.delete(
    "/workspaces/{workspace_id}/conversa/contacts/{contact_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remover contato do App Conversa",
)
async def delete_contact_endpoint(
    workspace_id: uuid.UUID,
    contact_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_contact(session, workspace_id, contact_id)


# =========================================================================
# 4. Caixa de Entrada 1:1 (`/workspaces/{workspace_id}/conversa/threads`)
# =========================================================================


@router.get(
    "/workspaces/{workspace_id}/conversa/threads",
    response_model=list[ConversaThreadResponse],
    summary="Listar conversas da Caixa de Entrada 1:1 do App Conversa",
)
async def get_threads_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    channel: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    include_tests: bool = Query(default=False),
    contact_id: uuid.UUID | None = Query(default=None),
    q: str | None = Query(default=None),
) -> list[ConversaThreadResponse]:
    _ = membership
    return await list_threads(
        session,
        workspace_id,
        channel,
        status_filter,
        include_tests,
        contact_id=contact_id,
        q=q,
    )


@router.post(
    "/workspaces/{workspace_id}/conversa/threads",
    response_model=ConversaThreadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Abrir ou obter conversa 1:1 para um contato",
)
async def create_thread_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaThreadCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaThreadResponse:
    _ = membership
    return await create_or_get_thread(session, workspace_id, req)


@router.get(
    "/workspaces/{workspace_id}/conversa/threads/by-ref/{code_or_id}",
    response_model=ConversaThreadResponse,
    summary="Obter conversa pelo código curto CNV-XXXX ou UUID (Página Isolada de Auditoria)",
)
async def get_thread_by_ref_endpoint(
    workspace_id: uuid.UUID,
    code_or_id: Annotated[str, Path(min_length=1, max_length=64)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaThreadResponse:
    _ = membership
    return await get_thread_by_ref(session, workspace_id, code_or_id)


@router.get(
    "/workspaces/{workspace_id}/conversa/messages/by-ref/{code_or_id}",
    response_model=ConversaMessageByRefResponse,
    summary="Obter mensagem 1:1 ou de grupo pelo código curto MSG-XXXXXX ou UUID",
)
async def get_message_by_ref_endpoint(
    workspace_id: uuid.UUID,
    code_or_id: Annotated[str, Path(min_length=1, max_length=64)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaMessageByRefResponse:
    _ = membership
    return await get_message_by_ref(session, workspace_id, code_or_id)


@router.patch(
    "/workspaces/{workspace_id}/conversa/threads/{thread_id}",
    response_model=ConversaThreadResponse,
    summary="Atualizar status, pausa de IA ou leitura de uma conversa",
)
async def update_thread_endpoint(
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    req: ConversaThreadUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaThreadResponse:
    _ = membership
    return await update_thread(session, workspace_id, thread_id, req)


@router.get(
    "/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages",
    response_model=list[ConversaThreadMessageResponse],
    summary="Listar histórico de mensagens de uma conversa 1:1",
)
async def get_thread_messages_endpoint(
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    q: str | None = Query(default=None),
) -> list[ConversaThreadMessageResponse]:
    _ = membership
    items = await list_thread_messages(session, workspace_id, thread_id, q=q)
    return [ConversaThreadMessageResponse.model_validate(m) for m in items]


@router.post(
    "/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages",
    response_model=ConversaThreadMessageResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Enviar mensagem na conversa (com guarda de Janela de 24h)",
)
async def send_thread_message_endpoint(
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    req: ConversaThreadMessageCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaThreadMessageResponse:
    msg = await send_thread_message(
        session,
        workspace_id,
        thread_id,
        req,
        sender_user_id=membership.user_id if membership else None,
    )
    return ConversaThreadMessageResponse.model_validate(msg)


@router.patch(
    "/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages/{message_id}",
    response_model=ConversaThreadMessageResponse,
    summary="Atualizar legenda e metadados de uma mensagem/mídia na conversa",
)
async def update_thread_message_details_endpoint(
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    message_id: uuid.UUID,
    req: ConversaMessageDetailsUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaThreadMessageResponse:
    _ = membership
    msg = await update_thread_message_details(session, workspace_id, thread_id, message_id, req)
    return ConversaThreadMessageResponse.model_validate(msg)


@router.post(
    "/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages/{message_id}/transcribe",
    response_model=ConversaThreadMessageResponse,
    summary="Transcrever áudio sob demanda na Caixa de Entrada 1:1",
)
async def transcribe_thread_audio_endpoint(
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    message_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    req: ConversaTranscribeAudioRequest | None = None,
) -> ConversaThreadMessageResponse:
    msg = await transcribe_thread_audio_message(
        session,
        workspace_id,
        thread_id,
        message_id,
        user_id=membership.user_id if membership else None,
        req=req,
    )
    return ConversaThreadMessageResponse.model_validate(msg)


@router.post(
    "/workspaces/{workspace_id}/conversa/messages/forward",
    response_model=ConversaForwardMessagesResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Encaminhar mídias, arquivos, álbuns ou mensagens para múltiplos destinos",
)
async def forward_conversa_messages_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaForwardMessagesRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaForwardMessagesResponse:
    _ = membership
    return await forward_conversa_messages(
        session=session,
        workspace_id=workspace_id,
        req=req,
        sender_user_id=current_user.id,
    )


@router.post(
    "/workspaces/{workspace_id}/conversa/inbound",
    response_model=ConversaThreadMessageResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Ingerir mensagem inbound de cliente (abre/renova janela de 24h)",
)
async def ingest_inbound_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaInboundMessageIngest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaThreadMessageResponse:
    _ = membership
    msg = await ingest_inbound_message(session, workspace_id, req)
    return ConversaThreadMessageResponse.model_validate(msg)


# =========================================================================
# 5. Grupos de WhatsApp (`/workspaces/{workspace_id}/conversa/groups`)
# =========================================================================


@router.get(
    "/workspaces/{workspace_id}/conversa/groups",
    response_model=list[ConversaGroupResponse],
    summary="Listar grupos de WhatsApp do App Conversa",
)
async def get_groups_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    instance_name: str | None = Query(default=None),
    monitored_only: bool = Query(default=False),
    q: str | None = Query(default=None),
    favorite_folder_id: str | None = Query(default=None),
    include_favorites: bool = Query(default=False),
) -> list[ConversaGroupResponse]:
    _ = membership
    items = await list_groups(
        session,
        workspace_id,
        instance_name,
        monitored_only,
        q=q,
        favorite_folder_id=favorite_folder_id,
        include_favorites=include_favorites,
    )
    return [ConversaGroupResponse.model_validate(g) for g in items]


@router.post(
    "/workspaces/{workspace_id}/conversa/groups",
    response_model=ConversaGroupResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastrar grupo de WhatsApp para monitoramento",
)
async def create_group_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaGroupCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaGroupResponse:
    _ = membership
    item = await create_group(session, workspace_id, req)
    return ConversaGroupResponse.model_validate(item)


@router.patch(
    "/workspaces/{workspace_id}/conversa/groups/{group_id}",
    response_model=ConversaGroupResponse,
    summary="Atualizar grupo de WhatsApp (monitoramento, assunto, leitura)",
)
async def update_group_endpoint(
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    req: ConversaGroupUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaGroupResponse:
    _ = membership
    item = await update_group(session, workspace_id, group_id, req)
    return ConversaGroupResponse.model_validate(item)


@router.get(
    "/workspaces/{workspace_id}/conversa/groups/{group_id}/participants",
    response_model=list[ConversaGroupParticipantResponse],
    summary="Listar participantes de um grupo de WhatsApp para menções (@) e Ficha",
)
async def get_group_participants_endpoint(
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[ConversaGroupParticipantResponse]:
    _ = membership
    return await list_group_participants(session, workspace_id, group_id)


@router.post(
    "/workspaces/{workspace_id}/conversa/whatsapp/check-numbers",
    response_model=WhatsAppNumberCheckResponse,
    summary="Verificar silenciosamente se contatos possuem WhatsApp ativo (IsOnWhatsApp)",
)
async def check_whatsapp_numbers_endpoint(
    workspace_id: uuid.UUID,
    req: WhatsAppNumberCheckRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WhatsAppNumberCheckResponse:
    _ = membership
    return await check_whatsapp_numbers(session, workspace_id, req)


@router.post(
    "/workspaces/{workspace_id}/conversa/groups/create-whatsapp",
    response_model=ConversaGroupResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar grupo real no WhatsApp validando participantes via IsOnWhatsApp",
)
async def create_whatsapp_group_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaGroupWhatsAppCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaGroupResponse:
    _ = membership
    item = await create_whatsapp_group(session, workspace_id, req)
    return ConversaGroupResponse.model_validate(item)


@router.post(
    "/workspaces/{workspace_id}/conversa/groups/{group_id}/participants",
    response_model=ConversaGroupAddParticipantsResponse,
    summary="Adicionar participantes validados com WhatsApp a um grupo existente",
)
async def add_group_participants_endpoint(
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    req: ConversaGroupAddParticipantsRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaGroupAddParticipantsResponse:
    _ = membership
    return await add_group_participants(session, workspace_id, group_id, req)


@router.post(
    "/workspaces/{workspace_id}/conversa/groups/{group_id}/open-direct-chat",
    response_model=ConversaThreadResponse,
    status_code=status.HTTP_200_OK,
    summary="Abrir ou reutilizar conversa 1:1 com remetente de um grupo de WhatsApp",
)
async def open_group_sender_direct_chat_endpoint(
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    req: ConversaGroupOpenDirectChatRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaThreadResponse:
    _ = membership
    return await open_direct_chat_from_group(session, workspace_id, group_id, req)


@router.get(
    "/workspaces/{workspace_id}/conversa/groups/{group_id}/messages",
    response_model=list[ConversaGroupMessageResponse],
    summary="Listar mensagens de um grupo de WhatsApp",
)
async def get_group_messages_endpoint(
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    q: str | None = Query(default=None),
    limit: int | None = Query(default=None, ge=1, le=1000, description="Retorna só as N mensagens mais recentes"),
) -> list[ConversaGroupMessageResponse]:
    _ = membership
    items = await list_group_messages(session, workspace_id, group_id, q=q, limit=limit)
    return [ConversaGroupMessageResponse.model_validate(m) for m in items]


@router.post(
    "/workspaces/{workspace_id}/conversa/groups/{group_id}/messages",
    response_model=ConversaGroupMessageResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar ou enviar mensagem em um grupo de WhatsApp",
)
async def create_group_message_endpoint(
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    req: ConversaGroupMessageCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaGroupMessageResponse:
    msg = await create_group_message(
        session,
        workspace_id,
        group_id,
        req,
        sender_user_id=membership.user_id if membership else None,
    )
    return ConversaGroupMessageResponse.model_validate(msg)


@router.patch(
    "/workspaces/{workspace_id}/conversa/groups/{group_id}/messages/{message_id}",
    response_model=ConversaGroupMessageResponse,
    summary="Atualizar legenda e metadados de uma mensagem/mídia no grupo",
)
async def update_group_message_details_endpoint(
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    message_id: uuid.UUID,
    req: ConversaMessageDetailsUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaGroupMessageResponse:
    _ = membership
    msg = await update_group_message_details(session, workspace_id, group_id, message_id, req)
    return ConversaGroupMessageResponse.model_validate(msg)


@router.post(
    "/workspaces/{workspace_id}/conversa/groups/{group_id}/messages/{message_id}/transcribe",
    response_model=ConversaGroupMessageResponse,
    summary="Transcrever áudio sob demanda em Grupo de WhatsApp",
)
async def transcribe_group_audio_endpoint(
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    message_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    req: ConversaTranscribeAudioRequest | None = None,
) -> ConversaGroupMessageResponse:
    msg = await transcribe_group_audio_message(
        session,
        workspace_id,
        group_id,
        message_id,
        user_id=membership.user_id if membership else None,
        req=req,
    )
    return ConversaGroupMessageResponse.model_validate(msg)


# =========================================================================
# 6. Social & Google Meu Negócio (`/workspaces/{workspace_id}/conversa/social`)
# =========================================================================


@router.get(
    "/workspaces/{workspace_id}/conversa/social/posts",
    response_model=list[ConversaSocialPostResponse],
    summary="Listar publicações monitoradas (Instagram / Facebook)",
)
async def get_social_posts_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    platform: str | None = Query(default=None),
) -> list[ConversaSocialPostResponse]:
    _ = membership
    items = await list_social_posts(session, workspace_id, platform)
    return [ConversaSocialPostResponse.model_validate(p) for p in items]


@router.post(
    "/workspaces/{workspace_id}/conversa/social/posts",
    response_model=ConversaSocialPostResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar publicação social (Instagram / Facebook)",
)
async def create_social_post_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaSocialPostCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaSocialPostResponse:
    _ = membership
    item = await create_social_post(session, workspace_id, req)
    return ConversaSocialPostResponse.model_validate(item)


@router.get(
    "/workspaces/{workspace_id}/conversa/social/interactions",
    response_model=list[ConversaSocialInteractionResponse],
    summary="Listar comentários sociais (IG/FB) e avaliações (Google Meu Negócio)",
)
async def get_social_interactions_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    interaction_type: str | None = Query(default=None),
    platform: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
) -> list[ConversaSocialInteractionResponse]:
    _ = membership
    return await list_social_interactions(
        session, workspace_id, interaction_type, platform, status_filter
    )


@router.post(
    "/workspaces/{workspace_id}/conversa/social/interactions",
    response_model=ConversaSocialInteractionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar comentário (IG/FB) ou avaliação 1-5 estrelas (GBP)",
)
async def create_social_interaction_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaSocialInteractionCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaSocialInteractionResponse:
    _ = membership
    return await create_social_interaction(session, workspace_id, req)


@router.post(
    "/workspaces/{workspace_id}/conversa/social/interactions/{interaction_id}/reply",
    response_model=ConversaSocialInteractionResponse,
    summary="Responder comentário social ou avaliação do Google Meu Negócio",
)
async def reply_social_interaction_endpoint(
    workspace_id: uuid.UUID,
    interaction_id: uuid.UUID,
    req: ConversaSocialReplyRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaSocialInteractionResponse:
    _ = membership
    return await reply_to_social_interaction(
        session,
        workspace_id,
        interaction_id,
        req,
        replied_by=current_user.full_name or current_user.email,
    )


@router.patch(
    "/workspaces/{workspace_id}/conversa/social/interactions/{interaction_id}",
    response_model=ConversaSocialInteractionResponse,
    summary="Alterar status de comentário ou avaliação (pending, replied, archived)",
)
async def update_social_interaction_status_endpoint(
    workspace_id: uuid.UUID,
    interaction_id: uuid.UUID,
    req: ConversaSocialStatusUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaSocialInteractionResponse:
    _ = membership
    return await update_social_interaction_status(session, workspace_id, interaction_id, req)


# =========================================================================
# 7. Pipeline Kanban (`/workspaces/{workspace_id}/conversa/leads`) — Fase 3
# =========================================================================


@router.get(
    "/workspaces/{workspace_id}/conversa/leads",
    response_model=list[ConversaLeadResponse],
    summary="Listar Leads do Pipeline Kanban do App Conversa",
)
async def get_leads_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    stage: str | None = Query(default=None),
    include_tests: bool = Query(default=False),
) -> list[ConversaLeadResponse]:
    _ = membership
    return await list_leads(session, workspace_id, stage, include_tests)


@router.post(
    "/workspaces/{workspace_id}/conversa/leads",
    response_model=ConversaLeadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar card de Lead no Pipeline Kanban",
)
async def create_lead_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaLeadCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaLeadResponse:
    _ = membership
    return await create_lead(
        session,
        workspace_id,
        req,
        actor_name=current_user.full_name or current_user.email,
    )


@router.post(
    "/workspaces/{workspace_id}/conversa/leads/{lead_id}/move",
    response_model=ConversaLeadResponse,
    summary="Mover Lead de estágio no Kanban com registro auditável de transição",
)
async def move_lead_stage_endpoint(
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
    req: ConversaLeadStageMoveRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaLeadResponse:
    _ = membership
    return await move_lead_stage(
        session,
        workspace_id,
        lead_id,
        req,
        actor_name=current_user.full_name or current_user.email,
    )


@router.patch(
    "/workspaces/{workspace_id}/conversa/leads/{lead_id}",
    response_model=ConversaLeadResponse,
    summary="Atualizar dados de um Lead no Pipeline Kanban",
)
async def update_lead_endpoint(
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
    req: ConversaLeadUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaLeadResponse:
    _ = membership
    return await update_lead(session, workspace_id, lead_id, req)


@router.delete(
    "/workspaces/{workspace_id}/conversa/leads/{lead_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remover Lead do Pipeline Kanban",
)
async def delete_lead_endpoint(
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_lead(session, workspace_id, lead_id)


# =========================================================================
# 8. Agenda & Compromissos (`/workspaces/{workspace_id}/conversa/bookings`) — Fase 3
# =========================================================================


@router.get(
    "/workspaces/{workspace_id}/conversa/bookings",
    response_model=list[ConversaBookingResponse],
    summary="Listar compromissos da Agenda do App Conversa",
)
async def get_bookings_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    status_filter: str | None = Query(default=None, alias="status"),
    specialist_name: str | None = Query(default=None),
) -> list[ConversaBookingResponse]:
    _ = membership
    return await list_bookings(session, workspace_id, status_filter, specialist_name)


@router.post(
    "/workspaces/{workspace_id}/conversa/bookings",
    response_model=ConversaBookingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Agendar compromisso (com prevenção de double-booking por especialista)",
)
async def create_booking_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaBookingCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaBookingResponse:
    _ = membership
    return await create_booking(session, workspace_id, req)


@router.patch(
    "/workspaces/{workspace_id}/conversa/bookings/{booking_id}",
    response_model=ConversaBookingResponse,
    summary="Atualizar status ou horário de compromisso na Agenda",
)
async def update_booking_endpoint(
    workspace_id: uuid.UUID,
    booking_id: uuid.UUID,
    req: ConversaBookingUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaBookingResponse:
    _ = membership
    return await update_booking(session, workspace_id, booking_id, req)


@router.delete(
    "/workspaces/{workspace_id}/conversa/bookings/{booking_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remover compromisso da Agenda",
)
async def delete_booking_endpoint(
    workspace_id: uuid.UUID,
    booking_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_booking(session, workspace_id, booking_id)


# =========================================================================
# 9. Agente IA & Laboratório (`/workspaces/{workspace_id}/conversa/agent`) — Fase 3
# =========================================================================


@router.get(
    "/workspaces/{workspace_id}/conversa/agent/config",
    response_model=ConversaAgentConfigResponse,
    summary="Obter configuração do Agente IA de Atendimento do Workspace",
)
async def get_agent_config_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaAgentConfigResponse:
    _ = membership
    cfg = await get_or_create_agent_config(session, workspace_id)
    return ConversaAgentConfigResponse.model_validate(cfg)


@router.put(
    "/workspaces/{workspace_id}/conversa/agent/config",
    response_model=ConversaAgentConfigResponse,
    summary="Atualizar prompt, campos de qualificação, coalesce e Bot API do Agente IA",
)
async def update_agent_config_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaAgentConfigUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaAgentConfigResponse:
    _ = membership
    cfg = await update_agent_config(session, workspace_id, req)
    return ConversaAgentConfigResponse.model_validate(cfg)


@router.get(
    "/workspaces/{workspace_id}/conversa/agent/lab/runs",
    response_model=list[ConversaLabRunResponse],
    summary="Listar simulações do Laboratório de Testes do Agente IA (Juiz LLM)",
)
async def get_lab_runs_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[ConversaLabRunResponse]:
    _ = membership
    items = await list_lab_runs(session, workspace_id)
    return [ConversaLabRunResponse.model_validate(i) for i in items]


@router.post(
    "/workspaces/{workspace_id}/conversa/agent/lab/runs",
    response_model=ConversaLabRunResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Executar simulação com persona sintética (is_test=True) e avaliação por Juiz LLM",
)
async def run_lab_simulation_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaLabSimulationRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaLabRunResponse:
    _ = membership
    run = await run_lab_simulation(session, workspace_id, req)
    return ConversaLabRunResponse.model_validate(run)


# =========================================================================
# 10. Resultados & Meta Ads CAPI (`/workspaces/{workspace_id}/conversa/results`) — Fase 3
# =========================================================================


@router.get(
    "/workspaces/{workspace_id}/conversa/results/summary",
    response_model=ConversaResultsSummaryResponse,
    summary="Obter resumo consolidado de Funil, Performance IA e CAPI (exclui is_test=True)",
)
async def get_results_summary_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaResultsSummaryResponse:
    _ = membership
    return await get_results_summary(session, workspace_id)


@router.get(
    "/workspaces/{workspace_id}/conversa/results/capi-events",
    response_model=list[ConversaCapiEventResponse],
    summary="Listar eventos de conversão enviados para a Meta Conversions API (ctwa_clid)",
)
async def get_capi_events_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[ConversaCapiEventResponse]:
    _ = membership
    items = await list_capi_events(session, workspace_id)
    return [ConversaCapiEventResponse.model_validate(i) for i in items]


@router.post(
    "/workspaces/{workspace_id}/conversa/results/capi-events",
    response_model=ConversaCapiEventResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Disparar evento de conversão para a Meta Conversions API (Lead, Schedule, Purchase)",
)
async def create_capi_event_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaCapiEventCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaCapiEventResponse:
    _ = membership
    item = await create_capi_event(session, workspace_id, req)
    return ConversaCapiEventResponse.model_validate(item)


@router.post(
    "/workspaces/{workspace_id}/conversa/maintenance/auto-resolve-inactive",
    response_model=ConversaAutoResolveResponse,
    summary="Resolver automaticamente conversas e grupos sem interações além da janela de inatividade",
)
async def auto_resolve_inactive_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    inactivity_hours: int = Query(default=72, ge=1, le=8760),
) -> ConversaAutoResolveResponse:
    _ = membership
    clear_inactivity_sweep_cache(workspace_id)
    summary = await auto_resolve_inactive_conversations(
        session,
        workspace_id=workspace_id,
        inactivity_hours=inactivity_hours,
        commit=True,
    )
    return ConversaAutoResolveResponse(**summary)


# =========================================================================
# 5B. Pastas de Favoritos (`/workspaces/{workspace_id}/conversa/favorites`)
# =========================================================================


@router.get(
    "/workspaces/{workspace_id}/conversa/favorites/sidebar-summary",
    response_model=ConversaSidebarSummaryResponse,
    summary="Obter resumo de contadores não lidos da sidebar do Conversa e pastas de Favoritos",
)
async def get_conversa_sidebar_summary_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaSidebarSummaryResponse:
    _ = membership
    return await get_conversa_sidebar_summary(session, workspace_id)


@router.get(
    "/workspaces/{workspace_id}/conversa/favorites/folders",
    response_model=list[ConversaFavoriteFolderResponse],
    summary="Listar pastas de Favoritos compartilhadas do workspace",
)
async def list_favorite_folders_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[ConversaFavoriteFolderResponse]:
    _ = membership
    return await list_favorite_folders(session, workspace_id)


@router.post(
    "/workspaces/{workspace_id}/conversa/favorites/folders",
    response_model=ConversaFavoriteFolderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar pasta de Favoritos tipada (Grupos ou Contatos)",
)
async def create_favorite_folder_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaFavoriteFolderCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaFavoriteFolderResponse:
    _ = membership
    return await create_favorite_folder(session, workspace_id, req)


@router.patch(
    "/workspaces/{workspace_id}/conversa/favorites/folders/{folder_id}",
    response_model=ConversaFavoriteFolderResponse,
    summary="Renomear ou reordenar pasta de Favoritos",
)
async def update_favorite_folder_endpoint(
    workspace_id: uuid.UUID,
    folder_id: uuid.UUID,
    req: ConversaFavoriteFolderUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaFavoriteFolderResponse:
    _ = membership
    return await update_favorite_folder(session, workspace_id, folder_id, req)


@router.delete(
    "/workspaces/{workspace_id}/conversa/favorites/folders/{folder_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir pasta de Favoritos desvinculando itens sem apagar conversas",
)
async def delete_favorite_folder_endpoint(
    workspace_id: uuid.UUID,
    folder_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_favorite_folder(session, workspace_id, folder_id)


@router.get(
    "/workspaces/{workspace_id}/conversa/favorites/folders/{folder_id}/contacts",
    response_model=list[ConversaFavoriteContactItemResponse],
    summary="Listar contatos favoritados na pasta com última sessão (aberta, encerrada ou sem sessão)",
)
async def list_favorite_folder_contacts_endpoint(
    workspace_id: uuid.UUID,
    folder_id: str,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    q: str | None = Query(default=None),
) -> list[ConversaFavoriteContactItemResponse]:
    _ = membership
    return await list_favorite_folder_contacts(session, workspace_id, folder_id, q=q)


@router.post(
    "/workspaces/{workspace_id}/conversa/favorites/folders/{folder_id}/items",
    response_model=ConversaFavoriteFolderResponse,
    summary="Vincular grupo ou contato compatível à pasta de Favoritos",
)
async def assign_item_to_favorite_folder_endpoint(
    workspace_id: uuid.UUID,
    folder_id: uuid.UUID,
    req: ConversaFavoriteFolderAssignItemRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaFavoriteFolderResponse:
    _ = membership
    return await assign_item_to_favorite_folder(session, workspace_id, folder_id, req.item_id)


@router.delete(
    "/workspaces/{workspace_id}/conversa/favorites/folders/{folder_id}/items/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remover vínculo de grupo ou contato da pasta de Favoritos",
)
async def remove_item_from_favorite_folder_endpoint(
    workspace_id: uuid.UUID,
    folder_id: uuid.UUID,
    item_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await remove_item_from_favorite_folder(session, workspace_id, folder_id, item_id)


# =========================================================================
# 9. Pacotes de Figurinhas, Favoritas/Recentes e Reações com Emoji
# =========================================================================


@router.get(
    "/workspaces/{workspace_id}/conversa/stickers/library",
    response_model=ConversaStickerLibraryResponse,
    summary="Listar biblioteca consolidada de figurinhas (pacotes, favoritas, recentes e recebidas)",
)
async def get_sticker_library_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaStickerLibraryResponse:
    return await get_sticker_library(session, workspace_id, membership.user_id)


@router.get(
    "/workspaces/{workspace_id}/conversa/sticker-packs",
    response_model=list[ConversaStickerPackResponse],
    summary="Listar pacotes compartilhados de figurinhas do Workspace",
)
async def list_sticker_packs_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[ConversaStickerPackResponse]:
    return await list_sticker_packs(session, workspace_id, user_id=membership.user_id)


@router.post(
    "/workspaces/{workspace_id}/conversa/sticker-packs",
    response_model=ConversaStickerPackResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar pacote compartilhado de figurinhas no Workspace",
)
async def create_sticker_pack_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaStickerPackCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaStickerPackResponse:
    return await create_sticker_pack(session, workspace_id, req, user_id=membership.user_id)


@router.patch(
    "/workspaces/{workspace_id}/conversa/sticker-packs/{pack_id}",
    response_model=ConversaStickerPackResponse,
    summary="Atualizar pacote de figurinhas",
)
async def update_sticker_pack_endpoint(
    workspace_id: uuid.UUID,
    pack_id: uuid.UUID,
    req: ConversaStickerPackUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaStickerPackResponse:
    return await update_sticker_pack(session, workspace_id, pack_id, req, user_id=membership.user_id)


@router.delete(
    "/workspaces/{workspace_id}/conversa/sticker-packs/{pack_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir pacote de figurinhas do Workspace",
)
async def delete_sticker_pack_endpoint(
    workspace_id: uuid.UUID,
    pack_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_sticker_pack(session, workspace_id, pack_id)


@router.post(
    "/workspaces/{workspace_id}/conversa/sticker-packs/{pack_id}/stickers",
    response_model=list[ConversaStickerItemResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Enviar imagens/GIFs em lote convertendo para figurinhas WebP 512x512",
)
async def upload_stickers_to_pack_endpoint(
    workspace_id: uuid.UUID,
    pack_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    files: list[UploadFile] = File(...),
    label: str | None = Form(default=None),
    keywords: str | None = Form(default=None),
    emojis: str | None = Form(default=None),
) -> list[ConversaStickerItemResponse]:
    uploads: list[tuple[str | None, str | None, bytes]] = []
    for f in files:
        raw = await f.read()
        uploads.append((f.filename, f.content_type, raw))
    parsed_emojis = [part.strip() for part in (emojis or "").replace(",", " ").split() if part.strip()]
    return await upload_stickers_to_pack(
        session,
        workspace_id,
        pack_id,
        uploads,
        label=label,
        keywords=keywords,
        emojis=parsed_emojis,
        user_id=membership.user_id,
    )


@router.post(
    "/workspaces/{workspace_id}/conversa/sticker-packs/{pack_id}/stickers/from-file",
    response_model=ConversaStickerItemResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Salvar figurinha já existente no Storage (ex.: recebida no chat) em um pacote",
)
async def add_stored_file_to_sticker_pack_endpoint(
    workspace_id: uuid.UUID,
    pack_id: uuid.UUID,
    req: ConversaStickerFromFileCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaStickerItemResponse:
    return await add_stored_file_to_sticker_pack(
        session,
        workspace_id,
        pack_id,
        req,
        user_id=membership.user_id,
    )


@router.patch(
    "/workspaces/{workspace_id}/conversa/stickers/{sticker_id}",
    response_model=ConversaStickerItemResponse,
    summary="Atualizar rótulo, palavras-chave e emojis associados a uma figurinha",
)
async def update_sticker_endpoint(
    workspace_id: uuid.UUID,
    sticker_id: uuid.UUID,
    req: ConversaStickerUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaStickerItemResponse:
    _ = membership
    return await update_sticker(session, workspace_id, sticker_id, req)


@router.delete(
    "/workspaces/{workspace_id}/conversa/stickers/{sticker_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remover figurinha do pacote",
)
async def delete_sticker_endpoint(
    workspace_id: uuid.UUID,
    sticker_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_sticker(session, workspace_id, sticker_id)


@router.post(
    "/workspaces/{workspace_id}/conversa/stickers/favorites/{stored_file_id}",
    response_model=ConversaStickerFavoriteStateResponse,
    summary="Favoritar figurinha individualmente para o usuário autenticado",
)
async def favorite_sticker_endpoint(
    workspace_id: uuid.UUID,
    stored_file_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaStickerFavoriteStateResponse:
    return await set_sticker_favorite(
        session,
        workspace_id,
        membership.user_id,
        stored_file_id,
        True,
    )


@router.delete(
    "/workspaces/{workspace_id}/conversa/stickers/favorites/{stored_file_id}",
    response_model=ConversaStickerFavoriteStateResponse,
    summary="Remover figurinha dos favoritos individuais do usuário autenticado",
)
async def unfavorite_sticker_endpoint(
    workspace_id: uuid.UUID,
    stored_file_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaStickerFavoriteStateResponse:
    return await set_sticker_favorite(
        session,
        workspace_id,
        membership.user_id,
        stored_file_id,
        False,
    )


@router.post(
    "/workspaces/{workspace_id}/conversa/groups/{group_id}/messages/{message_id}/reactions",
    response_model=ConversaMessageReactionResponse,
    summary="Enviar ou remover reação com emoji em mensagem de grupo WhatsApp",
)
async def react_to_group_message_endpoint(
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    message_id: uuid.UUID,
    req: ConversaMessageReactionRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaMessageReactionResponse:
    return await react_to_group_message(
        session,
        workspace_id,
        group_id,
        message_id,
        req.emoji,
        sender_user_id=membership.user_id,
    )


@router.post(
    "/workspaces/{workspace_id}/conversa/threads/{thread_id}/messages/{message_id}/reactions",
    response_model=ConversaMessageReactionResponse,
    summary="Enviar ou remover reação com emoji em mensagem de conversa 1:1 (Inbox)",
)
async def react_to_thread_message_endpoint(
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    message_id: uuid.UUID,
    req: ConversaMessageReactionRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaMessageReactionResponse:
    return await react_to_thread_message(
        session,
        workspace_id,
        thread_id,
        message_id,
        req.emoji,
        sender_user_id=membership.user_id,
    )


# =========================================================================
# 10. Tempo Real (SSE via Redis Pub/Sub `/workspaces/{workspace_id}/conversa/events`)
# =========================================================================


async def _authorize_conversa_sse(
    workspace_id: uuid.UUID,
    request: Request,
    authorization: str | None,
    x_api_key: str | None,
) -> WorkspaceMember:
    """Valida autenticação e papel MEMBER em sessão curta para não prender o pool durante SSE."""
    from src.slices.workspaces.models import ROLE_HIERARCHY

    async with core_db.AsyncSessionLocal() as session:
        current_user = await get_current_user(
            request=request,
            session=session,
            authorization=authorization,
            x_api_key=x_api_key,
        )
        api_key = get_current_api_key()
        if api_key and api_key.workspace_id != workspace_id:
            raise ForbiddenException(
                message="Esta chave de API não possui autorização para operar neste workspace."
            )

        stmt = select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == current_user.id,
        )
        member = (await session.execute(stmt)).scalar_one_or_none()
        if not member:
            raise ForbiddenException(message="Você não é membro deste workspace")

        if ROLE_HIERARCHY.get(member.role, 0) < ROLE_HIERARCHY.get(WorkspaceRole.MEMBER, 0):
            raise ForbiddenException(
                message=f"Esta ação requer papel mínimo '{WorkspaceRole.MEMBER.value}'. Seu papel atual é '{member.role.value}'."
            )

        if member.role != WorkspaceRole.OWNER:
            try:
                from src.slices.pessoas.models import PessoasPerson
            except ImportError:
                PessoasPerson = None  # type: ignore[assignment,misc]

            if PessoasPerson is not None:
                person_row = (
                    await session.execute(
                        select(PessoasPerson.status, PessoasPerson.is_trashed).where(
                            PessoasPerson.workspace_id == workspace_id,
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

        return member


@router.get(
    "/workspaces/{workspace_id}/conversa/events",
    summary="Stream SSE em tempo real de eventos do App Conversa",
)
async def stream_conversa_events_endpoint(
    workspace_id: Annotated[uuid.UUID, Path(description="ID do Workspace")],
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    once: bool = Query(default=False, description="Fecha o stream após o handshake inicial (uso em testes)."),
    max_events: int | None = Query(default=None, ge=1, le=50, description="Encerra após N eventos recebidos."),
    timeout_seconds: float | None = Query(
        default=None,
        gt=0,
        le=30,
        description="Tempo máximo de espera do stream antes de encerrar.",
    ),
) -> StreamingResponse:
    await _authorize_conversa_sse(workspace_id, request, authorization, x_api_key)

    async def event_generator() -> AsyncIterator[str]:
        ready_payload = json.dumps({"workspace_id": str(workspace_id)})
        yield f"event: ready\ndata: {ready_payload}\n\n"
        try:
            async with core_db.AsyncSessionLocal() as snap_session:
                active_calls = await list_calls(
                    snap_session,
                    workspace_id,
                    active_only=True,
                    limit=50,
                )
            snapshot_payload = json.dumps(
                {"calls": [c.model_dump(mode="json") for c in active_calls]},
                default=str,
            )
            yield f"event: call.snapshot\ndata: {snapshot_payload}\n\n"
        except Exception:
            pass
        if once and max_events is None:
            return

        started = time.monotonic()
        emitted = 0
        sub_gen = subscribe_conversa_events(workspace_id, heartbeat_seconds=20.0)
        try:
            async for ev in sub_gen:
                if await request.is_disconnected():
                    break
                if timeout_seconds is not None and (time.monotonic() - started) >= timeout_seconds:
                    break
                if ev is None:
                    yield ": heartbeat\n\n"
                    continue
                ev_type = str(ev.get("type") or "message")
                ev_data = json.dumps(ev.get("data") or {}, default=str)
                yield f"event: {ev_type}\ndata: {ev_data}\n\n"
                emitted += 1
                if max_events is not None and emitted >= max_events:
                    break
        except asyncio.CancelledError:
            pass
        finally:
            aclose = getattr(sub_gen, "aclose", None)
            if callable(aclose):
                await aclose()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# =========================================================================
# 9. Templates de Mensagens (`/workspaces/{workspace_id}/conversa/message-templates`)
# =========================================================================


@router.get(
    "/workspaces/{workspace_id}/conversa/message-templates",
    response_model=list[ConversaMessageTemplateResponse],
    summary="Listar templates de mensagens (sistema e equipe) do App Conversa",
)
async def list_message_templates_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    category: str | None = Query(default=None),
    only_active: bool = Query(default=False),
    q: str | None = Query(default=None),
) -> list[ConversaMessageTemplateResponse]:
    _ = membership
    return await list_message_templates(
        session,
        workspace_id,
        category=category,
        only_active=only_active,
        q=q,
    )


@router.post(
    "/workspaces/{workspace_id}/conversa/message-templates",
    response_model=ConversaMessageTemplateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar novo template de mensagem personalizado no Workspace",
)
async def create_message_template_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaMessageTemplateCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaMessageTemplateResponse:
    _ = membership
    return await create_message_template(session, workspace_id, req)


@router.patch(
    "/workspaces/{workspace_id}/conversa/message-templates/{template_id}",
    response_model=ConversaMessageTemplateResponse,
    summary="Atualizar template de mensagem (sistema ou equipe)",
)
async def update_message_template_endpoint(
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
    req: ConversaMessageTemplateUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaMessageTemplateResponse:
    _ = membership
    return await update_message_template(session, workspace_id, template_id, req)


@router.post(
    "/workspaces/{workspace_id}/conversa/message-templates/{template_id}/reset",
    response_model=ConversaMessageTemplateResponse,
    summary="Restaurar texto padrão de template de sistema",
)
async def reset_message_template_endpoint(
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaMessageTemplateResponse:
    _ = membership
    return await reset_message_template(session, workspace_id, template_id)


@router.delete(
    "/workspaces/{workspace_id}/conversa/message-templates/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir template de mensagem personalizado",
)
async def delete_message_template_endpoint(
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_message_template(session, workspace_id, template_id)


# =========================================================================
# 11. Chamadas de Voz WhatsApp 1:1 (`/workspaces/{workspace_id}/conversa/calls`)
# =========================================================================


@router.get(
    "/workspaces/{workspace_id}/conversa/calls",
    response_model=list[ConversaCallResponse],
    summary="Listar chamadas de voz 1:1 do workspace (ativas ou histórico)",
    dependencies=[Depends(check_rate_limit(requests=120, window_seconds=60, by="auto", action="conversa_calls_list"))],
)
async def list_voice_calls_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    active_only: bool = Query(default=False),
    thread_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[ConversaCallResponse]:
    _ = membership
    return await list_calls(
        session,
        workspace_id,
        active_only=active_only,
        thread_id=thread_id,
        limit=limit,
    )


@router.get(
    "/workspaces/{workspace_id}/conversa/calls/diagnostics",
    response_model=ConversaCallDiagnosticsResponse,
    summary="Diagnóstico de infraestrutura WebRTC e prontidão das instâncias WhatsApp para chamadas de voz",
    dependencies=[Depends(check_rate_limit(requests=60, window_seconds=60, by="auto", action="conversa_calls_diagnostics"))],
)
async def voice_calls_diagnostics_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaCallDiagnosticsResponse:
    _ = membership
    return await get_voice_calls_diagnostics(session, workspace_id)


@router.post(
    "/workspaces/{workspace_id}/conversa/calls/outbound",
    response_model=ConversaCallActionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Iniciar chamada de voz 1:1 de saída para um contato da conversa",
    dependencies=[Depends(check_rate_limit(requests=30, window_seconds=60, by="auto", action="conversa_calls_outbound"))],
)
async def start_outbound_voice_call_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaCallOutboundRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaCallActionResponse:
    _ = membership
    return await start_outbound_call(session, workspace_id, current_user.id, req)


@router.post(
    "/workspaces/{workspace_id}/conversa/calls/offers",
    response_model=ConversaCallOfferResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar oferta de chamada de voz (Passo 1 do fluxo de confirmação IA)",
    dependencies=[Depends(check_rate_limit(requests=60, window_seconds=60, by="auto", action="conversa_calls_offer"))],
)
async def create_voice_call_offer_endpoint(
    workspace_id: uuid.UUID,
    req: ConversaCallOfferCreateRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaCallOfferResponse:
    _ = membership
    return await create_call_offer(session, workspace_id, req)


@router.post(
    "/workspaces/{workspace_id}/conversa/calls/offers/{offer_id}/confirm",
    response_model=ConversaCallResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Confirmar oferta de chamada e solicitar handoff assistido para operador (Passo 2)",
    dependencies=[Depends(check_rate_limit(requests=60, window_seconds=60, by="auto", action="conversa_calls_offer_confirm"))],
)
async def confirm_voice_call_offer_endpoint(
    workspace_id: uuid.UUID,
    offer_id: uuid.UUID,
    req: ConversaCallOfferConfirmRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaCallResponse:
    _ = membership
    return await confirm_call_offer_and_request_handoff(session, workspace_id, offer_id, req)


@router.post(
    "/workspaces/{workspace_id}/conversa/calls/reconcile",
    response_model=ConversaCallReconcileResponse,
    summary="Reconciliar chamadas órfãs com o estado vivo do gateway WhatsApp",
    dependencies=[Depends(check_rate_limit(requests=20, window_seconds=60, by="auto", action="conversa_calls_reconcile"))],
)
async def reconcile_voice_calls_endpoint(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaCallReconcileResponse:
    _ = membership
    return await reconcile_orphaned_calls(session, workspace_id=workspace_id)


@router.post(
    "/workspaces/{workspace_id}/conversa/calls/{call_id}/accept",
    response_model=ConversaCallActionResponse,
    summary="Aceitar chamada entrante ou assumir handoff IA (trava otimista de primeiro-a-atender)",
    dependencies=[Depends(check_rate_limit(requests=60, window_seconds=60, by="auto", action="conversa_calls_accept"))],
)
async def accept_voice_call_endpoint(
    workspace_id: uuid.UUID,
    call_id: uuid.UUID,
    req: ConversaCallAcceptRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaCallActionResponse:
    _ = membership
    return await accept_call(session, workspace_id, current_user.id, call_id, req)


@router.post(
    "/workspaces/{workspace_id}/conversa/calls/{call_id}/reject",
    response_model=ConversaCallResponse,
    summary="Recusar chamada de voz entrante ou cancelar handoff IA",
    dependencies=[Depends(check_rate_limit(requests=60, window_seconds=60, by="auto", action="conversa_calls_reject"))],
)
async def reject_voice_call_endpoint(
    workspace_id: uuid.UUID,
    call_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    req: ConversaCallEndRequest | None = None,
) -> ConversaCallResponse:
    _ = membership
    return await reject_call(session, workspace_id, current_user.id, call_id, req)


@router.post(
    "/workspaces/{workspace_id}/conversa/calls/{call_id}/end",
    response_model=ConversaCallResponse,
    summary="Encerrar chamada de voz ativa",
    dependencies=[Depends(check_rate_limit(requests=60, window_seconds=60, by="auto", action="conversa_calls_end"))],
)
async def end_voice_call_endpoint(
    workspace_id: uuid.UUID,
    call_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    req: ConversaCallEndRequest | None = None,
) -> ConversaCallResponse:
    _ = membership
    return await end_call(session, workspace_id, current_user.id, call_id, req)


@router.post(
    "/workspaces/{workspace_id}/conversa/calls/{call_id}/sdp",
    response_model=ConversaCallActionResponse,
    summary="Trocar ou renegociar oferta SDP WebRTC com o gateway WhatsApp",
    dependencies=[Depends(check_rate_limit(requests=60, window_seconds=60, by="auto", action="conversa_calls_sdp"))],
)
async def exchange_voice_call_sdp_endpoint(
    workspace_id: uuid.UUID,
    call_id: uuid.UUID,
    req: ConversaCallSDPRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaCallActionResponse:
    is_admin = membership.role in (WorkspaceRole.ADMIN, WorkspaceRole.OWNER)
    return await exchange_call_sdp(session, workspace_id, current_user.id, is_admin, call_id, req)


@router.post(
    "/workspaces/{workspace_id}/conversa/calls/{call_id}/mute",
    response_model=ConversaCallResponse,
    summary="Alternar microfone mudo em chamada de voz ativa",
    dependencies=[Depends(check_rate_limit(requests=60, window_seconds=60, by="auto", action="conversa_calls_mute"))],
)
async def mute_voice_call_endpoint(
    workspace_id: uuid.UUID,
    call_id: uuid.UUID,
    req: ConversaCallMuteRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConversaCallResponse:
    is_admin = membership.role in (WorkspaceRole.ADMIN, WorkspaceRole.OWNER)
    return await mute_call(session, workspace_id, current_user.id, is_admin, call_id, req)




