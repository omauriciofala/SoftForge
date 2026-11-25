from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, NotFoundException
from src.slices.ai_assistants.models import AiAssistant, AiPromptTemplate
from src.slices.ai_assistants.schemas import (
    AiAssistantCreate,
    AiAssistantUpdate,
    AiPromptRenderResponse,
    AiPromptTemplateCreate,
    AiPromptTemplateUpdate,
)

DEFAULT_ASSISTANT_SYSTEM_PROMPT = (
    "Você é o Assistente de Produtividade do SoftForge. "
    "Responda de forma clara, objetiva, estruturada em Markdown e sempre em português (salvo pedido em contrário)."
)

_VAR_PATTERN = re.compile(r"\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}")


def _slugify(raw: str) -> str:
    clean = raw.strip().lower()
    clean = re.sub(r"[^\w\s-]", "", clean)
    clean = re.sub(r"[\s_]+", "-", clean)
    return re.sub(r"^-+|-+$", "", clean) or f"item-{uuid.uuid4().hex[:6]}"


def extract_template_variables(content: str) -> list[str]:
    """Extrai variáveis `{{var}}` preservando ordem de aparição sem duplicatas."""
    seen: set[str] = set()
    ordered: list[str] = []
    for match in _VAR_PATTERN.finditer(content or ""):
        name = match.group(1)
        if name not in seen:
            seen.add(name)
            ordered.append(name)
    return ordered


def render_prompt_template(
    content: str,
    variables: dict[str, str] | None = None,
) -> tuple[str, list[str]]:
    """Substitui variáveis `{{var}}` com segurança, retornando texto renderizado e variáveis faltantes."""
    vars_map = {str(k).strip(): str(v) for k, v in (variables or {}).items()}
    missing: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key in vars_map and vars_map[key] != "":
            return vars_map[key]
        if key not in missing:
            missing.append(key)
        return match.group(0)

    rendered = _VAR_PATTERN.sub(_replace, content or "")
    return rendered, missing


async def _ensure_unique_slug(
    session: AsyncSession,
    model_cls: type[AiPromptTemplate] | type[AiAssistant],
    workspace_id: uuid.UUID,
    desired: str,
) -> str:
    base = _slugify(desired)[:100]
    candidate = base
    counter = 1
    while True:
        exists = (
            await session.execute(
                select(model_cls.id).where(
                    model_cls.workspace_id == workspace_id,
                    model_cls.slug == candidate,
                )
            )
        ).scalar_one_or_none()
        if exists is None:
            return candidate
        candidate = f"{base[:90]}-{counter}"
        counter += 1


# =========================================================================
# Prompts (`/ai-prompts`)
# =========================================================================


async def list_prompt_templates(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    category: str | None = None,
    active_only: bool = False,
) -> list[AiPromptTemplate]:
    stmt = select(AiPromptTemplate).where(AiPromptTemplate.workspace_id == workspace_id)
    if category:
        stmt = stmt.where(AiPromptTemplate.category == category.strip())
    if active_only:
        stmt = stmt.where(AiPromptTemplate.is_active.is_(True))
    stmt = stmt.order_by(AiPromptTemplate.name.asc())
    return list((await session.scalars(stmt)).all())


async def get_prompt_template_or_404(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
) -> AiPromptTemplate:
    item = (
        await session.execute(
            select(AiPromptTemplate).where(
                AiPromptTemplate.id == template_id,
                AiPromptTemplate.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundException(message="Template de prompt não encontrado.")
    return item


async def create_prompt_template(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: AiPromptTemplateCreate,
    *,
    user_id: uuid.UUID,
) -> AiPromptTemplate:
    slug = await _ensure_unique_slug(
        session,
        AiPromptTemplate,
        workspace_id,
        req.slug or req.name,
    )
    content = req.content.strip()
    tpl = AiPromptTemplate(
        workspace_id=workspace_id,
        name=req.name.strip(),
        slug=slug,
        category=(req.category or "geral").strip(),
        description=req.description.strip() if req.description else None,
        content=content,
        variables_json=extract_template_variables(content),
        tags_json=[t.strip() for t in req.tags_json if t.strip()],
        version=1,
        is_active=req.is_active,
        created_by_user_id=user_id,
    )
    session.add(tpl)
    await session.commit()
    await session.refresh(tpl)
    return tpl


async def update_prompt_template(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
    req: AiPromptTemplateUpdate,
) -> AiPromptTemplate:
    tpl = await get_prompt_template_or_404(session, workspace_id, template_id)
    if req.name is not None:
        tpl.name = req.name.strip()
    if req.category is not None:
        tpl.category = req.category.strip()
    if req.description is not None:
        tpl.description = req.description.strip() or None
    if req.content is not None:
        clean_content = req.content.strip()
        if clean_content != tpl.content:
            tpl.version += 1
        tpl.content = clean_content
        tpl.variables_json = extract_template_variables(clean_content)
    if req.tags_json is not None:
        tpl.tags_json = [t.strip() for t in req.tags_json if t.strip()]
    if req.is_active is not None:
        tpl.is_active = req.is_active

    tpl.updated_at = datetime.now(UTC)
    session.add(tpl)
    await session.commit()
    await session.refresh(tpl)
    return tpl


async def delete_prompt_template(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
) -> None:
    tpl = await get_prompt_template_or_404(session, workspace_id, template_id)
    await session.delete(tpl)
    await session.commit()


async def render_saved_prompt_template(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    template_id: uuid.UUID,
    variables: dict[str, str],
) -> AiPromptRenderResponse:
    tpl = await get_prompt_template_or_404(session, workspace_id, template_id)
    rendered, missing = render_prompt_template(tpl.content, variables)
    return AiPromptRenderResponse(
        template_id=tpl.id,
        rendered_content=rendered,
        missing_variables=missing,
    )


# =========================================================================
# Assistentes (`/ai-assistants`)
# =========================================================================


def _normalize_interaction_scopes(scopes: list[str] | None) -> list[str]:
    if not scopes:
        return []
    seen: set[str] = set()
    ordered: list[str] = []
    for raw in scopes:
        clean = str(raw).strip().lower()
        if clean and clean not in seen:
            seen.add(clean)
            ordered.append(clean)
    return ordered


async def ensure_default_assistant(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    created_by_user_id: uuid.UUID | None = None,
) -> AiAssistant:
    """Garante ao menos 1 Assistente padrão ativo no Workspace para consumo imediato no `/home/chat`."""
    existing_default = (
        await session.execute(
            select(AiAssistant)
            .where(
                AiAssistant.workspace_id == workspace_id,
                AiAssistant.is_active.is_(True),
            )
            .order_by(AiAssistant.is_default.desc(), AiAssistant.created_at.asc())
        )
    ).scalars().first()
    if existing_default is not None:
        return existing_default

    total = (
        await session.scalar(
            select(func.count()).select_from(AiAssistant).where(
                AiAssistant.workspace_id == workspace_id
            )
        )
        or 0
    )
    if total > 0:
        first_any = (
            await session.execute(
                select(AiAssistant)
                .where(AiAssistant.workspace_id == workspace_id)
                .order_by(AiAssistant.created_at.asc())
            )
        ).scalars().first()
        if first_any is not None:
            return first_any

    slug = await _ensure_unique_slug(session, AiAssistant, workspace_id, "assistente-softforge")
    assistant = AiAssistant(
        workspace_id=workspace_id,
        name="Assistente SoftForge",
        slug=slug,
        description="Assistente padrão de produtividade conectado ao Catálogo e RAG do Workspace.",
        icon="sparkles",
        system_prompt=DEFAULT_ASSISTANT_SYSTEM_PROMPT,
        interaction_scopes=["ai_chat"],
        temperature=0.7,
        rag_enabled=True,
        is_default=True,
        is_active=True,
        created_by_user_id=created_by_user_id,
    )
    session.add(assistant)
    await session.flush()
    return assistant


async def list_assistants(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    active_only: bool = False,
    scope: str | None = None,
) -> list[AiAssistant]:
    await ensure_default_assistant(session, workspace_id)
    stmt = select(AiAssistant).where(AiAssistant.workspace_id == workspace_id)
    if active_only:
        stmt = stmt.where(AiAssistant.is_active.is_(True))
    stmt = stmt.order_by(AiAssistant.is_default.desc(), AiAssistant.name.asc())
    items = list((await session.scalars(stmt)).all())
    clean_scope = (scope or "").strip().lower()
    if clean_scope:
        return [
            item
            for item in items
            if clean_scope in _normalize_interaction_scopes(item.interaction_scopes)
        ]
    return items


async def resolve_default_assistant_for_scope(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    scope: str,
) -> AiAssistant | None:
    """Retorna o assistente ativo com o escopo informado, priorizando is_default=True e depois ordem alfabética."""
    clean_scope = scope.strip().lower()
    stmt = (
        select(AiAssistant)
        .where(
            AiAssistant.workspace_id == workspace_id,
            AiAssistant.is_active.is_(True),
        )
        .order_by(AiAssistant.is_default.desc(), AiAssistant.name.asc())
    )
    candidates = list((await session.scalars(stmt)).all())
    for item in candidates:
        if clean_scope in _normalize_interaction_scopes(item.interaction_scopes):
            return item
    return None


async def get_assistant_or_404(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    assistant_id: uuid.UUID,
) -> AiAssistant:
    item = (
        await session.execute(
            select(AiAssistant).where(
                AiAssistant.id == assistant_id,
                AiAssistant.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundException(message="Assistente de IA não encontrado.")
    return item


async def _validate_assistant_refs(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    prompt_template_id: uuid.UUID | None,
    provider_connection_id: uuid.UUID | None,
) -> None:
    if prompt_template_id is not None:
        await get_prompt_template_or_404(session, workspace_id, prompt_template_id)
    if provider_connection_id is not None:
        try:
            from src.slices.ai_providers.models import AiProviderConnection

            conn = (
                await session.execute(
                    select(AiProviderConnection.id).where(
                        AiProviderConnection.id == provider_connection_id,
                        AiProviderConnection.workspace_id == workspace_id,
                    )
                )
            ).scalar_one_or_none()
            if conn is None:
                raise AppException(
                    message="Conexão de provedor selecionada não pertence a este Workspace.",
                    status_code=400,
                )
        except ImportError:
            pass


async def create_assistant(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: AiAssistantCreate,
    *,
    user_id: uuid.UUID,
) -> AiAssistant:
    clean_model = (req.model_override or "").strip()
    if req.provider_connection_id is None or not clean_model:
        raise AppException(
            message="Configure Provedor / Conexão e Modelo obrigatórios para criar o Assistente.",
            status_code=400,
        )
    await _validate_assistant_refs(
        session,
        workspace_id,
        req.prompt_template_id,
        req.provider_connection_id,
    )
    if req.is_default:
        await session.execute(
            update(AiAssistant)
            .where(AiAssistant.workspace_id == workspace_id)
            .values(is_default=False)
        )

    slug = await _ensure_unique_slug(session, AiAssistant, workspace_id, req.slug or req.name)
    assistant = AiAssistant(
        workspace_id=workspace_id,
        name=req.name.strip(),
        slug=slug,
        description=req.description.strip() if req.description else None,
        icon=(req.icon or "robot").strip(),
        system_prompt=req.system_prompt.strip(),
        prompt_template_id=req.prompt_template_id,
        provider_connection_id=req.provider_connection_id,
        model_override=clean_model,
        interaction_scopes=_normalize_interaction_scopes(list(req.interaction_scopes)),
        temperature=req.temperature,
        max_tokens=req.max_tokens,
        rag_enabled=req.rag_enabled,
        is_default=req.is_default,
        is_active=req.is_active,
        created_by_user_id=user_id,
    )
    session.add(assistant)
    await session.commit()
    await session.refresh(assistant)
    return assistant


async def update_assistant(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    assistant_id: uuid.UUID,
    req: AiAssistantUpdate,
) -> AiAssistant:
    assistant = await get_assistant_or_404(session, workspace_id, assistant_id)
    if "provider_connection_id" in req.model_fields_set and req.provider_connection_id is None:
        raise AppException(
            message="Provedor / Conexão é obrigatório para o Assistente.",
            status_code=400,
        )
    if "model_override" in req.model_fields_set and not (req.model_override or "").strip():
        raise AppException(
            message="Modelo é obrigatório para o Assistente.",
            status_code=400,
        )

    await _validate_assistant_refs(
        session,
        workspace_id,
        req.prompt_template_id,
        req.provider_connection_id,
    )

    if req.is_default:
        await session.execute(
            update(AiAssistant)
            .where(
                AiAssistant.workspace_id == workspace_id,
                AiAssistant.id != assistant_id,
            )
            .values(is_default=False)
        )
        assistant.is_default = True
    elif req.is_default is False:
        assistant.is_default = False

    if req.name is not None:
        assistant.name = req.name.strip()
    if req.description is not None:
        assistant.description = req.description.strip() or None
    if req.icon is not None:
        assistant.icon = req.icon.strip() or "robot"
    if req.system_prompt is not None:
        assistant.system_prompt = req.system_prompt.strip()
    if "prompt_template_id" in req.model_fields_set:
        assistant.prompt_template_id = req.prompt_template_id
    if "provider_connection_id" in req.model_fields_set:
        assistant.provider_connection_id = req.provider_connection_id
    if "model_override" in req.model_fields_set:
        assistant.model_override = req.model_override.strip() if req.model_override else None
    if "interaction_scopes" in req.model_fields_set and req.interaction_scopes is not None:
        assistant.interaction_scopes = _normalize_interaction_scopes(list(req.interaction_scopes))
    if req.temperature is not None:
        assistant.temperature = req.temperature
    if "max_tokens" in req.model_fields_set:
        assistant.max_tokens = req.max_tokens
    if req.rag_enabled is not None:
        assistant.rag_enabled = req.rag_enabled
    if req.is_active is not None:
        assistant.is_active = req.is_active

    if assistant.provider_connection_id is None or not (assistant.model_override or "").strip():
        raise AppException(
            message="Configure Provedor / Conexão e Modelo obrigatórios para salvar o Assistente.",
            status_code=400,
        )

    assistant.updated_at = datetime.now(UTC)
    session.add(assistant)
    await session.commit()
    await session.refresh(assistant)
    return assistant


async def delete_assistant(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    assistant_id: uuid.UUID,
) -> None:
    assistant = await get_assistant_or_404(session, workspace_id, assistant_id)
    await session.delete(assistant)
    await session.commit()
