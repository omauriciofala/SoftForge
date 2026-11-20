"""Ferramentas MCP (Model Context Protocol) da fatia Skills Hub no barramento geral `/api/v1/mcp`."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.skills.schemas import (
    SkillCatalogCreate,
    SkillCatalogUpdate,
    SkillFileUpsertRequest,
)
from src.slices.skills.search_utils import normalize_relative_skill_path, slugify_kebab
from src.slices.skills.service import (
    create_catalog,
    delete_skill,
    get_skill_by_slug,
    list_catalogs,
    search_skills_hybrid,
    update_catalog,
    upsert_skill_by_slug,
    upsert_skill_file,
)

SLICE_MCP_META = {
    "slice_id": "skills",
    "slice_label": "Skills & MCPs Virtuais",
    "category": "addon",
    "description": "Busca híbrida, leitura, criação e publicação de Agent Skills (SKILL.md) e Catálogos MCP Virtuais.",
}

TOOLS_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "search_skills",
        "description": "Pesquisa skills cadastradas no workspace (busca híbrida semântica + texto).",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Descrição da tarefa ou termos de busca"},
                "catalog_slug": {"type": "string", "description": "Filtrar opcionalmente por slug do catálogo"},
                "tag": {"type": "string", "description": "Filtrar opcionalmente por tag exata"},
                "limit": {"type": "integer", "default": 10},
            },
        },
    },
    {
        "name": "get_skill",
        "description": "Lê o SKILL.md completo, metadados e arquivos auxiliares de uma skill pelo slug.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {"slug": {"type": "string", "description": "Slug da skill"}},
            "required": ["slug"],
        },
    },
    {
        "name": "get_skill_file",
        "description": "Lê o conteúdo de um arquivo auxiliar pertencente a uma skill.",
        "required_scope": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "slug": {"type": "string", "description": "Slug da skill"},
                "path": {"type": "string", "description": "Caminho relativo do arquivo"},
            },
            "required": ["slug", "path"],
        },
    },
    {
        "name": "list_skill_catalogs",
        "description": "Lista os catálogos (MCPs Virtuais) disponíveis neste workspace.",
        "required_scope": "read",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "upsert_skill",
        "description": "Cria ou atualiza uma skill (SKILL.md) no workspace e opcionalmente a vincula a catálogos.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "slug": {"type": "string", "description": "Slug kebab-case único"},
                "name": {"type": "string", "description": "Nome da skill"},
                "description": {"type": "string", "description": "Critério de ativação da skill"},
                "skill_md": {"type": "string", "description": "Conteúdo Markdown completo do SKILL.md"},
                "tags": {"type": "array", "items": {"type": "string"}},
                "version": {"type": "string", "default": "1.0.0"},
                "is_public": {"type": "boolean", "default": False},
                "catalog_slugs": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["slug", "skill_md"],
        },
    },
    {
        "name": "upsert_skill_file",
        "description": "Adiciona ou atualiza um arquivo auxiliar (references/, scripts/) em uma skill.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "slug": {"type": "string", "description": "Slug da skill"},
                "path": {"type": "string", "description": "Caminho relativo"},
                "content_text": {"type": "string", "description": "Conteúdo textual UTF-8"},
                "mime_type": {"type": "string"},
            },
            "required": ["slug", "path", "content_text"],
        },
    },
    {
        "name": "delete_skill",
        "description": "Exclui permanentemente uma skill do workspace pelo slug.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {"slug": {"type": "string", "description": "Slug da skill"}},
            "required": ["slug"],
        },
    },
    {
        "name": "upsert_skill_catalog",
        "description": "Cria ou atualiza um catálogo MCP Virtual (público ou privado) no workspace.",
        "required_scope": "write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "slug": {"type": "string", "description": "Slug do endpoint /mcp/<slug>"},
                "name": {"type": "string", "description": "Nome do catálogo"},
                "description": {"type": "string"},
                "instructions": {"type": "string"},
                "is_public": {"type": "boolean", "default": False},
                "is_default": {"type": "boolean", "default": False},
            },
            "required": ["slug", "name"],
        },
    },
]


async def execute_slice_tool(
    tool_name: str,
    arguments: dict[str, Any],
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: Any = None,
) -> dict[str, Any]:
    """Executa uma tool MCP da fatia skills."""
    uid = getattr(user, "id", None) if user else None
    uemail = getattr(user, "email", None) if user else None

    if tool_name == "search_skills":
        cat_id: uuid.UUID | None = None
        if arguments.get("catalog_slug"):
            target_cslug = slugify_kebab(str(arguments["catalog_slug"]))
            cats = await list_catalogs(session, workspace_id)
            matched = next((c for c in cats if c.slug == target_cslug), None)
            if not matched:
                return {"content": [{"type": "text", "text": f"Catálogo '{target_cslug}' não encontrado."}], "isError": True}
            cat_id = matched.id

        items, total, mode = await search_skills_hybrid(
            session,
            workspace_id=workspace_id,
            catalog_id=cat_id,
            active_only=True,
            query=arguments.get("query"),
            tag=arguments.get("tag"),
            limit=max(1, min(int(arguments.get("limit") or 10), 50)),
        )
        payload = {
            "mode": mode,
            "total": total,
            "items": [
                {
                    "id": str(s.id),
                    "slug": s.slug,
                    "name": s.name,
                    "description": s.description,
                    "tags": list(s.tags or []),
                    "version": s.version,
                    "is_public": s.is_public,
                    "score": score,
                }
                for s, score in items
            ],
        }
        return {"content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}]}

    if tool_name == "get_skill":
        slug = str(arguments["slug"]).strip()
        skill = await get_skill_by_slug(session, workspace_id, slug)
        if not skill:
            return {"content": [{"type": "text", "text": f"Skill '{slug}' não encontrada."}], "isError": True}
        payload = {
            "id": str(skill.id),
            "slug": skill.slug,
            "name": skill.name,
            "description": skill.description,
            "version": skill.version,
            "tags": list(skill.tags or []),
            "is_public": skill.is_public,
            "sha256": skill.content_sha256,
            "files": [{"path": f.path, "mime_type": f.mime_type, "size_bytes": f.size_bytes} for f in skill.files],
            "skill_md": skill.skill_md,
        }
        return {"content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}]}

    if tool_name == "get_skill_file":
        slug = str(arguments["slug"]).strip()
        skill = await get_skill_by_slug(session, workspace_id, slug)
        if not skill:
            return {"content": [{"type": "text", "text": f"Skill '{slug}' não encontrada."}], "isError": True}
        rel_path = normalize_relative_skill_path(str(arguments["path"]))
        f_obj = next((f for f in skill.files if f.path == rel_path), None)
        if not f_obj:
            return {"content": [{"type": "text", "text": f"Arquivo '{rel_path}' não encontrado."}], "isError": True}
        payload = {
            "skill_slug": skill.slug,
            "path": f_obj.path,
            "mime_type": f_obj.mime_type,
            "content_text": f_obj.content_text,
            "content_b64": f_obj.content_b64 if f_obj.content_text is None else None,
        }
        return {"content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}]}

    if tool_name == "list_skill_catalogs":
        cats = await list_catalogs(session, workspace_id)
        catalogs_payload = [
            {
                "id": str(c.id),
                "slug": c.slug,
                "name": c.name,
                "is_public": c.is_public,
                "is_default": c.is_default,
                "is_active": c.is_active,
                "mcp_path": f"/mcp/{c.slug}",
                "skills_count": len(c.catalog_items or []),
            }
            for c in cats
        ]
        return {"content": [{"type": "text", "text": json.dumps(catalogs_payload, indent=2, ensure_ascii=False)}]}

    if tool_name == "upsert_skill":
        cat_ids: list[uuid.UUID] | None = None
        if arguments.get("catalog_slugs"):
            wanted = {slugify_kebab(str(s)) for s in arguments["catalog_slugs"]}
            cats = await list_catalogs(session, workspace_id)
            cat_ids = [c.id for c in cats if c.slug in wanted]

        skill, action = await upsert_skill_by_slug(
            session,
            workspace_id,
            slug=str(arguments["slug"]),
            name=arguments.get("name"),
            description=arguments.get("description"),
            skill_md=str(arguments["skill_md"]),
            tags=arguments.get("tags"),
            version=arguments.get("version"),
            is_public=arguments.get("is_public"),
            catalog_ids_to_attach=cat_ids,
            user_id=uid,
            user_email=uemail,
        )
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(
                        {"action": action, "id": str(skill.id), "slug": skill.slug, "version": skill.version},
                        indent=2,
                        ensure_ascii=False,
                    ),
                }
            ]
        }

    if tool_name == "upsert_skill_file":
        skill = await get_skill_by_slug(session, workspace_id, str(arguments["slug"]))
        if not skill:
            return {"content": [{"type": "text", "text": f"Skill '{arguments['slug']}' não encontrada."}], "isError": True}
        file_obj = await upsert_skill_file(
            session,
            workspace_id,
            skill.id,
            SkillFileUpsertRequest(
                path=str(arguments["path"]),
                content_text=str(arguments["content_text"]),
                mime_type=arguments.get("mime_type"),
            ),
            user_id=uid,
            user_email=uemail,
        )
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(
                        {"skill_slug": skill.slug, "path": file_obj.path, "size_bytes": file_obj.size_bytes},
                        indent=2,
                        ensure_ascii=False,
                    ),
                }
            ]
        }

    if tool_name == "delete_skill":
        skill = await get_skill_by_slug(session, workspace_id, str(arguments["slug"]))
        if not skill:
            return {"content": [{"type": "text", "text": f"Skill '{arguments['slug']}' não encontrada."}], "isError": True}
        await delete_skill(session, workspace_id, skill.id, user_id=uid, user_email=uemail)
        return {"content": [{"type": "text", "text": json.dumps({"deleted": True, "slug": skill.slug})}]}

    if tool_name == "upsert_skill_catalog":
        c_slug = slugify_kebab(str(arguments["slug"]))
        cats = await list_catalogs(session, workspace_id)
        existing_cat = next((c for c in cats if c.slug == c_slug), None)
        if existing_cat is None:
            cat = await create_catalog(
                session,
                workspace_id,
                SkillCatalogCreate(
                    slug=c_slug,
                    name=str(arguments["name"]),
                    description=str(arguments.get("description") or ""),
                    instructions=str(arguments.get("instructions") or ""),
                    is_public=bool(arguments.get("is_public", False)),
                    is_default=bool(arguments.get("is_default", False)),
                ),
                user_id=uid,
                user_email=uemail,
            )
            action = "created"
        else:
            cat = await update_catalog(
                session,
                workspace_id,
                existing_cat.id,
                SkillCatalogUpdate(
                    name=str(arguments["name"]),
                    description=arguments.get("description"),
                    instructions=arguments.get("instructions"),
                    is_public=arguments.get("is_public"),
                    is_default=arguments.get("is_default"),
                ),
                user_id=uid,
                user_email=uemail,
            )
            action = "updated"
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(
                        {"action": action, "id": str(cat.id), "slug": cat.slug, "mcp_path": f"/mcp/{cat.slug}"},
                        indent=2,
                        ensure_ascii=False,
                    ),
                }
            ]
        }

    return {"content": [{"type": "text", "text": f"Tool desconhecida: {tool_name}"}], "isError": True}
