from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, case, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, NotFoundException
from src.slices.auth.models import User
from src.slices.brasilapi.service import lookup_cep
from src.slices.legendarios.base_service import ensure_person_in_legendarios_group
from src.slices.legendarios.deps import (
    SAO_PAULO_TZ,
    clean_display_name,
    parse_uuid_or_none,
    strip_accents_lower,
)
from src.slices.legendarios.models import (
    LegendarioBase,
    LegendarioCidade,
    LegendarioConfiguracao,
    LegendarioEvento,
    LegendarioIgreja,
    LegendarioProfile,
    LegendarioServo,
    LegendarioSetor,
)
from src.slices.legendarios.schemas import (
    GaleriaItemUpdateRequest,
    IgrejaCreateRequest,
    IgrejaMergeRequest,
    IgrejaUpdateRequest,
    SetorCreateRequest,
    SetorMergeRequest,
    SetorUpdateRequest,
)
from src.slices.pessoas.models import PessoasPerson
from src.slices.storage.models import StoredFile
from src.slices.storage.service import (
    build_download_url,
    build_thumbnail_url,
    delete_workspace_file,
    get_stored_file,
    upload_workspace_file,
)
from src.slices.workspaces.models import WorkspaceMember

WEEKDAY_NAMES: dict[int, str] = {
    0: "Domingo",
    1: "Segunda-feira",
    2: "Terça-feira",
    3: "Quarta-feira",
    4: "Quinta-feira",
    5: "Sexta-feira",
    6: "Sábado",
}

DASHBOARD_MODULES_CATALOG: list[dict[str, Any]] = [
    {
        "key": "legendarios",
        "title": "Legendários",
        "description": "Acesse e gerencie informações dos membros da comunidade espiritual.",
        "link": "/dashboard/legendarios",
        "icon": "IconFlag",
        "default": True,
        "locked": False,
    },
    {
        "key": "servos",
        "title": "Servos",
        "description": "Gerencie os legendários que serviram em TOPs e seus setores de atuação.",
        "link": "/dashboard/servos",
        "icon": "IconShield",
        "default": True,
        "locked": False,
    },
    {
        "key": "patches",
        "title": "Patches",
        "description": "Visualize e acione seus patches de número, montanha, serviço em TOPs e conquistas.",
        "link": "/dashboard/patches",
        "icon": "IconAward",
        "default": True,
        "locked": False,
    },
    {
        "key": "eventos",
        "title": "Eventos",
        "description": "Gerencie eventos, listas de presença, QR Codes, TOPs, Manadas e encontros.",
        "link": "/dashboard/eventos",
        "icon": "IconCalendar",
        "default": True,
        "locked": False,
    },
    {
        "key": "presenca",
        "title": "Presença",
        "description": "Atalho do leitor de QR Code para registrar presença rapidamente em eventos.",
        "link": "/dashboard/presenca",
        "icon": "IconQrcode",
        "default": True,
        "locked": False,
    },
    {
        "key": "formularios",
        "title": "Formulários",
        "description": "Gerencie formulários externos temporários com link e QR Code.",
        "link": "/dashboard/formularios",
        "icon": "IconFileText",
        "default": True,
        "locked": False,
    },
    {
        "key": "missoes",
        "title": "Missões",
        "description": "Acompanhe os próximos eventos, retiros e encontros da comunidade.",
        "link": "/dashboard/missoes",
        "icon": "IconTarget",
        "default": False,
        "locked": False,
    },
    {
        "key": "meu-perfil",
        "title": "Meu Perfil",
        "description": "Gerencie suas informações pessoais e configurações de conta.",
        "link": "/dashboard/meu-perfil",
        "icon": "IconUserEdit",
        "default": True,
        "locked": False,
    },
    {
        "key": "acompanhamento",
        "title": "Relatórios",
        "description": "Consulte indicadores gerais, gráficos, aniversariantes e histórico.",
        "link": "/dashboard/relatorios",
        "icon": "IconChartBar",
        "default": True,
        "locked": False,
    },
    {
        "key": "configuracoes",
        "title": "Configurações",
        "description": "Configurações e gestão geral da plataforma.",
        "link": "/dashboard/configuracoes",
        "icon": "IconSettings",
        "default": True,
        "locked": True,
    },
]

CONFIG_DASHBOARD_MODULES_KEY = "dashboard_modules"


def ensure_tz(dt: datetime | None) -> datetime | None:
    """Garante datetime com timezone para comparações seguras em SQLite e PostgreSQL."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def _py_weekday_to_sunday0(dt: datetime) -> int:
    # Python Monday=0..Sunday=6 -> Carbon/Laravel Sunday=0..Saturday=6
    return (dt.weekday() + 1) % 7


def format_duration_label(minutes: int) -> str:
    if minutes <= 0:
        return "sem expiração"
    if minutes % 60 == 0:
        hours = minutes // 60
        return "1h" if hours == 1 else f"{hours}h"
    return f"{minutes} min"


def format_event_schedule_label(evento: LegendarioEvento, include_duration: bool = False) -> str | None:
    if not evento.recorrente:
        return None
    day_name = WEEKDAY_NAMES.get(evento.recorrencia_dia_semana) if evento.recorrencia_dia_semana is not None else None
    hora = evento.recorrencia_hora_inicio or "06:00"
    if not include_duration:
        return f"Toda {day_name} às {hora}" if day_name else f"Recorrente às {hora}"
    dur = format_duration_label(int(evento.recorrencia_duracao_minutos or 120))
    return f"Toda {day_name} às {hora} ({dur})" if day_name else f"Recorrente às {hora} ({dur})"


def resolve_next_occurrence_dt(evento: LegendarioEvento, now: datetime | None = None) -> datetime | None:
    if not evento.recorrente or evento.recorrencia_dia_semana is None or not evento.recorrencia_hora_inicio:
        fallback = ensure_tz(evento.data_inicio or evento.data_evento)
        return fallback.astimezone(SAO_PAULO_TZ) if fallback else None

    parts = str(evento.recorrencia_hora_inicio).strip().split(":")
    if len(parts) < 2:
        return None
    try:
        hour = int(parts[0])
        minute = int(parts[1])
    except ValueError:
        return None

    dur_minutes = max(1, int(evento.recorrencia_duracao_minutos or 120))
    ref_now = ensure_tz(now or datetime.now(SAO_PAULO_TZ))
    assert ref_now is not None
    ref_sp = ref_now.astimezone(SAO_PAULO_TZ)
    base_day = ref_sp.replace(hour=0, minute=0, second=0, microsecond=0)

    for offset in range(-1, 8):
        cand_day = base_day + timedelta(days=offset)
        if _py_weekday_to_sunday0(cand_day) != int(evento.recorrencia_dia_semana):
            continue
        window_start = cand_day.replace(hour=hour, minute=minute, second=0, microsecond=0)
        window_end = window_start + timedelta(minutes=dur_minutes)
        if window_end >= ref_sp:
            return window_start
    return None


async def get_site_home(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Retorna até 6 próximos eventos públicos para a Landing Page."""
    now_sp = datetime.now(SAO_PAULO_TZ)
    stmt = select(LegendarioEvento).where(
        LegendarioEvento.workspace_id == workspace_id,
        or_(
            LegendarioEvento.recorrente.is_(True),
            LegendarioEvento.data_inicio >= now_sp - timedelta(days=1),
            LegendarioEvento.data_evento >= now_sp - timedelta(days=1),
        ),
    )
    if base_id is not None:
        stmt = stmt.where(LegendarioEvento.base_id == base_id)
    stmt = stmt.order_by(LegendarioEvento.created_at.desc()).limit(24)
    events = (await session.execute(stmt)).scalars().all()
    cidade_ids = {ev.cidade_id for ev in events if ev.cidade_id is not None}
    cidades_map: dict[uuid.UUID, LegendarioCidade] = {}
    if cidade_ids:
        crows = (
            await session.execute(
                select(LegendarioCidade).where(LegendarioCidade.id.in_(cidade_ids))
            )
        ).scalars().all()
        cidades_map = {c.id: c for c in crows}

    items: list[tuple[float, dict[str, Any]]] = []
    for ev in events:
        if ev.tipo == "top_service" and ev.evento_pai_id is None:
            continue
        next_dt = resolve_next_occurrence_dt(ev, now_sp)
        sort_ts = next_dt.timestamp() if next_dt else float("inf")
        cidade = cidades_map.get(ev.cidade_id) if ev.cidade_id else None
        data_fim_tz = ensure_tz(ev.data_fim)
        items.append(
            (
                sort_ts,
                {
                    "id": str(ev.id),
                    "slug": ev.slug,
                    "nome": ev.nome,
                    "tipo": ev.tipo,
                    "recorrente": bool(ev.recorrente),
                    "recorrencia_label": format_event_schedule_label(ev),
                    "data_inicio": next_dt.strftime("%d/%m/%Y %H:%M") if next_dt else None,
                    "data_fim": (
                        None
                        if ev.recorrente or data_fim_tz is None
                        else data_fim_tz.astimezone(SAO_PAULO_TZ).strftime("%d/%m/%Y %H:%M")
                    ),
                    "local": ev.local,
                    "cidade": cidade.nome if cidade else None,
                    "uf": cidade.uf if cidade else None,
                    "descricao": ev.descricao,
                    "capacidade": ev.capacidade,
                },
            )
        )

    items.sort(key=lambda pair: pair[0])
    return {"eventos": [payload for _, payload in items[:6]]}


async def search_cidades(
    session: AsyncSession,
    q: str = "",
    uf: str = "",
) -> list[dict[str, Any]]:
    """Autocomplete IBGE com suporte a 'Cidade - UF' / 'Cidade/UF'."""
    clean_q = clean_display_name(q)
    clean_uf = uf.strip().upper()
    if not clean_uf and ("-" in clean_q or "/" in clean_q):
        for sep in ("-", "/"):
            if sep in clean_q:
                left, right = clean_q.rsplit(sep, 1)
                if len(right.strip()) == 2 and right.strip().isalpha():
                    clean_q = left.strip()
                    clean_uf = right.strip().upper()
                    break

    if len(clean_q) < 2 and not clean_uf:
        return []

    stmt = select(LegendarioCidade)
    if len(clean_uf) == 2:
        stmt = stmt.where(LegendarioCidade.uf == clean_uf)
    if len(clean_q) >= 2:
        escaped = clean_q.replace("%", r"\%").replace("_", r"\_")
        stmt = stmt.where(LegendarioCidade.nome.ilike(f"%{escaped}%")).order_by(
            case((LegendarioCidade.nome.ilike(f"{escaped}%"), 0), else_=1),
            LegendarioCidade.nome.asc(),
        )
    else:
        stmt = stmt.order_by(LegendarioCidade.nome.asc())

    rows = (await session.execute(stmt.limit(30))).scalars().all()
    return [
        {
            "id": str(c.id),
            "nome": c.nome,
            "uf": c.uf,
            "codigo_ibge": c.codigo_ibge,
            "label": f"{c.nome} - {c.uf}",
        }
        for c in rows
    ]


async def list_cidades(session: AsyncSession) -> list[dict[str, Any]]:
    """Lista completa do catálogo de cidades IBGE ordenadas por nome."""
    rows = (
        await session.execute(select(LegendarioCidade).order_by(LegendarioCidade.nome.asc()))
    ).scalars().all()
    return [
        {
            "id": str(c.id),
            "nome": c.nome,
            "uf": c.uf,
            "codigo_ibge": c.codigo_ibge,
            "label": f"{c.nome} - {c.uf}",
        }
        for c in rows
    ]


async def lookup_legendario_cep(cep: str) -> dict[str, Any]:
    """Consulta endereço de CEP usando a fatia BrasilAPI nativa do SoftForge."""
    res = await lookup_cep(cep)
    return {
        "cep": res.cep,
        "state": res.state,
        "uf": res.state,
        "city": res.city,
        "municipio": res.city,
        "neighborhood": res.neighborhood,
        "bairro": res.neighborhood,
        "street": res.street,
        "logradouro": res.street,
        "service": res.service,
    }


def _mount_igreja_chave_unica(nome_norm: str, cidade_id: uuid.UUID | None) -> str:
    return f"{nome_norm}::{cidade_id}" if cidade_id else f"{nome_norm}::sem-cidade"


async def find_or_create_igreja_by_nome(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    nome: str,
    cidade_id: uuid.UUID | None = None,
) -> LegendarioIgreja:
    clean_nome = clean_display_name(nome)
    norm = strip_accents_lower(clean_nome)
    if not clean_nome or not norm:
        raise AppException(message="Informe um nome válido para a igreja.", status_code=422, code="INVALID_IGREJA_NAME")

    chave = _mount_igreja_chave_unica(norm, cidade_id)
    existing = (
        await session.execute(
            select(LegendarioIgreja).where(
                LegendarioIgreja.workspace_id == workspace_id,
                LegendarioIgreja.chave_unica == chave,
            )
        )
    ).scalar_one_or_none()
    if existing:
        return existing

    igreja = LegendarioIgreja(
        workspace_id=workspace_id,
        nome=clean_nome,
        nome_normalizado=norm,
        chave_unica=chave,
        cidade_id=cidade_id,
        ativo=True,
    )
    session.add(igreja)
    await session.flush()
    return igreja


async def list_igrejas_catalog(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[dict[str, Any]]:
    igrejas = (
        await session.execute(
            select(LegendarioIgreja)
            .where(LegendarioIgreja.workspace_id == workspace_id)
            .order_by(LegendarioIgreja.nome.asc())
        )
    ).scalars().all()

    cidade_ids = {i.cidade_id for i in igrejas if i.cidade_id is not None}
    cidades_map: dict[uuid.UUID, LegendarioCidade] = {}
    if cidade_ids:
        crows = (
            await session.execute(select(LegendarioCidade).where(LegendarioCidade.id.in_(cidade_ids)))
        ).scalars().all()
        cidades_map = {c.id: c for c in crows}

    counts_rows = (
        await session.execute(
            select(LegendarioProfile.igreja_id, func.count(LegendarioProfile.id))
            .join(PessoasPerson, PessoasPerson.id == LegendarioProfile.person_id)
            .where(
                LegendarioProfile.workspace_id == workspace_id,
                LegendarioProfile.igreja_id.is_not(None),
                PessoasPerson.is_trashed.is_(False),
            )
            .group_by(LegendarioProfile.igreja_id)
        )
    ).all()
    counts_map: dict[uuid.UUID, int] = {row[0]: int(row[1]) for row in counts_rows if row[0] is not None}

    result: list[dict[str, Any]] = []
    for i in igrejas:
        cid = cidades_map.get(i.cidade_id) if i.cidade_id else None
        result.append(
            {
                "id": str(i.id),
                "nome": i.nome,
                "nome_normalizado": i.nome_normalizado,
                "cidade_id": str(i.cidade_id) if i.cidade_id else None,
                "cidade": (
                    {"id": str(cid.id), "nome": cid.nome, "uf": cid.uf}
                    if cid
                    else None
                ),
                "ativo": bool(i.ativo),
                "legendarios_count": counts_map.get(i.id, 0),
            }
        )
    return result


async def create_igreja(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: IgrejaCreateRequest,
) -> dict[str, Any]:
    clean_nome = clean_display_name(req.nome)
    norm = strip_accents_lower(clean_nome)
    if not clean_nome or not norm:
        raise AppException(message="Informe um nome válido para a igreja.", status_code=422, code="INVALID_IGREJA_NAME")

    if req.cidade_id is not None:
        cid = (
            await session.execute(select(LegendarioCidade).where(LegendarioCidade.id == req.cidade_id))
        ).scalar_one_or_none()
        if not cid:
            raise AppException(message="Município inválido.", status_code=422, code="INVALID_CIDADE")

    chave = _mount_igreja_chave_unica(norm, req.cidade_id)
    dup = (
        await session.execute(
            select(LegendarioIgreja).where(
                LegendarioIgreja.workspace_id == workspace_id,
                LegendarioIgreja.chave_unica == chave,
            )
        )
    ).scalar_one_or_none()
    if dup:
        raise AppException(
            message=f'Já existe uma igreja cadastrada com nome equivalente ("{dup.nome}").',
            status_code=422,
            code="DUPLICATE_IGREJA",
        )

    igreja = LegendarioIgreja(
        workspace_id=workspace_id,
        nome=clean_nome,
        nome_normalizado=norm,
        chave_unica=chave,
        cidade_id=req.cidade_id,
        ativo=req.ativo,
    )
    session.add(igreja)
    await session.flush()

    catalog = await list_igrejas_catalog(session, workspace_id)
    created = next((item for item in catalog if item["id"] == str(igreja.id)), None)
    return {"message": "Igreja cadastrada com sucesso!", "igreja": created, "igrejas": catalog}


async def update_igreja(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    igreja_id: uuid.UUID,
    req: IgrejaUpdateRequest,
) -> dict[str, Any]:
    igreja = (
        await session.execute(
            select(LegendarioIgreja).where(
                LegendarioIgreja.workspace_id == workspace_id,
                LegendarioIgreja.id == igreja_id,
            )
        )
    ).scalar_one_or_none()
    if not igreja:
        raise NotFoundException(message="Igreja não encontrada.")

    clean_nome = clean_display_name(req.nome)
    norm = strip_accents_lower(clean_nome)
    if not clean_nome or not norm:
        raise AppException(message="Informe um nome válido para a igreja.", status_code=422, code="INVALID_IGREJA_NAME")

    target_cidade_id = req.cidade_id if "cidade_id" in req.model_fields_set else igreja.cidade_id
    if target_cidade_id is not None:
        cid = (
            await session.execute(select(LegendarioCidade).where(LegendarioCidade.id == target_cidade_id))
        ).scalar_one_or_none()
        if not cid:
            raise AppException(message="Município inválido.", status_code=422, code="INVALID_CIDADE")

    chave = _mount_igreja_chave_unica(norm, target_cidade_id)
    dup = (
        await session.execute(
            select(LegendarioIgreja).where(
                LegendarioIgreja.workspace_id == workspace_id,
                LegendarioIgreja.chave_unica == chave,
                LegendarioIgreja.id != igreja.id,
            )
        )
    ).scalar_one_or_none()
    if dup:
        raise AppException(
            message=f'Já existe outra igreja cadastrada com nome equivalente ("{dup.nome}"). Use Mesclar para unificá-las.',
            status_code=422,
            code="DUPLICATE_IGREJA",
        )

    igreja.nome = clean_nome
    igreja.nome_normalizado = norm
    igreja.cidade_id = target_cidade_id
    igreja.chave_unica = chave
    if req.ativo is not None:
        igreja.ativo = req.ativo
    await session.flush()

    await session.execute(
        update(LegendarioProfile)
        .where(LegendarioProfile.workspace_id == workspace_id, LegendarioProfile.igreja_id == igreja.id)
        .values(igreja=clean_nome)
    )
    await session.flush()

    catalog = await list_igrejas_catalog(session, workspace_id)
    updated = next((item for item in catalog if item["id"] == str(igreja.id)), None)
    return {"message": "Igreja atualizada com sucesso!", "igreja": updated, "igrejas": catalog}


async def merge_igrejas(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: IgrejaMergeRequest,
) -> dict[str, Any]:
    target = (
        await session.execute(
            select(LegendarioIgreja).where(
                LegendarioIgreja.workspace_id == workspace_id,
                LegendarioIgreja.id == req.target_id,
            )
        )
    ).scalar_one_or_none()
    if not target:
        raise AppException(message="Igreja de destino não encontrada.", status_code=422, code="TARGET_NOT_FOUND")

    source_ids = list(dict.fromkeys(req.source_ids))
    if target.id in source_ids:
        raise AppException(
            message="A igreja de destino não pode estar na lista de igrejas de origem.",
            status_code=422,
            code="INVALID_MERGE_TARGET",
        )

    sources = (
        await session.execute(
            select(LegendarioIgreja).where(
                LegendarioIgreja.workspace_id == workspace_id,
                LegendarioIgreja.id.in_(source_ids),
            )
        )
    ).scalars().all()
    if len(sources) != len(source_ids):
        raise AppException(
            message="Uma ou mais igrejas selecionadas não foram encontradas neste workspace.",
            status_code=422,
            code="SOURCE_NOT_FOUND",
        )

    res = await session.execute(
        update(LegendarioProfile)
        .where(
            LegendarioProfile.workspace_id == workspace_id,
            LegendarioProfile.igreja_id.in_(source_ids),
        )
        .values(igreja_id=target.id, igreja=target.nome)
    )
    merged_count = int(cast(CursorResult[Any], res).rowcount or 0)

    source_names = {s.nome for s in sources}
    source_norms = {s.nome_normalizado for s in sources}
    orphans = (
        await session.execute(
            select(LegendarioProfile).where(
                LegendarioProfile.workspace_id == workspace_id,
                LegendarioProfile.igreja_id.is_(None),
                LegendarioProfile.igreja.is_not(None),
            )
        )
    ).scalars().all()
    for orphan in orphans:
        if orphan.igreja in source_names or strip_accents_lower(orphan.igreja) in source_norms:
            orphan.igreja_id = target.id
            orphan.igreja = target.nome
            merged_count += 1

    for src in sources:
        await session.delete(src)
    await session.flush()

    catalog = await list_igrejas_catalog(session, workspace_id)
    target_item = next((item for item in catalog if item["id"] == str(target.id)), None)
    return {
        "message": (
            f'Igreja mesclada em "{target.nome}" com sucesso!'
            if len(sources) == 1
            else f'{len(sources)} igrejas mescladas em "{target.nome}" com sucesso!'
        ),
        "target": target_item,
        "merged_profiles_count": merged_count,
        "removed_churches_count": len(sources),
        "igrejas": catalog,
    }


async def delete_igreja(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    igreja_id: uuid.UUID,
) -> dict[str, Any]:
    igreja = (
        await session.execute(
            select(LegendarioIgreja).where(
                LegendarioIgreja.workspace_id == workspace_id,
                LegendarioIgreja.id == igreja_id,
            )
        )
    ).scalar_one_or_none()
    if not igreja:
        raise NotFoundException(message="Igreja não encontrada.")

    linked_count = int(
        (
            await session.execute(
                select(func.count(LegendarioProfile.id)).where(
                    LegendarioProfile.workspace_id == workspace_id,
                    LegendarioProfile.igreja_id == igreja.id,
                )
            )
        ).scalar_one()
        or 0
    )
    if linked_count > 0:
        raise AppException(
            message=f"Não é possível excluir esta igreja pois existem {linked_count} legendário(s) vinculado(s).",
            status_code=422,
            code="IGREJA_HAS_LINKED_PEOPLE",
        )

    await session.delete(igreja)
    await session.flush()
    return {
        "message": "Igreja excluída com sucesso!",
        "igrejas": await list_igrejas_catalog(session, workspace_id),
    }


async def list_igreja_legendarios(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    igreja_id: uuid.UUID,
) -> dict[str, Any]:
    catalog = await list_igrejas_catalog(session, workspace_id)
    igreja_item = next((item for item in catalog if item["id"] == str(igreja_id)), None)
    if not igreja_item:
        raise NotFoundException(message="Igreja não encontrada.")

    rows = (
        await session.execute(
            select(PessoasPerson, LegendarioProfile)
            .join(LegendarioProfile, LegendarioProfile.person_id == PessoasPerson.id)
            .where(
                PessoasPerson.workspace_id == workspace_id,
                PessoasPerson.is_trashed.is_(False),
                LegendarioProfile.igreja_id == igreja_id,
            )
            .order_by(PessoasPerson.name.asc())
        )
    ).all()

    legendarios = [
        {
            "id": str(person.id),
            "slug": person.slug,
            "name": person.name,
            "role": profile.papel,
            "avatar": profile.avatar_url,
            "userdata": {
                "numero_id": profile.numero_id,
                "igreja_id": str(profile.igreja_id) if profile.igreja_id else None,
                "igreja": profile.igreja,
                "telefone": person.ct_mobile_phone,
            },
        }
        for person, profile in rows
    ]
    return {"igreja": igreja_item, "legendarios": legendarios}


async def attach_igreja_legendarios(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    igreja_id: uuid.UUID,
    person_ids: list[uuid.UUID],
) -> dict[str, Any]:
    igreja = (
        await session.execute(
            select(LegendarioIgreja).where(
                LegendarioIgreja.workspace_id == workspace_id,
                LegendarioIgreja.id == igreja_id,
            )
        )
    ).scalar_one_or_none()
    if not igreja:
        raise NotFoundException(message="Igreja não encontrada.")

    people = (
        await session.execute(
            select(PessoasPerson).where(
                PessoasPerson.workspace_id == workspace_id,
                PessoasPerson.is_trashed.is_(False),
                PessoasPerson.id.in_(person_ids),
            )
        )
    ).scalars().all()
    if not people:
        raise AppException(message="Nenhum legendário ativo encontrado.", status_code=422, code="NO_VALID_PEOPLE")

    linked = 0
    transferred = 0
    for person in people:
        prof = (
            await session.execute(
                select(LegendarioProfile).where(
                    LegendarioProfile.workspace_id == workspace_id,
                    LegendarioProfile.person_id == person.id,
                )
            )
        ).scalar_one_or_none()
        if prof:
            if prof.igreja_id == igreja.id:
                continue
            if prof.igreja_id is not None:
                transferred += 1
            prof.igreja_id = igreja.id
            prof.igreja = igreja.nome
        else:
            session.add(
                LegendarioProfile(
                    workspace_id=workspace_id,
                    person_id=person.id,
                    papel="senderista",
                    igreja_id=igreja.id,
                    igreja=igreja.nome,
                )
            )
            await ensure_person_in_legendarios_group(session, workspace_id, person.id)
        linked += 1
    await session.flush()

    res = await list_igreja_legendarios(session, workspace_id, igreja.id)
    return {
        "message": f"{linked} legendário(s) vinculado(s) à igreja com sucesso!",
        "linked_count": linked,
        "transferred_count": transferred,
        "igreja": res["igreja"],
        "legendarios": res["legendarios"],
        "igrejas": await list_igrejas_catalog(session, workspace_id),
    }


async def detach_igreja_legendario(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    igreja_id: uuid.UUID,
    person_id: uuid.UUID,
) -> dict[str, Any]:
    prof = (
        await session.execute(
            select(LegendarioProfile).where(
                LegendarioProfile.workspace_id == workspace_id,
                LegendarioProfile.person_id == person_id,
                LegendarioProfile.igreja_id == igreja_id,
            )
        )
    ).scalar_one_or_none()
    if not prof:
        raise AppException(
            message="Este legendário não está vinculado a esta igreja.",
            status_code=422,
            code="NOT_LINKED_TO_IGREJA",
        )
    prof.igreja_id = None
    prof.igreja = None
    await session.flush()

    res = await list_igreja_legendarios(session, workspace_id, igreja_id)
    return {
        "message": "Vínculo com a igreja removido com sucesso!",
        "igreja": res["igreja"],
        "legendarios": res["legendarios"],
        "igrejas": await list_igrejas_catalog(session, workspace_id),
    }


async def list_setores_catalog(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[dict[str, Any]]:
    setores = (
        await session.execute(
            select(LegendarioSetor)
            .where(LegendarioSetor.workspace_id == workspace_id)
            .order_by(LegendarioSetor.nome.asc())
        )
    ).scalars().all()

    counts_rows = (
        await session.execute(
            select(
                LegendarioServo.setor_id,
                func.count(LegendarioServo.id),
                func.count(func.distinct(LegendarioServo.person_id)),
            )
            .where(
                LegendarioServo.workspace_id == workspace_id,
                LegendarioServo.setor_id.is_not(None),
            )
            .group_by(LegendarioServo.setor_id)
        )
    ).all()
    atuacoes_map: dict[uuid.UUID, int] = {r[0]: int(r[1]) for r in counts_rows if r[0] is not None}
    servos_map: dict[uuid.UUID, int] = {r[0]: int(r[2]) for r in counts_rows if r[0] is not None}

    img_ids = {s.imagem_id for s in setores if s.imagem_id is not None}
    imgs_map: dict[uuid.UUID, StoredFile] = {}
    if img_ids:
        frows = (
            await session.execute(select(StoredFile).where(StoredFile.id.in_(img_ids)))
        ).scalars().all()
        imgs_map = {f.id: f for f in frows}

    result: list[dict[str, Any]] = []
    for s in setores:
        img = imgs_map.get(s.imagem_id) if s.imagem_id else None
        result.append(
            {
                "id": str(s.id),
                "nome": s.nome,
                "nome_normalizado": s.nome_normalizado,
                "imagem_id": str(s.imagem_id) if s.imagem_id else None,
                "imagem_url": build_download_url(img.id, img.checksum_sha256) if img else None,
                "atuacoes_count": atuacoes_map.get(s.id, 0),
                "servos_count": servos_map.get(s.id, 0),
            }
        )
    return result


async def find_or_create_setor_by_nome(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    nome: str,
) -> LegendarioSetor:
    clean_nome = clean_display_name(nome)
    norm = strip_accents_lower(clean_nome)
    if not clean_nome or not norm:
        raise AppException(message="Informe um nome válido para o setor.", status_code=422, code="INVALID_SETOR_NAME")

    existing = (
        await session.execute(
            select(LegendarioSetor).where(
                LegendarioSetor.workspace_id == workspace_id,
                LegendarioSetor.nome_normalizado == norm,
            )
        )
    ).scalar_one_or_none()
    if existing:
        return existing

    setor = LegendarioSetor(
        workspace_id=workspace_id,
        nome=clean_nome,
        nome_normalizado=norm,
    )
    session.add(setor)
    await session.flush()
    return setor


async def create_setor(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: SetorCreateRequest,
) -> dict[str, Any]:
    clean_nome = clean_display_name(req.nome)
    norm = strip_accents_lower(clean_nome)
    if not clean_nome or not norm:
        raise AppException(message="Informe um nome válido para o setor.", status_code=422, code="INVALID_SETOR_NAME")

    dup = (
        await session.execute(
            select(LegendarioSetor).where(
                LegendarioSetor.workspace_id == workspace_id,
                LegendarioSetor.nome_normalizado == norm,
            )
        )
    ).scalar_one_or_none()
    if dup:
        raise AppException(
            message=f'Já existe um setor cadastrado com nome equivalente ("{dup.nome}").',
            status_code=422,
            code="DUPLICATE_SETOR",
        )

    setor = LegendarioSetor(workspace_id=workspace_id, nome=clean_nome, nome_normalizado=norm)
    session.add(setor)
    await session.flush()
    catalog = await list_setores_catalog(session, workspace_id)
    created = next((item for item in catalog if item["id"] == str(setor.id)), None)
    return {"message": "Setor cadastrado com sucesso!", "setor": created, "setores": catalog}


async def update_setor(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    setor_id: uuid.UUID,
    req: SetorUpdateRequest,
) -> dict[str, Any]:
    setor = (
        await session.execute(
            select(LegendarioSetor).where(
                LegendarioSetor.workspace_id == workspace_id,
                LegendarioSetor.id == setor_id,
            )
        )
    ).scalar_one_or_none()
    if not setor:
        raise NotFoundException(message="Setor não encontrado.")

    clean_nome = clean_display_name(req.nome)
    norm = strip_accents_lower(clean_nome)
    if not clean_nome or not norm:
        raise AppException(message="Informe um nome válido para o setor.", status_code=422, code="INVALID_SETOR_NAME")

    dup = (
        await session.execute(
            select(LegendarioSetor).where(
                LegendarioSetor.workspace_id == workspace_id,
                LegendarioSetor.nome_normalizado == norm,
                LegendarioSetor.id != setor.id,
            )
        )
    ).scalar_one_or_none()
    if dup:
        raise AppException(
            message=f'Já existe outro setor cadastrado com nome equivalente ("{dup.nome}"). Use Mesclar para unificá-los.',
            status_code=422,
            code="DUPLICATE_SETOR",
        )

    setor.nome = clean_nome
    setor.nome_normalizado = norm
    await session.flush()
    catalog = await list_setores_catalog(session, workspace_id)
    updated = next((item for item in catalog if item["id"] == str(setor.id)), None)
    return {"message": "Setor atualizado com sucesso!", "setor": updated, "setores": catalog}


async def merge_setores(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: SetorMergeRequest,
) -> dict[str, Any]:
    target = (
        await session.execute(
            select(LegendarioSetor).where(
                LegendarioSetor.workspace_id == workspace_id,
                LegendarioSetor.id == req.target_id,
            )
        )
    ).scalar_one_or_none()
    if not target:
        raise AppException(message="Setor de destino não encontrado.", status_code=422, code="TARGET_NOT_FOUND")

    source_ids = list(dict.fromkeys(req.source_ids))
    if target.id in source_ids:
        raise AppException(
            message="O setor de destino não pode estar na lista de setores de origem.",
            status_code=422,
            code="INVALID_MERGE_TARGET",
        )

    sources = (
        await session.execute(
            select(LegendarioSetor).where(
                LegendarioSetor.workspace_id == workspace_id,
                LegendarioSetor.id.in_(source_ids),
            )
        )
    ).scalars().all()
    if len(sources) != len(source_ids):
        raise AppException(
            message="Um ou mais setores selecionados não foram encontrados neste workspace.",
            status_code=422,
            code="SOURCE_NOT_FOUND",
        )

    res = await session.execute(
        update(LegendarioServo)
        .where(
            LegendarioServo.workspace_id == workspace_id,
            LegendarioServo.setor_id.in_(source_ids),
        )
        .values(setor_id=target.id)
    )
    merged_count = int(cast(CursorResult[Any], res).rowcount or 0)
    for src in sources:
        await session.delete(src)
    await session.flush()

    catalog = await list_setores_catalog(session, workspace_id)
    target_item = next((item for item in catalog if item["id"] == str(target.id)), None)
    return {
        "message": (
            f'Setor mesclado em "{target.nome}" com sucesso!'
            if len(sources) == 1
            else f'{len(sources)} setores mesclados em "{target.nome}" com sucesso!'
        ),
        "target": target_item,
        "merged_records_count": merged_count,
        "removed_sectors_count": len(sources),
        "setores": catalog,
    }


async def delete_setor(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    setor_id: uuid.UUID,
) -> dict[str, Any]:
    setor = (
        await session.execute(
            select(LegendarioSetor).where(
                LegendarioSetor.workspace_id == workspace_id,
                LegendarioSetor.id == setor_id,
            )
        )
    ).scalar_one_or_none()
    if not setor:
        raise NotFoundException(message="Setor não encontrado.")

    linked = int(
        (
            await session.execute(
                select(func.count(LegendarioServo.id)).where(
                    LegendarioServo.workspace_id == workspace_id,
                    LegendarioServo.setor_id == setor.id,
                )
            )
        ).scalar_one()
        or 0
    )
    if linked > 0:
        raise AppException(
            message=f"Não é possível excluir este setor pois existem {linked} registro(s) de atuação vinculados.",
            status_code=422,
            code="SETOR_HAS_LINKED_RECORDS",
        )

    await session.delete(setor)
    await session.flush()
    return {"message": "Setor excluído com sucesso!", "setores": await list_setores_catalog(session, workspace_id)}


async def _resolve_effective_base_id(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    base_id: uuid.UUID | None,
) -> uuid.UUID:
    if base_id is not None:
        return base_id
    found = (
        await session.execute(
            select(LegendarioBase.id)
            .where(LegendarioBase.workspace_id == workspace_id)
            .order_by(LegendarioBase.is_default.desc(), LegendarioBase.created_at.asc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if found is None:
        raise AppException("Base Legendários não encontrada.", status_code=404, code="BASE_NOT_FOUND")
    return found


async def get_dashboard_modules_visibility(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, bool]:
    defaults: dict[str, bool] = {
        item["key"]: True if item["locked"] else bool(item["default"])
        for item in DASHBOARD_MODULES_CATALOG
    }
    stmt = select(LegendarioConfiguracao).where(
        LegendarioConfiguracao.workspace_id == workspace_id,
        LegendarioConfiguracao.chave == CONFIG_DASHBOARD_MODULES_KEY,
    )
    if base_id is not None:
        stmt = stmt.where(LegendarioConfiguracao.base_id == base_id)
    row = (await session.execute(stmt.limit(1))).scalar_one_or_none()
    if row and isinstance(row.valor_json, dict):
        for key in defaults:
            if key == "configuracoes":
                defaults[key] = True
            elif key in row.valor_json:
                defaults[key] = bool(row.valor_json[key])
    return defaults


async def update_dashboard_modules_visibility(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    incoming: dict[str, bool],
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    effective_base_id = await _resolve_effective_base_id(session, workspace_id, base_id)
    current = await get_dashboard_modules_visibility(
        session, workspace_id, base_id=effective_base_id
    )
    for item in DASHBOARD_MODULES_CATALOG:
        k = item["key"]
        if item["locked"]:
            current[k] = True
        elif k in incoming:
            current[k] = bool(incoming[k])

    row = (
        await session.execute(
            select(LegendarioConfiguracao).where(
                LegendarioConfiguracao.workspace_id == workspace_id,
                LegendarioConfiguracao.base_id == effective_base_id,
                LegendarioConfiguracao.chave == CONFIG_DASHBOARD_MODULES_KEY,
            )
        )
    ).scalar_one_or_none()
    if row:
        row.valor_json = current
    else:
        session.add(
            LegendarioConfiguracao(
                workspace_id=workspace_id,
                base_id=effective_base_id,
                chave=CONFIG_DASHBOARD_MODULES_KEY,
                valor_json=current,
            )
        )
    await session.flush()

    return {
        "message": "Botões do painel atualizados com sucesso!",
        "dashboardModules": current,
        "dashboardModulesCatalog": [
            {
                **item,
                "enabled": True if item["locked"] else current.get(item["key"], bool(item["default"])),
            }
            for item in DASHBOARD_MODULES_CATALOG
        ],
    }


async def get_configuracoes_payload(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    visibility = await get_dashboard_modules_visibility(session, workspace_id, base_id=base_id)
    return {
        "dashboardModules": visibility,
        "dashboardModulesCatalog": [
            {
                **item,
                "enabled": True if item["locked"] else visibility.get(item["key"], bool(item["default"])),
            }
            for item in DASHBOARD_MODULES_CATALOG
        ],
        "galeriaImagens": await list_galeria_imagens(session, workspace_id),
        "igrejas": await list_igrejas_catalog(session, workspace_id),
        "setores": await list_setores_catalog(session, workspace_id),
    }


def serialize_stored_file_for_gallery(f: StoredFile) -> dict[str, Any]:
    meta_title = (f.metadata_json or {}).get("title") if isinstance(f.metadata_json, dict) else None
    return {
        "id": str(f.id),
        "code": f.code,
        "title": str(meta_title or f.description or f.filename),
        "description": f.description,
        "filename": f.filename,
        "content_type": f.content_type,
        "file_size_bytes": f.file_size_bytes,
        "width": f.width,
        "height": f.height,
        "url": build_download_url(f.id, f.checksum_sha256),
        "thumbnail_url": build_thumbnail_url(f),
        "created_at": f.created_at.isoformat() if f.created_at else None,
    }


async def list_galeria_imagens(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[dict[str, Any]]:
    files = (
        await session.execute(
            select(StoredFile)
            .where(
                StoredFile.workspace_id == workspace_id,
                StoredFile.is_trashed.is_(False),
                StoredFile.entity_type == "legendarios_galeria",
            )
            .order_by(StoredFile.created_at.desc())
        )
    ).scalars().all()
    return [serialize_stored_file_for_gallery(f) for f in files]


async def upload_galeria_imagem(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    filename: str,
    content_type: str,
    data: bytes,
    title: str | None = None,
    description: str | None = None,
) -> dict[str, Any]:
    stored = await upload_workspace_file(
        session=session,
        workspace_id=workspace_id,
        user_id=user_id,
        filename=filename,
        content_type=content_type or "image/png",
        data=data,
        is_public=True,
        entity_type="legendarios_galeria",
        entity_id=str(workspace_id),
        category="galeria",
        description=description or title or filename,
        deduplicate_module_checksum=False,
    )
    if title:
        meta = dict(stored.metadata_json or {})
        meta["title"] = title.strip()[:180]
        stored.metadata_json = meta
        await session.flush()
    return {
        "message": "Imagem adicionada à galeria com sucesso!",
        "imagem": serialize_stored_file_for_gallery(stored),
    }


async def update_galeria_imagem(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    req: GaleriaItemUpdateRequest,
) -> dict[str, Any]:
    stored = await get_stored_file(session, file_id)
    if stored.workspace_id != workspace_id or stored.is_trashed:
        raise NotFoundException(message="Imagem não encontrada na galeria.")
    if req.title is not None:
        meta = dict(stored.metadata_json or {})
        meta["title"] = req.title.strip()[:180]
        stored.metadata_json = meta
    if req.description is not None:
        stored.description = req.description.strip()[:500]
    await session.flush()
    return {
        "message": "Imagem atualizada com sucesso!",
        "imagem": serialize_stored_file_for_gallery(stored),
    }


async def delete_galeria_imagem(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
    member: WorkspaceMember | None,
    user_id: uuid.UUID,
    user: User | None = None,
) -> dict[str, Any]:
    # Limpa eventuais referências diretas nas tabelas do domínio antes de remover
    await session.execute(
        update(LegendarioEvento)
        .where(LegendarioEvento.workspace_id == workspace_id, LegendarioEvento.imagem_id == file_id)
        .values(imagem_id=None)
    )
    await session.execute(
        update(LegendarioEvento)
        .where(LegendarioEvento.workspace_id == workspace_id, LegendarioEvento.patch_servico_imagem_id == file_id)
        .values(patch_servico_imagem_id=None)
    )
    await session.execute(
        update(LegendarioSetor)
        .where(LegendarioSetor.workspace_id == workspace_id, LegendarioSetor.imagem_id == file_id)
        .values(imagem_id=None)
    )
    from src.slices.legendarios.models import LegendarioPatch

    await session.execute(
        update(LegendarioPatch)
        .where(LegendarioPatch.workspace_id == workspace_id, LegendarioPatch.imagem_id == file_id)
        .values(imagem_id=None)
    )
    await session.flush()

    await delete_workspace_file(
        session=session,
        workspace_id=workspace_id,
        file_id=file_id,
        user=user,
        membership=member,
        force_purge=True,
    )
    return {"message": "Imagem excluída da galeria com sucesso!"}


async def get_galeria_file_download(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_id: uuid.UUID,
) -> StoredFile:
    stored = await get_stored_file(session, file_id)
    if stored.workspace_id != workspace_id or stored.is_trashed:
        raise NotFoundException(message="Imagem não encontrada na galeria.")
    return stored


def parse_optional_uuid(raw: str | uuid.UUID | None) -> uuid.UUID | None:
    return parse_uuid_or_none(raw)
