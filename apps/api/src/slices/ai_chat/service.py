from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.core.logging import logger
from src.slices.ai_chat.models import AiConversation, AiMessage, AiProviderConfig
from src.slices.ai_chat.schemas import (
    AiConversationSummaryResponse,
    AiMessageResponse,
    AiProviderConfigInfo,
    AiProviderConfigUpsertRequest,
    AiProviderType,
    AiSendMessageResponse,
    AiSettingsOverviewResponse,
    AiTestConnectionRequest,
    AiTestConnectionResponse,
)
from src.slices.audit.service import log_audit_event

DEFAULT_SYSTEM_PROMPT = (
    "Você é o Assistente de Produtividade do SoftForge. "
    "Responda de forma clara, objetiva, estruturada em Markdown e sempre em português (salvo pedido em contrário)."
)


def mask_api_key(raw_key: str | None) -> str:
    """Mascara a chave de API preservando apenas o prefixo e os 4 últimos caracteres."""
    if not raw_key:
        return ""
    cleaned = raw_key.strip()
    if len(cleaned) <= 8:
        return "••••••••"
    return f"{cleaned[:4]}••••••••{cleaned[-4:]}"


def to_config_info(cfg: AiProviderConfig) -> AiProviderConfigInfo:
    provider_val: AiProviderType = (
        cfg.provider  # type: ignore[assignment]
        if cfg.provider in ("openai", "gemini", "anthropic", "openai_compatible")
        else "openai"
    )
    return AiProviderConfigInfo(
        id=cfg.id,
        workspace_id=cfg.workspace_id,
        user_id=cfg.user_id,
        provider=provider_val,
        model=cfg.model,
        api_key_masked=mask_api_key(cfg.api_key),
        has_api_key=bool(cfg.api_key and cfg.api_key.strip()),
        base_url=cfg.base_url,
        system_prompt=cfg.system_prompt,
        temperature=cfg.temperature,
        is_active=cfg.is_active,
        updated_at=cfg.updated_at,
    )


async def get_provider_configs(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> tuple[AiProviderConfig | None, AiProviderConfig | None]:
    """Retorna `(workspace_config, user_config)` para o Workspace e Usuário informados."""
    stmt_ws = select(AiProviderConfig).where(
        AiProviderConfig.workspace_id == workspace_id,
        AiProviderConfig.user_id.is_(None),
    )
    ws_res = await session.execute(stmt_ws)
    ws_cfg = ws_res.scalar_one_or_none()

    stmt_user = select(AiProviderConfig).where(
        AiProviderConfig.workspace_id == workspace_id,
        AiProviderConfig.user_id == user_id,
    )
    user_res = await session.execute(stmt_user)
    user_cfg = user_res.scalar_one_or_none()

    return ws_cfg, user_cfg


_VALID_AI_PROVIDERS: frozenset[str] = frozenset(
    {"openrouter", "groq", "openai", "gemini", "anthropic", "openai_compatible"}
)


def _normalize_provider_type(raw: str | None) -> AiProviderType:
    if raw and raw in _VALID_AI_PROVIDERS:
        return raw  # type: ignore[return-value]
    return "openai_compatible"


async def _try_resolve_catalog_chat_route(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    connection_id_override: uuid.UUID | None = None,
    model_override: str | None = None,
    raise_on_override_error: bool = False,
) -> Any | None:
    try:
        from sqlalchemy import func

        from src.slices.ai_providers.gateway import resolve_route
        from src.slices.ai_providers.models import AiProviderConnection
    except ImportError:
        return None

    active_count = (
        await session.scalar(
            select(func.count())
            .select_from(AiProviderConnection)
            .where(
                AiProviderConnection.workspace_id == workspace_id,
                AiProviderConnection.is_active.is_(True),
            )
        )
        or 0
    )
    if active_count == 0 and connection_id_override is None:
        return None

    try:
        return await resolve_route(
            session,
            workspace_id,
            "chat",
            connection_id_override=connection_id_override,
            model_override=model_override,
        )
    except Exception as exc:
        if raise_on_override_error and connection_id_override is not None:
            detail = getattr(exc, "message", None) or str(exc)
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail) from exc
        return None


async def _resolve_optional_assistant(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    assistant_id: uuid.UUID | None,
    *,
    dev_task_id: uuid.UUID | None = None,
) -> tuple[uuid.UUID | None, str, uuid.UUID | None, str | None, float, int | None]:
    """Resolve assistente ativo (explícito, vinculado à DevTask ou padrão por escopo) preservando Deletion Test."""
    try:
        from src.slices.ai_assistants.service import (
            ensure_default_assistant,
            get_assistant_or_404,
            get_prompt_template_or_404,
            resolve_default_assistant_for_scope,
        )
    except ImportError:
        return None, DEFAULT_SYSTEM_PROMPT, None, None, 0.7, None

    try:
        assistant = None
        if assistant_id is not None:
            assistant = await get_assistant_or_404(session, workspace_id, assistant_id)
        else:
            if dev_task_id is not None:
                try:
                    linked_task = await _resolve_optional_dev_task(session, workspace_id, dev_task_id)
                except Exception:
                    linked_task = None
                linked_asst_id = getattr(linked_task, "assistant_id", None) if linked_task else None
                if linked_asst_id is not None:
                    try:
                        cand = await get_assistant_or_404(session, workspace_id, linked_asst_id)
                        if cand.is_active:
                            assistant = cand
                    except Exception:
                        assistant = None
                if assistant is None:
                    assistant = await resolve_default_assistant_for_scope(
                        session, workspace_id, "dev_tasks"
                    )
            else:
                assistant = await resolve_default_assistant_for_scope(
                    session, workspace_id, "ai_chat"
                )

            if assistant is None:
                assistant = await ensure_default_assistant(
                    session, workspace_id, created_by_user_id=user_id
                )
    except Exception as exc:
        if assistant_id is not None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Assistente de IA não encontrado neste Workspace.",
            ) from exc
        logger.debug(f"[AI Chat] Assistente padrão indisponível: {exc}")
        return None, DEFAULT_SYSTEM_PROMPT, None, None, 0.7, None

    sys_prompt = (assistant.system_prompt or "").strip()
    if not sys_prompt and assistant.prompt_template_id is not None:
        try:
            tpl = await get_prompt_template_or_404(
                session, workspace_id, assistant.prompt_template_id
            )
            sys_prompt = (tpl.content or "").strip()
        except Exception:
            pass
    if not sys_prompt:
        sys_prompt = DEFAULT_SYSTEM_PROMPT

    return (
        assistant.id,
        sys_prompt,
        assistant.provider_connection_id,
        assistant.model_override,
        assistant.temperature,
        assistant.max_tokens,
    )


async def get_ai_settings_overview(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> AiSettingsOverviewResponse:
    ws_cfg, user_cfg = await get_provider_configs(session, workspace_id, user_id)

    resolved_catalog = await _try_resolve_catalog_chat_route(session, workspace_id)
    if resolved_catalog is None:
        _, _, asst_conn_id, asst_model_override, _, _ = await _resolve_optional_assistant(
            session,
            workspace_id,
            user_id,
            None,
        )
        clean_asst_model = (asst_model_override or "").strip() or None
        if asst_conn_id is not None or clean_asst_model is not None:
            resolved_catalog = await _try_resolve_catalog_chat_route(
                session,
                workspace_id,
                connection_id_override=asst_conn_id,
                model_override=clean_asst_model,
            )
    if resolved_catalog is not None:
        primary_conn = resolved_catalog.primary.connection
        return AiSettingsOverviewResponse(
            active_source="catalog",
            catalog_configured=True,
            active_connection_id=primary_conn.id,
            active_connection_name=primary_conn.name,
            effective_provider=_normalize_provider_type(primary_conn.provider_slug),
            effective_model=resolved_catalog.primary.model_id,
            workspace_config=to_config_info(ws_cfg) if ws_cfg else None,
            user_config=to_config_info(user_cfg) if user_cfg else None,
        )

    active_source: Literal["catalog", "user_override", "workspace_global", "unconfigured"] = (
        "unconfigured"
    )
    effective_cfg: AiProviderConfig | None = None

    if user_cfg and user_cfg.is_active and user_cfg.api_key.strip():
        active_source = "user_override"
        effective_cfg = user_cfg
    elif ws_cfg and ws_cfg.is_active and ws_cfg.api_key.strip():
        active_source = "workspace_global"
        effective_cfg = ws_cfg

    eff_provider: AiProviderType | None = (
        _normalize_provider_type(effective_cfg.provider) if effective_cfg else None
    )

    return AiSettingsOverviewResponse(
        active_source=active_source,
        catalog_configured=False,
        active_connection_id=None,
        active_connection_name=None,
        effective_provider=eff_provider,
        effective_model=effective_cfg.model if effective_cfg else None,
        workspace_config=to_config_info(ws_cfg) if ws_cfg else None,
        user_config=to_config_info(user_cfg) if user_cfg else None,
    )


async def upsert_ai_provider_config(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    target_user_id: uuid.UUID | None,
    req: AiProviderConfigUpsertRequest,
    actor_user_id: uuid.UUID,
    actor_email: str,
) -> AiProviderConfig:
    if target_user_id is None:
        stmt = select(AiProviderConfig).where(
            AiProviderConfig.workspace_id == workspace_id,
            AiProviderConfig.user_id.is_(None),
        )
    else:
        stmt = select(AiProviderConfig).where(
            AiProviderConfig.workspace_id == workspace_id,
            AiProviderConfig.user_id == target_user_id,
        )

    res = await session.execute(stmt)
    existing = res.scalar_one_or_none()

    incoming_key = req.api_key.strip() if req.api_key else ""
    if existing is None:
        if not incoming_key:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Informe a Chave de API (API Key) para ativar a conexão com o provedor de IA.",
            )
        cfg = AiProviderConfig(
            workspace_id=workspace_id,
            user_id=target_user_id,
            provider=req.provider,
            model=req.model.strip(),
            api_key=incoming_key,
            base_url=req.base_url.strip() if req.base_url else None,
            system_prompt=req.system_prompt.strip() if req.system_prompt else None,
            temperature=req.temperature,
            is_active=req.is_active,
        )
        session.add(cfg)
    else:
        cfg = existing
        cfg.provider = req.provider
        cfg.model = req.model.strip()
        if incoming_key:
            cfg.api_key = incoming_key
        cfg.base_url = req.base_url.strip() if req.base_url else None
        cfg.system_prompt = req.system_prompt.strip() if req.system_prompt else None
        cfg.temperature = req.temperature
        cfg.is_active = req.is_active
        cfg.updated_at = datetime.now(UTC)

    await session.commit()
    await session.refresh(cfg)

    scope_label = "workspace" if target_user_id is None else "user_override"
    await log_audit_event(
        action=f"ai_chat.config.{scope_label}.updated",
        resource_type="ai_provider_config",
        resource_id=str(cfg.id),
        workspace_id=workspace_id,
        user_id=actor_user_id,
        user_email=actor_email,
    )
    return cfg


async def delete_user_ai_override(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> bool:
    stmt = select(AiProviderConfig).where(
        AiProviderConfig.workspace_id == workspace_id,
        AiProviderConfig.user_id == user_id,
    )
    res = await session.execute(stmt)
    cfg = res.scalar_one_or_none()
    if not cfg:
        return False
    await session.delete(cfg)
    await session.commit()
    return True


async def call_llm_provider(
    provider: str,
    model: str,
    api_key: str,
    messages: list[dict[str, str]],
    base_url: str | None = None,
    system_prompt: str | None = None,
    temperature: float = 0.7,
) -> str:
    """Executa chamada assíncrona ao provedor de IA selecionado (`openai`, `gemini`, `anthropic`, `openai_compatible`)."""
    clean_key = api_key.strip()
    effective_system = (system_prompt or DEFAULT_SYSTEM_PROMPT).strip()

    # Modo de demonstração / homologação determinística para chaves `sk-demo*` ou `test-*`
    if clean_key.startswith("sk-demo") or clean_key.startswith("test-"):
        last_user_msg = next(
            (m["content"] for m in reversed(messages) if m["role"] == "user"),
            "Olá",
        )
        return (
            f"**[Resposta Simulada — {provider.upper()} · `{model}`]**\n\n"
            f"Recebi sua mensagem: *\"{last_user_msg[:240]}\"*.\n\n"
            "A conexão de demonstração está ativa e operacional no Workspace. "
            "Para respostas reais de produção, insira sua chave oficial da OpenAI, Google Gemini, Anthropic ou OpenRouter em **Configurar Conexão de IA**."
        )

    async with httpx.AsyncClient(timeout=45.0) as client:
        if provider in ("openai", "openai_compatible"):
            if provider == "openai":
                endpoint = "https://api.openai.com/v1/chat/completions"
            else:
                from src.slices.webhooks.security import validate_webhook_url

                root = (base_url or "https://openrouter.ai/api/v1").rstrip("/")
                endpoint = (
                    root
                    if root.endswith("/chat/completions")
                    else f"{root}/chat/completions"
                )
                validate_webhook_url(endpoint, allow_mock=True)

            payload_messages: list[dict[str, str]] = [
                {"role": "system", "content": effective_system},
                *messages,
            ]
            resp = await client.post(
                endpoint,
                headers={
                    "Authorization": f"Bearer {clean_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "messages": payload_messages,
                    "temperature": temperature,
                },
            )
            if resp.status_code >= 400:
                detail = resp.text[:300]
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"Erro na API {provider} ({resp.status_code}): {detail}",
                )
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Resposta vazia do provedor compatível com OpenAI.",
                )
            return str(choices[0].get("message", {}).get("content", "")).strip()

        if provider == "gemini":
            clean_model = model.removeprefix("models/").strip()
            endpoint = (
                f"https://generativelanguage.googleapis.com/v1beta/models/{clean_model}:generateContent"
            )
            contents: list[dict[str, Any]] = []
            for msg in messages:
                role = "model" if msg["role"] == "assistant" else "user"
                contents.append(
                    {
                        "role": role,
                        "parts": [{"text": msg["content"]}],
                    }
                )
            body: dict[str, Any] = {
                "systemInstruction": {"parts": [{"text": effective_system}]},
                "contents": contents,
                "generationConfig": {"temperature": temperature},
            }
            resp = await client.post(
                endpoint,
                params={"key": clean_key},
                headers={"Content-Type": "application/json"},
                json=body,
            )
            if resp.status_code >= 400:
                detail = resp.text[:300]
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"Erro na API Google Gemini ({resp.status_code}): {detail}",
                )
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Resposta sem candidatos retornada pelo Google Gemini.",
                )
            parts = candidates[0].get("content", {}).get("parts") or []
            text_out = "\n".join(str(p.get("text", "")) for p in parts if "text" in p).strip()
            return text_out or "(Sem texto na resposta)"

        if provider == "anthropic":
            endpoint = "https://api.anthropic.com/v1/messages"
            anthropic_msgs = [
                {
                    "role": "assistant" if m["role"] == "assistant" else "user",
                    "content": m["content"],
                }
                for m in messages
            ]
            resp = await client.post(
                endpoint,
                headers={
                    "x-api-key": clean_key,
                    "anthropic-version": "2023-06-01",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "max_tokens": 2048,
                    "system": effective_system,
                    "messages": anthropic_msgs,
                    "temperature": temperature,
                },
            )
            if resp.status_code >= 400:
                detail = resp.text[:300]
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"Erro na API Anthropic ({resp.status_code}): {detail}",
                )
            data = resp.json()
            blocks = data.get("content") or []
            text_out = "\n".join(
                str(b.get("text", "")) for b in blocks if b.get("type") == "text"
            ).strip()
            return text_out or "(Sem texto na resposta)"

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"Provedor de IA não suportado: '{provider}'.",
    )


async def test_ai_provider_connection(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    req: AiTestConnectionRequest,
) -> AiTestConnectionResponse:
    ws_cfg, user_cfg = await get_provider_configs(session, workspace_id, user_id)

    api_key = (req.api_key or "").strip()
    if not api_key:
        if req.scope == "user" and user_cfg and user_cfg.api_key:
            api_key = user_cfg.api_key
        elif ws_cfg and ws_cfg.api_key:
            api_key = ws_cfg.api_key
        elif user_cfg and user_cfg.api_key:
            api_key = user_cfg.api_key

    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Informe uma Chave de API válida para testar a conexão.",
        )

    t0 = time.perf_counter()
    reply = await call_llm_provider(
        provider=req.provider,
        model=req.model,
        api_key=api_key,
        messages=[
            {
                "role": "user",
                "content": "Responda apenas com: Conexão SoftForge OK.",
            }
        ],
        base_url=req.base_url,
        system_prompt="Você é um verificador de conectividade. Responda em uma frase curta.",
        temperature=0.1,
    )
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    return AiTestConnectionResponse(
        ok=True,
        provider=req.provider,
        model=req.model,
        latency_ms=max(1, elapsed_ms),
        reply_preview=reply[:200],
        message=f"Conexão validada com sucesso em {max(1, elapsed_ms)}ms ({req.provider} · {req.model}).",
    )


async def _resolve_optional_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    dev_task_id: uuid.UUID,
) -> Any | None:
    """Resolve DevTask vinculado no mesmo workspace preservando Deletion Test."""
    try:
        from src.slices.dev_tasks.models import DevTask
    except ImportError:
        return None

    res = await session.execute(
        select(DevTask).where(
            DevTask.id == dev_task_id,
            DevTask.workspace_id == workspace_id,
        )
    )
    task = res.scalar_one_or_none()
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tarefa de desenvolvimento não encontrada neste Workspace.",
        )
    return task


async def _build_optional_dev_task_interview_context(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    dev_task_id: uuid.UUID,
) -> tuple[str, bool]:
    """Monta prompt de contexto curado da tarefa para entrevistas no pipeline DevTasks."""
    try:
        from src.slices.dev_tasks.models import DevTask
    except ImportError:
        return "", False

    res = await session.execute(
        select(DevTask).where(
            DevTask.id == dev_task_id,
            DevTask.workspace_id == workspace_id,
        )
    )
    task = res.scalar_one_or_none()
    if task is None:
        return "", False

    raw_instruction = (task.description or "").strip()[:1600]
    raw_compilation = (task.interview_summary or "").strip()[:2400]
    has_compilation = bool(raw_compilation)

    context_block = (
        "\n\n--- Contexto da Entrevista (DevTasks · Modo Economico/Curado) ---\n"
        "Você está atuando como Assistente de Entrevista Técnico da tarefa abaixo.\n"
        "Diretrizes:\n"
        "- Faça perguntas curtas e objetivas (1 a 3 por turno, estilo /grill-me) para remover ambiguidades antes de gerar o plano.\n"
        "- Confronte a demanda com os padrões arquiteturais do sistema (Vertical Slices, RBAC multi-tenant, banco/alembic, DESIGN.md e testes).\n"
        "- Ajude o operador a consolidar: Objetivo, Contexto, Escopo (Inclui / Não inclui), Decisões, Premissas, Perguntas em Aberto, Riscos, Arquivos/Áreas Afetadas, Critérios de Aceite, Verificação e Parking Lot.\n"
        "- NÃO escreva código completo de implementação nem instrua pular o fechamento do plano.\n"
        f"\nMetadados: Código={task.code} | Estágio={task.status} | Slice={task.slice_name} | "
        f"Tipo={task.task_type} | Prioridade={task.priority} | Domínio={task.domain_target}\n"
        f"Título: {task.title}\n"
        f"Instrução inicial:\n{raw_instruction or '(não informada)'}\n"
        f"Compilação atual:\n{raw_compilation or '(ainda não compilada — use as perguntas para estruturá-la)'}\n"
    )
    return context_block, has_compilation


async def list_conversations(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    dev_task_id: uuid.UUID | None = None,
    include_task_conversations: bool = False,
) -> list[AiConversation]:
    stmt = select(AiConversation).where(
        AiConversation.workspace_id == workspace_id,
        AiConversation.user_id == user_id,
    )
    if dev_task_id is not None:
        stmt = stmt.where(AiConversation.dev_task_id == dev_task_id)
    elif not include_task_conversations:
        stmt = stmt.where(AiConversation.dev_task_id.is_(None))
    stmt = stmt.order_by(AiConversation.updated_at.desc())
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def create_conversation(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    title: str = "Nova Conversa",
    dev_task_id: uuid.UUID | None = None,
    assistant_id: uuid.UUID | None = None,
    provider_connection_id: uuid.UUID | None = None,
    model: str | None = None,
) -> AiConversation:
    resolved_assistant_id = assistant_id
    resolved_title = title.strip() or "Nova Conversa"
    if dev_task_id is not None:
        linked_task = await _resolve_optional_dev_task(session, workspace_id, dev_task_id)
        if linked_task is not None:
            if resolved_title == "Nova Conversa":
                resolved_title = f"Entrevista {linked_task.code} — {str(linked_task.title)[:80]}"
            if (
                resolved_assistant_id is None
                and getattr(linked_task, "assistant_id", None) is not None
            ):
                resolved_assistant_id = linked_task.assistant_id

    conv = AiConversation(
        workspace_id=workspace_id,
        user_id=user_id,
        title=resolved_title,
        dev_task_id=dev_task_id,
        assistant_id=resolved_assistant_id,
        provider_connection_id=provider_connection_id,
        model=model.strip() if model else None,
    )
    session.add(conv)
    await session.commit()
    await session.refresh(conv)
    return conv


async def get_conversation_detail(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> AiConversation | None:
    stmt = (
        select(AiConversation)
        .options(selectinload(AiConversation.messages))
        .where(
            AiConversation.id == conversation_id,
            AiConversation.workspace_id == workspace_id,
            AiConversation.user_id == user_id,
        )
    )
    res = await session.execute(stmt)
    return res.scalar_one_or_none()


async def update_conversation_title(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    title: str,
) -> AiConversation | None:
    conv = await get_conversation_detail(session, conversation_id, workspace_id, user_id)
    if not conv:
        return None
    conv.title = title.strip() or conv.title
    conv.updated_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(conv)
    return conv


async def delete_conversation(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> bool:
    conv = await get_conversation_detail(session, conversation_id, workspace_id, user_id)
    if not conv:
        return False
    await session.delete(conv)
    await session.commit()
    return True


async def _fetch_optional_knowledge_context(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    query_text: str,
) -> tuple[str, list[str]]:
    """Consulta opcionalmente a fatia `knowledge` (pgvector) se estiver presente no projeto."""
    try:
        from src.slices.knowledge.service import semantic_search
    except ImportError:
        return "", []

    try:
        results = await semantic_search(
            session=session,
            workspace_id=workspace_id,
            query=query_text,
            top_k=3,
            threshold=0.35,
        )
        if not results:
            return "", []
        sources: list[str] = []
        snippets: list[str] = []
        for item in results:
            doc_title = str(item.get("document_title", "Documento"))
            if doc_title not in sources:
                sources.append(doc_title)
            snippets.append(f"[{doc_title}]: {item.get('content', '')}")
        context_block = (
            "\n\nContexto relevante encontrado na Base de Conhecimento deste Workspace:\n"
            + "\n---\n".join(snippets)
        )
        return context_block, sources
    except Exception as exc:
        logger.debug(f"[AI Chat] Busca opcional na base de conhecimento ignorada: {exc}")
        return "", []


@dataclass(slots=True)
class _PreparedChatTurn:
    conv: AiConversation
    user_msg: AiMessage
    history_messages: list[dict[str, str]]
    knowledge_sources: list[str]
    resolved_assistant_id: uuid.UUID | None
    effective_system_prompt: str
    temperature: float
    max_tokens: int | None
    active_source: Literal["catalog", "user_override", "workspace_global"]
    use_catalog: bool
    catalog_connection_id: uuid.UUID | None
    catalog_model_override: str | None
    resolved_provider: str
    resolved_model: str
    legacy_cfg: AiProviderConfig | None


async def _prepare_chat_turn(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    content: str,
    *,
    use_knowledge_rag: bool = True,
    assistant_id: uuid.UUID | None = None,
    provider_connection_id: uuid.UUID | None = None,
    model_override: str | None = None,
) -> _PreparedChatTurn:
    conv = await get_conversation_detail(session, conversation_id, workspace_id, user_id)
    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversa não encontrada neste Workspace.",
        )

    chosen_assistant_id = assistant_id or conv.assistant_id
    (
        resolved_asst_id,
        asst_system_prompt,
        asst_conn_id,
        asst_model_override,
        asst_temp,
        asst_max_tokens,
    ) = await _resolve_optional_assistant(
        session,
        workspace_id,
        user_id,
        chosen_assistant_id,
        dev_task_id=conv.dev_task_id,
    )

    chosen_conn_id = provider_connection_id or asst_conn_id or conv.provider_connection_id
    chosen_model = (model_override or "").strip() or (asst_model_override or "").strip() or None

    resolved_route = await _try_resolve_catalog_chat_route(
        session,
        workspace_id,
        connection_id_override=chosen_conn_id,
        model_override=chosen_model,
        raise_on_override_error=True,
    )

    legacy_cfg: AiProviderConfig | None = None
    active_source: Literal["catalog", "user_override", "workspace_global"]
    use_catalog = False
    catalog_conn_id: uuid.UUID | None = None
    resolved_provider: str
    resolved_model: str
    effective_system_base = asst_system_prompt
    effective_temperature = asst_temp

    if resolved_route is not None:
        use_catalog = True
        active_source = "catalog"
        catalog_conn_id = resolved_route.primary.connection.id
        resolved_provider = resolved_route.primary.connection.provider_slug
        resolved_model = resolved_route.primary.model_id
    else:
        ws_cfg, user_cfg = await get_provider_configs(session, workspace_id, user_id)
        if user_cfg and user_cfg.is_active and user_cfg.api_key.strip():
            legacy_cfg = user_cfg
            active_source = "user_override"
        elif ws_cfg and ws_cfg.is_active and ws_cfg.api_key.strip():
            legacy_cfg = ws_cfg
            active_source = "workspace_global"
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Nenhum provedor de IA configurado para Chat. "
                    "Configure Provedor e Modelo no Assistente em Agêntico > Assistentes (/ia/assistentes)."
                ),
            )
        resolved_provider = legacy_cfg.provider
        resolved_model = chosen_model or legacy_cfg.model
        if assistant_id is None and legacy_cfg.system_prompt:
            effective_system_base = legacy_cfg.system_prompt
        effective_temperature = legacy_cfg.temperature

    clean_content = content.strip()
    if conv.title == "Nova Conversa" and not conv.messages:
        short_title = clean_content.splitlines()[0][:60].strip()
        if short_title:
            conv.title = short_title

    if resolved_asst_id is not None:
        conv.assistant_id = resolved_asst_id
    if catalog_conn_id is not None:
        conv.provider_connection_id = catalog_conn_id

    user_msg = AiMessage(
        conversation_id=conv.id,
        workspace_id=workspace_id,
        role="user",
        content=clean_content,
        provider=resolved_provider,
        model=resolved_model,
    )
    session.add(user_msg)
    await session.flush()

    history_limit = 14
    task_context_block = ""
    if conv.dev_task_id is not None:
        task_context_block, has_compilation = await _build_optional_dev_task_interview_context(
            session=session,
            workspace_id=workspace_id,
            dev_task_id=conv.dev_task_id,
        )
        if has_compilation:
            history_limit = 10

    history_messages: list[dict[str, str]] = [
        {"role": m.role, "content": m.content}
        for m in conv.messages[-history_limit:]
        if m.role in ("user", "assistant")
    ]
    if not history_messages or history_messages[-1]["content"] != clean_content:
        history_messages.append({"role": "user", "content": clean_content})

    rag_block = ""
    knowledge_sources: list[str] = []
    if use_knowledge_rag:
        rag_block, knowledge_sources = await _fetch_optional_knowledge_context(
            session=session,
            workspace_id=workspace_id,
            query_text=clean_content,
        )

    effective_system_prompt = effective_system_base + task_context_block + rag_block
    return _PreparedChatTurn(
        conv=conv,
        user_msg=user_msg,
        history_messages=history_messages,
        knowledge_sources=knowledge_sources,
        resolved_assistant_id=resolved_asst_id,
        effective_system_prompt=effective_system_prompt,
        temperature=effective_temperature,
        max_tokens=asst_max_tokens,
        active_source=active_source,
        use_catalog=use_catalog,
        catalog_connection_id=catalog_conn_id,
        catalog_model_override=chosen_model,
        resolved_provider=resolved_provider,
        resolved_model=resolved_model,
        legacy_cfg=legacy_cfg,
    )


async def send_chat_message(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    content: str,
    use_knowledge_rag: bool = True,
    assistant_id: uuid.UUID | None = None,
    provider_connection_id: uuid.UUID | None = None,
    model_override: str | None = None,
) -> tuple[
    AiConversation,
    AiMessage,
    AiMessage,
    Literal["catalog", "user_override", "workspace_global"],
    list[str],
]:
    prepared = await _prepare_chat_turn(
        session,
        conversation_id,
        workspace_id,
        user_id,
        content,
        use_knowledge_rag=use_knowledge_rag,
        assistant_id=assistant_id,
        provider_connection_id=provider_connection_id,
        model_override=model_override,
    )

    conv = prepared.conv
    user_msg = prepared.user_msg
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: int | None = None
    final_provider = prepared.resolved_provider
    final_model = prepared.resolved_model

    if prepared.use_catalog:
        from src.slices.ai_providers.gateway import chat_complete

        gw_res = await chat_complete(
            session,
            workspace_id=workspace_id,
            user_id=user_id,
            source_module="ai_chat",
            messages=prepared.history_messages,
            capability="chat",
            system_prompt=prepared.effective_system_prompt,
            temperature=prepared.temperature,
            max_tokens=prepared.max_tokens,
            connection_id_override=prepared.catalog_connection_id,
            model_override=prepared.catalog_model_override,
        )
        reply_text = gw_res.content
        final_provider = gw_res.provider_slug
        final_model = gw_res.model_id
        conv.provider_connection_id = gw_res.connection_id
        prompt_tokens = gw_res.prompt_tokens
        completion_tokens = gw_res.completion_tokens
        latency_ms = gw_res.latency_ms
    else:
        assert prepared.legacy_cfg is not None
        t0 = time.perf_counter()
        reply_text = await call_llm_provider(
            provider=prepared.legacy_cfg.provider,
            model=prepared.resolved_model,
            api_key=prepared.legacy_cfg.api_key,
            messages=prepared.history_messages,
            base_url=prepared.legacy_cfg.base_url,
            system_prompt=prepared.effective_system_prompt,
            temperature=prepared.temperature,
        )
        latency_ms = max(1, int((time.perf_counter() - t0) * 1000))

    assistant_msg = AiMessage(
        conversation_id=conv.id,
        workspace_id=workspace_id,
        role="assistant",
        content=reply_text,
        provider=final_provider,
        model=final_model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency_ms=latency_ms,
    )
    session.add(assistant_msg)

    conv.provider = final_provider
    conv.model = final_model
    conv.updated_at = datetime.now(UTC)

    await session.commit()
    await session.refresh(conv)
    await session.refresh(user_msg)
    await session.refresh(assistant_msg)

    return conv, user_msg, assistant_msg, prepared.active_source, prepared.knowledge_sources


def _sse_frame(event_name: str, payload: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False, default=str)}\n\n"


async def prepare_stream_chat(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    content: str,
    use_knowledge_rag: bool = True,
    assistant_id: uuid.UUID | None = None,
    provider_connection_id: uuid.UUID | None = None,
    model_override: str | None = None,
) -> _PreparedChatTurn:
    return await _prepare_chat_turn(
        session,
        conversation_id,
        workspace_id,
        user_id,
        content,
        use_knowledge_rag=use_knowledge_rag,
        assistant_id=assistant_id,
        provider_connection_id=provider_connection_id,
        model_override=model_override,
    )


async def stream_chat_message(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    prepared: _PreparedChatTurn,
) -> AsyncIterator[str]:
    """Executa streaming SSE (`meta` -> `delta` -> `done` | `error`) persistindo histórico e telemetria."""
    conv = prepared.conv
    user_msg = prepared.user_msg

    yield _sse_frame(
        "meta",
        {
            "conversation_id": str(conv.id),
            "assistant_id": str(prepared.resolved_assistant_id)
            if prepared.resolved_assistant_id
            else None,
            "provider": prepared.resolved_provider,
            "model": prepared.resolved_model,
            "active_source": prepared.active_source,
            "knowledge_sources": prepared.knowledge_sources,
            "user_message": AiMessageResponse.model_validate(user_msg).model_dump(mode="json"),
        },
    )

    chunks: list[str] = []
    final_provider = prepared.resolved_provider
    final_model = prepared.resolved_model
    final_conn_id = prepared.catalog_connection_id
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: int | None = None

    try:
        if prepared.use_catalog:
            from src.slices.ai_providers.gateway import chat_stream

            async for ev in chat_stream(
                session,
                workspace_id=workspace_id,
                user_id=user_id,
                source_module="ai_chat",
                messages=prepared.history_messages,
                capability="chat",
                system_prompt=prepared.effective_system_prompt,
                temperature=prepared.temperature,
                max_tokens=prepared.max_tokens,
                connection_id_override=prepared.catalog_connection_id,
                model_override=prepared.catalog_model_override,
            ):
                if ev.connection_id is not None:
                    final_conn_id = ev.connection_id
                if ev.provider_slug:
                    final_provider = ev.provider_slug
                if ev.model_id:
                    final_model = ev.model_id
                if ev.kind == "delta" and ev.delta:
                    chunks.append(ev.delta)
                    yield _sse_frame(
                        "delta",
                        {
                            "text": ev.delta,
                            "provider": final_provider,
                            "model": final_model,
                        },
                    )
                elif ev.kind == "final":
                    prompt_tokens = ev.prompt_tokens
                    completion_tokens = ev.completion_tokens
                    latency_ms = ev.latency_ms
        else:
            assert prepared.legacy_cfg is not None
            t0 = time.perf_counter()
            full_reply = await call_llm_provider(
                provider=prepared.legacy_cfg.provider,
                model=prepared.resolved_model,
                api_key=prepared.legacy_cfg.api_key,
                messages=prepared.history_messages,
                base_url=prepared.legacy_cfg.base_url,
                system_prompt=prepared.effective_system_prompt,
                temperature=prepared.temperature,
            )
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
            step = 48
            for idx in range(0, len(full_reply), step):
                part = full_reply[idx : idx + step]
                chunks.append(part)
                yield _sse_frame(
                    "delta",
                    {
                        "text": part,
                        "provider": final_provider,
                        "model": final_model,
                    },
                )

        reply_text = "".join(chunks).strip() or "(Sem resposta)"
        assistant_msg = AiMessage(
            conversation_id=conv.id,
            workspace_id=workspace_id,
            role="assistant",
            content=reply_text,
            provider=final_provider,
            model=final_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
        )
        session.add(assistant_msg)
        if final_conn_id is not None:
            conv.provider_connection_id = final_conn_id
        conv.provider = final_provider
        conv.model = final_model
        conv.updated_at = datetime.now(UTC)

        await session.commit()
        await session.refresh(conv)
        await session.refresh(user_msg)
        await session.refresh(assistant_msg)

        done_payload = AiSendMessageResponse(
            conversation=AiConversationSummaryResponse.model_validate(conv),
            user_message=AiMessageResponse.model_validate(user_msg),
            assistant_message=AiMessageResponse.model_validate(assistant_msg),
            active_source=prepared.active_source,
            knowledge_sources=prepared.knowledge_sources,
        ).model_dump(mode="json")
        yield _sse_frame("done", done_payload)
    except Exception as exc:
        await session.rollback()
        exc_msg = getattr(exc, "message", None)
        raw_detail = getattr(exc, "detail", None) or exc_msg or str(exc)
        logger.warning(f"[AI Chat SSE] Falha no stream: {raw_detail}")
        if isinstance(exc, HTTPException) and isinstance(exc.detail, str) and exc.detail.strip():
            client_msg = exc.detail.strip()
        elif isinstance(exc_msg, str) and exc_msg.strip():
            client_msg = exc_msg.strip()
        else:
            client_msg = "Falha interna ao processar resposta do assistente."
        yield _sse_frame("error", {"message": client_msg})
