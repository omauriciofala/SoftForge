import os
import re
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, cast

from sqlalchemy import delete, func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, NotFoundException
from src.core.queue import get_queue
from src.core.security import get_password_hash
from src.core.slugs import generate_unique_slug, make_unique_slug
from src.slices.auth.models import RefreshToken, User
from src.slices.auth.service import get_user_by_email
from src.slices.workspaces.dependencies import normalize_allowed_modules
from src.slices.workspaces.models import (
    Workspace,
    WorkspaceInvite,
    WorkspaceMember,
    WorkspaceRole,
    WorkspaceRoleDefinition,
    WorkspaceSliceConfig,
)
from src.slices.workspaces.schemas import (
    AddMemberRequest,
    SlicePermissionFlags,
    SliceRolePermissionEntry,
    UpdateMemberRoleRequest,
    WorkspaceCreate,
    WorkspaceInviteCreate,
    WorkspaceInviteResponse,
    WorkspaceMemberResponse,
    WorkspaceResponse,
    WorkspaceRoleDefinitionCreate,
    WorkspaceRoleDefinitionResponse,
    WorkspaceRoleDefinitionUpdate,
    WorkspaceSliceConfigResponse,
    WorkspaceSliceSettingsResponse,
    WorkspaceSliceSettingsUpdate,
    WorkspaceUpdate,
)

KNOWN_SLICES: list[str] = [
    "ai_chat",
    "ai_providers",
    "ai_assistants",
    "ai_prompts",
    "projects",
    "dev_tasks",
    "skills",
    "mcp",
    "knowledge",
    "whatsapp",
    "conversa_inbox",
    "conversa_groups",
    "conversa_social",
    "conversa_contacts",
    "conversa_pipeline",
    "conversa_bookings",
    "conversa_agent",
    "conversa_results",
    "billing",
    "notifications",
    "audit",
    "webhooks",
    "apikeys",
    "members",
    "storage",
    "themes",
    "design_system",
    "profile",
    "carroz",
    "legendarios",
]

OPT_IN_SLICES: set[str] = {"legendarios"}

APP_LABELS: dict[str, str] = {
    "home": "Home",
    "core": "SoftForge",
    "conversa": "Conversa",
    "financas": "Finanças",
    "pessoas": "Pessoas",
    "suprimentos": "Suprimentos",
    "tickets": "Tickets",
    "arquivos": "Arquivos",
    "toolbox": "ToolBox",
    "design": "Design",
    "agentico": "Agêntico",
    "carroz": "Carroz",
    "legendarios": "Legendários",
}

SLICE_APP_MAP: dict[str, str] = {
    "startpage": "home",
    "ai_chat": "home",
    "whatsapp": "conversa",
    "members": "pessoas",
    "storage": "arquivos",
    "toolbox": "toolbox",
    "design_system": "design",
    "projects": "agentico",
    "dev_tasks": "agentico",
    "ai_providers": "agentico",
    "ai_assistants": "agentico",
    "ai_prompts": "agentico",
    "skills": "agentico",
    "knowledge": "agentico",
    "mcp": "agentico",
    "terminal": "agentico",
    "carroz": "carroz",
    "legendarios": "legendarios",
}


def resolve_slice_app_info(slice_id: str) -> tuple[str, str]:
    clean = slice_id.strip().lower()
    if clean in SLICE_APP_MAP:
        app_id = SLICE_APP_MAP[clean]
    elif clean.startswith("conversa_"):
        app_id = "conversa"
    elif clean.startswith("financas_"):
        app_id = "financas"
    elif clean.startswith("pessoas_"):
        app_id = "pessoas"
    elif clean.startswith("suprimentos_"):
        app_id = "suprimentos"
    elif clean.startswith("tickets_"):
        app_id = "tickets"
    elif clean.startswith("arquivos_"):
        app_id = "arquivos"
    elif clean.startswith("toolbox_"):
        app_id = "toolbox"
    elif clean.startswith("terminal_"):
        app_id = "agentico"
    else:
        app_id = "core"
    return app_id, APP_LABELS.get(app_id, app_id.capitalize())

SYSTEM_ROLE_SPECS: list[dict[str, Any]] = [
    {
        "role_key": "owner",
        "name": "Owner (Proprietário)",
        "description": "Acesso irrestrito a todos os módulos, configurações de slices, faturamento e transferência de posse do Workspace.",
        "base_role": WorkspaceRole.OWNER,
    },
    {
        "role_key": "admin",
        "name": "Admin (Administrador)",
        "description": "Gestão operacional completa de equipe, papéis, chaves de API, webhooks, temas e módulos de negócio.",
        "base_role": WorkspaceRole.ADMIN,
    },
    {
        "role_key": "member",
        "name": "Member (Colaborador)",
        "description": "Operação diária nos módulos de produtividade (Chat IA, Projetos, Tarefas, Conhecimento, WhatsApp e Storage).",
        "base_role": WorkspaceRole.MEMBER,
    },
    {
        "role_key": "viewer",
        "name": "Viewer (Leitura)",
        "description": "Acesso somente leitura aos módulos autorizados sem permissão de criação, edição ou exclusão.",
        "base_role": WorkspaceRole.VIEWER,
    },
]


def default_slice_permissions_for_base_role(
    base_role: WorkspaceRole,
    slice_id: str,
) -> dict[str, bool]:
    if base_role == WorkspaceRole.OWNER:
        return {
            "view": True,
            "create": True,
            "edit": True,
            "delete": True,
            "manage": True,
        }
    if base_role == WorkspaceRole.ADMIN:
        return {
            "view": True,
            "create": True,
            "edit": True,
            "delete": slice_id not in ("audit",),
            "manage": slice_id != "billing",
        }
    if base_role == WorkspaceRole.MEMBER:
        admin_only = {"apikeys", "webhooks", "themes", "billing", "ai_providers"}
        if slice_id in admin_only:
            return {
                "view": True,
                "create": False,
                "edit": False,
                "delete": False,
                "manage": False,
            }
        if slice_id in ("audit", "members", "design_system"):
            return {
                "view": True,
                "create": False,
                "edit": False,
                "delete": False,
                "manage": False,
            }
        return {
            "view": True,
            "create": True,
            "edit": True,
            "delete": False,
            "manage": False,
        }
    # VIEWER
    return {
        "view": True,
        "create": False,
        "edit": False,
        "delete": False,
        "manage": False,
    }


def build_default_permissions_map(base_role: WorkspaceRole) -> dict[str, dict[str, bool]]:
    return {
        slice_id: default_slice_permissions_for_base_role(base_role, slice_id)
        for slice_id in KNOWN_SLICES
    }


def normalize_permissions_map(
    raw_permissions: dict[str, Any] | None,
    base_role: WorkspaceRole,
    extra_slices: list[str] | None = None,
) -> dict[str, SlicePermissionFlags]:
    raw = raw_permissions or {}
    all_slices = list(dict.fromkeys([*KNOWN_SLICES, *(extra_slices or []), *list(raw.keys())]))
    out: dict[str, SlicePermissionFlags] = {}
    for s_id in all_slices:
        if base_role == WorkspaceRole.OWNER:
            out[s_id] = SlicePermissionFlags(
                view=True,
                create=True,
                edit=True,
                delete=True,
                manage=True,
            )
            continue
        fallback = default_slice_permissions_for_base_role(base_role, s_id)
        entry = raw.get(s_id)
        if isinstance(entry, SlicePermissionFlags):
            out[s_id] = entry
        elif isinstance(entry, dict):
            out[s_id] = SlicePermissionFlags(
                view=bool(entry.get("view", fallback["view"])),
                create=bool(entry.get("create", fallback["create"])),
                edit=bool(entry.get("edit", fallback["edit"])),
                delete=bool(entry.get("delete", fallback["delete"])),
                manage=bool(entry.get("manage", fallback["manage"])),
            )
        else:
            out[s_id] = SlicePermissionFlags(**fallback)
    return out


def slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_-]+", "-", text)
    return text.strip("-")


async def ensure_workspace_system_roles(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[WorkspaceRoleDefinition]:
    """Garante que os 4 papéis nativos existam no workspace com matriz padrão de permissões."""
    stmt = (
        select(WorkspaceRoleDefinition)
        .where(WorkspaceRoleDefinition.workspace_id == workspace_id)
        .order_by(WorkspaceRoleDefinition.created_at.asc())
    )
    res = await session.execute(stmt)
    existing = list(res.scalars().all())
    existing_keys = {r.role_key for r in existing}
    missing_specs = [s for s in SYSTEM_ROLE_SPECS if s["role_key"] not in existing_keys]

    if missing_specs:
        try:
            # Savepoint: a tela abre membros e papéis ao mesmo tempo, e as duas requisições
            # tentam criar os papéis. Quem perde a corrida desfaz só este trecho e relê.
            async with session.begin_nested():
                for spec in missing_specs:
                    base_role: WorkspaceRole = spec["base_role"]
                    session.add(
                        WorkspaceRoleDefinition(
                            workspace_id=workspace_id,
                            role_key=spec["role_key"],
                            name=spec["name"],
                            description=spec["description"],
                            base_role=base_role,
                            is_system=True,
                            permissions=build_default_permissions_map(base_role),
                        )
                    )
        except IntegrityError:
            res = await session.execute(stmt)
            existing = list(res.scalars().all())
            found = {r.role_key for r in existing}
            if any(s["role_key"] not in found for s in SYSTEM_ROLE_SPECS):
                raise
            return existing
        await session.commit()
        res = await session.execute(stmt)
        existing = list(res.scalars().all())

    return existing


async def create_workspace(
    session: AsyncSession,
    owner_id: uuid.UUID,
    req: WorkspaceCreate,
) -> WorkspaceResponse:
    base_slug = req.slug if req.slug else slugify(req.name)
    slug = base_slug

    # Verifica duplicidade de slug e incrementa se necessário
    counter = 1
    while True:
        existing = await session.execute(select(Workspace).where(Workspace.slug == slug))
        if not existing.scalar_one_or_none():
            break
        slug = f"{base_slug}-{counter}"
        counter += 1

    workspace = Workspace(
        name=req.name,
        slug=slug,
        owner_id=owner_id,
    )
    session.add(workspace)
    await session.flush()

    # Adiciona o criador como OWNER
    membership = WorkspaceMember(
        workspace_id=workspace.id,
        user_id=owner_id,
        role=WorkspaceRole.OWNER,
        custom_role_key="owner",
    )
    session.add(membership)
    await session.flush()

    return WorkspaceResponse(
        id=workspace.id,
        name=workspace.name,
        slug=workspace.slug,
        owner_id=workspace.owner_id,
        role=WorkspaceRole.OWNER,
        custom_role_key="owner",
        allowed_modules=None,
        created_at=workspace.created_at,
    )


async def ensure_user_can_create_workspace(session: AsyncSession, user: User) -> None:
    """Impede usuários com acesso restrito por módulo (sem vínculo completo) de criar novos workspaces."""
    if getattr(user, "is_superuser", False):
        return
    rows = (
        await session.execute(
            select(WorkspaceMember.role, WorkspaceMember.allowed_modules).where(
                WorkspaceMember.user_id == user.id
            )
        )
    ).all()
    if not rows:
        return
    has_unrestricted = any(
        role == WorkspaceRole.OWNER or normalize_allowed_modules(allowed) is None
        for role, allowed in rows
    )
    if not has_unrestricted:
        raise AppException(
            message="Usuários com acesso restrito por módulo não podem criar novos workspaces.",
            status_code=403,
            code="MODULE_ACCESS_RESTRICTED",
        )


async def list_user_workspaces(
    session: AsyncSession,
    user_id: uuid.UUID,
) -> list[WorkspaceResponse]:
    stmt = (
        select(
            Workspace,
            WorkspaceMember.role,
            WorkspaceMember.custom_role_key,
            WorkspaceMember.allowed_modules,
        )
        .join(WorkspaceMember, Workspace.id == WorkspaceMember.workspace_id)
        .where(WorkspaceMember.user_id == user_id)
        .order_by(Workspace.created_at.desc())
    )
    results = await session.execute(stmt)

    workspaces = []
    for ws, role, custom_role_key, allowed_modules in results.all():
        workspaces.append(
            WorkspaceResponse(
                id=ws.id,
                name=ws.name,
                slug=ws.slug,
                owner_id=ws.owner_id,
                role=role,
                custom_role_key=custom_role_key or role.value,
                allowed_modules=None
                if role == WorkspaceRole.OWNER
                else normalize_allowed_modules(allowed_modules),
                created_at=ws.created_at,
            )
        )
    return workspaces


async def get_workspace(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> Workspace:
    result = await session.execute(select(Workspace).where(Workspace.id == workspace_id))
    ws = result.scalar_one_or_none()
    if not ws:
        raise NotFoundException(message="Workspace não encontrado")
    return ws


async def update_workspace(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: WorkspaceUpdate,
) -> Workspace:
    ws = await get_workspace(session, workspace_id)

    if req.name is not None and req.name.strip():
        ws.name = req.name.strip()

    if req.slug is not None and req.slug.strip():
        new_slug = slugify(req.slug.strip())
        if len(new_slug) < 2:
            raise AppException(
                message="Slug do workspace deve ter ao menos 2 caracteres.",
                status_code=400,
                code="INVALID_WORKSPACE_SLUG",
            )
        if new_slug != ws.slug:
            existing = await session.execute(
                select(Workspace).where(
                    Workspace.slug == new_slug,
                    Workspace.id != workspace_id,
                )
            )
            if existing.scalar_one_or_none():
                raise AppException(
                    message=f"Já existe outro workspace utilizando o slug '{new_slug}'.",
                    status_code=409,
                    code="WORKSPACE_SLUG_ALREADY_EXISTS",
                )
            old_slug = ws.slug
            ws.slug = new_slug
            await _relocate_workspace_storage_on_slug_change(
                session=session,
                workspace_id=workspace_id,
                old_slug=old_slug,
                new_slug=new_slug,
            )

    session.add(ws)
    await session.commit()
    await session.refresh(ws)
    return ws


async def _relocate_workspace_storage_on_slug_change(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    old_slug: str,
    new_slug: str,
) -> None:
    """Move arquivos físicos e caminhos em `stored_files` de `ws/<old_slug>/` para `ws/<new_slug>/`."""
    import shutil

    from src.slices.storage.models import StoredFile
    from src.slices.storage.service import get_local_storage_root

    old_prefix = f"ws/{old_slug}/"
    new_prefix = f"ws/{new_slug}/"
    root = get_local_storage_root()
    root_str = os.path.normpath(str(root))
    root_prefix = root_str if root_str.endswith(os.sep) else root_str + os.sep
    real_root = os.path.realpath(root_str)
    real_prefix = real_root if real_root.endswith(os.sep) else real_root + os.sep

    def _safe_storage_subpath(rel_path: str) -> Path | None:
        if not rel_path or "\x00" in rel_path:
            return None
        norm_p = os.path.normpath(os.path.join(root_str, rel_path))
        if not norm_p.startswith(root_prefix):
            return None
        real_parent = os.path.realpath(os.path.dirname(norm_p))
        if real_parent != real_root and not real_parent.startswith(real_prefix):
            return None
        if os.path.exists(norm_p):
            real_p = os.path.realpath(norm_p)
            if not real_p.startswith(real_prefix):
                return None
        return Path(norm_p)

    res = await session.execute(
        select(StoredFile).where(StoredFile.workspace_id == workspace_id)
    )
    for sf in res.scalars().all():
        if sf.storage_path and sf.storage_path.startswith(old_prefix):
            old_rel = sf.storage_path
            new_rel = new_prefix + old_rel[len(old_prefix) :]
            try:
                src = _safe_storage_subpath(old_rel)
                dst = _safe_storage_subpath(new_rel)
                if src is not None and dst is not None and src.is_file():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    if not dst.exists():
                        shutil.move(str(src), str(dst))
                    else:
                        src.unlink()
            except Exception:
                pass
            sf.storage_path = new_rel
            old_thumb_prefix = f"thumbs/{old_prefix}"
            new_thumb_prefix = f"thumbs/{new_prefix}"
            if sf.thumbnail_path and (
                sf.thumbnail_path.startswith(old_prefix)
                or sf.thumbnail_path.startswith(old_thumb_prefix)
            ):
                old_th = sf.thumbnail_path
                if old_th.startswith(old_thumb_prefix):
                    new_th = new_thumb_prefix + old_th[len(old_thumb_prefix) :]
                else:
                    new_th = new_prefix + old_th[len(old_prefix) :]
                try:
                    src_t = _safe_storage_subpath(old_th)
                    dst_t = _safe_storage_subpath(new_th)
                    if src_t is not None and dst_t is not None and src_t.is_file():
                        dst_t.parent.mkdir(parents=True, exist_ok=True)
                        if not dst_t.exists():
                            shutil.move(str(src_t), str(dst_t))
                        else:
                            src_t.unlink()
                except Exception:
                    pass
                sf.thumbnail_path = new_th
            session.add(sf)


def _get_pessoas_person_model() -> Any:
    try:
        from src.slices.pessoas.models import PessoasPerson

        return PessoasPerson
    except ImportError:
        return None


def _normalize_doc_digits(raw: str | None) -> str:
    if not raw:
        return ""
    return re.sub(r"\D+", "", raw)


def _infer_person_type(doc_digits: str) -> str:
    if len(doc_digits) == 11:
        return "PF"
    if len(doc_digits) == 14:
        return "PJ"
    return "PF"


def _is_person_access_suspended(person: Any, is_owner: bool) -> bool:
    if is_owner or person is None:
        return False
    return bool(person.is_trashed or person.status in ("blocked", "inactive"))


async def sync_workspace_members_with_persons(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> dict[uuid.UUID, Any]:
    """Garante vínculo 1:1 entre membros do workspace e o Cadastro Mestre de Pessoas."""
    PessoasPerson = _get_pessoas_person_model()
    if PessoasPerson is None:
        return {}

    member_rows = (
        await session.execute(
            select(WorkspaceMember, User)
            .join(User, WorkspaceMember.user_id == User.id)
            .where(WorkspaceMember.workspace_id == workspace_id)
            .order_by(WorkspaceMember.created_at.asc())
        )
    ).all()
    if not member_rows:
        return {}

    persons = list(
        (
            await session.scalars(
                select(PessoasPerson).where(PessoasPerson.workspace_id == workspace_id)
            )
        ).all()
    )

    by_user_id: dict[uuid.UUID, Any] = {
        p.user_id: p for p in persons if p.user_id is not None
    }
    existing_person_slugs = {
        p.slug.strip().lower()
        for p in persons
        if getattr(p, "slug", None) and p.slug.strip()
    }
    max_code = max((p.code for p in persons), default=100)
    changed = False

    for _member, user in member_rows:
        email_clean = (user.email or "").strip().lower()
        full_name_clean = (user.full_name or user.email.split("@")[0]).strip()

        matched = by_user_id.get(user.id)
        if matched is not None:
            if not matched.is_user:
                matched.is_user = True
                changed = True
            if email_clean and not (matched.ct_main_email or "").strip():
                matched.ct_main_email = email_clean
                changed = True
            continue

        # 1. Tenta parear por e-mail exato em pessoa ativa não vinculada
        for p in persons:
            if p.user_id is None and not p.is_trashed:
                p_email = (p.ct_main_email or "").strip().lower()
                if email_clean and p_email == email_clean:
                    matched = p
                    break

        # 2. Se não encontrou por e-mail, tenta PF única sem e-mail com nome exato ou primeiro nome único
        if matched is None and full_name_clean:
            lower_full = full_name_clean.lower()
            first_token = lower_full.split()[0] if lower_full.split() else ""
            exact_candidates = [
                p
                for p in persons
                if p.user_id is None
                and not p.is_trashed
                and p.person_type in ("PF", "ND")
                and not (p.ct_main_email or "").strip()
                and (p.name or "").strip().lower() == lower_full
            ]
            if len(exact_candidates) == 1:
                matched = exact_candidates[0]
            elif len(first_token) >= 3:
                first_candidates = [
                    p
                    for p in persons
                    if p.user_id is None
                    and not p.is_trashed
                    and p.person_type in ("PF", "ND")
                    and not (p.ct_main_email or "").strip()
                    and (p.name or "").strip().lower() == first_token
                ]
                if len(first_candidates) == 1:
                    matched = first_candidates[0]

        if matched is not None:
            matched.user_id = user.id
            matched.is_user = True
            if email_clean and not (matched.ct_main_email or "").strip():
                matched.ct_main_email = email_clean
            by_user_id[user.id] = matched
            changed = True
        else:
            max_code += 1
            member_slug = make_unique_slug(
                full_name_clean,
                existing_person_slugs,
                max_length=180,
                fallback=f"pessoa-{max_code}",
            )
            existing_person_slugs.add(member_slug.lower())
            new_person = PessoasPerson(
                workspace_id=workspace_id,
                user_id=user.id,
                code=max_code,
                name=full_name_clean,
                slug=member_slug,
                profile_name=full_name_clean,
                person_type="PF",
                status="active",
                register_date=date.today(),
                ct_main_email=email_clean or None,
                is_employee=True,
                is_user=True,
            )
            session.add(new_person)
            persons.append(new_person)
            by_user_id[user.id] = new_person
            changed = True

    if changed:
        await session.flush()

    return by_user_id


async def _resolve_or_create_person_for_access(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    email: str,
    target_user_id: uuid.UUID | None,
    person_id: uuid.UUID | None,
    person_name: str | None,
    person_doc_num: str | None,
    person_whatsapp_phone: str | None,
    person_is_employee: bool,
    fallback_name: str | None = None,
) -> Any:
    """Vincula ou cria uma Pessoa em Pessoas para provisionamento direto ou convite."""
    PessoasPerson = _get_pessoas_person_model()
    if PessoasPerson is None:
        return None

    email_clean = email.strip().lower()
    active_member_user_ids = set(
        (
            await session.scalars(
                select(WorkspaceMember.user_id).where(WorkspaceMember.workspace_id == workspace_id)
            )
        ).all()
    )

    person = None
    if person_id is not None:
        person = await session.scalar(
            select(PessoasPerson).where(
                PessoasPerson.id == person_id,
                PessoasPerson.workspace_id == workspace_id,
            )
        )
        if person is None:
            raise NotFoundException(message="Pessoa selecionada não foi encontrada neste workspace.")

        if (
            person.user_id is not None
            and person.user_id != target_user_id
            and person.user_id in active_member_user_ids
        ):
            raise AppException(
                message="Esta pessoa já possui um usuário ativo vinculado neste workspace.",
                status_code=409,
                code="PERSON_ALREADY_LINKED",
            )
    else:
        if target_user_id is not None:
            person = await session.scalar(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.user_id == target_user_id,
                )
            )

        doc_digits = _normalize_doc_digits(person_doc_num)
        if person is None and doc_digits:
            by_doc = await session.scalar(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.doc_num == doc_digits,
                    PessoasPerson.is_trashed.is_(False),
                )
            )
            if by_doc is not None:
                if (
                    by_doc.user_id is not None
                    and by_doc.user_id != target_user_id
                    and by_doc.user_id in active_member_user_ids
                ):
                    raise AppException(
                        message=f"Já existe pessoa com este CPF/CNPJ ({by_doc.name}) vinculada a outro usuário.",
                        status_code=409,
                        code="PERSON_DOC_ALREADY_LINKED",
                    )
                person = by_doc

        if person is None and email_clean:
            by_email = await session.scalar(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == workspace_id,
                    func.lower(PessoasPerson.ct_main_email) == email_clean,
                    PessoasPerson.is_trashed.is_(False),
                )
            )
            if by_email is not None and (
                by_email.user_id is None
                or by_email.user_id == target_user_id
                or by_email.user_id not in active_member_user_ids
            ):
                person = by_email

        if person is None and (target_user_id is not None or (person_name or "").strip()):
            max_code = (
                await session.scalar(
                    select(func.max(PessoasPerson.code)).where(
                        PessoasPerson.workspace_id == workspace_id
                    )
                )
                or 100
            )
            display_name = (
                (person_name or "").strip()
                or (fallback_name or "").strip()
                or email_clean.split("@")[0]
            )
            access_slug = await generate_unique_slug(
                session,
                PessoasPerson,
                raw_value=display_name,
                scope_filters=[PessoasPerson.workspace_id == workspace_id],
                fallback=f"pessoa-{max_code + 1}",
                max_length=180,
            )
            person = PessoasPerson(
                workspace_id=workspace_id,
                user_id=None,
                code=max_code + 1,
                name=display_name,
                slug=access_slug,
                profile_name=display_name,
                doc_num=doc_digits or None,
                person_type=_infer_person_type(doc_digits),
                status="active",
                register_date=date.today(),
                ct_main_email=email_clean,
                ct_mobile_phone=(person_whatsapp_phone or "").strip() or None,
                ct_whatsapp_phone=(person_whatsapp_phone or "").strip() or None,
                is_employee=person_is_employee,
                is_user=bool(target_user_id),
            )
            session.add(person)
            await session.flush()

    if person is not None:
        if email_clean and not (person.ct_main_email or "").strip():
            person.ct_main_email = email_clean
        if target_user_id is not None:
            # Limpa vínculo anterior caso este user_id estivesse em outra Pessoa
            prev_linked = (
                await session.scalars(
                    select(PessoasPerson).where(
                        PessoasPerson.workspace_id == workspace_id,
                        PessoasPerson.user_id == target_user_id,
                        PessoasPerson.id != person.id,
                    )
                )
            ).all()
            for prev in prev_linked:
                prev.user_id = None
                prev.is_user = False
            if prev_linked:
                await session.flush()

            person.user_id = target_user_id
            person.is_user = True
            person.is_trashed = False
            person.deleted_at = None
            person.deleted_by_name = None
            if person.status in ("blocked", "inactive"):
                person.status = "active"
            await session.flush()

    return person


def _build_member_response(
    member: WorkspaceMember,
    *,
    email: str,
    full_name: str,
    avatar_url: str | None,
    role_name_by_key: dict[str, str],
    person: Any = None,
    is_owner: bool = False,
    user_created: bool = False,
) -> WorkspaceMemberResponse:
    effective_key = member.custom_role_key or member.role.value
    effective_allowed = (
        None
        if (is_owner or member.role == WorkspaceRole.OWNER)
        else normalize_allowed_modules(member.allowed_modules)
    )
    return WorkspaceMemberResponse(
        id=member.id,
        user_id=member.user_id,
        email=email,
        full_name=full_name,
        avatar_url=avatar_url,
        role=member.role,
        custom_role_key=effective_key,
        role_label=role_name_by_key.get(effective_key, member.role.value.upper()),
        allowed_modules=effective_allowed,
        person_id=person.id if person is not None else None,
        person_code=person.code if person is not None else None,
        person_name=person.name if person is not None else None,
        person_status=person.status if person is not None else None,
        person_is_trashed=bool(person.is_trashed) if person is not None else False,
        access_suspended=_is_person_access_suspended(person, is_owner),
        user_created=user_created,
        created_at=member.created_at,
    )


async def list_workspace_members(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[WorkspaceMemberResponse]:
    ws = await get_workspace(session, workspace_id)
    roles = await ensure_workspace_system_roles(session, workspace_id)
    role_name_by_key = {r.role_key: r.name for r in roles}
    persons_by_user = await sync_workspace_members_with_persons(session, workspace_id)

    stmt = (
        select(WorkspaceMember, User.email, User.full_name, User.avatar_url)
        .join(User, WorkspaceMember.user_id == User.id)
        .where(WorkspaceMember.workspace_id == workspace_id)
        .order_by(WorkspaceMember.created_at.asc())
    )
    results = await session.execute(stmt)

    members = []
    for member, email, full_name, avatar_url in results.all():
        person = persons_by_user.get(member.user_id)
        members.append(
            _build_member_response(
                member,
                email=email,
                full_name=full_name,
                avatar_url=avatar_url,
                role_name_by_key=role_name_by_key,
                person=person,
                is_owner=(ws.owner_id == member.user_id or member.role == WorkspaceRole.OWNER),
            )
        )
    return members


async def resolve_role_assignment(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    requested_base_role: WorkspaceRole,
    custom_role_key: str | None,
) -> tuple[WorkspaceRole, str]:
    roles = await ensure_workspace_system_roles(session, workspace_id)
    by_key = {r.role_key: r for r in roles}
    if custom_role_key:
        clean_key = custom_role_key.strip().lower()
        if clean_key in by_key:
            matched = by_key[clean_key]
            return matched.base_role, matched.role_key
    return requested_base_role, requested_base_role.value


async def add_workspace_member(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: AddMemberRequest,
) -> WorkspaceMemberResponse:
    ws = await get_workspace(session, workspace_id)
    email = req.email.lower().strip()
    PessoasPerson = _get_pessoas_person_model()

    preselected_person = None
    if req.person_id is not None and PessoasPerson is not None:
        preselected_person = await session.scalar(
            select(PessoasPerson).where(
                PessoasPerson.id == req.person_id,
                PessoasPerson.workspace_id == workspace_id,
            )
        )
        if preselected_person is None:
            raise NotFoundException(message="Pessoa selecionada não foi encontrada neste workspace.")

    user = await get_user_by_email(session, email)
    user_created = False

    if not user:
        if not req.initial_password:
            raise NotFoundException(
                message=f"Usuário com e-mail '{email}' não cadastrado. Defina uma senha inicial ou envie um convite."
            )
        resolved_full_name = (
            (req.person_name or "").strip()
            or (preselected_person.name.strip() if preselected_person is not None else "")
            or email.split("@")[0]
        )
        user = User(
            email=email,
            hashed_password=get_password_hash(req.initial_password),
            full_name=resolved_full_name,
            is_active=True,
        )
        session.add(user)
        await session.flush()
        user_created = True
    elif not user.is_active:
        user.is_active = True
        session.add(user)

    existing = await session.execute(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user.id,
        )
    )
    if existing.scalar_one_or_none():
        raise AppException(
            message="Este usuário já faz parte deste workspace",
            status_code=409,
            code="MEMBER_ALREADY_EXISTS",
        )

    effective_base_role, effective_key = await resolve_role_assignment(
        session, workspace_id, req.role, req.custom_role_key
    )
    normalized_modules = normalize_allowed_modules(req.allowed_modules)
    if effective_base_role == WorkspaceRole.OWNER and normalized_modules is not None:
        raise AppException(
            message="Não é permitido restringir módulos para o proprietário (Owner) do workspace.",
            status_code=400,
            code="CANNOT_RESTRICT_OWNER",
        )

    person = await _resolve_or_create_person_for_access(
        session,
        workspace_id,
        email=email,
        target_user_id=user.id,
        person_id=req.person_id,
        person_name=req.person_name,
        person_doc_num=req.person_doc_num,
        person_whatsapp_phone=req.person_whatsapp_phone,
        person_is_employee=req.person_is_employee,
        fallback_name=user.full_name,
    )

    membership = WorkspaceMember(
        workspace_id=workspace_id,
        user_id=user.id,
        role=effective_base_role,
        custom_role_key=effective_key,
        allowed_modules=normalized_modules,
    )
    session.add(membership)
    await session.flush()

    roles = await ensure_workspace_system_roles(session, workspace_id)
    role_name_by_key = {r.role_key: r.name for r in roles}

    return _build_member_response(
        membership,
        email=user.email,
        full_name=user.full_name,
        avatar_url=user.avatar_url,
        role_name_by_key=role_name_by_key,
        person=person,
        is_owner=(ws.owner_id == user.id or membership.role == WorkspaceRole.OWNER),
        user_created=user_created,
    )


async def remove_workspace_member(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    target_user_id: uuid.UUID,
) -> None:
    ws = await get_workspace(session, workspace_id)
    if ws.owner_id == target_user_id:
        raise AppException(
            message="Não é permitido remover o proprietário (Owner) do workspace",
            status_code=400,
            code="CANNOT_REMOVE_OWNER",
        )

    result = cast(
        CursorResult[Any],
        await session.execute(
            delete(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == target_user_id,
            )
        ),
    )
    if result.rowcount == 0:
        raise NotFoundException(message="Membro não encontrado no workspace")

    PessoasPerson = _get_pessoas_person_model()
    if PessoasPerson is not None:
        linked_persons = (
            await session.scalars(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.user_id == target_user_id,
                )
            )
        ).all()
        for person in linked_persons:
            person.user_id = None
            person.is_user = False
        if linked_persons:
            await session.flush()


async def update_workspace_member_role(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    target_user_id: uuid.UUID,
    req: UpdateMemberRoleRequest,
    operator_user: User,
) -> WorkspaceMemberResponse:
    """Atualiza o papel RBAC, vínculo de Pessoa ou reativação de acesso de um membro existente."""
    ws = await get_workspace(session, workspace_id)

    stmt = select(WorkspaceMember).where(
        WorkspaceMember.workspace_id == workspace_id,
        WorkspaceMember.user_id == target_user_id,
    )
    result = await session.execute(stmt)
    member = result.scalar_one_or_none()
    if not member:
        raise NotFoundException(message="Membro não encontrado neste workspace.")

    if req.role is not None or req.custom_role_key is not None:
        effective_base_role, effective_key = await resolve_role_assignment(
            session,
            workspace_id,
            req.role if req.role is not None else member.role,
            req.custom_role_key,
        )
    else:
        effective_base_role = member.role
        effective_key = member.custom_role_key or member.role.value

    if ws.owner_id == target_user_id and effective_base_role != WorkspaceRole.OWNER:
        raise AppException(
            message="Não é permitido rebaixar o proprietário (Owner) do workspace.",
            status_code=400,
            code="CANNOT_DEMOTE_OWNER",
        )

    if effective_base_role == WorkspaceRole.OWNER and ws.owner_id != operator_user.id:
        raise AppException(
            message="Apenas o proprietário atual pode transferir a posse do workspace.",
            status_code=403,
            code="ONLY_OWNER_CAN_TRANSFER",
        )

    next_allowed_modules = (
        normalize_allowed_modules(req.allowed_modules)
        if "allowed_modules" in req.model_fields_set
        else normalize_allowed_modules(member.allowed_modules)
    )
    if (
        ws.owner_id == target_user_id or effective_base_role == WorkspaceRole.OWNER
    ) and next_allowed_modules is not None:
        raise AppException(
            message="Não é permitido restringir módulos para o proprietário (Owner) do workspace.",
            status_code=400,
            code="CANNOT_RESTRICT_OWNER",
        )

    member.role = effective_base_role
    member.custom_role_key = effective_key
    if "allowed_modules" in req.model_fields_set or effective_base_role == WorkspaceRole.OWNER:
        member.allowed_modules = None if effective_base_role == WorkspaceRole.OWNER else next_allowed_modules
    session.add(member)

    if effective_base_role == WorkspaceRole.OWNER:
        ws.owner_id = target_user_id
        session.add(ws)

    user_stmt = select(User).where(User.id == target_user_id)
    user_res = await session.execute(user_stmt)
    user = user_res.scalar_one()

    PessoasPerson = _get_pessoas_person_model()
    person = None
    if PessoasPerson is not None:
        if req.person_id is not None:
            person = await _resolve_or_create_person_for_access(
                session,
                workspace_id,
                email=user.email,
                target_user_id=user.id,
                person_id=req.person_id,
                person_name=None,
                person_doc_num=None,
                person_whatsapp_phone=None,
                person_is_employee=True,
                fallback_name=user.full_name,
            )
        else:
            person = await session.scalar(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.user_id == target_user_id,
                )
            )

        if req.reactivate_person_access and person is not None:
            person.status = "active"
            person.is_trashed = False
            person.deleted_at = None
            person.deleted_by_name = None
            person.is_user = True
            session.add(person)

    await session.commit()
    await session.refresh(member)

    roles = await ensure_workspace_system_roles(session, workspace_id)
    role_name_by_key = {r.role_key: r.name for r in roles}

    return _build_member_response(
        member,
        email=user.email,
        full_name=user.full_name,
        avatar_url=user.avatar_url,
        role_name_by_key=role_name_by_key,
        person=person,
        is_owner=(ws.owner_id == user.id or member.role == WorkspaceRole.OWNER),
    )


async def reset_workspace_member_password(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    target_user_id: uuid.UUID,
    new_password: str,
    operator_user: User,
) -> WorkspaceMemberResponse:
    """Redefine administrativamente a senha de um usuário do workspace e revoga sessões."""
    ws = await get_workspace(session, workspace_id)

    member = await session.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == target_user_id,
        )
    )
    if not member:
        raise NotFoundException(message="Membro não encontrado neste workspace.")

    if ws.owner_id == target_user_id and ws.owner_id != operator_user.id:
        raise AppException(
            message="Apenas o proprietário (Owner) pode redefinir a própria senha.",
            status_code=403,
            code="CANNOT_RESET_OWNER_PASSWORD",
        )

    other_owned_ws = await session.scalar(
        select(Workspace.id).where(
            Workspace.owner_id == target_user_id,
            Workspace.owner_id != operator_user.id,
        )
    )
    if other_owned_ws is not None:
        raise AppException(
            message="Não é permitido redefinir a senha de um usuário proprietário de outro workspace.",
            status_code=403,
            code="CANNOT_RESET_EXTERNAL_OWNER_PASSWORD",
        )

    user = await session.scalar(select(User).where(User.id == target_user_id))
    if not user:
        raise NotFoundException(message="Conta de usuário não encontrada.")

    user.hashed_password = get_password_hash(new_password)
    user.is_active = True
    session.add(user)

    await session.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == target_user_id,
            RefreshToken.revoked.is_(False),
        )
        .values(revoked=True)
    )
    await session.commit()
    await session.refresh(member)

    roles = await ensure_workspace_system_roles(session, workspace_id)
    role_name_by_key = {r.role_key: r.name for r in roles}
    persons_by_user = await sync_workspace_members_with_persons(session, workspace_id)
    person = persons_by_user.get(target_user_id)

    return _build_member_response(
        member,
        email=user.email,
        full_name=user.full_name,
        avatar_url=user.avatar_url,
        role_name_by_key=role_name_by_key,
        person=person,
        is_owner=(ws.owner_id == user.id or member.role == WorkspaceRole.OWNER),
    )


async def serialize_workspace_invites(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    invites: list[WorkspaceInvite],
) -> list[WorkspaceInviteResponse]:
    if not invites:
        return []
    PessoasPerson = _get_pessoas_person_model()
    persons_by_id: dict[uuid.UUID, Any] = {}
    if PessoasPerson is not None:
        pids = [i.person_id for i in invites if i.person_id is not None]
        if pids:
            rows = (
                await session.scalars(
                    select(PessoasPerson).where(
                        PessoasPerson.workspace_id == workspace_id,
                        PessoasPerson.id.in_(pids),
                    )
                )
            ).all()
            persons_by_id = {p.id: p for p in rows}

    serialized: list[WorkspaceInviteResponse] = []
    for inv in invites:
        dto = WorkspaceInviteResponse.model_validate(inv)
        person = persons_by_id.get(inv.person_id) if inv.person_id else None
        if person is not None:
            dto.person_code = person.code
            dto.person_name = person.name
        serialized.append(dto)
    return serialized


async def create_workspace_invite(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    inviter_user: User,
    req: WorkspaceInviteCreate,
) -> WorkspaceInviteResponse:
    """Emite um convite de usuário para o e-mail informado (opcionalmente vinculado a uma Pessoa)."""
    email = req.email.lower().strip()
    effective_base_role, effective_key = await resolve_role_assignment(
        session, workspace_id, req.role, req.custom_role_key
    )
    normalized_modules = normalize_allowed_modules(req.allowed_modules)
    if effective_base_role == WorkspaceRole.OWNER and normalized_modules is not None:
        raise AppException(
            message="Não é permitido restringir módulos para o proprietário (Owner) do workspace.",
            status_code=400,
            code="CANNOT_RESTRICT_OWNER",
        )

    existing_member_stmt = (
        select(WorkspaceMember)
        .join(User, WorkspaceMember.user_id == User.id)
        .where(
            WorkspaceMember.workspace_id == workspace_id,
            func.lower(User.email) == email,
        )
    )
    existing_member = await session.execute(existing_member_stmt)
    if existing_member.scalar_one_or_none():
        raise AppException(
            message=f"O usuário com e-mail '{email}' já é membro ativo deste workspace.",
            status_code=400,
            code="USER_ALREADY_MEMBER",
        )

    person = await _resolve_or_create_person_for_access(
        session,
        workspace_id,
        email=email,
        target_user_id=None,
        person_id=req.person_id,
        person_name=req.person_name,
        person_doc_num=req.person_doc_num,
        person_whatsapp_phone=req.person_whatsapp_phone,
        person_is_employee=req.person_is_employee,
        fallback_name=req.person_name,
    )

    existing_invite_stmt = select(WorkspaceInvite).where(
        WorkspaceInvite.workspace_id == workspace_id,
        WorkspaceInvite.email == email,
        WorkspaceInvite.status == "pending",
    )
    existing_invite_res = await session.execute(existing_invite_stmt)
    existing_invite = existing_invite_res.scalar_one_or_none()

    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + timedelta(days=7)

    if existing_invite:
        existing_invite.token = token
        existing_invite.role = effective_base_role
        existing_invite.custom_role_key = effective_key
        existing_invite.allowed_modules = normalized_modules
        existing_invite.expires_at = expires_at
        existing_invite.invited_by_user_id = inviter_user.id
        if person is not None:
            existing_invite.person_id = person.id
        invite = existing_invite
    else:
        invite = WorkspaceInvite(
            workspace_id=workspace_id,
            invited_by_user_id=inviter_user.id,
            person_id=person.id if person is not None else None,
            email=email,
            role=effective_base_role,
            custom_role_key=effective_key,
            allowed_modules=normalized_modules,
            token=token,
            status="pending",
            expires_at=expires_at,
        )
        session.add(invite)

    await session.commit()
    await session.refresh(invite)

    queue = await get_queue()
    try:
        await queue.enqueue(
            "send_transactional_email_task",
            to_email=email,
            subject="Convite para ingressar no Workspace - SoftForge",
            content=f"Você foi convidado para colaborar no workspace da SoftForge. Token: {invite.token}",
        )
    except Exception:
        pass

    return (await serialize_workspace_invites(session, workspace_id, [invite]))[0]


async def list_workspace_invites(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[WorkspaceInviteResponse]:
    """Retorna todos os convites pendentes do workspace com dados da Pessoa vinculada."""
    stmt = (
        select(WorkspaceInvite)
        .where(
            WorkspaceInvite.workspace_id == workspace_id,
            WorkspaceInvite.status == "pending",
        )
        .order_by(WorkspaceInvite.created_at.desc())
    )
    res = await session.execute(stmt)
    invites = list(res.scalars().all())
    return await serialize_workspace_invites(session, workspace_id, invites)


async def revoke_workspace_invite(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    invite_id: uuid.UUID,
) -> WorkspaceInviteResponse:
    """Revoga imediatamente um convite de equipe pendente."""
    stmt = select(WorkspaceInvite).where(
        WorkspaceInvite.id == invite_id,
        WorkspaceInvite.workspace_id == workspace_id,
    )
    res = await session.execute(stmt)
    invite = res.scalar_one_or_none()
    if not invite:
        raise NotFoundException(message="Convite não encontrado.")

    invite.status = "revoked"
    session.add(invite)
    await session.commit()
    await session.refresh(invite)
    return (await serialize_workspace_invites(session, workspace_id, [invite]))[0]


async def accept_workspace_invite(
    session: AsyncSession,
    token: str,
    user: User,
) -> tuple[Workspace, WorkspaceMember]:
    """Valida o token do convite, adiciona o usuário como membro e vincula a Pessoa."""
    stmt = select(WorkspaceInvite).where(
        WorkspaceInvite.token == token.strip(),
        WorkspaceInvite.status == "pending",
    )
    res = await session.execute(stmt)
    invite = res.scalar_one_or_none()

    if not invite:
        raise NotFoundException(message="Convite inválido ou expirado.")

    now_utc = datetime.now(UTC)
    exp = invite.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=UTC)

    if exp < now_utc:
        invite.status = "expired"
        session.add(invite)
        await session.commit()
        raise AppException(
            message="Este convite expirou. Solicite um novo convite ao administrador.",
            status_code=400,
            code="INVITE_EXPIRED",
        )

    existing_membership_stmt = select(WorkspaceMember).where(
        WorkspaceMember.workspace_id == invite.workspace_id,
        WorkspaceMember.user_id == user.id,
    )
    existing_membership_res = await session.execute(existing_membership_stmt)
    membership = existing_membership_res.scalar_one_or_none()

    if not membership:
        membership = WorkspaceMember(
            workspace_id=invite.workspace_id,
            user_id=user.id,
            role=invite.role,
            custom_role_key=invite.custom_role_key or invite.role.value,
            allowed_modules=None
            if invite.role == WorkspaceRole.OWNER
            else normalize_allowed_modules(invite.allowed_modules),
        )
        session.add(membership)
        await session.flush()

    if invite.person_id is not None:
        await _resolve_or_create_person_for_access(
            session,
            invite.workspace_id,
            email=user.email,
            target_user_id=user.id,
            person_id=invite.person_id,
            person_name=None,
            person_doc_num=None,
            person_whatsapp_phone=None,
            person_is_employee=True,
            fallback_name=user.full_name,
        )
    else:
        await sync_workspace_members_with_persons(session, invite.workspace_id)

    invite.status = "accepted"
    invite.accepted_at = now_utc
    session.add(invite)

    await session.commit()
    await session.refresh(membership)

    ws = await get_workspace(session, invite.workspace_id)
    return ws, membership


# --- Gestão de Papéis (Roles), Matriz de Permissões e Configurações por Slice ---


def _serialize_role_definition(
    role_def: WorkspaceRoleDefinition,
    members_count: int = 0,
) -> WorkspaceRoleDefinitionResponse:
    perms = normalize_permissions_map(role_def.permissions, role_def.base_role)
    return WorkspaceRoleDefinitionResponse(
        id=role_def.id,
        workspace_id=role_def.workspace_id,
        role_key=role_def.role_key,
        name=role_def.name,
        description=role_def.description,
        base_role=role_def.base_role,
        is_system=role_def.is_system,
        permissions=perms,
        members_count=members_count,
        created_at=role_def.created_at,
        updated_at=role_def.updated_at,
    )


async def list_workspace_roles(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[WorkspaceRoleDefinitionResponse]:
    roles = await ensure_workspace_system_roles(session, workspace_id)

    member_stmt = select(WorkspaceMember).where(WorkspaceMember.workspace_id == workspace_id)
    member_res = await session.execute(member_stmt)
    members = list(member_res.scalars().all())

    counts: dict[str, int] = {}
    for m in members:
        key = m.custom_role_key or m.role.value
        counts[key] = counts.get(key, 0) + 1

    # Ordena: owner -> admin -> member -> viewer -> customizados
    system_order = {"owner": 0, "admin": 1, "member": 2, "viewer": 3}
    sorted_roles = sorted(
        roles,
        key=lambda r: (0 if r.is_system else 1, system_order.get(r.role_key, 99), r.name.lower()),
    )
    return [_serialize_role_definition(r, counts.get(r.role_key, 0)) for r in sorted_roles]


async def create_workspace_role(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: WorkspaceRoleDefinitionCreate,
) -> WorkspaceRoleDefinitionResponse:
    await ensure_workspace_system_roles(session, workspace_id)

    if req.base_role == WorkspaceRole.OWNER:
        raise AppException(
            message="Papéis customizados não podem ter nível hierárquico de Owner.",
            status_code=400,
            code="INVALID_BASE_ROLE",
        )

    role_key = req.role_key.strip().lower() if req.role_key else slugify(req.name)
    if not role_key or len(role_key) < 2:
        raise AppException(
            message="Identificador (role_key) inválido para o papel.",
            status_code=400,
            code="INVALID_ROLE_KEY",
        )

    existing_stmt = select(WorkspaceRoleDefinition).where(
        WorkspaceRoleDefinition.workspace_id == workspace_id,
        WorkspaceRoleDefinition.role_key == role_key,
    )
    existing_res = await session.execute(existing_stmt)
    if existing_res.scalar_one_or_none():
        raise AppException(
            message=f"Já existe um papel com o identificador '{role_key}' neste workspace.",
            status_code=409,
            code="ROLE_ALREADY_EXISTS",
        )

    base_perms = build_default_permissions_map(req.base_role)
    for s_id, flags in req.permissions.items():
        base_perms[s_id] = flags.model_dump()

    new_role = WorkspaceRoleDefinition(
        workspace_id=workspace_id,
        role_key=role_key,
        name=req.name.strip(),
        description=req.description.strip() if req.description else None,
        base_role=req.base_role,
        is_system=False,
        permissions=base_perms,
    )
    session.add(new_role)
    await session.commit()
    await session.refresh(new_role)
    return _serialize_role_definition(new_role, 0)


async def update_workspace_role(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    role_key: str,
    req: WorkspaceRoleDefinitionUpdate,
) -> WorkspaceRoleDefinitionResponse:
    await ensure_workspace_system_roles(session, workspace_id)

    clean_key = role_key.strip().lower()
    stmt = select(WorkspaceRoleDefinition).where(
        WorkspaceRoleDefinition.workspace_id == workspace_id,
        WorkspaceRoleDefinition.role_key == clean_key,
    )
    res = await session.execute(stmt)
    role_def = res.scalar_one_or_none()
    if not role_def:
        raise NotFoundException(message=f"Papel '{role_key}' não encontrado no workspace.")

    if req.name is not None:
        role_def.name = req.name.strip()
    if req.description is not None:
        role_def.description = req.description.strip() if req.description else None

    if req.base_role is not None and not role_def.is_system:
        if req.base_role == WorkspaceRole.OWNER:
            raise AppException(
                message="Papéis customizados não podem usar nível base Owner.",
                status_code=400,
                code="INVALID_BASE_ROLE",
            )
        role_def.base_role = req.base_role
        # Atualiza também os membros que possuem este custom_role_key
        member_stmt = select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.custom_role_key == clean_key,
        )
        member_res = await session.execute(member_stmt)
        for m in member_res.scalars().all():
            m.role = req.base_role
            session.add(m)

    if req.permissions is not None and role_def.role_key != "owner":
        merged = dict(role_def.permissions or {})
        for s_id, flags in req.permissions.items():
            merged[s_id] = flags.model_dump()
        role_def.permissions = merged

    session.add(role_def)
    await session.commit()
    await session.refresh(role_def)

    count_stmt = select(func.count(WorkspaceMember.id)).where(
        WorkspaceMember.workspace_id == workspace_id,
        WorkspaceMember.custom_role_key == clean_key,
    )
    count_res = await session.execute(count_stmt)
    members_count = int(count_res.scalar() or 0)
    return _serialize_role_definition(role_def, members_count)


async def delete_workspace_role(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    role_key: str,
) -> None:
    await ensure_workspace_system_roles(session, workspace_id)

    clean_key = role_key.strip().lower()
    stmt = select(WorkspaceRoleDefinition).where(
        WorkspaceRoleDefinition.workspace_id == workspace_id,
        WorkspaceRoleDefinition.role_key == clean_key,
    )
    res = await session.execute(stmt)
    role_def = res.scalar_one_or_none()
    if not role_def:
        raise NotFoundException(message=f"Papel '{role_key}' não encontrado.")

    if role_def.is_system:
        raise AppException(
            message="Papéis nativos do sistema (Owner, Admin, Member, Viewer) não podem ser excluídos.",
            status_code=400,
            code="CANNOT_DELETE_SYSTEM_ROLE",
        )

    # Reverte membros vinculados a este papel customizado para o seu base_role
    member_stmt = select(WorkspaceMember).where(
        WorkspaceMember.workspace_id == workspace_id,
        WorkspaceMember.custom_role_key == clean_key,
    )
    member_res = await session.execute(member_stmt)
    for m in member_res.scalars().all():
        m.custom_role_key = m.role.value
        session.add(m)

    await session.delete(role_def)
    await session.commit()


async def list_workspace_slice_configs(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[WorkspaceSliceConfigResponse]:
    stmt = select(WorkspaceSliceConfig).where(WorkspaceSliceConfig.workspace_id == workspace_id)
    res = await session.execute(stmt)
    configs = {c.slice_id: c for c in res.scalars().all()}

    all_slice_ids = list(dict.fromkeys([*KNOWN_SLICES, *list(configs.keys())]))
    out: list[WorkspaceSliceConfigResponse] = []
    for s_id in all_slice_ids:
        app_id, app_label = resolve_slice_app_info(s_id)
        cfg = configs.get(s_id)
        if cfg:
            out.append(
                WorkspaceSliceConfigResponse(
                    slice_id=cfg.slice_id,
                    app_id=app_id,
                    app_label=app_label,
                    is_enabled=cfg.is_enabled,
                    audit_mutations=cfg.audit_mutations,
                    emit_webhooks=cfg.emit_webhooks,
                    custom_params=dict(cfg.custom_params or {}),
                )
            )
        else:
            out.append(
                WorkspaceSliceConfigResponse(
                    slice_id=s_id,
                    app_id=app_id,
                    app_label=app_label,
                    is_enabled=s_id not in OPT_IN_SLICES,
                    audit_mutations=True,
                    emit_webhooks=True,
                    custom_params={},
                )
            )
    return out


async def get_workspace_slice_settings(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    slice_id: str,
) -> WorkspaceSliceSettingsResponse:
    clean_slice = slice_id.strip().lower()
    app_id, app_label = resolve_slice_app_info(clean_slice)
    roles = await ensure_workspace_system_roles(session, workspace_id)

    cfg_stmt = select(WorkspaceSliceConfig).where(
        WorkspaceSliceConfig.workspace_id == workspace_id,
        WorkspaceSliceConfig.slice_id == clean_slice,
    )
    cfg_res = await session.execute(cfg_stmt)
    cfg = cfg_res.scalar_one_or_none()

    system_order = {"owner": 0, "admin": 1, "member": 2, "viewer": 3}
    sorted_roles = sorted(
        roles,
        key=lambda r: (0 if r.is_system else 1, system_order.get(r.role_key, 99), r.name.lower()),
    )

    role_entries: list[SliceRolePermissionEntry] = []
    for r in sorted_roles:
        norm_map = normalize_permissions_map(r.permissions, r.base_role, [clean_slice])
        role_entries.append(
            SliceRolePermissionEntry(
                role_key=r.role_key,
                role_name=r.name,
                base_role=r.base_role,
                is_system=r.is_system,
                permissions=norm_map[clean_slice],
            )
        )

    return WorkspaceSliceSettingsResponse(
        workspace_id=workspace_id,
        slice_id=clean_slice,
        app_id=app_id,
        app_label=app_label,
        is_enabled=cfg.is_enabled if cfg else (clean_slice not in OPT_IN_SLICES),
        audit_mutations=cfg.audit_mutations if cfg else True,
        emit_webhooks=cfg.emit_webhooks if cfg else True,
        custom_params=dict(cfg.custom_params or {}) if cfg else {},
        role_permissions=role_entries,
    )


async def update_workspace_slice_settings(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    slice_id: str,
    req: WorkspaceSliceSettingsUpdate,
) -> WorkspaceSliceSettingsResponse:
    clean_slice = slice_id.strip().lower()
    roles = await ensure_workspace_system_roles(session, workspace_id)

    cfg_stmt = select(WorkspaceSliceConfig).where(
        WorkspaceSliceConfig.workspace_id == workspace_id,
        WorkspaceSliceConfig.slice_id == clean_slice,
    )
    cfg_res = await session.execute(cfg_stmt)
    cfg = cfg_res.scalar_one_or_none()

    if not cfg:
        cfg = WorkspaceSliceConfig(
            workspace_id=workspace_id,
            slice_id=clean_slice,
            is_enabled=(
                req.is_enabled
                if req.is_enabled is not None
                else (clean_slice not in OPT_IN_SLICES)
            ),
            audit_mutations=req.audit_mutations if req.audit_mutations is not None else True,
            emit_webhooks=req.emit_webhooks if req.emit_webhooks is not None else True,
            custom_params=req.custom_params if req.custom_params is not None else {},
        )
        session.add(cfg)
    else:
        if req.is_enabled is not None:
            cfg.is_enabled = req.is_enabled
        if req.audit_mutations is not None:
            cfg.audit_mutations = req.audit_mutations
        if req.emit_webhooks is not None:
            cfg.emit_webhooks = req.emit_webhooks
        if req.custom_params is not None:
            cfg.custom_params = req.custom_params
        session.add(cfg)

    if req.role_permissions is not None:
        by_key = {r.role_key: r for r in roles}
        for r_key, flags in req.role_permissions.items():
            clean_r_key = r_key.strip().lower()
            if clean_r_key == "owner" or clean_r_key not in by_key:
                continue
            target_role = by_key[clean_r_key]
            updated_perms = dict(target_role.permissions or {})
            updated_perms[clean_slice] = flags.model_dump()
            target_role.permissions = updated_perms
            session.add(target_role)

    await session.commit()
    return await get_workspace_slice_settings(session, workspace_id, clean_slice)
