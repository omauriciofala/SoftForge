"""Canal bidirecional do Agêntico via Grupos WhatsApp (@g.us) para Tarefas de IA (DevTasks)."""

from __future__ import annotations

import base64
import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, cast

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import AppException, NotFoundException
from src.core.logging import logger
from src.core.queue import FakeQueueClient, get_queue
from src.slices.dev_tasks.models import (
    DEV_TASK_WA_ALL_EVENTS,
    DEV_TASK_WA_DEFAULT_EVENTS,
    TASK_CODE_RE,
    DevTask,
    DevTaskNoteType,
    DevTaskPriority,
    DevTaskType,
    DevTaskWhatsAppGroup,
    DevTaskWhatsAppMessageLink,
    normalize_task_code,
)
from src.slices.dev_tasks.schemas import (
    AgentExecutorProfile,
    DevTaskApprove,
    DevTaskCreate,
    DevTaskExecuteRequest,
    DevTaskNoteCreate,
    DevTaskReturn,
    DevTaskWhatsAppAvailableGroupItem,
    DevTaskWhatsAppGroupCreate,
    DevTaskWhatsAppGroupResponse,
    DevTaskWhatsAppGroupUpdate,
    DevTaskWhatsAppTestSendResponse,
)

AGENTIC_WA_CONTEXT_REF = "agentic_wa_bot"
CRITICAL_TOOLS = frozenset({"execute_dev_task", "fail_dev_task", "delete_dev_task"})
CONFIRMATION_TTL_MINUTES = 10
MAX_TOOL_ITERATIONS = 5

_CONFIRM_WORDS = frozenset(
    {
        "sim",
        "s",
        "confirmo",
        "confirmar",
        "confirmado",
        "ok",
        "pode executar",
        "pode fazer",
        "executa",
        "executar",
        "manda ver",
        "vai",
        "autorizo",
    }
)
_CANCEL_WORDS = frozenset(
    {
        "nao",
        "não",
        "n",
        "cancelar",
        "cancela",
        "aborta",
        "abortar",
        "deixa",
        "negativo",
        "para",
    }
)

_EVENT_TITLES: dict[str, str] = {
    "created": "Nova tarefa registrada",
    "interview": "Entrevista iniciada",
    "interview_question": "Pergunta aberta na entrevista",
    "planned": "Plano fechado (3. Plano)",
    "in_progress": "Execução iniciada (4. Em Execução)",
    "review": "Entrega pronta para homologação (5. Homologação)",
    "completed": "Tarefa concluída (6. Concluída)",
    "blocked": "Tarefa bloqueada",
    "failed": "Falha na execução da tarefa",
    "promoted": "Promovida em produção",
    "note": "Nova nota registrada",
}


def normalize_group_jid(raw: str) -> str:
    """Valida e normaliza JID de grupo WhatsApp (@g.us)."""
    cleaned = (raw or "").strip().lower()
    if not cleaned.endswith("@g.us") or len(cleaned) <= len("@g.us") + 3:
        raise AppException(
            message="Informe um JID de grupo WhatsApp válido terminado em '@g.us' (ex.: 120363000000000101@g.us).",
            status_code=422,
        )
    return cleaned


def normalize_notify_events(events: list[str] | None) -> list[str]:
    """Normaliza lista de eventos proativos preservando ordem e validando catálogo."""
    if events is None:
        return list(DEV_TASK_WA_DEFAULT_EVENTS)
    allowed = set(DEV_TASK_WA_ALL_EVENTS)
    cleaned: list[str] = []
    for item in events:
        token = str(item or "").strip().lower()
        if token in allowed and token not in cleaned:
            cleaned.append(token)
    return cleaned


def normalize_phone_list(phones: list[str] | None) -> list[str]:
    """Extrai dígitos únicos de uma lista opcional de telefones autorizados."""
    if not phones:
        return []
    cleaned: list[str] = []
    for raw in phones:
        digits = re.sub(r"\D+", "", str(raw or ""))
        if len(digits) >= 8 and digits not in cleaned:
            cleaned.append(digits)
    return cleaned


def _extract_sender_digits(sender_phone: str | None, sender_jid: str | None) -> str:
    raw_phone = re.sub(r"\D+", "", str(sender_phone or ""))
    if raw_phone:
        return raw_phone
    jid_local = str(sender_jid or "").split("@", 1)[0].split(":", 1)[0]
    return re.sub(r"\D+", "", jid_local)


def _phones_match(cand_digits: str, allowed_digits: str) -> bool:
    if not cand_digits or not allowed_digits:
        return False
    if cand_digits == allowed_digits:
        return True
    if len(cand_digits) >= 10 and len(allowed_digits) >= 10:
        return cand_digits[-10:] == allowed_digits[-10:]
    return False


def is_sender_authorized(
    group: DevTaskWhatsAppGroup,
    *,
    sender_phone: str | None,
    sender_jid: str | None,
    is_from_me: bool,
) -> bool:
    """Verifica autorização do remetente (aceita is_from_me e lista opcional de telefones)."""
    if is_from_me:
        return True
    whitelist = normalize_phone_list(group.allowed_sender_phones)
    if not whitelist:
        return True
    sender_digits = _extract_sender_digits(sender_phone, sender_jid)
    return any(_phones_match(sender_digits, allowed) for allowed in whitelist)


async def _validate_workspace_instance(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
) -> Any:
    try:
        from src.slices.whatsapp.models import WhatsAppInstance
    except ImportError as exc:
        raise AppException(
            message="Módulo WhatsApp indisponível neste projeto.",
            status_code=400,
        ) from exc

    inst = (
        await session.execute(
            select(WhatsAppInstance).where(
                WhatsAppInstance.id == instance_id,
                WhatsAppInstance.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if inst is None:
        raise NotFoundException(message="Instância do WhatsApp não encontrada neste workspace.")
    return inst


async def _validate_workspace_assistant(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    assistant_id: uuid.UUID | None,
) -> Any | None:
    if assistant_id is None:
        return None
    try:
        from src.slices.ai_assistants.models import AiAssistant
    except ImportError:
        return None

    asst = (
        await session.execute(
            select(AiAssistant).where(
                AiAssistant.id == assistant_id,
                AiAssistant.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if asst is None:
        raise NotFoundException(message="Assistente de IA não encontrado neste workspace.")
    return asst


async def _hydrate_whatsapp_groups(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    groups: list[DevTaskWhatsAppGroup],
) -> list[DevTaskWhatsAppGroupResponse]:
    if not groups:
        return []

    instance_ids = list({g.instance_id for g in groups})
    assistant_ids = list({g.assistant_id for g in groups if g.assistant_id is not None})

    instances_by_id: dict[uuid.UUID, Any] = {}
    if instance_ids:
        try:
            from src.slices.whatsapp.models import WhatsAppInstance

            rows = (
                await session.execute(
                    select(WhatsAppInstance).where(
                        WhatsAppInstance.workspace_id == workspace_id,
                        WhatsAppInstance.id.in_(instance_ids),
                    )
                )
            ).scalars().all()
            instances_by_id = {row.id: row for row in rows}
        except ImportError:
            pass

    assistants_by_id: dict[uuid.UUID, Any] = {}
    if assistant_ids:
        try:
            from src.slices.ai_assistants.models import AiAssistant

            asst_rows = (
                await session.execute(
                    select(AiAssistant).where(
                        AiAssistant.workspace_id == workspace_id,
                        AiAssistant.id.in_(assistant_ids),
                    )
                )
            ).scalars().all()
            assistants_by_id = {row.id: row for row in asst_rows}
        except ImportError:
            pass

    result: list[DevTaskWhatsAppGroupResponse] = []
    for grp in groups:
        item = DevTaskWhatsAppGroupResponse.model_validate(grp)
        inst = instances_by_id.get(grp.instance_id)
        if inst is not None:
            item.instance_name = getattr(inst, "name", None)
            item.instance_status = getattr(inst, "status", None)
            item.instance_enable_agentic = bool(getattr(inst, "enable_agentic", False))
        if grp.assistant_id is not None:
            asst = assistants_by_id.get(grp.assistant_id)
            if asst is not None:
                item.assistant_name = getattr(asst, "name", None)
        result.append(item)
    return result


async def list_whatsapp_groups(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[DevTaskWhatsAppGroupResponse]:
    stmt = (
        select(DevTaskWhatsAppGroup)
        .where(DevTaskWhatsAppGroup.workspace_id == workspace_id)
        .order_by(DevTaskWhatsAppGroup.created_at.desc())
    )
    groups = list((await session.execute(stmt)).scalars().all())
    return await _hydrate_whatsapp_groups(session, workspace_id, groups)


async def create_whatsapp_group(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: DevTaskWhatsAppGroupCreate,
    *,
    created_by_id: uuid.UUID | None = None,
) -> DevTaskWhatsAppGroupResponse:
    await _validate_workspace_instance(session, workspace_id, req.instance_id)
    await _validate_workspace_assistant(session, workspace_id, req.assistant_id)

    clean_jid = normalize_group_jid(req.group_jid)
    clean_name = (req.group_name or "").strip() or clean_jid

    dup = (
        await session.execute(
            select(DevTaskWhatsAppGroup).where(
                DevTaskWhatsAppGroup.workspace_id == workspace_id,
                DevTaskWhatsAppGroup.instance_id == req.instance_id,
                DevTaskWhatsAppGroup.group_jid == clean_jid,
            )
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppException(
            message=f"O grupo '{clean_jid}' já está cadastrado para esta instância neste workspace.",
            status_code=409,
        )

    grp = DevTaskWhatsAppGroup(
        workspace_id=workspace_id,
        instance_id=req.instance_id,
        group_jid=clean_jid,
        group_name=clean_name[:160],
        assistant_id=req.assistant_id,
        is_active=bool(req.is_active),
        notify_events=normalize_notify_events(req.notify_events),
        allowed_sender_phones=normalize_phone_list(req.allowed_sender_phones),
        memory_window_size=max(4, min(30, int(req.memory_window_size))),
        created_by_id=created_by_id,
    )
    session.add(grp)
    await session.flush()
    await session.refresh(grp)
    return (await _hydrate_whatsapp_groups(session, workspace_id, [grp]))[0]


async def _get_whatsapp_group_or_404(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
) -> DevTaskWhatsAppGroup:
    grp = (
        await session.execute(
            select(DevTaskWhatsAppGroup).where(
                DevTaskWhatsAppGroup.id == group_id,
                DevTaskWhatsAppGroup.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if grp is None:
        raise NotFoundException(message="Grupo WhatsApp do Agêntico não encontrado.")
    return grp


async def update_whatsapp_group(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    req: DevTaskWhatsAppGroupUpdate,
) -> DevTaskWhatsAppGroupResponse:
    grp = await _get_whatsapp_group_or_404(session, workspace_id, group_id)

    next_instance_id = req.instance_id or grp.instance_id
    if req.instance_id is not None:
        await _validate_workspace_instance(session, workspace_id, next_instance_id)

    next_jid = normalize_group_jid(req.group_jid) if req.group_jid is not None else grp.group_jid

    if next_instance_id != grp.instance_id or next_jid != grp.group_jid:
        dup = (
            await session.execute(
                select(DevTaskWhatsAppGroup).where(
                    DevTaskWhatsAppGroup.workspace_id == workspace_id,
                    DevTaskWhatsAppGroup.instance_id == next_instance_id,
                    DevTaskWhatsAppGroup.group_jid == next_jid,
                    DevTaskWhatsAppGroup.id != grp.id,
                )
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise AppException(
                message=f"Já existe outro cadastro para o grupo '{next_jid}' nesta instância.",
                status_code=409,
            )

    if req.clear_assistant:
        grp.assistant_id = None
    elif req.assistant_id is not None:
        await _validate_workspace_assistant(session, workspace_id, req.assistant_id)
        grp.assistant_id = req.assistant_id

    grp.instance_id = next_instance_id
    grp.group_jid = next_jid
    if req.group_name is not None:
        grp.group_name = (req.group_name.strip() or next_jid)[:160]
    if req.is_active is not None:
        grp.is_active = bool(req.is_active)
    if req.notify_events is not None:
        grp.notify_events = normalize_notify_events(req.notify_events)
    if req.allowed_sender_phones is not None:
        grp.allowed_sender_phones = normalize_phone_list(req.allowed_sender_phones)
    if req.memory_window_size is not None:
        grp.memory_window_size = max(4, min(30, int(req.memory_window_size)))

    session.add(grp)
    await session.flush()
    await session.refresh(grp)
    return (await _hydrate_whatsapp_groups(session, workspace_id, [grp]))[0]


async def delete_whatsapp_group(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
) -> None:
    grp = await _get_whatsapp_group_or_404(session, workspace_id, group_id)
    await session.delete(grp)
    await session.flush()


async def list_available_whatsapp_groups(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
) -> list[DevTaskWhatsAppAvailableGroupItem]:
    instance = await _validate_workspace_instance(session, workspace_id, instance_id)

    registered_jids = {
        str(j).strip().lower()
        for j in (
            await session.execute(
                select(DevTaskWhatsAppGroup.group_jid).where(
                    DevTaskWhatsAppGroup.workspace_id == workspace_id,
                    DevTaskWhatsAppGroup.instance_id == instance_id,
                )
            )
        ).scalars().all()
    }

    groups_by_jid: dict[str, DevTaskWhatsAppAvailableGroupItem] = {}

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(
                f"{settings.WHATSAPP_GATEWAY_URL}/api/sessions/{instance.id}/groups"
            )
            if resp.status_code == 200:
                gw_json = resp.json()
                for g in gw_json.get("data") or gw_json.get("groups") or []:
                    jid = str(g.get("JID") or g.get("jid") or "").strip().lower()
                    if jid.endswith("@g.us"):
                        name = str(g.get("Name") or g.get("name") or g.get("subject") or jid).strip()
                        groups_by_jid[jid] = DevTaskWhatsAppAvailableGroupItem(
                            jid=jid,
                            name=name,
                            description=str(g.get("description") or ""),
                            participant_count=int(g.get("participant_count") or 0),
                            already_registered=jid in registered_jids,
                        )
    except Exception:
        pass

    try:
        from src.slices.conversa.models import ConversaWhatsAppGroup

        rows = (
            await session.execute(
                select(ConversaWhatsAppGroup).where(
                    ConversaWhatsAppGroup.workspace_id == workspace_id
                )
            )
        ).scalars().all()
        for row in rows:
            jid = (row.group_jid or "").strip().lower()
            if jid.endswith("@g.us") and jid not in groups_by_jid:
                groups_by_jid[jid] = DevTaskWhatsAppAvailableGroupItem(
                    jid=jid,
                    name=(row.subject or jid).strip(),
                    description=row.description or "",
                    participant_count=int(row.participant_count or 0),
                    already_registered=jid in registered_jids,
                )
    except ImportError:
        pass

    try:
        from src.slices.whatsapp.models import WhatsAppConversation

        convs = (
            await session.execute(
                select(WhatsAppConversation).where(
                    WhatsAppConversation.workspace_id == workspace_id,
                    WhatsAppConversation.instance_id == instance_id,
                )
            )
        ).scalars().all()
        for conv in convs:
            jid = (conv.contact_phone or "").strip().lower()
            if jid.endswith("@g.us") and jid not in groups_by_jid:
                groups_by_jid[jid] = DevTaskWhatsAppAvailableGroupItem(
                    jid=jid,
                    name=(conv.contact_name or jid).strip(),
                    already_registered=jid in registered_jids,
                )
    except ImportError:
        pass

    return sorted(groups_by_jid.values(), key=lambda item: item.name.lower())


async def send_test_whatsapp_group_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    custom_message: str | None = None,
) -> DevTaskWhatsAppTestSendResponse:
    grp = await _get_whatsapp_group_or_404(session, workspace_id, group_id)
    inst = await _validate_workspace_instance(session, workspace_id, grp.instance_id)

    if not getattr(inst, "is_active", False):
        raise AppException(
            message="A instância WhatsApp vinculada a este grupo está inativa.",
            status_code=400,
        )

    try:
        from src.slices.whatsapp.schemas import WhatsAppMessageSendRequest
        from src.slices.whatsapp.service import send_message as wa_send_message
    except ImportError as exc:
        raise AppException(
            message="Serviço de envio WhatsApp indisponível.",
            status_code=400,
        ) from exc

    body = (custom_message or "").strip() or (
        f"🤖 *SoftForge Agêntico conectado!*\n\n"
        f"Grupo *{grp.group_name}* (`{grp.group_jid}`) homologado para notificações e comandos de Tarefas de IA.\n"
        f"_Você pode responder citando mensagens de tarefas ou enviar pedidos em linguagem natural._"
    )
    msg = await wa_send_message(
        session=session,
        workspace_id=workspace_id,
        instance_id=grp.instance_id,
        req=WhatsAppMessageSendRequest(
            to_phone=grp.group_jid,
            content=body,
            context_ref=AGENTIC_WA_CONTEXT_REF,
        ),
    )

    if msg.external_id:
        session.add(
            DevTaskWhatsAppMessageLink(
                workspace_id=workspace_id,
                group_id=grp.id,
                external_message_id=msg.external_id,
                direction="outbound_notification",
                sender_key="bot",
            )
        )
        await session.flush()

    ok = msg.status != "failed"
    detail = (
        "Mensagem de teste enviada ao grupo."
        if ok
        else f"Falha ao enviar para o gateway: {msg.error_message or 'erro desconhecido'}"
    )
    if ok and not getattr(inst, "enable_agentic", False):
        detail += " Atenção: ative o objetivo '3. Agêntico' na instância WhatsApp para habilitar notificações automáticas e respostas."

    return DevTaskWhatsAppTestSendResponse(
        ok=ok,
        external_message_id=msg.external_id,
        status=msg.status,
        detail=detail,
    )


def format_task_notification_message(
    event_type: str,
    task: DevTask,
    extra: dict[str, Any] | None = None,
) -> str:
    """Formata notificação proativa limpa em português para envio em grupo WhatsApp."""
    extra_data = extra or {}
    title_label = _EVENT_TITLES.get(event_type, f"Atualização ({event_type})")
    project_label = task.project_name or task.domain_target or settings.default_domain
    code = task.formatted_number

    lines = [
        f"*{title_label}*",
        f"Tarefa: *{code}* — {task.title}",
        f"Projeto: `{project_label}` • Fatia: `{task.slice_name}`",
    ]

    if event_type == "planned":
        files_count = len(task.target_files or [])
        criteria_count = len(task.acceptance_criteria or [])
        lines.append(
            f"Contrato pronto: {files_count} arquivo(s)-alvo e {criteria_count} critério(s) de aceite."
        )
    elif event_type == "review":
        summary = (task.delivery_summary or "").strip()
        if summary:
            lines.append(f"Entrega: {summary[:400]}")
        if task.dev_commit_sha:
            lines.append(f"Commit dev: `{task.dev_commit_sha[:12]}`")
    elif event_type in ("blocked", "failed"):
        reason = str(extra_data.get("reason") or task.dispatch_error or "").strip()
        if reason == "timeout":
            lines.append("Motivo: Timeout do watchdog de execução autônoma atingido.")
        elif reason:
            lines.append(f"Motivo: {reason[:400]}")
    elif event_type == "interview_question":
        questions = extra_data.get("open_questions") or []
        if isinstance(questions, list) and questions:
            lines.append("Pergunta(s) pendente(s):")
            for q in questions[:5]:
                lines.append(f"• {str(q).strip()}")
    elif event_type == "promoted":
        version = str(extra_data.get("prod_version") or task.prod_version or "").strip()
        if version:
            lines.append(f"Versão em produção: *{version}*")
    elif event_type == "note":
        author = str(extra_data.get("author") or "Operador").strip()
        content = str(extra_data.get("content") or "").strip()
        if content:
            lines.append(f"Nota ({author}): {content[:350]}")
    elif task.description:
        lines.append(f"Resumo: {task.description.strip()[:260]}")

    lines.append("")
    lines.append(f"_Responda citando esta mensagem para interagir com {code}._")
    return "\n".join(lines)


async def enqueue_dev_task_whatsapp_notification(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    event_type: str,
    task: DevTask,
    extra: dict[str, Any] | None = None,
) -> bool:
    """Enfileira notificação WhatsApp para grupos configurados (não-bloqueante)."""
    try:
        has_group = (
            await session.execute(
                select(DevTaskWhatsAppGroup.id)
                .where(
                    DevTaskWhatsAppGroup.workspace_id == workspace_id,
                    DevTaskWhatsAppGroup.is_active.is_(True),
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if has_group is None:
            return False

        safe_extra = dict(extra or {})
        queue = await get_queue()
        if isinstance(queue, FakeQueueClient):
            await dispatch_dev_task_whatsapp_notification(
                session,
                workspace_id=workspace_id,
                event_type=event_type,
                task_id=task.id,
                extra=safe_extra,
            )
            return True

        await queue.enqueue(
            "dispatch_dev_task_whatsapp_notification_task",
            workspace_id=str(workspace_id),
            event_type=event_type,
            task_id=str(task.id),
            extra=safe_extra,
        )
        return True
    except Exception as exc:
        logger.warning(
            "[DevTasks->WhatsApp] Falha não-bloqueante ao enfileirar notificação %s (%s): %s",
            event_type,
            getattr(task, "code", None),
            exc,
        )
        return False


async def dispatch_dev_task_whatsapp_notification(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    event_type: str,
    task_id: uuid.UUID,
    extra: dict[str, Any] | None = None,
) -> dict[str, int]:
    """Despacha notificação de Tarefa de IA para todos os grupos elegíveis do workspace."""
    task = (
        await session.execute(
            select(DevTask).where(
                DevTask.id == task_id,
                DevTask.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if task is None:
        return {"sent": 0, "skipped": 0}

    groups = list(
        (
            await session.execute(
                select(DevTaskWhatsAppGroup).where(
                    DevTaskWhatsAppGroup.workspace_id == workspace_id,
                    DevTaskWhatsAppGroup.is_active.is_(True),
                )
            )
        ).scalars().all()
    )
    eligible_groups = [
        g for g in groups if event_type in (g.notify_events or list(DEV_TASK_WA_DEFAULT_EVENTS))
    ]
    if not eligible_groups:
        return {"sent": 0, "skipped": len(groups)}

    try:
        from src.slices.whatsapp.models import WhatsAppInstance
        from src.slices.whatsapp.schemas import WhatsAppMessageSendRequest
        from src.slices.whatsapp.service import send_message as wa_send_message
    except ImportError:
        return {"sent": 0, "skipped": len(eligible_groups)}

    inst_ids = list({g.instance_id for g in eligible_groups})
    instances = {
        inst.id: inst
        for inst in (
            await session.execute(
                select(WhatsAppInstance).where(
                    WhatsAppInstance.workspace_id == workspace_id,
                    WhatsAppInstance.id.in_(inst_ids),
                )
            )
        ).scalars().all()
    }

    text = format_task_notification_message(event_type, task, extra)
    sent_count = 0
    skipped_count = 0

    for grp in eligible_groups:
        inst = instances.get(grp.instance_id)
        if inst is None or not getattr(inst, "is_active", False) or not getattr(inst, "enable_agentic", False):
            skipped_count += 1
            continue
        try:
            msg = await wa_send_message(
                session=session,
                workspace_id=workspace_id,
                instance_id=grp.instance_id,
                req=WhatsAppMessageSendRequest(
                    to_phone=grp.group_jid,
                    content=text,
                    context_ref=AGENTIC_WA_CONTEXT_REF,
                ),
            )
            if msg.external_id:
                session.add(
                    DevTaskWhatsAppMessageLink(
                        workspace_id=workspace_id,
                        group_id=grp.id,
                        external_message_id=msg.external_id,
                        direction="outbound_notification",
                        task_id=task.id,
                        task_code=task.code,
                        sender_key="bot",
                    )
                )
            sent_count += 1
        except Exception as exc:
            logger.warning(
                "[DevTasks->WhatsApp] Erro ao enviar notificação %s para grupo %s: %s",
                task.code,
                grp.group_jid,
                exc,
            )
            skipped_count += 1

    await session.flush()
    return {"sent": sent_count, "skipped": skipped_count}


async def is_bot_outbound_or_processed(
    session: AsyncSession,
    group_id: uuid.UUID,
    external_message_id: str | None,
    context_ref: str | None = None,
) -> bool:
    """Previne loops verificando contexto do bot e registro prévio em DevTaskWhatsAppMessageLink."""
    if context_ref == AGENTIC_WA_CONTEXT_REF:
        return True
    ext = (external_message_id or "").strip()
    if not ext:
        return False
    existing = (
        await session.execute(
            select(DevTaskWhatsAppMessageLink.id)
            .where(
                DevTaskWhatsAppMessageLink.group_id == group_id,
                DevTaskWhatsAppMessageLink.external_message_id == ext,
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return True

    try:
        from src.slices.whatsapp.models import WhatsAppMessage

        wa_msg_ctx = (
            await session.execute(
                select(WhatsAppMessage.context_ref)
                .where(WhatsAppMessage.external_id == ext)
                .limit(1)
            )
        ).scalar_one_or_none()
        if wa_msg_ctx == AGENTIC_WA_CONTEXT_REF:
            return True
    except ImportError:
        pass
    return False


async def _extract_audio_bytes(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    media_url: str | None,
    media_data_b64: str | None = None,
    media_mimetype: str | None = None,
) -> tuple[bytes, str, str] | None:
    mime = (media_mimetype or "audio/ogg").split(";", 1)[0].strip() or "audio/ogg"
    ext_map = {
        "audio/ogg": "ogg",
        "audio/mpeg": "mp3",
        "audio/mp4": "m4a",
        "audio/wav": "wav",
        "audio/webm": "webm",
    }
    filename = f"whatsapp_audio.{ext_map.get(mime, 'ogg')}"

    if media_data_b64 and media_data_b64.strip():
        raw_b64 = media_data_b64.strip()
        if "," in raw_b64 and raw_b64.lower().startswith("data:"):
            raw_b64 = raw_b64.split(",", 1)[1]
        try:
            return base64.b64decode(raw_b64), filename, mime
        except Exception:
            pass

    clean_url = (media_url or "").strip()
    if not clean_url:
        return None

    m = re.search(r"/api/v1/storage/files/([0-9a-fA-F-]{36})", clean_url)
    if m:
        try:
            from src.slices.storage.models import StoredFile
            from src.slices.storage.service import read_bytes

            file_uuid = uuid.UUID(m.group(1))
            stored = (
                await session.execute(
                    select(StoredFile).where(
                        StoredFile.id == file_uuid,
                        StoredFile.workspace_id == workspace_id,
                    )
                )
            ).scalar_one_or_none()
            if stored is not None:
                return (
                    read_bytes(stored.storage_path),
                    stored.filename or filename,
                    stored.content_type or mime,
                )
        except Exception as exc:
            logger.warning("[DevTasks<-WhatsApp] Falha ao ler áudio arquivado: %s", exc)

    target_url = clean_url
    if target_url.startswith("/"):
        target_url = f"{settings.WHATSAPP_GATEWAY_URL.rstrip('/')}{target_url}"
    if target_url.startswith("http://") or target_url.startswith("https://"):
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(target_url)
                if resp.status_code == 200 and resp.content:
                    return resp.content, filename, mime
        except Exception as exc:
            logger.warning("[DevTasks<-WhatsApp] Falha ao baixar áudio do gateway: %s", exc)

    return None


async def _resolve_quoted_task_context(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    quoted_message_id: str | None,
    quoted_text: str | None,
) -> DevTask | None:
    from src.slices.dev_tasks.service import resolve_dev_task_by_ref

    q_id = (quoted_message_id or "").strip()
    if q_id:
        link = (
            await session.execute(
                select(DevTaskWhatsAppMessageLink)
                .where(
                    DevTaskWhatsAppMessageLink.group_id == group_id,
                    DevTaskWhatsAppMessageLink.external_message_id == q_id,
                )
                .order_by(DevTaskWhatsAppMessageLink.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if link is not None:
            ref = link.task_id or link.task_code
            if ref:
                try:
                    return await resolve_dev_task_by_ref(session, workspace_id, ref)
                except AppException:
                    pass

    if quoted_text:
        for token in re.findall(r"[2-9A-HJ-NP-Za-hj-np-z]{3}-[2-9A-HJ-NP-Za-hj-np-z]{3}", quoted_text):
            norm = normalize_task_code(token)
            if norm and TASK_CODE_RE.match(norm):
                try:
                    return await resolve_dev_task_by_ref(session, workspace_id, norm)
                except AppException:
                    continue
    return None


async def _load_recent_group_memory(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    group_jid: str,
    limit: int,
    exclude_ext_id: str | None = None,
) -> list[dict[str, str]]:
    try:
        from src.slices.whatsapp.models import WhatsAppMessage
    except ImportError:
        return []

    rows = list(
        (
            await session.execute(
                select(WhatsAppMessage)
                .where(
                    WhatsAppMessage.workspace_id == workspace_id,
                    WhatsAppMessage.instance_id == instance_id,
                    WhatsAppMessage.to_phone == group_jid,
                )
                .order_by(WhatsAppMessage.created_at.desc())
                .limit(max(4, min(30, limit)) + 2)
            )
        ).scalars().all()
    )
    rows.reverse()

    history: list[dict[str, str]] = []
    for row in rows:
        if exclude_ext_id and row.external_id == exclude_ext_id:
            continue
        body = (row.content or row.caption or "").strip()
        if not body:
            continue
        if row.context_ref == AGENTIC_WA_CONTEXT_REF:
            history.append({"role": "assistant", "content": body})
        else:
            sender_label = (row.sender_name or row.from_phone or "Participante").strip()
            history.append({"role": "user", "content": f"[{sender_label}]: {body}"})
    return history[-limit:]


def _classify_confirmation_reply(text: str) -> Literal["confirm", "cancel", "other"]:
    cleaned = re.sub(r"[!.?,]+$", "", (text or "").strip().lower())
    cleaned = re.sub(r"\s+", " ", cleaned)
    if cleaned in _CONFIRM_WORDS:
        return "confirm"
    if cleaned in _CANCEL_WORDS:
        return "cancel"
    return "other"


async def _find_pending_confirmation(
    session: AsyncSession,
    group_id: uuid.UUID,
    sender_key: str,
) -> DevTaskWhatsAppMessageLink | None:
    links = list(
        (
            await session.execute(
                select(DevTaskWhatsAppMessageLink)
                .where(
                    DevTaskWhatsAppMessageLink.group_id == group_id,
                    DevTaskWhatsAppMessageLink.sender_key == sender_key,
                    DevTaskWhatsAppMessageLink.pending_confirmation_json.is_not(None),
                )
                .order_by(DevTaskWhatsAppMessageLink.created_at.desc())
                .limit(5)
            )
        ).scalars().all()
    )
    now = datetime.now(UTC)
    for link in links:
        payload = link.pending_confirmation_json
        if not isinstance(payload, dict) or payload.get("consumed"):
            continue
        exp_raw = str(payload.get("expires_at") or "").strip()
        if exp_raw:
            try:
                exp_dt = datetime.fromisoformat(exp_raw)
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=UTC)
                if exp_dt <= now:
                    continue
            except ValueError:
                pass
        return link
    return None


async def _resolve_group_assistant(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    assistant_id: uuid.UUID | None,
) -> Any | None:
    try:
        from src.slices.ai_assistants.models import AiAssistant
    except ImportError:
        return None

    if assistant_id is not None:
        asst = (
            await session.execute(
                select(AiAssistant).where(
                    AiAssistant.id == assistant_id,
                    AiAssistant.workspace_id == workspace_id,
                    AiAssistant.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if asst is not None:
            return asst

    return (
        await session.execute(
            select(AiAssistant)
            .where(
                AiAssistant.workspace_id == workspace_id,
                AiAssistant.is_active.is_(True),
                AiAssistant.is_default.is_(True),
            )
            .limit(1)
        )
    ).scalar_one_or_none()


def _parse_assistant_json(raw_text: str) -> dict[str, Any] | None:
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return None
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    candidate = fenced.group(1) if fenced else cleaned
    try:
        parsed = json.loads(candidate)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(candidate[start : end + 1])
                return parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                return None
    return None


def _build_assistant_system_prompt(
    assistant_prompt: str | None,
    quoted_task: DevTask | None,
    sender_label: str,
) -> str:
    quoted_ctx = ""
    if quoted_task is not None:
        quoted_ctx = (
            f"\nCONTEXTO CITADO (REPLY): O usuário respondeu a uma mensagem vinculada à tarefa "
            f"{quoted_task.formatted_number} ('{quoted_task.title}', status='{quoted_task.status}', "
            f"slice='{quoted_task.slice_name}', domínio='{quoted_task.domain_target}').\n"
        )

    base_persona = (assistant_prompt or "").strip() or (
        "Você é o Orquestrador Agêntico do SoftForge no WhatsApp. "
        "Responda sempre em português do Brasil claro, objetivo e compatível com WhatsApp."
    )
    return (
        f"{base_persona}\n\n"
        f"Você está operando em um grupo WhatsApp dedicado às Tarefas de IA (DevTasks). "
        f"Remetente atual: {sender_label}.{quoted_ctx}\n"
        "REGRAS DE RESPOSTA E PROTOCOLO JSON:\n"
        "Você DEVE responder exclusivamente com um objeto JSON válido em um destes dois formatos:\n"
        '1) Para chamar uma ferramenta: {"type": "tool_call", "tool": "<nome>", "arguments": {...}}\n'
        '2) Para responder ao usuário: {"type": "final", "message": "<texto para WhatsApp>", "task_code": "<XXX-XXX opcional>"}\n\n'
        "CATÁLOGO DE FERRAMENTAS DISPONÍVEIS:\n"
        "- list_dev_tasks: {status?, project?, slice_name?, limit?} -> lista tarefas (status: draft, new, interview, planned, in_progress, review, completed, blocked, failed)\n"
        "- get_dev_task: {task_ref} -> obtém detalhes, plano, perguntas abertas e notas da tarefa (código XXX-XXX ou UUID)\n"
        "- get_stage_counts: {} -> contagem de tarefas por estágio\n"
        "- list_projects: {} -> lista projetos ativos do workspace\n"
        "- create_dev_task: {title, instruction?, slice_name?, task_type?, priority?, project?, initial_status?} -> cria tarefa (padrão initial_status='draft')\n"
        "- confirm_dev_task: {task_ref} -> confirma rascunho draft -> new\n"
        "- start_interview_dev_task: {task_ref} -> move new -> interview\n"
        "- answer_open_question: {task_ref, question, answer} -> responde pergunta em aberto na compilação\n"
        "- compile_interview: {task_ref} -> compila entrevista da tarefa\n"
        "- add_dev_task_note: {task_ref, content, note_type?} -> adiciona nota de progresso/decisão\n"
        "- approve_dev_task: {task_ref, note?} -> aprova tarefa em 5. Homologação (review -> completed)\n"
        "- return_dev_task: {task_ref, reason} -> devolve tarefa em 5. Homologação para 3. Plano\n"
        "- execute_dev_task: {task_ref, agent_profile?, force_new_session?} -> [CRÍTICA: exige confirmação] dispara execução no PTY\n"
        "- fail_dev_task: {task_ref, reason, is_blocked?} -> [CRÍTICA: exige confirmação] marca tarefa como bloqueada/falha\n"
        "- delete_dev_task: {task_ref} -> [CRÍTICA: exige confirmação] exclui tarefa\n\n"
        "Nunca invente códigos de tarefas; consulte get_dev_task ou list_dev_tasks antes."
    )


def _describe_critical_action(tool_name: str, args: dict[str, Any]) -> str:
    ref = str(args.get("task_ref") or args.get("task_id") or "").strip() or "selecionada"
    if tool_name == "execute_dev_task":
        prof = str(args.get("agent_profile") or "padrão").strip()
        return f"disparar execução autônoma no PTY para a tarefa *{ref}* (perfil `{prof}`)"
    if tool_name == "fail_dev_task":
        mode = "marcar como bloqueada" if args.get("is_blocked", True) else "marcar como falha"
        return f"{mode} a tarefa *{ref}* (motivo: {args.get('reason') or 'não informado'})"
    if tool_name == "delete_dev_task":
        return f"excluir permanentemente a tarefa *{ref}*"
    return f"executar `{tool_name}` em *{ref}*"


async def _execute_assistant_tool(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    tool_name: str,
    args: dict[str, Any],
    *,
    actor_label: str,
    tech_user_id: uuid.UUID,
    tech_user_email: str,
) -> tuple[dict[str, Any], str | None]:
    from src.slices.dev_tasks.interview import answer_open_question, compile_dev_task_interview
    from src.slices.dev_tasks.schemas import (
        DevTaskAnswerQuestionRequest,
        DevTaskCompileInterviewRequest,
    )
    from src.slices.dev_tasks.service import (
        add_dev_task_note,
        approve_dev_task,
        confirm_new_dev_task,
        create_dev_task,
        delete_dev_task,
        execute_dev_task,
        fail_dev_task,
        get_dev_task_stage_counts,
        list_dev_tasks,
        resolve_dev_task_by_ref,
        resolve_project_ref_for_dev_task,
        return_dev_task,
        start_interview_dev_task,
    )

    if tool_name == "list_dev_tasks":
        proj_id = None
        if args.get("project"):
            proj_id = await resolve_project_ref_for_dev_task(session, workspace_id, str(args["project"]))
        items, total = await list_dev_tasks(
            session,
            workspace_id,
            status=args.get("status"),
            slice_name=args.get("slice_name"),
            project_id=proj_id,
            limit=min(20, max(1, int(args.get("limit") or 10))),
        )
        return {
            "total": total,
            "items": [
                {
                    "code": t.formatted_number,
                    "title": t.title,
                    "status": t.status,
                    "priority": t.priority,
                    "slice": t.slice_name,
                    "project": t.project_name or t.domain_target,
                }
                for t in items
            ],
        }, None

    if tool_name == "get_dev_task":
        task = await resolve_dev_task_by_ref(session, workspace_id, str(args.get("task_ref") or ""))
        return {
            "code": task.formatted_number,
            "title": task.title,
            "status": task.status,
            "priority": task.priority,
            "slice": task.slice_name,
            "project": task.project_name or task.domain_target,
            "description": (task.description or "")[:600],
            "delivery_summary": (task.delivery_summary or "")[:600],
            "target_files": task.target_files,
            "notes": [
                {"author": n.author, "type": n.note_type, "content": n.content[:240]}
                for n in (task.notes or [])[-5:]
            ],
        }, task.formatted_number

    if tool_name == "get_stage_counts":
        return await get_dev_task_stage_counts(session, workspace_id, root_only=True), None

    if tool_name == "list_projects":
        try:
            from src.slices.projects.models import Project

            projs = list(
                (
                    await session.execute(
                        select(Project)
                        .where(Project.workspace_id == workspace_id, Project.is_archived.is_(False))
                        .order_by(Project.name.asc())
                    )
                ).scalars().all()
            )
            return {
                "projects": [{"name": p.name, "slug": p.slug, "domain": p.domain} for p in projs]
            }, None
        except ImportError:
            return {"projects": []}, None

    if tool_name == "create_dev_task":
        proj_id = None
        if args.get("project"):
            proj_id = await resolve_project_ref_for_dev_task(session, workspace_id, str(args["project"]))
        req = DevTaskCreate(
            title=str(args.get("title") or "Nova demanda via WhatsApp").strip()[:200],
            instruction=str(args.get("instruction") or args.get("description") or "").strip() or None,
            slice_name=str(args.get("slice_name") or "core").strip() or "core",
            task_type=DevTaskType(str(args.get("task_type") or "feature").strip() or "feature"),
            priority=DevTaskPriority(str(args.get("priority") or "medium").strip() or "medium"),
            project_id=proj_id,
            initial_status=str(args.get("initial_status") or "draft").strip(),
            assigned_agent=actor_label,
        )
        task = await create_dev_task(session, workspace_id, req, created_by_id=tech_user_id)
        return {
            "code": task.formatted_number,
            "title": task.title,
            "status": task.status,
        }, task.formatted_number

    if tool_name == "confirm_dev_task":
        task = await confirm_new_dev_task(
            session, workspace_id, str(args.get("task_ref") or ""), author=actor_label
        )
        return {"code": task.formatted_number, "status": task.status}, task.formatted_number

    if tool_name == "start_interview_dev_task":
        task = await start_interview_dev_task(
            session, workspace_id, str(args.get("task_ref") or ""), author=actor_label
        )
        return {"code": task.formatted_number, "status": task.status}, task.formatted_number

    if tool_name == "answer_open_question":
        ans_res = await answer_open_question(
            session,
            workspace_id,
            str(args.get("task_ref") or ""),
            DevTaskAnswerQuestionRequest(
                question=str(args.get("question") or ""),
                answer=str(args.get("answer") or ""),
                author=actor_label,
            ),
            user_id=tech_user_id,
            default_author=actor_label,
        )
        return {
            "code": ans_res.task.formatted_number,
            "answered_question": ans_res.answered_question,
            "status": ans_res.task.status,
        }, ans_res.task.formatted_number

    if tool_name == "compile_interview":
        comp_res = await compile_dev_task_interview(
            session,
            workspace_id,
            str(args.get("task_ref") or ""),
            DevTaskCompileInterviewRequest(use_ai=True),
            user_id=tech_user_id,
        )
        return {
            "code": comp_res.task.formatted_number,
            "status": comp_res.task.status,
            "open_questions": comp_res.self_evaluation.open_questions,
        }, comp_res.task.formatted_number

    if tool_name == "add_dev_task_note":
        note = await add_dev_task_note(
            session,
            workspace_id,
            str(args.get("task_ref") or ""),
            DevTaskNoteCreate(
                content=str(args.get("content") or ""),
                author=actor_label,
                note_type=DevTaskNoteType(str(args.get("note_type") or "progress")),
            ),
        )
        return {"ok": True, "note_id": str(note.id)}, normalize_task_code(str(args.get("task_ref") or ""))

    if tool_name == "approve_dev_task":
        task = await approve_dev_task(
            session,
            workspace_id,
            str(args.get("task_ref") or ""),
            DevTaskApprove(author=actor_label, note=args.get("note")),
        )
        return {"code": task.formatted_number, "status": task.status}, task.formatted_number

    if tool_name == "return_dev_task":
        task = await return_dev_task(
            session,
            workspace_id,
            str(args.get("task_ref") or ""),
            DevTaskReturn(author=actor_label, reason=str(args.get("reason") or "Ajuste solicitado via WhatsApp")),
        )
        return {"code": task.formatted_number, "status": task.status}, task.formatted_number

    if tool_name == "execute_dev_task":
        raw_profile = str(args.get("agent_profile") or "agy").strip().lower()
        if raw_profile not in ("agy", "claude", "codex", "opencode", "hermes"):
            raw_profile = "agy"
        profile_val = cast(AgentExecutorProfile, raw_profile)
        force_new = bool(args.get("force_new_session", False))
        exec_res = await execute_dev_task(
            session,
            workspace_id,
            str(args.get("task_ref") or ""),
            DevTaskExecuteRequest(
                agent_profile=profile_val,
                resume_conversation=not force_new,
            ),
            user_id=tech_user_id,
            user_email=tech_user_email,
            dispatch_source=f"WhatsApp ({actor_label})",
        )
        return {
            "code": exec_res.task.formatted_number,
            "status": exec_res.task.status,
            "terminal_session_id": exec_res.session_id,
            "agent_profile": exec_res.agent_profile,
        }, exec_res.task.formatted_number

    if tool_name == "fail_dev_task":
        task = await fail_dev_task(
            session,
            workspace_id,
            str(args.get("task_ref") or ""),
            reason=str(args.get("reason") or "Bloqueada via WhatsApp"),
            is_blocked=bool(args.get("is_blocked", True)),
        )
        return {"code": task.formatted_number, "status": task.status}, task.formatted_number

    if tool_name == "delete_dev_task":
        ref = str(args.get("task_ref") or "")
        task = await resolve_dev_task_by_ref(session, workspace_id, ref)
        code = task.formatted_number
        await delete_dev_task(session, workspace_id, task.id)
        return {"deleted": True, "code": code}, code

    raise AppException(message=f"Ferramenta desconhecida: {tool_name}", status_code=400)


async def _resolve_tech_user(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> tuple[uuid.UUID, str]:
    from src.slices.auth.models import User
    from src.slices.workspaces.models import Workspace

    owner_row = (
        await session.execute(
            select(User)
            .join(Workspace, Workspace.owner_id == User.id)
            .where(Workspace.id == workspace_id)
        )
    ).scalar_one_or_none()
    if owner_row is not None:
        return owner_row.id, owner_row.email
    return uuid.UUID(int=0), "whatsapp-agent@softforge.local"


async def run_agentic_whatsapp_assistant(
    session: AsyncSession,
    *,
    group: DevTaskWhatsAppGroup,
    user_text: str,
    sender_label: str,
    sender_key: str,
    quoted_task: DevTask | None,
    recent_history: list[dict[str, str]],
    tech_user_id: uuid.UUID,
    tech_user_email: str,
) -> tuple[str, str | None, dict[str, Any] | None]:
    """Executa o Assistente de IA com loop de tool-calling e guarda de confirmação em 2 passos."""
    from src.slices.ai_providers.gateway import chat_complete

    assistant = await _resolve_group_assistant(session, group.workspace_id, group.assistant_id)
    system_prompt = _build_assistant_system_prompt(
        getattr(assistant, "system_prompt", None),
        quoted_task,
        sender_label,
    )
    temperature = float(getattr(assistant, "temperature", 0.3) or 0.3)
    connection_override = getattr(assistant, "provider_connection_id", None)
    model_override = getattr(assistant, "model_override", None)

    messages: list[dict[str, str]] = [*recent_history]
    messages.append({"role": "user", "content": f"[{sender_label}]: {user_text}"})

    last_task_code: str | None = quoted_task.formatted_number if quoted_task else None

    for _ in range(MAX_TOOL_ITERATIONS):
        gw_res = await chat_complete(
            session,
            workspace_id=group.workspace_id,
            user_id=tech_user_id if tech_user_id.int != 0 else None,
            source_module="dev_tasks_whatsapp",
            messages=messages,
            capability="chat",
            system_prompt=system_prompt,
            temperature=temperature,
            connection_id_override=connection_override,
            model_override=model_override,
        )
        raw_content = (gw_res.content or "").strip()
        parsed = _parse_assistant_json(raw_content)

        if not parsed:
            return raw_content or "Não consegui gerar uma resposta no momento.", last_task_code, None

        kind = str(parsed.get("type") or "").strip().lower()
        if kind != "tool_call":
            reply = str(parsed.get("message") or raw_content).strip()
            code_hint = normalize_task_code(str(parsed.get("task_code") or ""))
            return reply, code_hint or last_task_code, None

        tool_name = str(parsed.get("tool") or "").strip()
        tool_args = parsed.get("arguments")
        if not isinstance(tool_args, dict):
            tool_args = {}

        if tool_name in CRITICAL_TOOLS:
            summary_desc = _describe_critical_action(tool_name, tool_args)
            ref_code = normalize_task_code(str(tool_args.get("task_ref") or "")) or last_task_code
            pending_payload = {
                "tool": tool_name,
                "arguments": tool_args,
                "summary": summary_desc,
                "task_code": ref_code,
                "expires_at": (datetime.now(UTC) + timedelta(minutes=CONFIRMATION_TTL_MINUTES)).isoformat(),
                "consumed": False,
            }
            confirm_msg = (
                f"⚠️ *Confirmação necessária*\n"
                f"Deseja realmente {summary_desc}?\n\n"
                f"Responda *sim* para confirmar ou *não* para cancelar (válido por {CONFIRMATION_TTL_MINUTES} min)."
            )
            return confirm_msg, ref_code, pending_payload

        try:
            tool_result, touched_code = await _execute_assistant_tool(
                session,
                group.workspace_id,
                tool_name,
                tool_args,
                actor_label=f"whatsapp:{sender_label}",
                tech_user_id=tech_user_id,
                tech_user_email=tech_user_email,
            )
            if touched_code:
                last_task_code = touched_code
        except AppException as exc:
            tool_result = {"error": exc.message, "status_code": exc.status_code}
        except Exception as exc:
            tool_result = {"error": str(exc)}

        messages.append({"role": "assistant", "content": raw_content})
        messages.append(
            {
                "role": "user",
                "content": f"[TOOL_RESULT {tool_name}]: {json.dumps(tool_result, ensure_ascii=False)}",
            }
        )

    return (
        "Concluí as consultas máximas desta interação. Se precisar continuar, envie uma nova instrução objetiva.",
        last_task_code,
        None,
    )


async def _send_group_reply_and_link(
    session: AsyncSession,
    *,
    group: DevTaskWhatsAppGroup,
    reply_text: str,
    quoted_message_id: str | None,
    sender_key: str,
    task_code: str | None = None,
    pending_confirmation: dict[str, Any] | None = None,
) -> str | None:
    from src.slices.dev_tasks.models import DevTask
    from src.slices.whatsapp.schemas import WhatsAppMessageSendRequest
    from src.slices.whatsapp.service import send_message as wa_send_message

    task_id: uuid.UUID | None = None
    if task_code:
        task_id = (
            await session.execute(
                select(DevTask.id).where(
                    DevTask.workspace_id == group.workspace_id,
                    DevTask.code == task_code,
                )
            )
        ).scalar_one_or_none()

    sent_msg = await wa_send_message(
        session=session,
        workspace_id=group.workspace_id,
        instance_id=group.instance_id,
        req=WhatsAppMessageSendRequest(
            to_phone=group.group_jid,
            content=reply_text,
            quoted_message_id=quoted_message_id,
            context_ref=AGENTIC_WA_CONTEXT_REF,
        ),
    )
    if sent_msg.external_id:
        session.add(
            DevTaskWhatsAppMessageLink(
                workspace_id=group.workspace_id,
                group_id=group.id,
                external_message_id=sent_msg.external_id,
                direction="outbound_reply",
                task_id=task_id,
                task_code=task_code,
                sender_key=sender_key,
                pending_confirmation_json=pending_confirmation,
            )
        )
        await session.flush()
    return sent_msg.external_id


async def process_agentic_whatsapp_group_message(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    instance_id: uuid.UUID,
    group_jid: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Processa mensagem recebida em grupo WhatsApp configurado para o Agêntico."""
    clean_jid = group_jid.strip().lower()
    group = (
        await session.execute(
            select(DevTaskWhatsAppGroup).where(
                DevTaskWhatsAppGroup.workspace_id == workspace_id,
                DevTaskWhatsAppGroup.instance_id == instance_id,
                DevTaskWhatsAppGroup.group_jid == clean_jid,
                DevTaskWhatsAppGroup.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if group is None:
        return {"status": "ignored", "reason": "group_not_registered_or_inactive"}

    inst = await _validate_workspace_instance(session, workspace_id, instance_id)
    if not getattr(inst, "is_active", False) or not getattr(inst, "enable_agentic", False):
        return {"status": "ignored", "reason": "instance_agentic_disabled"}

    ext_msg_id = str(payload.get("external_id") or payload.get("message_id") or "").strip() or None
    context_ref = str(payload.get("context_ref") or "").strip() or None
    if await is_bot_outbound_or_processed(session, group.id, ext_msg_id, context_ref=context_ref):
        return {"status": "ignored", "reason": "bot_echo_or_already_processed"}

    is_from_me = bool(payload.get("is_from_me", False))
    sender_phone = str(payload.get("sender_phone") or "").strip() or None
    sender_jid = str(payload.get("sender_jid") or "").strip() or None
    sender_name = str(payload.get("sender_name") or "").strip() or (
        "Operador" if is_from_me else (sender_phone or "Participante")
    )
    sender_key = _extract_sender_digits(sender_phone, sender_jid) or ("owner" if is_from_me else "group_user")

    if not is_sender_authorized(
        group,
        sender_phone=sender_phone,
        sender_jid=sender_jid,
        is_from_me=is_from_me,
    ):
        return {"status": "ignored", "reason": "sender_not_authorized"}

    if ext_msg_id:
        session.add(
            DevTaskWhatsAppMessageLink(
                workspace_id=workspace_id,
                group_id=group.id,
                external_message_id=ext_msg_id,
                direction="inbound_user",
                sender_key=sender_key,
            )
        )
        await session.flush()

    media_type = str(payload.get("media_type") or "text").strip().lower()
    raw_text = str(payload.get("content") or payload.get("caption") or "").strip()

    tech_user_id, tech_user_email = await _resolve_tech_user(session, workspace_id)

    if media_type in ("audio", "ptt"):
        audio_pack = await _extract_audio_bytes(
            session,
            workspace_id,
            payload.get("media_download_url") or payload.get("media_url"),
            media_data_b64=payload.get("media_data"),
            media_mimetype=payload.get("media_mimetype"),
        )
        if audio_pack is None:
            await _send_group_reply_and_link(
                session,
                group=group,
                reply_text="Não consegui baixar o áudio enviado. Por favor, envie sua solicitação em texto.",
                quoted_message_id=ext_msg_id,
                sender_key=sender_key,
            )
            return {"status": "replied", "reason": "audio_unavailable"}
        try:
            from src.slices.ai_providers.gateway import transcribe_audio

            audio_bytes, filename, mime = audio_pack
            tr_res = await transcribe_audio(
                session,
                workspace_id=workspace_id,
                user_id=tech_user_id if tech_user_id.int != 0 else None,
                source_module="dev_tasks_whatsapp",
                audio_bytes=audio_bytes,
                filename=filename,
                mime_type=mime,
                language="pt",
            )
            raw_text = (tr_res.text or "").strip()
        except Exception as exc:
            logger.warning("[DevTasks<-WhatsApp] Falha na transcrição de áudio: %s", exc)
            await _send_group_reply_and_link(
                session,
                group=group,
                reply_text="Não foi possível transcrever o áudio (verifique o provedor de transcrição). Por favor, envie em texto.",
                quoted_message_id=ext_msg_id,
                sender_key=sender_key,
            )
            return {"status": "replied", "reason": "audio_transcription_failed"}

    if not raw_text:
        return {"status": "ignored", "reason": "empty_message"}

    pending_link = await _find_pending_confirmation(session, group.id, sender_key)
    if pending_link is not None and isinstance(pending_link.pending_confirmation_json, dict):
        decision = _classify_confirmation_reply(raw_text)
        pending_data = dict(pending_link.pending_confirmation_json)
        if decision == "confirm":
            pending_data["consumed"] = True
            pending_link.pending_confirmation_json = pending_data
            session.add(pending_link)
            await session.flush()
            try:
                res_data, code = await _execute_assistant_tool(
                    session,
                    workspace_id,
                    str(pending_data.get("tool") or ""),
                    dict(pending_data.get("arguments") or {}),
                    actor_label=f"whatsapp:{sender_name}",
                    tech_user_id=tech_user_id,
                    tech_user_email=tech_user_email,
                )
                reply_msg = f"✅ Ação confirmada e executada com sucesso ({code or 'tarefa'}): {json.dumps(res_data, ensure_ascii=False)}"
            except AppException as exc:
                reply_msg = f"❌ Não foi possível concluir a ação confirmada: {exc.message}"
            except Exception as exc:
                reply_msg = f"❌ Erro ao executar ação confirmada: {exc}"

            await _send_group_reply_and_link(
                session,
                group=group,
                reply_text=reply_msg,
                quoted_message_id=ext_msg_id,
                sender_key=sender_key,
                task_code=pending_data.get("task_code"),
            )
            return {"status": "replied", "reason": "confirmation_executed"}

        if decision == "cancel":
            pending_data["consumed"] = True
            pending_link.pending_confirmation_json = pending_data
            session.add(pending_link)
            await session.flush()
            await _send_group_reply_and_link(
                session,
                group=group,
                reply_text="🚫 Ação pendente cancelada conforme solicitado.",
                quoted_message_id=ext_msg_id,
                sender_key=sender_key,
                task_code=pending_data.get("task_code"),
            )
            return {"status": "replied", "reason": "confirmation_cancelled"}

    quoted_task = await _resolve_quoted_task_context(
        session,
        workspace_id,
        group.id,
        payload.get("quoted_message_id"),
        payload.get("quoted_text"),
    )
    recent_history = await _load_recent_group_memory(
        session,
        workspace_id,
        instance_id,
        clean_jid,
        limit=group.memory_window_size,
        exclude_ext_id=ext_msg_id,
    )

    try:
        reply_text, task_code, next_pending = await run_agentic_whatsapp_assistant(
            session,
            group=group,
            user_text=raw_text,
            sender_label=sender_name,
            sender_key=sender_key,
            quoted_task=quoted_task,
            recent_history=recent_history,
            tech_user_id=tech_user_id,
            tech_user_email=tech_user_email,
        )
    except Exception as exc:
        logger.warning("[DevTasks<-WhatsApp] Erro no assistente de IA: %s", exc)
        reply_text = f"Não consegui processar sua solicitação agora ({exc})."
        task_code = quoted_task.formatted_number if quoted_task else None
        next_pending = None

    await _send_group_reply_and_link(
        session,
        group=group,
        reply_text=reply_text,
        quoted_message_id=ext_msg_id,
        sender_key=sender_key,
        task_code=task_code,
        pending_confirmation=next_pending,
    )
    return {"status": "replied", "task_code": task_code, "pending_confirmation": bool(next_pending)}
