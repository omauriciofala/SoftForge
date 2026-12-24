import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.whatsapp.hub_api import hub_router
from src.slices.whatsapp.schemas import (
    WhatsAppConversationResponse,
    WhatsAppHistorySyncRequest,
    WhatsAppInstanceCreate,
    WhatsAppInstanceResponse,
    WhatsAppInstanceRotateKeyResponse,
    WhatsAppInstanceUpdate,
    WhatsAppInstanceWebhookCreate,
    WhatsAppInstanceWebhookResponse,
    WhatsAppInstanceWebhookUpdate,
    WhatsAppMediaSendRequest,
    WhatsAppMessageResponse,
    WhatsAppMessageSendRequest,
    WhatsAppQRCodeResponse,
    WhatsAppStatusResponse,
    WhatsAppWebhookDeliveryResponse,
    WhatsAppWebhookPayload,
)
from src.slices.whatsapp.service import (
    create_instance,
    delete_instance,
    disconnect_session,
    fetch_gateway_avatar,
    fetch_gateway_media,
    get_instance,
    get_qr_code,
    get_status,
    handle_webhook_event,
    list_conversation_media,
    list_conversations,
    list_instances,
    list_messages,
    reconcile_instances_live_status,
    reconnect_session,
    request_chat_history_sync,
    send_media_message,
    send_message,
    serialize_instance_response,
    serialize_instances_response,
    start_session,
    sync_instance_data,
    update_instance,
)
from src.slices.whatsapp.webhook_fanout import (
    create_instance_webhook,
    delete_instance_webhook,
    list_instance_webhook_deliveries,
    list_instance_webhooks,
    rotate_instance_api_key,
    trigger_test_instance_webhook,
    update_instance_webhook,
)
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(tags=["WhatsApp"])


def _can_read_secret_key(membership: WorkspaceMember | None) -> bool:
    if membership is None:
        return False
    role_val = membership.role.value if hasattr(membership.role, "value") else str(membership.role)
    return role_val.lower() in ("owner", "admin")


@router.post(
    "/workspaces/{workspace_id}/whatsapp/instances",
    response_model=WhatsAppInstanceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar instância do WhatsApp",
)
async def create(
    workspace_id: uuid.UUID,
    req: WhatsAppInstanceCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WhatsAppInstanceResponse:
    item = await create_instance(session, workspace_id, req)
    return await serialize_instance_response(
        session, item, include_secret_key=_can_read_secret_key(membership), webhooks_count=0
    )


@router.get(
    "/workspaces/{workspace_id}/whatsapp/instances",
    response_model=list[WhatsAppInstanceResponse],
    summary="Listar instâncias do WhatsApp do workspace",
)
async def list_all(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[WhatsAppInstanceResponse]:
    items = await list_instances(session, workspace_id)
    return await serialize_instances_response(
        session, workspace_id, items, include_secret_key=_can_read_secret_key(membership)
    )


@router.get(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}",
    response_model=WhatsAppInstanceResponse,
    summary="Obter detalhes de uma instância do WhatsApp",
)
async def get_by_id(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WhatsAppInstanceResponse:
    item = await get_instance(session, workspace_id, instance_id)
    await reconcile_instances_live_status(session, [item])
    return await serialize_instance_response(
        session, item, include_secret_key=_can_read_secret_key(membership)
    )


@router.patch(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}",
    response_model=WhatsAppInstanceResponse,
    summary="Atualizar informações da instância",
)
async def update(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    req: WhatsAppInstanceUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WhatsAppInstanceResponse:
    item = await update_instance(session, workspace_id, instance_id, req)
    return await serialize_instance_response(
        session, item, include_secret_key=_can_read_secret_key(membership)
    )


@router.delete(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remover instância do WhatsApp",
)
async def delete(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_instance(session, workspace_id, instance_id)


@router.post(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/start",
    response_model=WhatsAppQRCodeResponse,
    summary="Iniciar pareamento e gerar QR Code no whatsmeow",
)
async def start(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WhatsAppQRCodeResponse:
    _ = membership
    return await start_session(session, workspace_id, instance_id)


@router.get(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/qr",
    response_model=WhatsAppQRCodeResponse,
    summary="Consultar QR Code atual da instância",
)
async def get_instance_qr(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WhatsAppQRCodeResponse:
    _ = membership
    return await get_qr_code(session, workspace_id, instance_id)


@router.get(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/status",
    response_model=WhatsAppStatusResponse,
    summary="Consultar status de conexão da instância",
)
async def get_instance_status(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WhatsAppStatusResponse:
    _ = membership
    return await get_status(session, workspace_id, instance_id)


@router.post(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/disconnect",
    response_model=WhatsAppInstanceResponse,
    summary="Desconectar sessão do WhatsApp",
)
async def disconnect(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WhatsAppInstanceResponse:
    item = await disconnect_session(session, workspace_id, instance_id)
    return await serialize_instance_response(
        session, item, include_secret_key=_can_read_secret_key(membership)
    )


@router.post(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/reconnect",
    response_model=WhatsAppStatusResponse,
    summary="Reconectar WebSocket da instância sem fazer logout",
)
async def reconnect(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WhatsAppStatusResponse:
    _ = membership
    return await reconnect_session(session, workspace_id, instance_id)


@router.post(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/rotate-key",
    response_model=WhatsAppInstanceRotateKeyResponse,
    summary="Rotacionar chave de API dedicada (apikey) da instância",
)
async def rotate_key_endpoint(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WhatsAppInstanceRotateKeyResponse:
    _ = membership
    inst, raw_key = await rotate_instance_api_key(session, workspace_id, instance_id)
    return WhatsAppInstanceRotateKeyResponse(
        instance_id=inst.id,
        api_key_prefix=inst.api_key_prefix or "",
        api_key=raw_key,
    )


@router.get(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/webhooks",
    response_model=list[WhatsAppInstanceWebhookResponse],
    summary="Listar assinaturas Multi-Webhook da instância",
)
async def list_webhooks_endpoint(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[WhatsAppInstanceWebhookResponse]:
    _ = await get_instance(session, workspace_id, instance_id)
    can_read_sec = _can_read_secret_key(membership)
    subs = await list_instance_webhooks(session, workspace_id, instance_id)
    out: list[WhatsAppInstanceWebhookResponse] = []
    for s in subs:
        item = WhatsAppInstanceWebhookResponse.model_validate(s)
        if not can_read_sec and item.secret:
            item.secret = f"{item.secret[:10]}..."
        out.append(item)
    return out


@router.post(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/webhooks",
    response_model=WhatsAppInstanceWebhookResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastrar ou atualizar assinatura Multi-Webhook na instância",
)
async def create_webhook_endpoint_route(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    req: WhatsAppInstanceWebhookCreate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WhatsAppInstanceWebhookResponse:
    _ = membership
    _ = await get_instance(session, workspace_id, instance_id)
    sub = await create_instance_webhook(session, workspace_id, instance_id, req)
    return WhatsAppInstanceWebhookResponse.model_validate(sub)


@router.patch(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/webhooks/{webhook_id}",
    response_model=WhatsAppInstanceWebhookResponse,
    summary="Atualizar assinatura Multi-Webhook da instância",
)
async def update_webhook_endpoint_route(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    webhook_id: uuid.UUID,
    req: WhatsAppInstanceWebhookUpdate,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WhatsAppInstanceWebhookResponse:
    _ = membership
    _ = await get_instance(session, workspace_id, instance_id)
    sub = await update_instance_webhook(session, workspace_id, instance_id, webhook_id, req)
    return WhatsAppInstanceWebhookResponse.model_validate(sub)


@router.delete(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/webhooks/{webhook_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remover assinatura Multi-Webhook da instância",
)
async def delete_webhook_endpoint_route(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    webhook_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    _ = await get_instance(session, workspace_id, instance_id)
    await delete_instance_webhook(session, workspace_id, instance_id, webhook_id)


@router.post(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/webhooks/{webhook_id}/test",
    response_model=WhatsAppWebhookDeliveryResponse,
    summary="Disparar ping de teste assinado para uma assinatura Multi-Webhook",
)
async def test_webhook_endpoint_route(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    webhook_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WhatsAppWebhookDeliveryResponse:
    _ = membership
    delivery = await trigger_test_instance_webhook(session, workspace_id, instance_id, webhook_id)
    return WhatsAppWebhookDeliveryResponse.model_validate(delivery)


@router.get(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/webhooks/{webhook_id}/deliveries",
    response_model=list[WhatsAppWebhookDeliveryResponse],
    summary="Listar histórico recente de entregas de uma assinatura Multi-Webhook",
)
async def list_webhook_deliveries_route(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    webhook_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    limit: int = 30,
) -> list[WhatsAppWebhookDeliveryResponse]:
    _ = membership
    items = await list_instance_webhook_deliveries(
        session, workspace_id, instance_id, webhook_id, limit=limit
    )
    return [WhatsAppWebhookDeliveryResponse.model_validate(d) for d in items]


@router.post(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/messages",
    response_model=WhatsAppMessageResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Enviar mensagem de texto via WhatsApp",
)
async def send_whatsapp_message(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    req: WhatsAppMessageSendRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WhatsAppMessageResponse:
    _ = membership
    item = await send_message(session, workspace_id, instance_id, req)
    return WhatsAppMessageResponse.model_validate(item)


@router.post(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/messages/media",
    response_model=WhatsAppMessageResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Enviar anexo de mídia (foto, vídeo, áudio PTT ou documento) via WhatsApp",
)
async def send_whatsapp_media(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    req: WhatsAppMediaSendRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> WhatsAppMessageResponse:
    item = await send_media_message(
        session,
        workspace_id,
        instance_id,
        req,
        sender_user_id=membership.user_id if membership else None,
    )
    return WhatsAppMessageResponse.model_validate(item)


@router.get(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/conversations",
    response_model=list[WhatsAppConversationResponse],
    summary="Listar conversas da instância identificadas por código #xxxx",
)
async def list_instance_conversations(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    limit: int = 50,
) -> list[WhatsAppConversationResponse]:
    _ = membership
    return await list_conversations(session, workspace_id, instance_id, limit=limit)


@router.get(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/conversations/{conversation_id}/media",
    response_model=list[WhatsAppMessageResponse],
    summary="Listar arquivos e anexos de mídia da conversa específica #xxxx",
)
async def list_conversation_media_items(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    conversation_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    media_type: str | None = None,
    limit: int = 100,
) -> list[WhatsAppMessageResponse]:
    _ = membership
    items = await list_conversation_media(
        session, workspace_id, instance_id, conversation_id, media_type=media_type, limit=limit
    )
    return [WhatsAppMessageResponse.model_validate(m) for m in items]


@router.get(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/messages",
    response_model=list[WhatsAppMessageResponse],
    summary="Listar histórico de mensagens da instância com filtros opcionais",
)
async def list_instance_messages(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
    conversation_id: uuid.UUID | None = None,
    phone: str | None = None,
    limit: int = 50,
) -> list[WhatsAppMessageResponse]:
    _ = membership
    items = await list_messages(
        session, workspace_id, instance_id, conversation_id=conversation_id, phone=phone, limit=limit
    )
    return [WhatsAppMessageResponse.model_validate(m) for m in items]


@router.post(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/sync",
    summary="Sincronizar conversas, contatos e grupos da instância conectada para o App Conversa",
    status_code=status.HTTP_200_OK,
)
async def sync_instance_endpoint(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    _ = membership
    return await sync_instance_data(session, workspace_id, instance_id)


@router.post(
    "/workspaces/{workspace_id}/whatsapp/instances/{instance_id}/history-sync",
    summary="Solicitar histórico sob demanda de um chat ou grupo ao gateway WhatsApp",
    status_code=status.HTTP_200_OK,
)
async def request_instance_history_sync_endpoint(
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    req: WhatsAppHistorySyncRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    _ = membership
    instance = await get_instance(session, workspace_id, instance_id)
    return await request_chat_history_sync(instance, req.model_dump(exclude_none=True))


@router.get(
    "/whatsapp/avatars/{workspace_id}",
    summary="Servir avatar de contato ou grupo do WhatsApp com cache em disco",
    status_code=status.HTTP_200_OK,
)
async def get_whatsapp_avatar(
    workspace_id: uuid.UUID,
    target: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    instance_id: uuid.UUID | None = None,
    full: bool = False,
) -> Response:
    avatar = await fetch_gateway_avatar(
        session,
        workspace_id,
        target,
        instance_id=instance_id,
        full=full,
    )
    if not avatar:
        # Cache curto para "sem avatar": evita que o navegador consulte o gateway a cada render.
        return Response(status_code=status.HTTP_204_NO_CONTENT, headers={"Cache-Control": "public, max-age=600"})
    media_bytes, content_type = avatar
    return Response(
        content=media_bytes,
        media_type=content_type,
        headers={"Cache-Control": "public, max-age=3600"},
    )


@router.get(
    "/whatsapp/media/{instance_id}/{filename}",
    summary="Servir arquivo de mídia baixado pelo gateway do WhatsApp (com resolução a partir do Hub de Arquivos)",
    status_code=status.HTTP_200_OK,
)
async def get_whatsapp_media_file(
    instance_id: uuid.UUID,
    filename: str,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    from src.slices.whatsapp.media_storage_bridge import resolve_legacy_whatsapp_media_from_storage

    stored_media = await resolve_legacy_whatsapp_media_from_storage(session, instance_id, filename)
    if stored_media is not None:
        media_bytes, content_type = stored_media
        return Response(content=media_bytes, media_type=content_type)

    media_bytes, content_type = await fetch_gateway_media(instance_id, filename)
    return Response(content=media_bytes, media_type=content_type)


@router.post(
    "/whatsapp/webhook",
    summary="Webhook receiver para eventos do gateway whatsmeow",
    status_code=status.HTTP_200_OK,
)
async def receive_webhook(
    request: Request,
    payload: WhatsAppWebhookPayload,
    session: Annotated[AsyncSession, Depends(get_db)],
    x_webhook_signature: Annotated[str | None, Header(alias="X-Webhook-Signature")] = None,
) -> dict[str, Any]:
    raw_body = await request.body()
    return await handle_webhook_event(
        session=session,
        event_payload=payload,
        signature=x_webhook_signature,
        raw_body=raw_body,
    )


router.include_router(hub_router, prefix="/wa")
extra_routers: list[tuple[str, APIRouter]] = [("/api/wa", hub_router)]

