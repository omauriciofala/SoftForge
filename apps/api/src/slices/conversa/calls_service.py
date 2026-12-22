"""Serviço de chamadas de voz WhatsApp 1:1, handoff assistido de IA, SSE e reconciliação."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import and_, or_, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from src.config import settings
from src.core.errors import AppException
from src.core.logging import logger
from src.slices.conversa.events_bus import publish_conversa_event, queue_conversa_event
from src.slices.conversa.models import (
    ConversaCall,
    ConversaCallOffer,
    ConversaContact,
    ConversaThread,
    ConversaThreadMessage,
)
from src.slices.conversa.schemas import (
    ConversaCallAcceptRequest,
    ConversaCallActionResponse,
    ConversaCallDiagnosticsResponse,
    ConversaCallEndRequest,
    ConversaCallInstanceDiagnostic,
    ConversaCallMuteRequest,
    ConversaCallOfferConfirmRequest,
    ConversaCallOfferCreateRequest,
    ConversaCallOfferResponse,
    ConversaCallOutboundRequest,
    ConversaCallReconcileResponse,
    ConversaCallResponse,
    ConversaCallSDPRequest,
)

ACTIVE_CALL_STATUSES: tuple[str, ...] = (
    "ringing",
    "handoff_pending",
    "connecting",
    "active",
    "reconnecting",
)
OPERATOR_BUSY_STATUSES: tuple[str, ...] = ("connecting", "active", "reconnecting")
GATEWAY_TRACKED_STATUSES: tuple[str, ...] = ("ringing", "connecting", "active", "reconnecting")


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _format_duration_mmss(seconds: int) -> str:
    sec = max(0, int(seconds or 0))
    mins, rem = divmod(sec, 60)
    return f"{mins:02d}:{rem:02d}"


def _build_timeline_summary(call: ConversaCall) -> str:
    dur = _format_duration_mmss(call.duration_seconds)
    if call.status == "ended" and call.duration_seconds > 0:
        return f"📞 Chamada de voz atendida · {dur}"
    if call.status == "ended":
        return "📞 Chamada de voz encerrada"
    if call.status == "rejected":
        return "📞 Chamada de voz recusada"
    if call.status == "missed":
        return "📞 Chamada de voz perdida"
    if call.status == "failed":
        return "📞 Chamada de voz não completada"
    if call.direction == "ai_handoff":
        return "📞 Solicitação de chamada de voz (IA → operador)"
    if call.direction == "outbound":
        return "📞 Chamada de voz realizada"
    return "📞 Chamada de voz recebida"


async def _upsert_call_timeline_message(
    session: AsyncSession,
    call: ConversaCall,
) -> None:
    """Registra ou atualiza o evento resumido da chamada na timeline 1:1 (sem quebrar prefixos legados)."""
    if call.thread_id is None:
        return
    body = _build_timeline_summary(call)
    msg: ConversaThreadMessage | None = None
    if call.timeline_message_id is not None:
        msg = (
            await session.execute(
                select(ConversaThreadMessage).where(
                    ConversaThreadMessage.id == call.timeline_message_id,
                    ConversaThreadMessage.workspace_id == call.workspace_id,
                )
            )
        ).scalar_one_or_none()

    if msg is not None:
        msg.body = body
        session.add(msg)
        return

    direction = "outbound" if call.direction in ("outbound", "ai_handoff") else "inbound"
    ext_key = f"voice_call:{call.whatsapp_call_id or call.id}"
    existing = (
        await session.execute(
            select(ConversaThreadMessage).where(
                ConversaThreadMessage.workspace_id == call.workspace_id,
                ConversaThreadMessage.thread_id == call.thread_id,
                ConversaThreadMessage.external_id == ext_key,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        existing.body = body
        call.timeline_message_id = existing.id
        session.add(existing)
        session.add(call)
        return

    new_msg = ConversaThreadMessage(
        workspace_id=call.workspace_id,
        thread_id=call.thread_id,
        direction=direction,
        sender_type="system",
        sender_name="Sistema de Voz",
        message_type="text",
        body=body,
        external_id=ext_key,
        status="sent",
    )
    session.add(new_msg)
    await session.flush()
    call.timeline_message_id = new_msg.id
    session.add(call)


async def _serialize_calls_batch(
    session: AsyncSession,
    calls: list[ConversaCall],
) -> list[ConversaCallResponse]:
    if not calls:
        return []
    contact_ids = {c.contact_id for c in calls if c.contact_id is not None}
    thread_ids = {c.thread_id for c in calls if c.thread_id is not None}

    contacts_map: dict[uuid.UUID, ConversaContact] = {}
    if contact_ids:
        rows = (
            await session.execute(
                select(ConversaContact).where(ConversaContact.id.in_(contact_ids))
            )
        ).scalars().all()
        contacts_map = {r.id: r for r in rows}

    threads_map: dict[uuid.UUID, ConversaThread] = {}
    if thread_ids:
        rows_t = (
            await session.execute(
                select(ConversaThread).where(ConversaThread.id.in_(thread_ids))
            )
        ).scalars().all()
        threads_map = {r.id: r for r in rows_t}

    out: list[ConversaCallResponse] = []
    for c in calls:
        ct = contacts_map.get(c.contact_id) if c.contact_id else None
        th = threads_map.get(c.thread_id) if c.thread_id else None
        out.append(
            ConversaCallResponse(
                id=c.id,
                workspace_id=c.workspace_id,
                instance_id=c.instance_id,
                thread_id=c.thread_id,
                contact_id=c.contact_id,
                operator_user_id=c.operator_user_id,
                ai_offer_id=c.ai_offer_id,
                whatsapp_call_id=c.whatsapp_call_id,
                direction=c.direction,
                status=c.status,
                peer_jid=c.peer_jid,
                peer_phone=c.peer_phone,
                peer_name=c.peer_name or (ct.name if ct else None),
                contact_name=ct.name if ct else c.peer_name,
                contact_avatar_url=getattr(ct, "avatar_url", None) if ct else None,
                thread_code=th.code if th else None,
                ai_reason=c.ai_reason,
                ai_summary=c.ai_summary,
                muted=c.muted,
                end_reason=c.end_reason,
                duration_seconds=c.duration_seconds,
                telemetry=dict(c.telemetry_json or {}),
                started_at=_as_utc(c.started_at) or datetime.now(UTC),
                answered_at=_as_utc(c.answered_at),
                ended_at=_as_utc(c.ended_at),
                created_at=_as_utc(c.created_at) or datetime.now(UTC),
                updated_at=_as_utc(c.updated_at) or datetime.now(UTC),
            )
        )
    return out


async def serialize_call(session: AsyncSession, call: ConversaCall) -> ConversaCallResponse:
    return (await _serialize_calls_batch(session, [call]))[0]


async def list_calls(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    active_only: bool = False,
    thread_id: uuid.UUID | None = None,
    limit: int = 50,
) -> list[ConversaCallResponse]:
    stmt = select(ConversaCall).where(ConversaCall.workspace_id == workspace_id)
    if active_only:
        stmt = stmt.where(ConversaCall.status.in_(ACTIVE_CALL_STATUSES))
    if thread_id is not None:
        stmt = stmt.where(ConversaCall.thread_id == thread_id)
    stmt = stmt.order_by(ConversaCall.started_at.desc()).limit(max(1, min(limit, 200)))
    calls = list((await session.execute(stmt)).scalars().all())
    return await _serialize_calls_batch(session, calls)


async def _get_call_or_404(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    call_id: uuid.UUID,
) -> ConversaCall:
    call = (
        await session.execute(
            select(ConversaCall).where(
                ConversaCall.id == call_id,
                ConversaCall.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if call is None:
        raise AppException(
            message="Chamada não encontrada neste workspace.",
            status_code=404,
            code="CALL_NOT_FOUND",
        )
    return call


async def _assert_operator_available(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    exclude_call_id: uuid.UUID | None = None,
) -> None:
    stmt = select(ConversaCall.id).where(
        ConversaCall.workspace_id == workspace_id,
        ConversaCall.operator_user_id == user_id,
        ConversaCall.status.in_(OPERATOR_BUSY_STATUSES),
    )
    if exclude_call_id is not None:
        stmt = stmt.where(ConversaCall.id != exclude_call_id)
    busy = (await session.execute(stmt.limit(1))).scalar_one_or_none()
    if busy is not None:
        raise AppException(
            message="Você já está em uma chamada ativa. Encerre a ligação atual antes de iniciar ou atender outra.",
            status_code=409,
            code="OPERATOR_BUSY",
        )


async def _resolve_voice_enabled_instance(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID | None = None,
) -> Any:
    try:
        from src.slices.whatsapp.models import WhatsAppInstance
        from src.slices.whatsapp.service import get_instance_settings
    except ImportError as exc:
        raise AppException(
            message="Fatia WhatsApp indisponível neste ambiente.",
            status_code=503,
            code="WHATSAPP_SLICE_UNAVAILABLE",
        ) from exc

    stmt = select(WhatsAppInstance).where(
        WhatsAppInstance.workspace_id == workspace_id,
        WhatsAppInstance.is_active.is_(True),
    )
    if instance_id is not None:
        stmt = stmt.where(WhatsAppInstance.id == instance_id)
    else:
        stmt = stmt.where(WhatsAppInstance.status == "connected").order_by(
            WhatsAppInstance.updated_at.desc()
        )
    candidates = list((await session.execute(stmt)).scalars().all())
    if not candidates:
        raise AppException(
            message="Nenhuma instância WhatsApp conectada está disponível para chamadas de voz.",
            status_code=409,
            code="WHATSAPP_NOT_CONNECTED",
        )

    if instance_id is not None:
        inst = candidates[0]
        if inst.status != "connected":
            raise AppException(
                message="A instância WhatsApp selecionada não está conectada.",
                status_code=409,
                code="WHATSAPP_NOT_CONNECTED",
            )
        cfg = get_instance_settings(inst)
        if cfg.reject_calls:
            raise AppException(
                message="Chamadas bloqueadas: 'reject_calls' está ativo nesta instância.",
                status_code=409,
                code="CALLS_REJECTED_ON_INSTANCE",
            )
        if not cfg.enable_voice_calls:
            raise AppException(
                message="Chamadas de voz não estão habilitadas nesta instância ('enable_voice_calls=false').",
                status_code=409,
                code="VOICE_CALLS_DISABLED",
            )
        return inst

    saw_rejected = False
    for inst in candidates:
        cfg = get_instance_settings(inst)
        if cfg.reject_calls:
            saw_rejected = True
            continue
        if cfg.enable_voice_calls:
            return inst

    if saw_rejected:
        raise AppException(
            message="Chamadas bloqueadas: 'reject_calls' está ativo na instância WhatsApp conectada.",
            status_code=409,
            code="CALLS_REJECTED_ON_INSTANCE",
        )
    raise AppException(
        message="Chamadas de voz não estão habilitadas em nenhuma instância WhatsApp conectada.",
        status_code=409,
        code="VOICE_CALLS_DISABLED",
    )


async def _get_thread_and_contact(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
) -> tuple[ConversaThread, ConversaContact]:
    thread = (
        await session.execute(
            select(ConversaThread).where(
                ConversaThread.id == thread_id,
                ConversaThread.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if thread is None:
        raise AppException(
            message="Conversa não encontrada neste workspace.",
            status_code=404,
            code="THREAD_NOT_FOUND",
        )
    contact = (
        await session.execute(
            select(ConversaContact).where(
                ConversaContact.id == thread.contact_id,
                ConversaContact.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if contact is None:
        raise AppException(
            message="Contato vinculado à conversa não encontrado.",
            status_code=404,
            code="CONTACT_NOT_FOUND",
        )
    return thread, contact


def _contact_call_target(contact: ConversaContact) -> str:
    raw_id = (contact.wa_identity or "").strip()
    if "@" in raw_id:
        return raw_id
    phone = (contact.canonical_phone or contact.phone or raw_id).strip()
    digits = "".join(ch for ch in phone if ch.isdigit())
    return digits


async def _gateway_post(path: str, payload: dict[str, Any], timeout: float = 15.0) -> dict[str, Any]:
    url = f"{settings.WHATSAPP_GATEWAY_URL}{path}"
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=payload)
    except Exception as exc:
        logger.warning(f"[ConversaCalls] Falha de comunicação com gateway em {path}: {exc}")
        raise AppException(
            message="Gateway WhatsApp indisponível para operações de voz.",
            status_code=502,
            code="GATEWAY_UNAVAILABLE",
        ) from exc

    if resp.status_code >= 400:
        detail = resp.text[:300]
        try:
            body = resp.json()
            detail = str(body.get("error") or body.get("detail") or detail)
        except Exception:
            pass
        raise AppException(
            message=detail or f"Gateway retornou HTTP {resp.status_code}.",
            status_code=502 if resp.status_code >= 500 else resp.status_code,
            code="GATEWAY_CALL_ERROR",
        )
    try:
        data = resp.json()
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


async def _resolve_contact_and_thread_for_peer(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    peer_jid: str,
    peer_phone: str,
) -> tuple[ConversaContact | None, ConversaThread | None]:
    """Localiza contato/conversa 1:1 por telefone ou @lid (tolerando @lid sem telefone)."""
    clean_digits = "".join(ch for ch in (peer_phone or "") if ch.isdigit())
    clean_jid = (peer_jid or "").strip()

    filters = []
    if clean_jid:
        filters.append(ConversaContact.wa_identity == clean_jid)
    if clean_digits:
        filters.append(ConversaContact.phone == clean_digits)
        filters.append(ConversaContact.canonical_phone == clean_digits)
        filters.append(ConversaContact.wa_identity == f"{clean_digits}@s.whatsapp.net")

    contact: ConversaContact | None = None
    if filters:
        contact = (
            await session.execute(
                select(ConversaContact)
                .where(ConversaContact.workspace_id == workspace_id, or_(*filters))
                .order_by(ConversaContact.updated_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    if contact is None:
        return None, None

    thread = (
        await session.execute(
            select(ConversaThread)
            .where(
                ConversaThread.workspace_id == workspace_id,
                ConversaThread.contact_id == contact.id,
            )
            .order_by(ConversaThread.updated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    return contact, thread


# =========================================================================
# Operações HTTP de Chamadas
# =========================================================================


async def _sync_instance_voice_config_before_call(inst: Any) -> bool:
    """Sincroniza preventivamente as flags de voz/chamada com o gateway Go antes de discar."""
    try:
        from src.slices.whatsapp.service import push_instance_config_to_gateway

        return bool(await push_instance_config_to_gateway(inst))
    except Exception as exc:
        logger.debug(f"[ConversaCalls] Aviso ao sincronizar config preventiva da instância {inst.id}: {exc}")
        return False


async def start_outbound_call(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    req: ConversaCallOutboundRequest,
) -> ConversaCallActionResponse:
    thread, contact = await _get_thread_and_contact(session, workspace_id, req.thread_id)
    if thread.channel not in ("whatsapp", "whatsapp_cloud"):
        raise AppException(
            message="Chamadas de voz estão disponíveis apenas em conversas do canal WhatsApp.",
            status_code=400,
            code="UNSUPPORTED_CHANNEL",
        )
    await _assert_operator_available(session, workspace_id, user_id)
    inst = await _resolve_voice_enabled_instance(session, workspace_id, req.instance_id)

    target = _contact_call_target(contact)
    if not target:
        raise AppException(
            message="O contato não possui telefone ou identificador WhatsApp válido para discagem.",
            status_code=400,
            code="INVALID_CALL_TARGET",
        )

    await _sync_instance_voice_config_before_call(inst)

    gw_payload: dict[str, Any] = {"to": target}
    if req.sdp_offer:
        gw_payload["sdp_offer"] = req.sdp_offer
    gw_data = await _gateway_post(f"/api/sessions/{inst.id}/calls/outbound", gw_payload)

    call = ConversaCall(
        workspace_id=workspace_id,
        instance_id=inst.id,
        thread_id=thread.id,
        contact_id=contact.id,
        operator_user_id=user_id,
        whatsapp_call_id=str(gw_data.get("call_id") or "").strip() or None,
        direction="outbound",
        status="ringing",
        peer_jid=str(gw_data.get("peer_jid") or target),
        peer_phone=str(gw_data.get("peer_phone") or contact.phone or "") or None,
        peer_name=contact.name,
        started_at=datetime.now(UTC),
    )
    session.add(call)
    await session.flush()
    await _upsert_call_timeline_message(session, call)
    await session.commit()
    await session.refresh(call)

    dto = await serialize_call(session, call)
    await publish_conversa_event(workspace_id, "call.updated", dto.model_dump(mode="json"))
    return ConversaCallActionResponse(call=dto, sdp_answer=gw_data.get("sdp_answer") or None)


async def accept_call(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    call_id: uuid.UUID,
    req: ConversaCallAcceptRequest,
) -> ConversaCallActionResponse:
    """Aceita chamada entrante ou assume handoff IA com trava otimista atômica de primeiro-a-atender."""
    await _assert_operator_available(session, workspace_id, user_id, exclude_call_id=call_id)
    now = datetime.now(UTC)

    claim_stmt = (
        update(ConversaCall)
        .where(
            ConversaCall.id == call_id,
            ConversaCall.workspace_id == workspace_id,
            ConversaCall.status.in_(("ringing", "handoff_pending")),
            or_(
                ConversaCall.operator_user_id.is_(None),
                ConversaCall.operator_user_id == user_id,
            ),
        )
        .values(status="connecting", operator_user_id=user_id, updated_at=now)
    )
    res = await session.execute(claim_stmt)
    if not isinstance(res, CursorResult) or (res.rowcount or 0) == 0:
        existing = await _get_call_or_404(session, workspace_id, call_id)
        raise AppException(
            message=f"Chamada já assumida ou não disponível para atendimento (status={existing.status}).",
            status_code=409,
            code="CALL_ALREADY_CLAIMED",
        )
    await session.commit()

    call = await _get_call_or_404(session, workspace_id, call_id)
    sdp_answer: str | None = None

    try:
        if call.direction == "ai_handoff" and not call.whatsapp_call_id:
            inst = await _resolve_voice_enabled_instance(session, workspace_id, call.instance_id)
            target = (call.peer_jid or call.peer_phone or "").strip()
            if not target and call.contact_id:
                ct = (
                    await session.execute(
                        select(ConversaContact).where(ConversaContact.id == call.contact_id)
                    )
                ).scalar_one_or_none()
                if ct:
                    target = _contact_call_target(ct)
            if not target:
                raise AppException(
                    message="Contato sem destino WhatsApp válido para iniciar chamada assistida.",
                    status_code=400,
                    code="INVALID_CALL_TARGET",
                )
            await _sync_instance_voice_config_before_call(inst)
            gw_payload: dict[str, Any] = {"to": target}
            if req.sdp_offer:
                gw_payload["sdp_offer"] = req.sdp_offer
            gw_data = await _gateway_post(f"/api/sessions/{inst.id}/calls/outbound", gw_payload)
            call.instance_id = inst.id
            call.whatsapp_call_id = str(gw_data.get("call_id") or "").strip() or None
            call.peer_jid = str(gw_data.get("peer_jid") or call.peer_jid or target)
            call.peer_phone = str(gw_data.get("peer_phone") or call.peer_phone or "") or None
            call.status = "ringing"
            sdp_answer = gw_data.get("sdp_answer") or None
        else:
            if not call.instance_id or not call.whatsapp_call_id:
                raise AppException(
                    message="Chamada sem vínculo ativo com o gateway WhatsApp.",
                    status_code=409,
                    code="CALL_MISSING_GATEWAY_REF",
                )
            gw_payload = {}
            if req.sdp_offer:
                gw_payload["sdp_offer"] = req.sdp_offer
            gw_data = await _gateway_post(
                f"/api/sessions/{call.instance_id}/calls/{call.whatsapp_call_id}/accept",
                gw_payload,
            )
            sdp_answer = gw_data.get("sdp_answer") or None
            call.answered_at = call.answered_at or now
            call.status = "connecting"
    except AppException as exc:
        call.status = "failed"
        call.end_reason = "whatsapp_answer_failed"
        call.ended_at = datetime.now(UTC)
        session.add(call)
        await _upsert_call_timeline_message(session, call)
        await session.commit()
        await session.refresh(call)
        dto_fail = await serialize_call(session, call)
        await publish_conversa_event(workspace_id, "call.ended", dto_fail.model_dump(mode="json"))
        raise AppException(
            message=exc.message,
            status_code=502 if exc.status_code >= 500 else exc.status_code,
            code=exc.code,
        ) from exc

    session.add(call)
    await session.commit()
    await session.refresh(call)
    dto = await serialize_call(session, call)
    await publish_conversa_event(workspace_id, "call.accepted", dto.model_dump(mode="json"))
    return ConversaCallActionResponse(call=dto, sdp_answer=sdp_answer)


async def exchange_call_sdp(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    is_admin: bool,
    call_id: uuid.UUID,
    req: ConversaCallSDPRequest,
) -> ConversaCallActionResponse:
    call = await _get_call_or_404(session, workspace_id, call_id)
    if call.status not in ACTIVE_CALL_STATUSES:
        raise AppException(
            message="Esta chamada já foi encerrada.",
            status_code=409,
            code="CALL_NOT_ACTIVE",
        )
    if call.operator_user_id and call.operator_user_id != user_id and not is_admin:
        raise AppException(
            message="Apenas o operador responsável pode renegociar o SDP desta chamada.",
            status_code=403,
            code="CALL_OWNED_BY_OTHER",
        )
    if not call.instance_id or not call.whatsapp_call_id:
        raise AppException(
            message="Chamada ainda não vinculada ao gateway WhatsApp.",
            status_code=409,
            code="CALL_MISSING_GATEWAY_REF",
        )
    gw_data = await _gateway_post(
        f"/api/sessions/{call.instance_id}/calls/{call.whatsapp_call_id}/sdp",
        {"sdp_offer": req.sdp_offer},
    )
    dto = await serialize_call(session, call)
    return ConversaCallActionResponse(call=dto, sdp_answer=gw_data.get("sdp_answer") or None)


async def reject_call(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    call_id: uuid.UUID,
    req: ConversaCallEndRequest | None = None,
) -> ConversaCallResponse:
    call = await _get_call_or_404(session, workspace_id, call_id)
    reason = (req.reason if req and req.reason else "declined").strip()
    if call.status not in ACTIVE_CALL_STATUSES:
        return await serialize_call(session, call)

    if call.instance_id and call.whatsapp_call_id and call.status != "handoff_pending":
        try:
            await _gateway_post(
                f"/api/sessions/{call.instance_id}/calls/{call.whatsapp_call_id}/reject",
                {"reason": reason},
            )
        except AppException as exc:
            logger.warning(f"[ConversaCalls] Aviso ao recusar no gateway ({call.whatsapp_call_id}): {exc.message}")

    call.status = "rejected"
    call.end_reason = reason
    call.ended_at = datetime.now(UTC)
    if call.operator_user_id is None:
        call.operator_user_id = user_id
    session.add(call)
    await _upsert_call_timeline_message(session, call)
    await session.commit()
    await session.refresh(call)
    dto = await serialize_call(session, call)
    await publish_conversa_event(workspace_id, "call.ended", dto.model_dump(mode="json"))
    return dto


async def end_call(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    call_id: uuid.UUID,
    req: ConversaCallEndRequest | None = None,
) -> ConversaCallResponse:
    call = await _get_call_or_404(session, workspace_id, call_id)
    reason = (req.reason if req and req.reason else "user_ended").strip()
    if call.status not in ACTIVE_CALL_STATUSES:
        return await serialize_call(session, call)

    if call.instance_id and call.whatsapp_call_id and call.status != "handoff_pending":
        try:
            await _gateway_post(
                f"/api/sessions/{call.instance_id}/calls/{call.whatsapp_call_id}/end",
                {"reason": reason},
            )
        except AppException as exc:
            logger.warning(f"[ConversaCalls] Aviso ao encerrar no gateway ({call.whatsapp_call_id}): {exc.message}")

    now = datetime.now(UTC)
    answered = _as_utc(call.answered_at)
    if answered is not None:
        call.duration_seconds = max(call.duration_seconds, int((now - answered).total_seconds()))
        call.status = "ended"
    elif call.status == "handoff_pending":
        call.status = "rejected"
    else:
        call.status = "missed" if reason in ("timeout", "cancelled") else "ended"

    call.end_reason = reason
    call.ended_at = now
    if call.operator_user_id is None:
        call.operator_user_id = user_id
    session.add(call)
    await _upsert_call_timeline_message(session, call)
    await session.commit()
    await session.refresh(call)
    dto = await serialize_call(session, call)
    await publish_conversa_event(workspace_id, "call.ended", dto.model_dump(mode="json"))
    return dto


async def mute_call(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    is_admin: bool,
    call_id: uuid.UUID,
    req: ConversaCallMuteRequest,
) -> ConversaCallResponse:
    call = await _get_call_or_404(session, workspace_id, call_id)
    if call.operator_user_id and call.operator_user_id != user_id and not is_admin:
        raise AppException(
            message="Apenas o operador responsável pode mutar esta chamada.",
            status_code=403,
            code="CALL_OWNED_BY_OTHER",
        )
    if call.instance_id and call.whatsapp_call_id:
        try:
            await _gateway_post(
                f"/api/sessions/{call.instance_id}/calls/{call.whatsapp_call_id}/mute",
                {"muted": req.muted},
            )
        except AppException as exc:
            logger.warning(f"[ConversaCalls] Aviso ao ajustar mudo no gateway: {exc.message}")
    call.muted = req.muted
    session.add(call)
    await session.commit()
    await session.refresh(call)
    dto = await serialize_call(session, call)
    await publish_conversa_event(workspace_id, "call.updated", dto.model_dump(mode="json"))
    return dto


# =========================================================================
# Webhooks do Gateway Go
# =========================================================================


async def handle_gateway_call_webhook(
    session: AsyncSession,
    instance: Any,
    event_type: str,
    data: dict[str, Any],
) -> ConversaCall | None:
    wa_call_id = str(data.get("call_id") or "").strip()
    if not wa_call_id:
        return None
    ws_id: uuid.UUID = instance.workspace_id
    peer_jid = str(data.get("peer_jid") or data.get("from_jid") or "").strip()
    peer_phone = str(data.get("peer_phone") or data.get("from_phone") or "").strip()
    now = datetime.now(UTC)

    call = (
        await session.execute(
            select(ConversaCall).where(
                ConversaCall.workspace_id == ws_id,
                ConversaCall.whatsapp_call_id == wa_call_id,
            )
        )
    ).scalar_one_or_none()

    if event_type == "whatsapp.call.offer":
        contact, thread = await _resolve_contact_and_thread_for_peer(session, ws_id, peer_jid, peer_phone)
        if call is None:
            call = ConversaCall(
                workspace_id=ws_id,
                instance_id=instance.id,
                thread_id=thread.id if thread else None,
                contact_id=contact.id if contact else None,
                whatsapp_call_id=wa_call_id,
                direction="inbound",
                status="ringing",
                peer_jid=peer_jid or None,
                peer_phone=peer_phone or (contact.phone if contact else None),
                peer_name=contact.name if contact else (peer_phone or peer_jid or "Contato WhatsApp"),
                started_at=now,
            )
            session.add(call)
            await session.flush()
        dto = await serialize_call(session, call)
        queue_conversa_event(session, ws_id, "call.incoming", dto.model_dump(mode="json"))
        return call

    if call is None:
        return None

    if event_type in ("whatsapp.call.accepted", "whatsapp.call.state"):
        raw_state = str(data.get("state") or "").strip().lower()
        if raw_state in ("ringing", "connecting", "active", "reconnecting"):
            call.status = raw_state
        if event_type == "whatsapp.call.accepted" or raw_state == "active":
            call.answered_at = call.answered_at or now
            call.status = "active"
        if "muted" in data and data.get("muted") is not None:
            call.muted = bool(data.get("muted"))
        session.add(call)
        await session.flush()
        dto = await serialize_call(session, call)
        queue_conversa_event(session, ws_id, "call.updated", dto.model_dump(mode="json"))
        return call

    if event_type == "whatsapp.call.terminated":
        reason = str(data.get("end_reason") or "unknown").strip().lower()
        duration_ms = int(data.get("duration_ms") or 0)
        telemetry = data.get("telemetry")
        if isinstance(telemetry, dict):
            call.telemetry_json = telemetry

        answered = _as_utc(call.answered_at)
        if duration_ms > 0:
            call.duration_seconds = max(call.duration_seconds, round(duration_ms / 1000))
        elif answered is not None:
            call.duration_seconds = max(call.duration_seconds, int((now - answered).total_seconds()))

        if answered is not None or call.duration_seconds > 0:
            call.status = "ended"
        elif reason == "declined":
            call.status = "rejected"
        elif reason in ("timeout", "cancelled"):
            call.status = "missed"
        else:
            call.status = "failed"

        call.end_reason = reason
        call.ended_at = now
        session.add(call)
        await _upsert_call_timeline_message(session, call)
        await session.flush()
        dto = await serialize_call(session, call)
        queue_conversa_event(session, ws_id, "call.ended", dto.model_dump(mode="json"))
        return call

    return call


# =========================================================================
# Fluxo de Oferta em 2 Passos do Agente IA (Handoff Assistido)
# =========================================================================


async def create_call_offer(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: ConversaCallOfferCreateRequest,
    *,
    offered_by: str = "ai_agent",
) -> ConversaCallOfferResponse:
    thread, contact = await _get_thread_and_contact(session, workspace_id, req.thread_id)
    now = datetime.now(UTC)
    offer = ConversaCallOffer(
        workspace_id=workspace_id,
        thread_id=thread.id,
        contact_id=contact.id,
        status="pending_confirmation",
        reason=req.reason.strip(),
        summary=req.summary.strip() if req.summary else None,
        message_to_customer=(
            req.message_to_customer.strip()
            if req.message_to_customer
            else "Posso pedir para um atendente te ligar por voz agora no WhatsApp?"
        ),
        offered_by=offered_by,
        offered_at=now,
        expires_at=now + timedelta(minutes=req.ttl_minutes),
    )
    session.add(offer)
    await session.flush()

    if req.send_message and offer.message_to_customer:
        msg = ConversaThreadMessage(
            workspace_id=workspace_id,
            thread_id=thread.id,
            direction="outbound",
            sender_type="ai",
            sender_name="Assistente IA",
            message_type="text",
            body=offer.message_to_customer,
            external_id=f"call_offer:{offer.id}",
            status="sent",
        )
        session.add(msg)

    await session.commit()
    await session.refresh(offer)
    return ConversaCallOfferResponse.model_validate(offer)


async def confirm_call_offer_and_request_handoff(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    offer_id: uuid.UUID,
    req: ConversaCallOfferConfirmRequest,
) -> ConversaCallResponse:
    if not req.customer_confirmed:
        raise AppException(
            message="Confirmação explícita do cliente (customer_confirmed=true) é obrigatória antes de solicitar a chamada.",
            status_code=400,
            code="CUSTOMER_CONFIRMATION_REQUIRED",
        )

    offer = (
        await session.execute(
            select(ConversaCallOffer).where(
                ConversaCallOffer.id == offer_id,
                ConversaCallOffer.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if offer is None:
        raise AppException(
            message="Oferta de chamada não encontrada neste workspace.",
            status_code=404,
            code="CALL_OFFER_NOT_FOUND",
        )

    now = datetime.now(UTC)
    if offer.status != "pending_confirmation":
        raise AppException(
            message=f"Oferta de chamada não está mais pendente (status={offer.status}).",
            status_code=409,
            code="CALL_OFFER_NOT_PENDING",
        )
    expires_at = _as_utc(offer.expires_at)
    if expires_at is not None and expires_at <= now:
        offer.status = "expired"
        session.add(offer)
        await session.commit()
        raise AppException(
            message="A oferta de chamada expirou. Crie uma nova oferta e peça confirmação ao cliente.",
            status_code=409,
            code="CALL_OFFER_EXPIRED",
        )

    if req.require_customer_reply:
        offered_at = _as_utc(offer.offered_at) or now
        reply_exists = (
            await session.execute(
                select(ConversaThreadMessage.id).where(
                    ConversaThreadMessage.workspace_id == workspace_id,
                    ConversaThreadMessage.thread_id == offer.thread_id,
                    ConversaThreadMessage.direction == "inbound",
                    ConversaThreadMessage.created_at > offered_at,
                ).limit(1)
            )
        ).scalar_one_or_none()
        if reply_exists is None:
            raise AppException(
                message="Ainda não há resposta recebida do cliente após a oferta de chamada.",
                status_code=409,
                code="CUSTOMER_REPLY_REQUIRED",
            )

    contact = (
        await session.execute(
            select(ConversaContact).where(ConversaContact.id == offer.contact_id)
        )
    ).scalar_one_or_none()

    offer.status = "consumed"
    offer.confirmed_at = now
    offer.confirmation_evidence = req.confirmation_evidence.strip() if req.confirmation_evidence else None
    session.add(offer)

    call = ConversaCall(
        workspace_id=workspace_id,
        thread_id=offer.thread_id,
        contact_id=offer.contact_id,
        ai_offer_id=offer.id,
        direction="ai_handoff",
        status="handoff_pending",
        peer_jid=(contact.wa_identity if contact and "@" in (contact.wa_identity or "") else None),
        peer_phone=(contact.canonical_phone or contact.phone) if contact else None,
        peer_name=contact.name if contact else "Contato WhatsApp",
        ai_reason=offer.reason,
        ai_summary=offer.summary,
        started_at=now,
    )
    session.add(call)
    await session.flush()
    await _upsert_call_timeline_message(session, call)
    await session.commit()
    await session.refresh(call)

    dto = await serialize_call(session, call)
    await publish_conversa_event(workspace_id, "call.handoff_requested", dto.model_dump(mode="json"))
    return dto


# =========================================================================
# Reconciliação de Chamadas Órfãs (Lição #7 DeskVoice)
# =========================================================================


async def reconcile_orphaned_calls(
    session: AsyncSession,
    workspace_id: uuid.UUID | None = None,
) -> ConversaCallReconcileResponse:
    """Encerra chamadas que permaneceram abertas no banco mas não existem mais no gateway Go."""
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(f"{settings.WHATSAPP_GATEWAY_URL}/api/calls")
        if resp.status_code != 200:
            return ConversaCallReconcileResponse(checked=0, reconciled_ids=[])
        payload = resp.json()
        gw_calls = payload.get("calls")
        if not isinstance(gw_calls, list):
            return ConversaCallReconcileResponse(checked=0, reconciled_ids=[])
    except Exception as exc:
        logger.debug(f"[ConversaCalls] Reconciliação ignorada (gateway indisponível): {exc}")
        return ConversaCallReconcileResponse(checked=0, reconciled_ids=[])

    live_wa_ids = {
        str(item.get("call_id") or "").strip()
        for item in gw_calls
        if isinstance(item, dict) and item.get("call_id")
    }

    conditions: list[ColumnElement[bool]] = [
        ConversaCall.status.in_(GATEWAY_TRACKED_STATUSES),
        ConversaCall.whatsapp_call_id.is_not(None),
    ]
    if workspace_id is not None:
        conditions.append(ConversaCall.workspace_id == workspace_id)

    db_calls = list((await session.execute(select(ConversaCall).where(and_(*conditions)))).scalars().all())
    reconciled_ids: list[uuid.UUID] = []
    events_to_emit: list[tuple[uuid.UUID, dict[str, Any]]] = []
    now = datetime.now(UTC)

    for call in db_calls:
        if call.whatsapp_call_id and call.whatsapp_call_id not in live_wa_ids:
            call.status = "failed"
            call.end_reason = "gateway_restarted"
            call.ended_at = now
            session.add(call)
            await _upsert_call_timeline_message(session, call)
            reconciled_ids.append(call.id)

    if reconciled_ids:
        await session.commit()
        refreshed = [c for c in db_calls if c.id in set(reconciled_ids)]
        dtos = await _serialize_calls_batch(session, refreshed)
        for dto in dtos:
            events_to_emit.append((dto.workspace_id, dto.model_dump(mode="json")))
        for ws_id, data in events_to_emit:
            await publish_conversa_event(ws_id, "call.ended", data)

    return ConversaCallReconcileResponse(checked=len(db_calls), reconciled_ids=reconciled_ids)


async def get_voice_calls_diagnostics(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> ConversaCallDiagnosticsResponse:
    """Diagnostica saúde WebRTC do gateway Go e prontidão das instâncias WhatsApp do workspace."""
    try:
        from src.slices.whatsapp.models import WhatsAppInstance
        from src.slices.whatsapp.service import get_instance_settings, push_instance_config_to_gateway
    except ImportError as exc:
        raise AppException(
            message="Fatia WhatsApp indisponível neste ambiente.",
            status_code=503,
            code="WHATSAPP_SLICE_UNAVAILABLE",
        ) from exc

    db_instances = list(
        (
            await session.execute(
                select(WhatsAppInstance)
                .where(
                    WhatsAppInstance.workspace_id == workspace_id,
                    WhatsAppInstance.is_active.is_(True),
                )
                .order_by(WhatsAppInstance.updated_at.desc())
            )
        )
        .scalars()
        .all()
    )

    gateway_reachable = False
    webrtc_udp_port = 0
    webrtc_public_ips: list[str] = []
    stun_urls: list[str] = []
    udp_configured = False
    public_ip_configured = False
    gw_sessions_map: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []

    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{settings.WHATSAPP_GATEWAY_URL}/api/calls/diagnostics")
        if resp.status_code == 200:
            payload = resp.json()
            if isinstance(payload, dict):
                gateway_reachable = True
                webrtc_udp_port = int(payload.get("webrtc_udp_port") or 0)
                raw_ips = payload.get("webrtc_public_ips")
                if isinstance(raw_ips, list):
                    webrtc_public_ips = [str(ip).strip() for ip in raw_ips if str(ip).strip()]
                raw_stuns = payload.get("stun_urls")
                if isinstance(raw_stuns, list):
                    stun_urls = [str(u).strip() for u in raw_stuns if str(u).strip()]
                udp_configured = bool(payload.get("udp_configured") or webrtc_udp_port > 0)
                public_ip_configured = bool(
                    payload.get("public_ip_configured") or len(webrtc_public_ips) > 0
                )
                raw_sessions = payload.get("sessions")
                if isinstance(raw_sessions, list):
                    for item in raw_sessions:
                        if isinstance(item, dict) and item.get("instance_id"):
                            gw_sessions_map[str(item["instance_id"])] = item
        else:
            warnings.append(
                f"Gateway WhatsApp retornou HTTP {resp.status_code} ao consultar diagnóstico de voz."
            )
    except Exception as exc:
        logger.debug(f"[ConversaCalls] Diagnóstico: gateway indisponível: {exc}")
        warnings.append("Gateway WhatsApp inacessível no momento para chamadas de voz.")

    if gateway_reachable and not udp_configured:
        warnings.append(
            "Porta UDP WebRTC (WEBRTC_UDP_PORT) não configurada no gateway — o áudio não conectará."
        )
    if gateway_reachable and not public_ip_configured:
        warnings.append(
            "IP público WebRTC (WEBRTC_PUBLIC_IP) não configurado no gateway — conexões ICE podem falhar atrás de NAT."
        )

    instances_out: list[ConversaCallInstanceDiagnostic] = []
    any_connected = False
    any_voice_enabled = False
    any_rejected = False

    for inst in db_instances:
        cfg = get_instance_settings(inst)
        gw_info = gw_sessions_map.get(str(inst.id), {})
        gw_connected = bool(gw_info.get("connected"))
        gw_voice_enabled = bool(gw_info.get("enable_voice_calls"))

        if inst.status == "connected":
            any_connected = True
        if cfg.reject_calls:
            any_rejected = True
        if inst.status == "connected" and cfg.enable_voice_calls and not cfg.reject_calls:
            any_voice_enabled = True
            if gateway_reachable and not gw_voice_enabled:
                if await push_instance_config_to_gateway(inst):
                    gw_voice_enabled = True

        ready = bool(
            gateway_reachable
            and udp_configured
            and inst.status == "connected"
            and cfg.enable_voice_calls
            and not cfg.reject_calls
        )
        instances_out.append(
            ConversaCallInstanceDiagnostic(
                instance_id=inst.id,
                name=inst.name,
                phone_number=inst.phone_number,
                status=inst.status,
                enable_voice_calls=cfg.enable_voice_calls,
                reject_calls=cfg.reject_calls,
                gateway_connected=gw_connected,
                gateway_voice_enabled=gw_voice_enabled,
                ready=ready,
            )
        )

    if not any_connected:
        warnings.append("Nenhuma instância WhatsApp conectada neste workspace.")
    elif not any_voice_enabled:
        if any_rejected:
            warnings.append(
                "Chamadas bloqueadas por 'Recusar chamadas' em instância conectada. Desative para ligar."
            )
        else:
            warnings.append(
                "Nenhuma instância conectada está com 'Chamadas de voz 1:1' habilitado."
            )

    voice_ready = bool(gateway_reachable and udp_configured and any(i.ready for i in instances_out))
    return ConversaCallDiagnosticsResponse(
        gateway_reachable=gateway_reachable,
        webrtc_udp_port=webrtc_udp_port,
        webrtc_public_ips=webrtc_public_ips,
        stun_urls=stun_urls,
        udp_configured=udp_configured,
        public_ip_configured=public_ip_configured,
        voice_ready=voice_ready,
        instances=instances_out,
        warnings=warnings,
    )
