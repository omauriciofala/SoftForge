import time
import uuid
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
    AiProviderConfigInfo,
    AiProviderConfigUpsertRequest,
    AiProviderType,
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


async def get_ai_settings_overview(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> AiSettingsOverviewResponse:
    ws_cfg, user_cfg = await get_provider_configs(session, workspace_id, user_id)

    active_source: Literal["user_override", "workspace_global", "unconfigured"] = "unconfigured"
    effective_cfg: AiProviderConfig | None = None

    if user_cfg and user_cfg.is_active and user_cfg.api_key.strip():
        active_source = "user_override"
        effective_cfg = user_cfg
    elif ws_cfg and ws_cfg.is_active and ws_cfg.api_key.strip():
        active_source = "workspace_global"
        effective_cfg = ws_cfg

    eff_provider: AiProviderType | None = None
    if effective_cfg and effective_cfg.provider in (
        "openai",
        "gemini",
        "anthropic",
        "openai_compatible",
    ):
        eff_provider = effective_cfg.provider  # type: ignore[assignment]

    return AiSettingsOverviewResponse(
        active_source=active_source,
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
                root = (base_url or "https://openrouter.ai/api/v1").rstrip("/")
                endpoint = (
                    root
                    if root.endswith("/chat/completions")
                    else f"{root}/chat/completions"
                )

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


async def list_conversations(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> list[AiConversation]:
    stmt = (
        select(AiConversation)
        .where(
            AiConversation.workspace_id == workspace_id,
            AiConversation.user_id == user_id,
        )
        .order_by(AiConversation.updated_at.desc())
    )
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def create_conversation(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    title: str = "Nova Conversa",
) -> AiConversation:
    conv = AiConversation(
        workspace_id=workspace_id,
        user_id=user_id,
        title=title.strip() or "Nova Conversa",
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


async def send_chat_message(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    content: str,
    use_knowledge_rag: bool = True,
) -> tuple[AiConversation, AiMessage, AiMessage, Literal["user_override", "workspace_global"], list[str]]:
    conv = await get_conversation_detail(session, conversation_id, workspace_id, user_id)
    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversa não encontrada neste Workspace.",
        )

    ws_cfg, user_cfg = await get_provider_configs(session, workspace_id, user_id)
    active_cfg: AiProviderConfig | None = None
    active_source: Literal["user_override", "workspace_global"] = "workspace_global"

    if user_cfg and user_cfg.is_active and user_cfg.api_key.strip():
        active_cfg = user_cfg
        active_source = "user_override"
    elif ws_cfg and ws_cfg.is_active and ws_cfg.api_key.strip():
        active_cfg = ws_cfg
        active_source = "workspace_global"

    if not active_cfg:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nenhuma Chave de API de IA está configurada. Clique em 'Configurar Conexão de IA' no topo da página para informar a chave do serviço.",
        )

    clean_content = content.strip()

    # Atualiza automaticamente o título da conversa na 1ª mensagem se ainda estiver com o título padrão
    if conv.title == "Nova Conversa" and not conv.messages:
        short_title = clean_content.splitlines()[0][:60].strip()
        if short_title:
            conv.title = short_title

    user_msg = AiMessage(
        conversation_id=conv.id,
        workspace_id=workspace_id,
        role="user",
        content=clean_content,
        provider=active_cfg.provider,
        model=active_cfg.model,
    )
    session.add(user_msg)
    await session.flush()

    history_messages: list[dict[str, str]] = [
        {"role": m.role, "content": m.content}
        for m in conv.messages[-14:]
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

    effective_system_prompt = (active_cfg.system_prompt or DEFAULT_SYSTEM_PROMPT) + rag_block

    reply_text = await call_llm_provider(
        provider=active_cfg.provider,
        model=active_cfg.model,
        api_key=active_cfg.api_key,
        messages=history_messages,
        base_url=active_cfg.base_url,
        system_prompt=effective_system_prompt,
        temperature=active_cfg.temperature,
    )

    assistant_msg = AiMessage(
        conversation_id=conv.id,
        workspace_id=workspace_id,
        role="assistant",
        content=reply_text,
        provider=active_cfg.provider,
        model=active_cfg.model,
    )
    session.add(assistant_msg)

    conv.provider = active_cfg.provider
    conv.model = active_cfg.model
    conv.updated_at = datetime.now(UTC)

    await session.commit()
    await session.refresh(conv)
    await session.refresh(user_msg)
    await session.refresh(assistant_msg)

    return conv, user_msg, assistant_msg, active_source, knowledge_sources
