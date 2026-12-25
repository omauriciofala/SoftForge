"""Motor Canônico de Anexos de Módulos (/arq/modulos) e Deduplicação Multi-Origem por SHA-256 (ADR-0008).

Responsabilidades encapsuladas (Deep Module):
1. Autodiscovery das fatias/módulos instalados em `src/slices/*` (100% compatível com Deletion Test / prune_slices.py).
2. Ingestão deduplicada por `(workspace_id, checksum_sha256)` com registro de múltiplas origens (`StorageFileModuleLink`).
3. Resolução automática e aditiva de vínculo com `Pessoas` (`/pes`) por `whatsapp_contact_id` ou telefone WhatsApp.
4. Construção da árvore hierárquica de `/arq/modulos` (`Módulo › Contexto › Contato/Grupo/Entidade`).
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import shutil
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import and_, case, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import AppException
from src.slices.storage.models import (
    StorageFileModuleLink,
    StorageFilePersonLink,
    StoredFile,
)
from src.slices.storage.schemas import (
    StorageFileModuleLinkResponse,
    StorageModuleBucketSummary,
    StorageModuleContextItem,
    StorageModuleGroupSummary,
)
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole


@dataclass(frozen=True)
class CanonicalModuleSpec:
    key: str
    slug: str
    label: str
    order: int
    slice_dirs: tuple[str, ...]
    aliases: tuple[str, ...]


CANONICAL_MODULES: tuple[CanonicalModuleSpec, ...] = (
    CanonicalModuleSpec(
        key="conversa",
        slug="crm",
        label="Conversa",
        order=10,
        slice_dirs=("conversa", "whatsapp"),
        aliases=(
            "conversa",
            "whatsapp",
            "crm",
            "conversa_inbox",
            "conversa_groups",
            "conversa_social",
            "conversa_contacts",
            "conversa_pipeline",
            "conversa_bookings",
        ),
    ),
    CanonicalModuleSpec(
        key="email",
        slug="mail",
        label="E-mail",
        order=15,
        slice_dirs=("webmail",),
        aliases=("email", "webmail", "mail"),
    ),
    CanonicalModuleSpec(
        key="suprimentos",
        slug="sup",
        label="Suprimentos",
        order=20,
        slice_dirs=("suprimentos",),
        aliases=(
            "suprimentos",
            "sup",
            "suprimentos_materiais",
            "suprimentos_movimentacoes",
            "suprimentos_inventario",
            "suprimentos_depositos",
            "suprimentos_seriais",
        ),
    ),
    CanonicalModuleSpec(
        key="tickets",
        slug="tkt",
        label="Tickets",
        order=30,
        slice_dirs=("tickets", "rdo"),
        aliases=(
            "tickets",
            "ticket",
            "tkt",
            "tickets_chamados",
            "tickets_tarefas",
            "tickets_acionamentos",
            "rdo",
            "rdo_obras",
            "rdo_obra",
            "rdo_evidencia",
        ),
    ),
    CanonicalModuleSpec(
        key="financas",
        slug="fin",
        label="Finanças",
        order=40,
        slice_dirs=("financas",),
        aliases=(
            "financas",
            "fin",
            "financas_payables",
            "financas_receivables",
            "financas_statement",
            "financas_accounts",
        ),
    ),
    CanonicalModuleSpec(
        key="pessoas",
        slug="pes",
        label="Pessoas",
        order=50,
        slice_dirs=("pessoas",),
        aliases=("pessoas", "person", "pes", "pessoas_todas"),
    ),
    CanonicalModuleSpec(
        key="agentico",
        slug="ia",
        label="Agêntico",
        order=60,
        slice_dirs=("dev_tasks", "terminal"),
        aliases=("agentico", "dev_tasks", "dev_task", "ia", "terminal"),
    ),
    CanonicalModuleSpec(
        key="projects",
        slug="proj",
        label="Projetos",
        order=70,
        slice_dirs=("projects",),
        aliases=("projects", "project", "proj"),
    ),
    CanonicalModuleSpec(
        key="knowledge",
        slug="rag",
        label="Conhecimento (RAG)",
        order=80,
        slice_dirs=("knowledge",),
        aliases=("knowledge", "knowledge_document", "rag"),
    ),
    CanonicalModuleSpec(
        key="carroz",
        slug="carroz",
        label="Carroz (Revendas)",
        order=85,
        slice_dirs=("carroz",),
        aliases=("carroz", "carroz_vehicle", "carroz_store"),
    ),
)

_SPEC_BY_KEY: dict[str, CanonicalModuleSpec] = {s.key: s for s in CANONICAL_MODULES}
_ALIAS_TO_KEY: dict[str, str] = {}
for _spec in CANONICAL_MODULES:
    for _al in _spec.aliases:
        _ALIAS_TO_KEY[_al] = _spec.key

CONTEXT_GROUP_LABELS: dict[str, str] = {
    "direct": "Conversas 1:1",
    "groups": "Grupos",
    "instances": "Instâncias WhatsApp API",
    "email_threads": "Conversas de E-mail",
    "deals": "Negócios (Pipeline)",
    "bookings": "Agendamentos",
    "social": "Redes Sociais",
    "chamados": "Chamados",
    "tarefas": "Tarefas Operacionais",
    "acionamentos": "Acionamentos de Campo",
    "materiais": "Catálogo de Materiais",
    "movimentacoes": "Movimentações de Estoque",
    "inventario": "Inventários",
    "lancamentos": "Lançamentos & Contas",
    "projetos": "Projetos",
    "tarefas_ia": "Tarefas Agênticas",
    "documentos": "Documentos & Base RAG",
    "pessoas": "Cadastro de Pessoas",
    "obras": "Obras & RDO",
    "evidencias": "Obras & RDO",
    "veiculos": "Veículos (Carroz)",
    "entity": "Registros Vinculados",
}


_MODULE_PREFIX_RULES: tuple[tuple[str, str], ...] = (
    ("conversa", "conversa"),
    ("whatsapp", "conversa"),
    ("webmail", "email"),
    ("email", "email"),
    ("suprimentos", "suprimentos"),
    ("tickets", "tickets"),
    ("ticket_", "tickets"),
    ("financas", "financas"),
    ("pessoas", "pessoas"),
    ("dev_task", "agentico"),
    ("project", "projects"),
    ("knowledge", "knowledge"),
    ("carroz", "carroz"),
    ("rdo", "tickets"),
)

_RDO_TICKETS_CONTEXT_GROUPS: frozenset[str] = frozenset({"obras", "evidencias", "rdo_obras"})
_RDO_LEGACY_MODULE_KEYS: frozenset[str] = frozenset({"rdo", "rdo_obras", "rdo_obra", "rdo_evidencia"})


def normalize_module_context_group(
    raw_module_key: str | None,
    norm_module_key: str | None,
    raw_context_group: str | None,
) -> str:
    """Normaliza subgrupos legados de RDO sob `tickets` para o subgrupo canônico `obras`."""
    cg = (raw_context_group or "entity").strip().lower() or "entity"
    raw_mk = (raw_module_key or "").strip().lower()
    if norm_module_key == "tickets" and (
        raw_mk in _RDO_LEGACY_MODULE_KEYS
        or raw_mk.startswith("rdo")
        or cg in _RDO_TICKETS_CONTEXT_GROUPS
    ):
        return "obras"
    return cg


def normalize_module_target_route(
    norm_module_key: str | None,
    norm_context_group: str | None,
    raw_target_route: Any,
) -> str | None:
    """Normaliza rotas legadas de RDO (`/obras/*`, `/rdo/obras/*`) para `/tkt/obras`."""
    clean = _sanitize_target_route(raw_target_route)
    if norm_module_key == "tickets" and norm_context_group == "obras":
        if (
            not clean
            or clean == "/obras"
            or clean.startswith("/obras/")
            or clean.startswith("/rdo/obras")
        ):
            return "/tkt/obras"
    return clean


def expand_context_group_aliases(module_key: str | None, context_group: str | None) -> list[str]:
    """Expande aliases de subgrupo para filtros SQL (ex.: `tickets` + `obras` inclui `evidencias`)."""
    cg = (context_group or "").strip().lower()
    if not cg:
        return []
    norm_mk = normalize_module_key(module_key) if module_key else ""
    if norm_mk == "tickets" and cg in _RDO_TICKETS_CONTEXT_GROUPS:
        return sorted(_RDO_TICKETS_CONTEXT_GROUPS)
    return [cg]


def normalize_module_key(raw: str | None) -> str:
    """Converte qualquer alias ou entity_type em sua chave canônica de módulo."""
    if not raw or not str(raw).strip():
        return ""
    clean = str(raw).strip().lower()
    if clean in _ALIAS_TO_KEY:
        return _ALIAS_TO_KEY[clean]
    for prefix, canonical in _MODULE_PREFIX_RULES:
        if clean.startswith(prefix):
            return canonical
    if clean == "user_avatar":
        return ""
    return clean


def expand_module_key_aliases(raw_key: str) -> list[str]:
    """Retorna todas as chaves e aliases mapeados para o mesmo módulo canônico."""
    clean = (raw_key or "").strip().lower()
    if not clean:
        return []
    norm = normalize_module_key(clean) or clean
    aliases = {norm, clean}
    for alias, canonical in _ALIAS_TO_KEY.items():
        if canonical == norm:
            aliases.add(alias)
    return sorted(aliases)


def build_legacy_module_key_condition(column: Any, raw_key: str) -> Any:
    """Constrói predicado SQL para entity_type legado equivalente a `normalize_module_key`."""
    clean = (raw_key or "").strip().lower()
    norm = normalize_module_key(clean) or clean
    aliases = expand_module_key_aliases(clean)
    col_lower = func.lower(func.coalesce(column, ""))
    conds: list[Any] = [col_lower.in_(aliases)]
    for prefix, canonical in _MODULE_PREFIX_RULES:
        if canonical == norm:
            conds.append(col_lower.like(f"{prefix}%"))
    if norm == "general":
        conds.append(col_lower == "")
    return or_(*conds)


def resolve_module_meta(module_key: str) -> tuple[str, str]:
    """Retorna `(module_label, module_slug)` para uma chave de módulo."""
    norm = normalize_module_key(module_key) or module_key.strip().lower()
    spec = _SPEC_BY_KEY.get(norm)
    if spec:
        if norm == "conversa":
            slices_root = Path(__file__).resolve().parent.parent
            if not (slices_root / "conversa").is_dir() and (slices_root / "whatsapp").is_dir():
                return "WhatsApp API", "wpp"
        return spec.label, spec.slug
    if norm == "tenant_branding":
        return "Identidade da Empresa", "empresa"
    if norm == "general":
        return "Geral", "geral"
    return norm.replace("_", " ").title(), norm[:8]


def resolve_context_group_label(context_group: str | None) -> str:
    cg = (context_group or "entity").strip().lower() or "entity"
    return CONTEXT_GROUP_LABELS.get(cg, cg.replace("_", " ").title())


def discover_installed_module_specs() -> list[CanonicalModuleSpec]:
    """Descobre dinamicamente os módulos instalados em `apps/api/src/slices/*` (Deletion Test safe)."""
    slices_root = Path(__file__).resolve().parent.parent
    installed: list[CanonicalModuleSpec] = []
    for spec in CANONICAL_MODULES:
        if any((slices_root / d).is_dir() for d in spec.slice_dirs):
            if spec.key == "conversa" and not (slices_root / "conversa").is_dir():
                installed.append(
                    CanonicalModuleSpec(
                        key="conversa",
                        slug="wpp",
                        label="WhatsApp API",
                        order=spec.order,
                        slice_dirs=spec.slice_dirs,
                        aliases=spec.aliases,
                    )
                )
            else:
                installed.append(spec)
    return sorted(installed, key=lambda s: s.order)


def _sort_datetime_ts(dt: datetime | None) -> float:
    if dt is None:
        return 0.0
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC).timestamp()
    return dt.timestamp()


async def build_module_buckets_sql(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    current_user_id: uuid.UUID,
    denied_folder_ids: set[uuid.UUID] | None = None,
    extra_file_conditions: Sequence[Any] = (),
) -> list[StorageModuleBucketSummary]:
    """Agrega os buckets de `/arq/modulos` diretamente via SQL sem carregar `StoredFile` em memória."""
    base_file_conds: list[Any] = [
        StoredFile.workspace_id == workspace_id,
        StoredFile.is_trashed.is_(False),
        or_(
            StoredFile.scope.is_(None),
            StoredFile.scope != "personal",
            StoredFile.uploaded_by_user_id == current_user_id,
        ),
    ]
    if denied_folder_ids:
        base_file_conds.append(
            or_(
                StoredFile.folder_id.is_(None),
                StoredFile.folder_id.notin_(denied_folder_ids),
            )
        )
    if extra_file_conditions:
        base_file_conds.extend(extra_file_conditions)

    # 1. Itens por contexto deduplicados por (module_key, context_group, context_id, file_id)
    ctx_file_dedup = (
        select(
            StorageFileModuleLink.module_key.label("module_key"),
            StorageFileModuleLink.context_group.label("context_group"),
            StorageFileModuleLink.context_id.label("context_id"),
            StoredFile.id.label("file_id"),
            func.max(StorageFileModuleLink.context_label).label("context_label"),
            func.max(StorageFileModuleLink.target_route).label("target_route"),
            func.max(
                func.coalesce(
                    StorageFileModuleLink.occurred_at,
                    StoredFile.updated_at,
                    StoredFile.created_at,
                )
            ).label("act_at"),
            func.max(StoredFile.file_size_bytes).label("file_size_bytes"),
        )
        .select_from(StorageFileModuleLink)
        .join(StoredFile, StoredFile.id == StorageFileModuleLink.file_id)
        .where(StorageFileModuleLink.workspace_id == workspace_id, *base_file_conds)
        .group_by(
            StorageFileModuleLink.module_key,
            StorageFileModuleLink.context_group,
            StorageFileModuleLink.context_id,
            StoredFile.id,
        )
        .subquery()
    )
    ctx_rows = (
        await session.execute(
            select(
                ctx_file_dedup.c.module_key,
                ctx_file_dedup.c.context_group,
                ctx_file_dedup.c.context_id,
                func.max(ctx_file_dedup.c.context_label),
                func.max(ctx_file_dedup.c.target_route),
                func.count(ctx_file_dedup.c.file_id),
                func.coalesce(func.sum(ctx_file_dedup.c.file_size_bytes), 0),
                func.max(ctx_file_dedup.c.act_at),
            ).group_by(
                ctx_file_dedup.c.module_key,
                ctx_file_dedup.c.context_group,
                ctx_file_dedup.c.context_id,
            )
        )
    ).all()

    # 2. Totais deduplicados por módulo e por grupo
    mod_file_dedup = (
        select(
            StorageFileModuleLink.module_key.label("module_key"),
            StoredFile.id.label("file_id"),
            func.max(StoredFile.file_size_bytes).label("file_size_bytes"),
        )
        .select_from(StorageFileModuleLink)
        .join(StoredFile, StoredFile.id == StorageFileModuleLink.file_id)
        .where(StorageFileModuleLink.workspace_id == workspace_id, *base_file_conds)
        .group_by(StorageFileModuleLink.module_key, StoredFile.id)
        .subquery()
    )
    mod_rows = (
        await session.execute(
            select(
                mod_file_dedup.c.module_key,
                func.count(mod_file_dedup.c.file_id),
                func.coalesce(func.sum(mod_file_dedup.c.file_size_bytes), 0),
            ).group_by(mod_file_dedup.c.module_key)
        )
    ).all()

    grp_file_dedup = (
        select(
            StorageFileModuleLink.module_key.label("module_key"),
            StorageFileModuleLink.context_group.label("context_group"),
            StoredFile.id.label("file_id"),
            func.max(StoredFile.file_size_bytes).label("file_size_bytes"),
        )
        .select_from(StorageFileModuleLink)
        .join(StoredFile, StoredFile.id == StorageFileModuleLink.file_id)
        .where(StorageFileModuleLink.workspace_id == workspace_id, *base_file_conds)
        .group_by(
            StorageFileModuleLink.module_key,
            StorageFileModuleLink.context_group,
            StoredFile.id,
        )
        .subquery()
    )
    grp_rows = (
        await session.execute(
            select(
                grp_file_dedup.c.module_key,
                grp_file_dedup.c.context_group,
                func.count(grp_file_dedup.c.file_id),
                func.coalesce(func.sum(grp_file_dedup.c.file_size_bytes), 0),
            ).group_by(grp_file_dedup.c.module_key, grp_file_dedup.c.context_group)
        )
    ).all()

    # Estruturas agregadas
    mod_counts: dict[str, int] = {}
    mod_bytes: dict[str, int] = {}
    grp_counts: dict[tuple[str, str], int] = {}
    grp_bytes: dict[tuple[str, str], int] = {}
    ctx_map: dict[tuple[str, str, str], dict[str, Any]] = {}

    for raw_mk, cnt, b_sum in mod_rows:
        mk = normalize_module_key(raw_mk) or (raw_mk or "").strip().lower() or "general"
        mod_counts[mk] = mod_counts.get(mk, 0) + int(cnt or 0)
        mod_bytes[mk] = mod_bytes.get(mk, 0) + int(b_sum or 0)

    for raw_mk, raw_cg, cnt, b_sum in grp_rows:
        mk = normalize_module_key(raw_mk) or (raw_mk or "").strip().lower() or "general"
        cg = normalize_module_context_group(raw_mk, mk, raw_cg)
        gk = (mk, cg)
        grp_counts[gk] = grp_counts.get(gk, 0) + int(cnt or 0)
        grp_bytes[gk] = grp_bytes.get(gk, 0) + int(b_sum or 0)

    for raw_mk, raw_cg, raw_cid, c_label, t_route, cnt, b_sum, act_at in ctx_rows:
        mk = normalize_module_key(raw_mk) or (raw_mk or "").strip().lower() or "general"
        cg = normalize_module_context_group(raw_mk, mk, raw_cg)
        norm_route = normalize_module_target_route(mk, cg, t_route)
        cid = (raw_cid or "").strip() or "general"
        ck = (mk, cg, cid)
        existing = ctx_map.get(ck)
        if existing is None:
            ctx_map[ck] = {
                "context_label": (c_label or "").strip() or cid,
                "target_route": norm_route,
                "files_count": int(cnt or 0),
                "total_bytes": int(b_sum or 0),
                "last_activity_at": act_at,
            }
        else:
            existing["files_count"] += int(cnt or 0)
            existing["total_bytes"] += int(b_sum or 0)
            if c_label and (existing["context_label"] == cid):
                existing["context_label"] = str(c_label).strip()
            if norm_route and not existing["target_route"]:
                existing["target_route"] = norm_route
            if act_at and (
                existing["last_activity_at"] is None
                or _sort_datetime_ts(act_at) > _sort_datetime_ts(existing["last_activity_at"])
            ):
                existing["last_activity_at"] = act_at

    # 3. Fallback leve apenas para registros legados sem linhas em storage_file_module_links
    has_any_mod_link = exists(
        select(StorageFileModuleLink.id).where(
            StorageFileModuleLink.workspace_id == workspace_id,
            StorageFileModuleLink.file_id == StoredFile.id,
        )
    )
    legacy_rows = (
        await session.execute(
            select(
                StoredFile.id,
                StoredFile.file_size_bytes,
                StoredFile.entity_type,
                StoredFile.entity_id,
                StoredFile.scope,
                StoredFile.category,
                StoredFile.metadata_json,
                StoredFile.updated_at,
                StoredFile.created_at,
            ).where(
                *base_file_conds,
                ~has_any_mod_link,
                or_(
                    StoredFile.scope == "module",
                    and_(
                        StoredFile.entity_type.is_not(None),
                        StoredFile.entity_type != "",
                        func.lower(StoredFile.entity_type) != "user_avatar",
                    ),
                ),
            )
        )
    ).all()

    for _fid, f_size, e_type, e_id, _f_scope, f_cat, f_meta, f_upd, f_cre in legacy_rows:
        if (e_type or "").strip().lower() == "user_avatar":
            continue
        mk, cg, c_label, t_route = infer_default_context_group_and_route(
            raw_entity_type=e_type,
            entity_id=e_id,
            category=f_cat,
            metadata_json=f_meta,
        )
        if not mk:
            continue
        cid = (e_id or "").strip() or (e_type or "").strip() or "general"
        size_val = int(f_size or 0)
        act_at = f_upd or f_cre

        mod_counts[mk] = mod_counts.get(mk, 0) + 1
        mod_bytes[mk] = mod_bytes.get(mk, 0) + size_val

        gk = (mk, cg)
        grp_counts[gk] = grp_counts.get(gk, 0) + 1
        grp_bytes[gk] = grp_bytes.get(gk, 0) + size_val

        ck = (mk, cg, cid)
        existing = ctx_map.get(ck)
        if existing is None:
            ctx_map[ck] = {
                "context_label": c_label or cid,
                "target_route": t_route,
                "files_count": 1,
                "total_bytes": size_val,
                "last_activity_at": act_at,
            }
        else:
            existing["files_count"] += 1
            existing["total_bytes"] += size_val
            if act_at and (
                existing["last_activity_at"] is None
                or _sort_datetime_ts(act_at) > _sort_datetime_ts(existing["last_activity_at"])
            ):
                existing["last_activity_at"] = act_at

    # Agrupa items -> groups -> buckets
    items_by_group: dict[tuple[str, str], list[StorageModuleContextItem]] = {}
    for (mk, cg, cid), info in ctx_map.items():
        items_by_group.setdefault((mk, cg), []).append(
            StorageModuleContextItem(
                context_group=cg,
                context_group_label=resolve_context_group_label(cg),
                context_id=cid,
                context_label=info["context_label"],
                target_route=info["target_route"],
                files_count=info["files_count"],
                total_bytes=info["total_bytes"],
                last_activity_at=info["last_activity_at"],
            )
        )

    groups_by_mod: dict[str, list[StorageModuleGroupSummary]] = {}
    for (mk, cg), grp_cnt in grp_counts.items():
        grp_items = sorted(
            items_by_group.get((mk, cg), []),
            key=lambda it: (
                -_sort_datetime_ts(it.last_activity_at),
                -it.files_count,
                it.context_label.lower(),
            ),
        )
        groups_by_mod.setdefault(mk, []).append(
            StorageModuleGroupSummary(
                context_group=cg,
                context_group_label=resolve_context_group_label(cg),
                files_count=grp_cnt,
                total_bytes=grp_bytes.get((mk, cg), 0),
                items=grp_items,
            )
        )
    for mk in groups_by_mod:
        groups_by_mod[mk].sort(
            key=lambda g: (-g.files_count, g.context_group_label.lower())
        )

    installed_specs = discover_installed_module_specs()
    installed_keys = {spec.key for spec in installed_specs}
    buckets: list[StorageModuleBucketSummary] = []

    for spec in installed_specs:
        mk = spec.key
        buckets.append(
            StorageModuleBucketSummary(
                module_key=mk,
                module_slug=spec.slug,
                module_label=spec.label,
                files_count=mod_counts.get(mk, 0),
                total_bytes=mod_bytes.get(mk, 0),
                groups=groups_by_mod.get(mk, []),
            )
        )

    extra_keys = sorted(
        (mk for mk in mod_counts if mk not in installed_keys),
        key=lambda mk: (-mod_counts[mk], resolve_module_meta(mk)[0].lower()),
    )
    for mk in extra_keys:
        mod_label, mod_slug = resolve_module_meta(mk)
        buckets.append(
            StorageModuleBucketSummary(
                module_key=mk,
                module_slug=mod_slug,
                module_label=mod_label,
                files_count=mod_counts.get(mk, 0),
                total_bytes=mod_bytes.get(mk, 0),
                groups=groups_by_mod.get(mk, []),
            )
        )

    return buckets


def _sanitize_target_route(raw_route: Any) -> str | None:
    if not raw_route:
        return None
    clean = str(raw_route).strip()[:500]
    if not clean.startswith("/") or clean.startswith("//"):
        return None
    return clean


def infer_default_context_group_and_route(
    raw_entity_type: str | None,
    entity_id: str | None,
    category: str | None = None,
    metadata_json: dict[str, Any] | None = None,
) -> tuple[str, str, str | None, str | None]:
    """Infere `(module_key, context_group, context_label, target_route)` para uploads via <EntityAttachments />."""
    meta = metadata_json if isinstance(metadata_json, dict) else {}
    raw_et = (raw_entity_type or "").strip().lower()
    mod_key = normalize_module_key(raw_et) or "general"
    eid = (entity_id or "").strip()

    explicit_group = str(meta.get("context_group") or "").strip().lower()
    explicit_label = str(meta.get("context_label") or meta.get("entity_label") or "").strip() or None
    explicit_route = _sanitize_target_route(meta.get("target_route"))

    if explicit_group:
        cg = normalize_module_context_group(raw_et, mod_key, explicit_group)
    elif mod_key == "conversa":
        cg = "groups" if "group" in raw_et or meta.get("origin_kind") == "group" else "direct"
    elif mod_key == "email":
        cg = "email_threads"
    elif mod_key == "tickets":
        if raw_et.startswith("rdo") or "obra" in raw_et:
            cg = "obras"
        elif "tarefa" in raw_et:
            cg = "tarefas"
        elif "acionamento" in raw_et:
            cg = "acionamentos"
        else:
            cg = "chamados"
    elif mod_key == "suprimentos":
        if "mov" in raw_et:
            cg = "movimentacoes"
        elif "inv" in raw_et:
            cg = "inventario"
        else:
            cg = "materiais"
    elif mod_key == "financas":
        cg = "lancamentos"
    elif mod_key == "projects":
        cg = "projetos"
    elif mod_key == "agentico":
        cg = "tarefas_ia"
    elif mod_key == "knowledge":
        cg = "documentos"
    elif mod_key == "pessoas":
        cg = "pessoas"
    else:
        cg = (category or "entity").strip().lower() or "entity"

    if not explicit_route:
        if mod_key == "conversa":
            if cg == "groups" and eid:
                explicit_route = f"/crm/grupos?group={eid}"
            elif eid:
                explicit_route = f"/crm/inbox?thread={eid}"
            else:
                explicit_route = "/crm/inbox"
        elif mod_key == "email":
            explicit_route = "/mail/inbox"
        elif mod_key == "tickets":
            explicit_route = (
                "/tkt/obras"
                if cg == "obras"
                else "/tkt/tarefas"
                if cg == "tarefas"
                else "/tkt/acionamentos"
                if cg == "acionamentos"
                else "/tkt/chamados"
            )
        elif mod_key == "suprimentos":
            explicit_route = (
                "/sup/mov"
                if cg == "movimentacoes"
                else "/sup/inv"
                if cg == "inventario"
                else "/sup/materiais"
            )
        elif mod_key == "financas":
            explicit_route = "/fin/extrato"
        elif mod_key == "projects":
            explicit_route = "/projetos"
        elif mod_key == "agentico":
            explicit_route = "/ia/tarefas/todas"
        elif mod_key == "knowledge":
            explicit_route = "/conhecimento"
        elif mod_key == "pessoas":
            explicit_route = "/pes/todas"

    if not explicit_label and eid:
        short_id = eid[:8] if len(eid) > 16 else eid
        explicit_label = f"{resolve_context_group_label(cg)} ({short_id})"

    return mod_key, cg, explicit_label, explicit_route


def serialize_module_links(file: StoredFile) -> list[StorageFileModuleLinkResponse]:
    """Serializa as origens de módulos vinculadas ao arquivo (com fallback sintético para registros legados)."""
    out: list[StorageFileModuleLinkResponse] = []
    try:
        raw_links = list(getattr(file, "module_links", None) or [])
    except Exception:
        raw_links = []

    raw_links.sort(
        key=lambda lk: (
            getattr(lk, "occurred_at", None)
            or getattr(lk, "created_at", None)
            or datetime.min.replace(tzinfo=UTC)
        ),
        reverse=True,
    )

    for lk in raw_links:
        norm_mk = normalize_module_key(lk.module_key) or (lk.module_key or "").strip().lower()
        norm_cg = normalize_module_context_group(lk.module_key, norm_mk, lk.context_group)
        norm_route = normalize_module_target_route(norm_mk, norm_cg, lk.target_route)
        mod_label, _ = resolve_module_meta(norm_mk)
        out.append(
            StorageFileModuleLinkResponse(
                id=lk.id,
                file_id=lk.file_id,
                module_key=norm_mk,
                module_label=mod_label,
                context_group=norm_cg,
                context_group_label=resolve_context_group_label(norm_cg),
                context_id=lk.context_id or "",
                context_label=lk.context_label,
                target_route=norm_route,
                external_ref=lk.external_ref,
                sender_name=lk.sender_name,
                caption=lk.caption,
                occurred_at=lk.occurred_at,
                created_at=lk.created_at,
            )
        )

    if not out and file.entity_type and file.entity_type != "user_avatar":
        mod_key, cg, ctx_label, route = infer_default_context_group_and_route(
            file.entity_type,
            file.entity_id,
            file.category,
            file.metadata_json if isinstance(file.metadata_json, dict) else None,
        )
        if mod_key:
            mod_label, _ = resolve_module_meta(mod_key)
            out.append(
                StorageFileModuleLinkResponse(
                    id=file.id,
                    file_id=file.id,
                    module_key=mod_key,
                    module_label=mod_label,
                    context_group=cg,
                    context_group_label=resolve_context_group_label(cg),
                    context_id=file.entity_id or "geral",
                    context_label=ctx_label or file.description or file.filename,
                    target_route=route,
                    caption=file.description,
                    occurred_at=file.updated_at or file.created_at,
                    created_at=file.created_at,
                )
            )
    return out


def _normalize_phone_digits(raw_phone: str | None) -> str:
    if not raw_phone:
        return ""
    digits = re.sub(r"\D", "", str(raw_phone))
    # Ignora JIDs de grupo (ex.: 120363...)
    if digits.startswith("120363") and len(digits) >= 16:
        return ""
    return digits


def _phones_match_br(digits_a: str, digits_b: str) -> bool:
    """Compara telefones considerando DDI 55 opcional e nono dígito móvel brasileiro."""
    if not digits_a or not digits_b:
        return False
    if digits_a == digits_b:
        return True

    def _strip_cc(d: str) -> str:
        return d[2:] if d.startswith("55") and len(d) in (12, 13) else d

    na = _strip_cc(digits_a)
    nb = _strip_cc(digits_b)
    if na == nb:
        return True
    # Compara DDD (2) + últimos 8 dígitos para cobrir variação com/sem 9º dígito no WhatsApp
    if len(na) in (10, 11) and len(nb) in (10, 11):
        if na[:2] == nb[:2] and na[-8:] == nb[-8:]:
            return True
    return False


async def resolve_matching_person_ids(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    whatsapp_contact_id: uuid.UUID | None = None,
    phone: str | None = None,
) -> list[uuid.UUID]:
    """Localiza Pessoas ativas do Workspace que correspondam ao contato de WhatsApp ou telefone (Deletion Test safe)."""
    try:
        from src.slices.pessoas.models import PessoasPerson
    except ImportError:
        return []

    clean_digits = _normalize_phone_digits(phone)
    if not whatsapp_contact_id and not clean_digits:
        return []

    stmt = select(
        PessoasPerson.id,
        PessoasPerson.whatsapp_contact_id,
        PessoasPerson.ct_whatsapp_phone,
        PessoasPerson.ct_mobile_phone,
    ).where(
        PessoasPerson.workspace_id == workspace_id,
        PessoasPerson.is_trashed.is_(False),
    )
    res = await session.execute(stmt)
    matched: list[uuid.UUID] = []
    for row_id, row_wa_cid, row_wa_phone, row_mob_phone in res.all():
        if whatsapp_contact_id and row_wa_cid == whatsapp_contact_id:
            matched.append(row_id)
            continue
        if clean_digits:
            wa_d = _normalize_phone_digits(row_wa_phone)
            mob_d = _normalize_phone_digits(row_mob_phone)
            if _phones_match_br(clean_digits, wa_d) or _phones_match_br(clean_digits, mob_d):
                matched.append(row_id)
    return matched


async def resolve_workspace_uploader_user_id(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    explicit_user_id: uuid.UUID | None = None,
) -> uuid.UUID:
    """Resolve um `user_id` válido do Workspace para ingestões assíncronas/webhooks sem sessão HTTP."""
    if explicit_user_id is not None:
        return explicit_user_id

    role_priority = case(
        (WorkspaceMember.role == WorkspaceRole.OWNER, 0),
        (WorkspaceMember.role == WorkspaceRole.ADMIN, 1),
        (WorkspaceMember.role == WorkspaceRole.MEMBER, 2),
        else_=3,
    )
    m_stmt = (
        select(WorkspaceMember.user_id)
        .where(WorkspaceMember.workspace_id == workspace_id)
        .order_by(role_priority.asc(), WorkspaceMember.created_at.asc())
        .limit(1)
    )
    uid = (await session.execute(m_stmt)).scalar_one_or_none()
    if uid is not None:
        return uid

    raise AppException(
        message="Nenhum usuário membro encontrado para associar o arquivo do workspace.",
        status_code=400,
    )


async def ensure_file_module_link(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    module_key: str,
    context_group: str = "entity",
    context_id: str = "",
    context_label: str | None = None,
    target_route: str | None = None,
    external_ref: str | None = None,
    sender_name: str | None = None,
    caption: str | None = None,
    occurred_at: datetime | None = None,
) -> StorageFileModuleLink:
    """Cria ou atualiza de forma idempotente uma ocorrência de origem em `storage_file_module_links`."""
    norm_mod = normalize_module_key(module_key) or (module_key or "general").strip().lower()
    clean_group = normalize_module_context_group(module_key, norm_mod, context_group)
    clean_ctx_id = (context_id or "").strip()[:140]
    clean_ext = (external_ref or "").strip()[:160] or None
    clean_label = (context_label or "").strip()[:255] or None
    clean_route = normalize_module_target_route(norm_mod, clean_group, target_route)
    clean_sender = (sender_name or "").strip()[:160] or None
    clean_caption = (caption or "").strip()[:500] or None
    ts = occurred_at or datetime.now(UTC)

    if clean_ext:
        stmt = select(StorageFileModuleLink).where(
            StorageFileModuleLink.workspace_id == workspace_id,
            StorageFileModuleLink.file_id == file_id,
            StorageFileModuleLink.module_key == norm_mod,
            StorageFileModuleLink.external_ref == clean_ext,
        )
    else:
        stmt = select(StorageFileModuleLink).where(
            StorageFileModuleLink.workspace_id == workspace_id,
            StorageFileModuleLink.file_id == file_id,
            StorageFileModuleLink.module_key == norm_mod,
            StorageFileModuleLink.context_group == clean_group,
            StorageFileModuleLink.context_id == clean_ctx_id,
        )

    existing = (await session.execute(stmt.limit(1))).scalar_one_or_none()
    if existing:
        existing.context_group = clean_group
        if clean_ctx_id:
            existing.context_id = clean_ctx_id
        if clean_label:
            existing.context_label = clean_label
        if clean_route:
            existing.target_route = clean_route
        if clean_sender:
            existing.sender_name = clean_sender
        if clean_caption:
            existing.caption = clean_caption
        if occurred_at:
            existing.occurred_at = occurred_at
        session.add(existing)
        await session.flush()
        return existing

    link = StorageFileModuleLink(
        workspace_id=workspace_id,
        file_id=file_id,
        module_key=norm_mod,
        context_group=clean_group,
        context_id=clean_ctx_id,
        context_label=clean_label,
        target_route=clean_route,
        external_ref=clean_ext,
        sender_name=clean_sender,
        caption=clean_caption,
        occurred_at=ts,
    )
    session.add(link)
    await session.flush()
    return link


async def remove_file_module_link(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    link_id: uuid.UUID,
) -> bool:
    """Remove apenas um vínculo StorageFileModuleLink sem excluir o arquivo ou sua cópia no Drive (ADR-0022)."""
    stmt = select(StorageFileModuleLink).where(
        StorageFileModuleLink.id == link_id,
        StorageFileModuleLink.workspace_id == workspace_id,
        StorageFileModuleLink.file_id == file_id,
    )
    link = (await session.execute(stmt)).scalar_one_or_none()
    if link is None:
        return False
    await session.delete(link)
    await session.flush()
    return True


async def ensure_additive_person_links(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    person_ids: list[uuid.UUID],
    role_label: str = "Conversa / WhatsApp",
    user_id: uuid.UUID | None = None,
) -> None:
    """Adiciona vínculos em `storage_file_person_links` sem apagar vínculos prévios do mesmo arquivo."""
    if not person_ids:
        return
    unique_pids = list(dict.fromkeys(person_ids))
    existing_res = await session.execute(
        select(StorageFilePersonLink.person_id).where(
            StorageFilePersonLink.workspace_id == workspace_id,
            StorageFilePersonLink.file_id == file_id,
            StorageFilePersonLink.person_id.in_(unique_pids),
        )
    )
    already_linked = set(existing_res.scalars().all())
    for pid in unique_pids:
        if pid in already_linked:
            continue
        session.add(
            StorageFilePersonLink(
                workspace_id=workspace_id,
                file_id=file_id,
                person_id=pid,
                role_label=role_label,
                created_by_user_id=user_id,
            )
        )
    await session.flush()


# Acima deste tamanho a ingestão por caminho (`source_path`) não carrega o binário na memória
INLINE_INGEST_MAX_BYTES = 50 * 1024 * 1024


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _persist_ingest_payload(storage_path: str, data: bytes, source_path: Path | None, save_bytes: Any) -> None:
    """Grava os bytes em memória ou copia em blocos do disco para o caminho canônico do storage."""
    if data or source_path is None:
        save_bytes(storage_path, data)
        return
    from src.slices.storage.core_io import get_local_storage_root

    root = get_local_storage_root()
    target = (root / storage_path).resolve()
    if not target.is_relative_to(root):
        raise AppException(message="Caminho inválido no storage (Path Traversal protection).", status_code=400)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source_path, target)


async def ingest_or_link_module_file(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    filename: str,
    content_type: str,
    data: bytes,
    module_key: str,
    context_group: str = "entity",
    context_id: str = "",
    context_label: str | None = None,
    target_route: str | None = None,
    external_ref: str | None = None,
    sender_name: str | None = None,
    caption: str | None = None,
    occurred_at: datetime | None = None,
    user_id: uuid.UUID | None = None,
    whatsapp_contact_id: uuid.UUID | None = None,
    contact_phone: str | None = None,
    extra_person_ids: list[uuid.UUID] | None = None,
    tags: list[str] | None = None,
    metadata_json: dict[str, Any] | None = None,
    max_size_mb: int | None = None,
    commit: bool = False,
    source_path: Path | None = None,
) -> StoredFile:
    """Ingere ou deduplica por SHA-256 um arquivo de módulo no Hub Único (`stored_files`), vinculando origem e Pessoas.

    Com `source_path`, o arquivo é lido do disco em blocos (hash e cópia), sem carregar o binário inteiro na
    memória; miniatura e metadados só são gerados quando ele cabe em `INLINE_INGEST_MAX_BYTES`.
    """
    from src.slices.storage.core_io import (
        _resolve_workspace_storage_segment,
        build_canonical_storage_path,
        compute_sha256,
        format_file_code,
        generate_unique_file_code,
        get_local_storage_root,
        get_stored_file,
        is_pdf_file,
        process_file_thumbnail_and_metadata,
        sanitize_filename,
        save_bytes,
    )

    if source_path is not None:
        size_bytes = source_path.stat().st_size
        data = await asyncio.to_thread(source_path.read_bytes) if size_bytes <= INLINE_INGEST_MAX_BYTES else b""
    else:
        size_bytes = len(data)
    if size_bytes == 0:
        raise AppException(message="Conteúdo binário vazio na ingestão de mídia.", status_code=400)

    limit_mb = max_size_mb if max_size_mb is not None else max(settings.MAX_UPLOAD_SIZE_MB, 100)
    max_bytes = limit_mb * 1024 * 1024
    if size_bytes > max_bytes:
        raise AppException(
            message=f"Arquivo excede o limite máximo permitido de {limit_mb}MB.",
            status_code=413,
            code="FILE_TOO_LARGE",
        )

    norm_mod = normalize_module_key(module_key) or (module_key or "general").strip().lower()
    checksum = compute_sha256(data) if data else await asyncio.to_thread(_sha256_file, source_path)  # type: ignore[arg-type]
    resolved_uid = await resolve_workspace_uploader_user_id(session, workspace_id, user_id)

    # 1. Busca arquivo não-pessoal existente no mesmo Workspace pelo SHA-256 (deduplicação multi-origem sem violar Meus Arquivos)
    existing_stmt = (
        select(StoredFile)
        .where(
            StoredFile.workspace_id == workspace_id,
            StoredFile.checksum_sha256 == checksum,
            StoredFile.scope != "personal",
        )
        .order_by(StoredFile.is_trashed.asc(), StoredFile.created_at.asc())
        .limit(1)
    )
    stored_file = (await session.execute(existing_stmt)).scalar_one_or_none()

    clean_name = sanitize_filename(filename or "anexo")
    clean_ct = (content_type or "application/octet-stream").split(";")[0].strip() or "application/octet-stream"
    ts = occurred_at or datetime.now(UTC)

    if stored_file is not None:
        # Garante que os bytes físicos existam no disco (auto-reparo se havia sido limpo)
        root = get_local_storage_root()
        phys_target = (root / stored_file.storage_path).resolve()
        needs_repair = phys_target.is_relative_to(root) and not phys_target.exists()
        needs_pdf_thumb = bool(data) and not stored_file.thumbnail_path and is_pdf_file(
            stored_file.filename, stored_file.content_type, data
        )
        if needs_repair:
            await asyncio.to_thread(_persist_ingest_payload, stored_file.storage_path, data, source_path, save_bytes)
            if stored_file.storage_tier == "cloud_only":
                stored_file.storage_tier = "synced" if stored_file.cloud_synced_at else "local"
                stored_file.offloaded_at = None
        stored_file.last_accessed_at = ts
        if data and (needs_repair or needs_pdf_thumb):
            w, h, thumb_p, extra_pdf_meta = await asyncio.to_thread(
                process_file_thumbnail_and_metadata,
                data,
                clean_ct,
                stored_file.storage_path,
                filename=stored_file.filename or clean_name,
                file_code=format_file_code(stored_file),
            )
            if thumb_p and not stored_file.thumbnail_path:
                stored_file.thumbnail_path = thumb_p
            if w and h and not stored_file.width:
                stored_file.width = w
                stored_file.height = h
            if extra_pdf_meta:
                metadata_json = {**(metadata_json or {}), **extra_pdf_meta}

        if stored_file.is_trashed:
            stored_file.is_trashed = False
            stored_file.trashed_at = None
            stored_file.trashed_by_user_id = None

        if caption and not stored_file.description:
            stored_file.description = caption.strip()[:500]

        merged_meta = dict(stored_file.metadata_json or {})
        if metadata_json:
            for k, v in metadata_json.items():
                if k == "album_by_ref" and isinstance(v, dict):
                    existing_map = merged_meta.get("album_by_ref")
                    combined_map = dict(existing_map) if isinstance(existing_map, dict) else {}
                    combined_map.update(v)
                    merged_meta["album_by_ref"] = combined_map
                elif v is not None and k not in merged_meta:
                    merged_meta[k] = v
            gw_fn = str(metadata_json.get("gateway_filename") or "").strip()
            if gw_fn:
                gw_list = list(merged_meta.get("gateway_filenames") or [])
                first_gw = str(merged_meta.get("gateway_filename") or "").strip()
                if first_gw and first_gw not in gw_list:
                    gw_list.append(first_gw)
                if gw_fn not in gw_list:
                    gw_list.append(gw_fn)
                merged_meta["gateway_filenames"] = gw_list
        stored_file.metadata_json = merged_meta
        if not stored_file.entity_type:
            stored_file.entity_type = norm_mod
        if not stored_file.entity_id and context_id:
            stored_file.entity_id = context_id[:100]
        stored_file.updated_at = ts
        session.add(stored_file)
        await session.flush()
    else:
        file_id = uuid.uuid4()
        file_code = await generate_unique_file_code(session, workspace_id=workspace_id, file_id=file_id)
        ws_segment = await _resolve_workspace_storage_segment(session, workspace_id)
        storage_path = build_canonical_storage_path(ws_segment, file_code, clean_name, ref_dt=ts)

        await asyncio.to_thread(_persist_ingest_payload, storage_path, data, source_path, save_bytes)
        width: int | None = None
        height: int | None = None
        thumb_path: str | None = None
        extra_meta: dict[str, Any] = {}
        if data:
            width, height, thumb_path, extra_meta = await asyncio.to_thread(
                process_file_thumbnail_and_metadata,
                data=data,
                content_type=clean_ct,
                storage_path=storage_path,
                filename=clean_name,
                file_code=file_code,
            )
        initial_meta = dict(metadata_json or {})
        initial_meta.update(extra_meta)

        stored_file = StoredFile(
            id=file_id,
            code=file_code,
            workspace_id=workspace_id,
            uploaded_by_user_id=resolved_uid,
            folder_id=None,
            scope="module",
            filename=clean_name,
            content_type=clean_ct,
            file_size_bytes=size_bytes,
            storage_backend=settings.STORAGE_BACKEND,
            storage_path=storage_path,
            is_public=False,
            entity_type=norm_mod,
            entity_id=(context_id or "").strip()[:100] or None,
            category=(context_group or "entity").strip()[:100],
            description=caption.strip()[:500] if caption and caption.strip() else None,
            tags=list(tags or []),
            metadata_json=initial_meta,
            checksum_sha256=checksum,
            thumbnail_path=thumb_path,
            width=width,
            height=height,
            storage_tier="local",
            last_accessed_at=ts,
            pin_local=False,
            is_trashed=False,
            created_at=ts,
            updated_at=ts,
        )
        session.add(stored_file)
        await session.flush()

    # 2. Registra ocorrência na árvore de Anexos de Módulos
    await ensure_file_module_link(
        session=session,
        workspace_id=workspace_id,
        file_id=stored_file.id,
        module_key=norm_mod,
        context_group=context_group,
        context_id=context_id,
        context_label=context_label,
        target_route=target_route,
        external_ref=external_ref,
        sender_name=sender_name,
        caption=caption,
        occurred_at=ts,
    )

    # 3. Vincula automaticamente às Pessoas correspondentes (/pes)
    matched_pids = await resolve_matching_person_ids(
        session=session,
        workspace_id=workspace_id,
        whatsapp_contact_id=whatsapp_contact_id,
        phone=contact_phone,
    )
    all_pids = list(extra_person_ids or []) + matched_pids
    if all_pids:
        role_lbl = "Conversa / WhatsApp" if norm_mod == "conversa" else resolve_module_meta(norm_mod)[0]
        await ensure_additive_person_links(
            session=session,
            workspace_id=workspace_id,
            file_id=stored_file.id,
            person_ids=all_pids,
            role_label=role_lbl,
            user_id=resolved_uid,
        )

    session.expire(stored_file, ["module_links", "person_links"])
    if commit:
        await session.commit()
    return await get_stored_file(session, stored_file.id)


def collect_file_module_occurrences(
    fi: StoredFile,
) -> list[tuple[str, str, str, str, str | None, datetime | None]]:
    """Extrai `(module_key, context_group, context_id, context_label, target_route, occurred_at)` de um arquivo."""
    occurrences: list[tuple[str, str, str, str, str | None, datetime | None]] = []
    seen: set[tuple[str, str, str]] = set()

    raw_links = list(getattr(fi, "module_links", None) or [])
    for lk in raw_links:
        mk = normalize_module_key(lk.module_key) or (lk.module_key or "").strip().lower()
        if not mk:
            continue
        cg = normalize_module_context_group(lk.module_key, mk, lk.context_group)
        norm_route = normalize_module_target_route(mk, cg, lk.target_route)
        cid = (lk.context_id or "geral").strip() or "geral"
        key = (mk, cg, cid)
        if key in seen:
            continue
        seen.add(key)
        lbl = (lk.context_label or "").strip() or (cid[:12] if cid != "geral" else "Geral")
        occurrences.append((mk, cg, cid, lbl, norm_route, lk.occurred_at or lk.created_at))

    # Fallback para arquivos legados com entity_type ou scope='module' sem linha em storage_file_module_links
    if not occurrences:
        raw_et = (fi.entity_type or ("general" if fi.scope == "module" else "")).strip()
        if raw_et and raw_et != "user_avatar":
            mk, cg, lbl, route = infer_default_context_group_and_route(
                raw_et,
                fi.entity_id,
                fi.category,
                fi.metadata_json if isinstance(fi.metadata_json, dict) else None,
            )
            if mk:
                cid = (fi.entity_id or "geral").strip() or "geral"
                occurrences.append(
                    (
                        mk,
                        cg,
                        cid,
                        lbl or ("Geral" if cid == "geral" else cid[:12]),
                        route,
                        fi.updated_at or fi.created_at,
                    )
                )

    return occurrences


def build_module_buckets_and_select_files(
    all_files: list[StoredFile],
    current_user_id: uuid.UUID,
    matches_filter_fn: Any,
    module_key: str | None = None,
    context_group: str | None = None,
    context_id: str | None = None,
) -> tuple[list[StorageModuleBucketSummary], list[StoredFile]]:
    """Monta a árvore completa de `module_buckets` (todos os módulos instalados + origens) e filtra os arquivos."""
    installed_specs = discover_installed_module_specs()

    # Inicializa todos os módulos instalados mesmo com 0 arquivos
    bucket_files: dict[str, dict[uuid.UUID, int]] = {s.key: {} for s in installed_specs}
    # module_key -> context_group -> context_id -> {label, route, files: {file_id: bytes}, last_at}
    group_tree: dict[str, dict[str, dict[str, dict[str, Any]]]] = {
        s.key: ({"direct": {}, "groups": {}} if s.key == "conversa" else {})
        for s in installed_specs
    }

    target_mod = normalize_module_key(module_key) if module_key else None
    if module_key and not target_mod:
        target_mod = module_key.strip().lower()
    target_group = context_group.strip().lower() if context_group and context_group.strip() else None
    target_cid = context_id.strip() if context_id and context_id.strip() else None

    matched_files: list[StoredFile] = []

    for fi in all_files:
        if fi.is_trashed:
            continue
        fi_scope = fi.scope or ("module" if fi.entity_type else "shared")
        if fi_scope == "personal" and fi.uploaded_by_user_id != current_user_id:
            continue

        occs = collect_file_module_occurrences(fi)
        if not occs:
            continue

        file_matched_selection = False
        for mk, cg, cid, lbl, route, occ_at in occs:
            bucket_files.setdefault(mk, {})[fi.id] = fi.file_size_bytes
            mod_groups = group_tree.setdefault(mk, {})
            ctx_map = mod_groups.setdefault(cg, {})
            node = ctx_map.get(cid)
            if node is None:
                node = {
                    "label": lbl,
                    "route": route,
                    "files": {},
                    "last_at": occ_at,
                }
                ctx_map[cid] = node
            else:
                if lbl and (not node["label"] or len(lbl) > len(node["label"])):
                    node["label"] = lbl
                if route and not node["route"]:
                    node["route"] = route
                if occ_at and (node["last_at"] is None or occ_at > node["last_at"]):
                    node["last_at"] = occ_at
            node["files"][fi.id] = fi.file_size_bytes

            if target_mod is None:
                file_matched_selection = True
            elif mk == target_mod or (module_key and (fi.entity_type or "").strip().lower() == module_key.strip().lower()):
                if target_group and cg != target_group:
                    continue
                if target_cid and cid != target_cid:
                    continue
                file_matched_selection = True

        if file_matched_selection and matches_filter_fn(fi):
            matched_files.append(fi)

    # Ordena os buckets respeitando a ordem dos módulos instalados + extras ao final
    installed_order = {s.key: s.order for s in installed_specs}
    sorted_mod_keys = sorted(
        bucket_files.keys(),
        key=lambda k: (installed_order.get(k, 999), k),
    )

    summaries: list[StorageModuleBucketSummary] = []
    for mk in sorted_mod_keys:
        mod_label, mod_slug = resolve_module_meta(mk)
        f_map = bucket_files.get(mk, {})
        mod_groups = group_tree.get(mk, {})

        group_summaries: list[StorageModuleGroupSummary] = []
        # Para Conversa, mantém "direct" antes de "groups"
        group_order_keys = sorted(
            mod_groups.keys(),
            key=lambda gk: (0 if gk == "direct" else 1 if gk == "groups" else 2, gk),
        )
        for gk in group_order_keys:
            ctx_map = mod_groups[gk]
            # Oculta grupos vazios de outros módulos, mas no Conversa mantém direct/groups visíveis se o módulo estiver aberto ou tiver itens
            if not ctx_map and mk != "conversa":
                continue
            grp_files_union: dict[uuid.UUID, int] = {}
            ctx_items: list[StorageModuleContextItem] = []
            for cid, cdata in ctx_map.items():
                c_files: dict[uuid.UUID, int] = cdata["files"]
                grp_files_union.update(c_files)
                ctx_items.append(
                    StorageModuleContextItem(
                        context_group=gk,
                        context_group_label=resolve_context_group_label(gk),
                        context_id=cid,
                        context_label=cdata["label"] or cid,
                        target_route=cdata["route"],
                        files_count=len(c_files),
                        total_bytes=sum(c_files.values()),
                        last_activity_at=cdata["last_at"],
                    )
                )

            ctx_items.sort(
                key=lambda item: (
                    item.last_activity_at or datetime.min.replace(tzinfo=UTC),
                    item.context_label.lower(),
                ),
                reverse=True,
            )
            group_summaries.append(
                StorageModuleGroupSummary(
                    context_group=gk,
                    context_group_label=resolve_context_group_label(gk),
                    files_count=len(grp_files_union),
                    total_bytes=sum(grp_files_union.values()),
                    items=ctx_items,
                )
            )

        summaries.append(
            StorageModuleBucketSummary(
                module_key=mk,
                module_slug=mod_slug,
                module_label=mod_label,
                files_count=len(f_map),
                total_bytes=sum(f_map.values()),
                groups=group_summaries,
            )
        )

    return summaries, matched_files
