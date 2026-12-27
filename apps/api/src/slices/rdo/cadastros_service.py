from __future__ import annotations

import re
import secrets
import uuid
from collections import defaultdict
from collections.abc import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import AppException, NotFoundException
from src.core.security import get_password_hash
from src.core.slugs import generate_unique_slug, slugify_kebab
from src.slices.auth.models import User
from src.slices.pessoas.models import PessoasGroup, PessoasPerson, PessoasPersonGroupLink
from src.slices.rdo.deps import RDO_ALLOWED_MODULE, STAFF_PERFIS, RdoActorContext, normalize_br_phone_key
from src.slices.rdo.models import (
    RdoDiario,
    RdoEvidencia,
    RdoKitFusao,
    RdoKitFusaoMaterial,
    RdoKitFusaoServico,
    RdoKitLancamento,
    RdoKitLancamentoMaterial,
    RdoKitLancamentoServico,
    RdoLoteCabo,
    RdoMaterialGrade,
    RdoMaterialMestre,
    RdoMensal,
    RdoObra,
    RdoPessoaObra,
    RdoPessoaObraGrupo,
    RdoProjetoElemento,
    RdoServicoGrade,
    RdoServicoGradeMaterial,
    RdoServicoMestre,
    RdoTipoCabo,
    RdoTipoCaboMaterial,
    RdoUserProfile,
)
from src.slices.rdo.schemas import (
    RdoDeleteResponse,
    RdoKitFusaoCreate,
    RdoKitFusaoMaterialInput,
    RdoKitFusaoMaterialRead,
    RdoKitFusaoRead,
    RdoKitFusaoServicoInput,
    RdoKitFusaoServicoRead,
    RdoKitFusaoUpdate,
    RdoKitLancamentoCreate,
    RdoKitLancamentoMaterialInput,
    RdoKitLancamentoMaterialRead,
    RdoKitLancamentoRead,
    RdoKitLancamentoServicoInput,
    RdoKitLancamentoServicoRead,
    RdoKitLancamentoUpdate,
    RdoLoteCaboCreate,
    RdoLoteCaboRead,
    RdoLoteCaboUpdate,
    RdoMaterialGradeCreate,
    RdoMaterialGradeRead,
    RdoMaterialGradeUpdate,
    RdoMaterialMestreCreate,
    RdoMaterialMestreRead,
    RdoMaterialMestreUpdate,
    RdoObraCreate,
    RdoObraMesDisponivel,
    RdoObraRead,
    RdoObraUpdate,
    RdoPessoaCreate,
    RdoPessoaGrupoCreate,
    RdoPessoaGrupoItem,
    RdoPessoaObraItem,
    RdoPessoaRead,
    RdoPessoaUpdate,
    RdoServicoGradeCreate,
    RdoServicoGradeMaterialInput,
    RdoServicoGradeMaterialRead,
    RdoServicoGradeRead,
    RdoServicoGradeUpdate,
    RdoServicoMestreCreate,
    RdoServicoMestreRead,
    RdoServicoMestreUpdate,
    RdoTipoCaboCreate,
    RdoTipoCaboMaterialInput,
    RdoTipoCaboMaterialRead,
    RdoTipoCaboRead,
    RdoTipoCaboUpdate,
    RdoUsuarioCreate,
    RdoUsuarioRead,
    RdoUsuarioUpdate,
    RdoWhatsappGrupoOption,
)
from src.slices.rdo.trecho_sync import propagar_bobina
from src.slices.whatsapp.models import WhatsAppConversation, WhatsAppInstance
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

try:
    from src.slices.conversa.models import ConversaWhatsAppGroup as _ConversaWhatsAppGroup
except ModuleNotFoundError:  # pragma: no cover - quando conversa é podada
    _ConversaWhatsAppGroup = None  # type: ignore[assignment,misc]

PRESTADORES_RDO_GROUP_NAME = "PRESTADORES RDO"
VALID_SECOES_GRUPO = frozenset({"fusao", "lancamento"})
CONCILIADO_STATUSES = frozenset({"aprovado", "conciliado", "conferido"})
REPROVADO_STATUSES = frozenset({"reprovado", "recusado"})
PRICE_FIELDS = (
    "preco_cto",
    "preco_sp",
    "preco_lr",
    "preco_fusao",
    "preco_metro_lancamento",
)

_MESES_PT: dict[int, str] = {
    1: "Jan",
    2: "Fev",
    3: "Mar",
    4: "Abr",
    5: "Mai",
    6: "Jun",
    7: "Jul",
    8: "Ago",
    9: "Set",
    10: "Out",
    11: "Nov",
    12: "Dez",
}


def _clean_opt_str(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _clean_req_str(value: str, field_label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise AppException(
            message=f"O campo '{field_label}' não pode ficar vazio.",
            status_code=400,
            code="RDO_EMPTY_FIELD",
        )
    return cleaned


def _format_mes_label(ano: int, mes: int) -> str:
    abrev = _MESES_PT.get(mes, f"{mes:02d}")
    return f"{abrev}/{ano}"


def _parse_year_month(raw_date: str | None) -> tuple[int, int] | None:
    if not raw_date:
        return None
    clean = raw_date.strip()
    if len(clean) < 7 or clean[4] != "-":
        return None
    try:
        ano = int(clean[0:4])
        mes = int(clean[5:7])
    except ValueError:
        return None
    if 1900 <= ano <= 2100 and 1 <= mes <= 12:
        return ano, mes
    return None


def _validate_non_negative_price(field_name: str, value: float | None) -> float | None:
    if value is None:
        return None
    if value < 0:
        raise AppException(
            message=f"Tarifa '{field_name}' não pode ser negativa.",
            status_code=400,
            code="RDO_INVALID_PRICE",
        )
    return float(value)


def _validate_non_negative_qty(field_name: str, value: float) -> float:
    if value < 0:
        raise AppException(
            message=f"O campo '{field_name}' não pode ser negativo.",
            status_code=400,
            code="RDO_INVALID_QUANTITY",
        )
    return float(value)


async def _load_materiais_mestre_map(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> tuple[dict[uuid.UUID, RdoMaterialMestre], dict[str, RdoMaterialMestre]]:
    rows = (
        await session.execute(
            select(RdoMaterialMestre).where(RdoMaterialMestre.workspace_id == workspace_id)
        )
    ).scalars().all()
    by_id = {item.id: item for item in rows}
    by_sap = {item.codigo_sap.strip().upper(): item for item in rows}
    return by_id, by_sap


async def _load_servicos_mestre_map(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> tuple[dict[uuid.UUID, RdoServicoMestre], dict[str, RdoServicoMestre]]:
    rows = (
        await session.execute(
            select(RdoServicoMestre).where(RdoServicoMestre.workspace_id == workspace_id)
        )
    ).scalars().all()
    by_id = {item.id: item for item in rows}
    by_lpu = {item.codigo_lpu.strip().upper(): item for item in rows}
    return by_id, by_lpu


def _resolve_material_mestre(
    codigo_sap: str,
    explicit_id: uuid.UUID | None,
    by_id: dict[uuid.UUID, RdoMaterialMestre],
    by_sap: dict[str, RdoMaterialMestre],
) -> RdoMaterialMestre | None:
    if explicit_id is not None and explicit_id in by_id:
        return by_id[explicit_id]
    return by_sap.get(codigo_sap.strip().upper())


def _resolve_servico_mestre(
    codigo_lpu: str | None,
    explicit_id: uuid.UUID | None,
    by_id: dict[uuid.UUID, RdoServicoMestre],
    by_lpu: dict[str, RdoServicoMestre],
) -> RdoServicoMestre | None:
    if explicit_id is not None and explicit_id in by_id:
        return by_id[explicit_id]
    if codigo_lpu:
        return by_lpu.get(codigo_lpu.strip().upper())
    return None


# =============================================================================
# 1. OBRAS
# =============================================================================


async def _build_obras_read(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obras: Sequence[RdoObra],
) -> list[RdoObraRead]:
    if not obras:
        return []

    obra_ids = [o.id for o in obras]

    # Contagem de dias RDO
    dias_rows = (
        await session.execute(
            select(RdoDiario.obra_id, func.count(RdoDiario.id))
            .where(
                RdoDiario.workspace_id == workspace_id,
                RdoDiario.obra_id.in_(obra_ids),
            )
            .group_by(RdoDiario.obra_id)
        )
    ).all()
    dias_count: dict[uuid.UUID, int] = {row[0]: int(row[1]) for row in dias_rows}

    # Contagem de elementos (total, conciliados, reprovados)
    elem_rows = (
        await session.execute(
            select(RdoProjetoElemento.obra_id, RdoProjetoElemento.status_conferencia).where(
                RdoProjetoElemento.workspace_id == workspace_id,
                RdoProjetoElemento.obra_id.in_(obra_ids),
            )
        )
    ).all()
    elem_total: dict[uuid.UUID, int] = defaultdict(int)
    elem_conciliados: dict[uuid.UUID, int] = defaultdict(int)
    elem_reprovados: dict[uuid.UUID, int] = defaultdict(int)
    for oid, status_conf in elem_rows:
        elem_total[oid] += 1
        norm_status = (status_conf or "").strip().lower()
        if norm_status in CONCILIADO_STATUSES:
            elem_conciliados[oid] += 1
        elif norm_status in REPROVADO_STATUSES:
            elem_reprovados[oid] += 1

    # Contagem de evidências ativas (não excluídas)
    evid_rows = (
        await session.execute(
            select(RdoEvidencia.obra_id, func.count(RdoEvidencia.id))
            .where(
                RdoEvidencia.workspace_id == workspace_id,
                RdoEvidencia.obra_id.in_(obra_ids),
                RdoEvidencia.excluida.is_(False),
            )
            .group_by(RdoEvidencia.obra_id)
        )
    ).all()
    evid_count: dict[uuid.UUID, int] = {row[0]: int(row[1]) for row in evid_rows}

    # Meses disponíveis (de RdoMensal + datas de RdoDiario)
    meses_by_obra: dict[uuid.UUID, set[tuple[int, int]]] = defaultdict(set)
    mensais_rows = (
        await session.execute(
            select(RdoMensal.obra_id, RdoMensal.ano, RdoMensal.mes).where(
                RdoMensal.workspace_id == workspace_id,
                RdoMensal.obra_id.in_(obra_ids),
            )
        )
    ).all()
    for oid, ano, mes in mensais_rows:
        if 1900 <= int(ano) <= 2100 and 1 <= int(mes) <= 12:
            meses_by_obra[oid].add((int(ano), int(mes)))

    diario_dates_rows = (
        await session.execute(
            select(RdoDiario.obra_id, RdoDiario.data)
            .where(
                RdoDiario.workspace_id == workspace_id,
                RdoDiario.obra_id.in_(obra_ids),
                RdoDiario.data.is_not(None),
            )
            .distinct()
        )
    ).all()
    for oid, raw_dt in diario_dates_rows:
        parsed = _parse_year_month(raw_dt)
        if parsed is not None:
            meses_by_obra[oid].add(parsed)

    result: list[RdoObraRead] = []
    for obra in obras:
        sorted_meses = sorted(meses_by_obra.get(obra.id, set()), key=lambda pair: (-pair[0], -pair[1]))
        result.append(
            RdoObraRead(
                id=obra.id,
                nome=obra.nome,
                slug=obra.slug,
                codigo_projeto=obra.codigo_projeto,
                eps=obra.eps,
                codigo_deposito=obra.codigo_deposito,
                ticket_padrao=obra.ticket_padrao,
                ativa=obra.ativa,
                data_inicio=obra.data_inicio,
                data_inicio_manual=obra.data_inicio_manual,
                data_termino=obra.data_termino,
                total_dias_rdo=dias_count.get(obra.id, 0),
                total_elementos=elem_total.get(obra.id, 0),
                total_elementos_conciliados=elem_conciliados.get(obra.id, 0),
                total_elementos_reprovados=elem_reprovados.get(obra.id, 0),
                total_evidencias=evid_count.get(obra.id, 0),
                meses_disponiveis=[
                    RdoObraMesDisponivel(ano=a, mes=m, label=_format_mes_label(a, m))
                    for a, m in sorted_meses
                ],
            )
        )
    return result


async def list_obras(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    ativa: bool | None = None,
) -> list[RdoObraRead]:
    stmt = select(RdoObra).where(RdoObra.workspace_id == workspace_id)
    if ativa is not None:
        stmt = stmt.where(RdoObra.ativa.is_(ativa))
    obras = (await session.execute(stmt.order_by(RdoObra.nome.asc()))).scalars().all()
    return await _build_obras_read(session, workspace_id, obras)


_OBRA_SLUG_RE = re.compile(r"^[a-z0-9]{2,6}$")


async def _normalize_obra_slug(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    raw: str | None,
    *,
    exclude_id: uuid.UUID | None = None,
) -> str | None:
    """Valida o slug da obra (^[a-z0-9]{2,6}$) e garante unicidade no workspace."""
    cleaned = _clean_opt_str(raw)
    if cleaned is None:
        return None
    slug = cleaned.lower()
    if not _OBRA_SLUG_RE.match(slug):
        raise AppException(
            message="O slug da obra deve ter de 2 a 6 caracteres: letras minúsculas e números.",
            status_code=400,
            code="RDO_INVALID_OBRA_SLUG",
        )
    stmt = select(RdoObra.id).where(RdoObra.workspace_id == workspace_id, RdoObra.slug == slug)
    if exclude_id is not None:
        stmt = stmt.where(RdoObra.id != exclude_id)
    if (await session.execute(stmt)).first() is not None:
        raise AppException(
            message=f"O slug '{slug}' já está em uso por outra obra.",
            status_code=409,
            code="RDO_DUPLICATE_OBRA_SLUG",
        )
    return slug


async def create_obra(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    body: RdoObraCreate,
) -> RdoObraRead:
    nome = _clean_req_str(body.nome, "nome")
    slug = await _normalize_obra_slug(session, workspace_id, body.slug)
    obra = RdoObra(
        workspace_id=workspace_id,
        nome=nome,
        slug=slug,
        codigo_projeto=_clean_opt_str(body.codigo_projeto),
        eps=_clean_opt_str(body.eps),
        codigo_deposito=_clean_opt_str(body.codigo_deposito),
        ticket_padrao=_clean_opt_str(body.ticket_padrao),
        ativa=body.ativa,
        data_inicio=_clean_opt_str(body.data_inicio),
        data_inicio_manual=body.data_inicio_manual,
        data_termino=_clean_opt_str(body.data_termino),
    )
    session.add(obra)
    await session.flush()
    items = await _build_obras_read(session, workspace_id, [obra])
    return items[0]


async def update_obra(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    body: RdoObraUpdate,
) -> RdoObraRead:
    obra = (
        await session.execute(
            select(RdoObra).where(
                RdoObra.id == obra_id,
                RdoObra.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if obra is None:
        raise NotFoundException(message="Obra RDO não encontrada.")

    fields = body.model_fields_set
    if "nome" in fields and body.nome is not None:
        obra.nome = _clean_req_str(body.nome, "nome")
    if "slug" in fields:
        obra.slug = await _normalize_obra_slug(session, workspace_id, body.slug, exclude_id=obra.id)
    if "codigo_projeto" in fields:
        obra.codigo_projeto = _clean_opt_str(body.codigo_projeto)
    if "eps" in fields:
        obra.eps = _clean_opt_str(body.eps)
    if "codigo_deposito" in fields:
        obra.codigo_deposito = _clean_opt_str(body.codigo_deposito)
    if "ticket_padrao" in fields:
        obra.ticket_padrao = _clean_opt_str(body.ticket_padrao)
    if "ativa" in fields and body.ativa is not None:
        obra.ativa = body.ativa
    if "data_inicio" in fields:
        obra.data_inicio = _clean_opt_str(body.data_inicio)
    if "data_inicio_manual" in fields and body.data_inicio_manual is not None:
        obra.data_inicio_manual = body.data_inicio_manual
    if "data_termino" in fields:
        obra.data_termino = _clean_opt_str(body.data_termino)

    await session.flush()
    items = await _build_obras_read(session, workspace_id, [obra])
    return items[0]


async def delete_obra(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
) -> RdoDeleteResponse:
    obra = (
        await session.execute(
            select(RdoObra).where(
                RdoObra.id == obra_id,
                RdoObra.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if obra is None:
        raise NotFoundException(message="Obra RDO não encontrada.")

    obra.ativa = False
    await session.flush()
    return RdoDeleteResponse(ok=True, id=obra.id, ativa=False)


# =============================================================================
# 2. MATERIAIS MESTRE
# =============================================================================


def _to_material_mestre_read(item: RdoMaterialMestre) -> RdoMaterialMestreRead:
    return RdoMaterialMestreRead(
        id=item.id,
        codigo_sap=item.codigo_sap,
        descricao=item.descricao,
        unidade=item.unidade,
        ativo=item.ativo,
        suprimentos_material_id=item.suprimentos_material_id,
    )


async def list_materiais_mestre(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    q: str | None = None,
    ativo: bool | None = None,
) -> list[RdoMaterialMestreRead]:
    stmt = select(RdoMaterialMestre).where(RdoMaterialMestre.workspace_id == workspace_id)
    if ativo is not None:
        stmt = stmt.where(RdoMaterialMestre.ativo.is_(ativo))
    clean_q = (q or "").strip()
    if clean_q:
        pattern = f"%{clean_q}%"
        stmt = stmt.where(
            or_(
                RdoMaterialMestre.codigo_sap.ilike(pattern),
                RdoMaterialMestre.descricao.ilike(pattern),
            )
        )
    rows = (await session.execute(stmt.order_by(RdoMaterialMestre.codigo_sap.asc()))).scalars().all()
    return [_to_material_mestre_read(item) for item in rows]


async def create_material_mestre(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    body: RdoMaterialMestreCreate,
) -> RdoMaterialMestreRead:
    codigo_sap = _clean_req_str(body.codigo_sap, "codigo_sap")
    descricao = _clean_req_str(body.descricao, "descricao")
    unidade = _clean_req_str(body.unidade, "unidade")

    existing = (
        await session.execute(
            select(RdoMaterialMestre.id).where(
                RdoMaterialMestre.workspace_id == workspace_id,
                func.lower(RdoMaterialMestre.codigo_sap) == codigo_sap.lower(),
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise AppException(
            message=f"Já existe material mestre com código SAP '{codigo_sap}'.",
            status_code=409,
            code="RDO_MATERIAL_SAP_DUPLICATE",
        )

    item = RdoMaterialMestre(
        workspace_id=workspace_id,
        codigo_sap=codigo_sap,
        descricao=descricao,
        unidade=unidade,
        ativo=body.ativo,
        suprimentos_material_id=body.suprimentos_material_id,
    )
    session.add(item)
    await session.flush()
    return _to_material_mestre_read(item)


async def update_material_mestre(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
    body: RdoMaterialMestreUpdate,
) -> RdoMaterialMestreRead:
    item = (
        await session.execute(
            select(RdoMaterialMestre).where(
                RdoMaterialMestre.id == item_id,
                RdoMaterialMestre.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundException(message="Material mestre não encontrado.")

    fields = body.model_fields_set
    if "codigo_sap" in fields and body.codigo_sap is not None:
        novo_sap = _clean_req_str(body.codigo_sap, "codigo_sap")
        if novo_sap.lower() != item.codigo_sap.lower():
            dup = (
                await session.execute(
                    select(RdoMaterialMestre.id).where(
                        RdoMaterialMestre.workspace_id == workspace_id,
                        func.lower(RdoMaterialMestre.codigo_sap) == novo_sap.lower(),
                        RdoMaterialMestre.id != item.id,
                    )
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise AppException(
                    message=f"Já existe material mestre com código SAP '{novo_sap}'.",
                    status_code=409,
                    code="RDO_MATERIAL_SAP_DUPLICATE",
                )
        item.codigo_sap = novo_sap
    if "descricao" in fields and body.descricao is not None:
        item.descricao = _clean_req_str(body.descricao, "descricao")
    if "unidade" in fields and body.unidade is not None:
        item.unidade = _clean_req_str(body.unidade, "unidade")
    if "ativo" in fields and body.ativo is not None:
        item.ativo = body.ativo
    if "suprimentos_material_id" in fields:
        item.suprimentos_material_id = body.suprimentos_material_id

    await session.flush()
    return _to_material_mestre_read(item)


async def delete_material_mestre(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
) -> RdoDeleteResponse:
    item = (
        await session.execute(
            select(RdoMaterialMestre).where(
                RdoMaterialMestre.id == item_id,
                RdoMaterialMestre.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundException(message="Material mestre não encontrado.")

    await session.delete(item)
    await session.flush()
    return RdoDeleteResponse(ok=True, id=item_id)


# =============================================================================
# 3. SERVIÇOS MESTRE LPU
# =============================================================================


def _to_servico_mestre_read(item: RdoServicoMestre) -> RdoServicoMestreRead:
    return RdoServicoMestreRead(
        id=item.id,
        codigo_lpu=item.codigo_lpu,
        descricao=item.descricao,
        unidade=item.unidade,
        ativo=item.ativo,
        suprimentos_service_id=item.suprimentos_service_id,
    )


async def list_servicos_mestre(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    q: str | None = None,
    ativo: bool | None = None,
) -> list[RdoServicoMestreRead]:
    stmt = select(RdoServicoMestre).where(RdoServicoMestre.workspace_id == workspace_id)
    if ativo is not None:
        stmt = stmt.where(RdoServicoMestre.ativo.is_(ativo))
    clean_q = (q or "").strip()
    if clean_q:
        pattern = f"%{clean_q}%"
        stmt = stmt.where(
            or_(
                RdoServicoMestre.codigo_lpu.ilike(pattern),
                RdoServicoMestre.descricao.ilike(pattern),
            )
        )
    rows = (await session.execute(stmt.order_by(RdoServicoMestre.codigo_lpu.asc()))).scalars().all()
    return [_to_servico_mestre_read(item) for item in rows]


async def create_servico_mestre(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    body: RdoServicoMestreCreate,
) -> RdoServicoMestreRead:
    codigo_lpu = _clean_req_str(body.codigo_lpu, "codigo_lpu")
    descricao = _clean_req_str(body.descricao, "descricao")
    unidade = _clean_req_str(body.unidade, "unidade")

    existing = (
        await session.execute(
            select(RdoServicoMestre.id).where(
                RdoServicoMestre.workspace_id == workspace_id,
                func.lower(RdoServicoMestre.codigo_lpu) == codigo_lpu.lower(),
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise AppException(
            message=f"Já existe serviço mestre com código LPU '{codigo_lpu}'.",
            status_code=409,
            code="RDO_SERVICO_LPU_DUPLICATE",
        )

    item = RdoServicoMestre(
        workspace_id=workspace_id,
        codigo_lpu=codigo_lpu,
        descricao=descricao,
        unidade=unidade,
        ativo=body.ativo,
        suprimentos_service_id=body.suprimentos_service_id,
    )
    session.add(item)
    await session.flush()
    return _to_servico_mestre_read(item)


async def update_servico_mestre(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
    body: RdoServicoMestreUpdate,
) -> RdoServicoMestreRead:
    item = (
        await session.execute(
            select(RdoServicoMestre).where(
                RdoServicoMestre.id == item_id,
                RdoServicoMestre.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundException(message="Serviço mestre LPU não encontrado.")

    fields = body.model_fields_set
    if "codigo_lpu" in fields and body.codigo_lpu is not None:
        novo_lpu = _clean_req_str(body.codigo_lpu, "codigo_lpu")
        if novo_lpu.lower() != item.codigo_lpu.lower():
            dup = (
                await session.execute(
                    select(RdoServicoMestre.id).where(
                        RdoServicoMestre.workspace_id == workspace_id,
                        func.lower(RdoServicoMestre.codigo_lpu) == novo_lpu.lower(),
                        RdoServicoMestre.id != item.id,
                    )
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise AppException(
                    message=f"Já existe serviço mestre com código LPU '{novo_lpu}'.",
                    status_code=409,
                    code="RDO_SERVICO_LPU_DUPLICATE",
                )
        item.codigo_lpu = novo_lpu
    if "descricao" in fields and body.descricao is not None:
        item.descricao = _clean_req_str(body.descricao, "descricao")
    if "unidade" in fields and body.unidade is not None:
        item.unidade = _clean_req_str(body.unidade, "unidade")
    if "ativo" in fields and body.ativo is not None:
        item.ativo = body.ativo
    if "suprimentos_service_id" in fields:
        item.suprimentos_service_id = body.suprimentos_service_id

    await session.flush()
    return _to_servico_mestre_read(item)


async def delete_servico_mestre(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
) -> RdoDeleteResponse:
    item = (
        await session.execute(
            select(RdoServicoMestre).where(
                RdoServicoMestre.id == item_id,
                RdoServicoMestre.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundException(message="Serviço mestre LPU não encontrado.")

    await session.delete(item)
    await session.flush()
    return RdoDeleteResponse(ok=True, id=item_id)


# =============================================================================
# 4. GRADES (MATERIAIS E SERVIÇOS + VÍNCULOS)
# =============================================================================


def _to_material_grade_read(item: RdoMaterialGrade) -> RdoMaterialGradeRead:
    return RdoMaterialGradeRead(
        id=item.id,
        tipo=item.tipo,
        ordem=item.ordem,
        excel_row=item.excel_row,
        col_qtd=item.col_qtd,
        codigo_sap=item.codigo_sap,
        descricao=item.descricao,
        unidade=item.unidade,
        ativo=item.ativo,
        material_mestre_id=item.material_mestre_id,
    )


async def list_materiais_grade(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    tipo: str | None = None,
    ativo: bool | None = None,
) -> list[RdoMaterialGradeRead]:
    stmt = select(RdoMaterialGrade).where(RdoMaterialGrade.workspace_id == workspace_id)
    if tipo:
        stmt = stmt.where(func.lower(RdoMaterialGrade.tipo) == tipo.strip().lower())
    if ativo is not None:
        stmt = stmt.where(RdoMaterialGrade.ativo.is_(ativo))
    rows = (
        await session.execute(
            stmt.order_by(
                RdoMaterialGrade.tipo.asc(),
                RdoMaterialGrade.ordem.asc(),
                RdoMaterialGrade.excel_row.asc(),
            )
        )
    ).scalars().all()
    return [_to_material_grade_read(item) for item in rows]


async def create_material_grade(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    body: RdoMaterialGradeCreate,
) -> RdoMaterialGradeRead:
    tipo = _clean_req_str(body.tipo, "tipo").lower()
    codigo_sap = _clean_req_str(body.codigo_sap, "codigo_sap")
    descricao = _clean_req_str(body.descricao, "descricao")
    unidade = _clean_req_str(body.unidade, "unidade")

    ordem = body.ordem
    if ordem is None:
        max_ordem = (
            await session.execute(
                select(func.coalesce(func.max(RdoMaterialGrade.ordem), 0)).where(
                    RdoMaterialGrade.workspace_id == workspace_id,
                    RdoMaterialGrade.tipo == tipo,
                )
            )
        ).scalar_one()
        ordem = int(max_ordem) + 1

    mat_by_id, mat_by_sap = await _load_materiais_mestre_map(session, workspace_id)
    resolved_mestre = _resolve_material_mestre(codigo_sap, body.material_mestre_id, mat_by_id, mat_by_sap)

    item = RdoMaterialGrade(
        workspace_id=workspace_id,
        tipo=tipo,
        ordem=ordem,
        excel_row=body.excel_row,
        col_qtd=body.col_qtd.strip(),
        codigo_sap=codigo_sap,
        descricao=descricao,
        unidade=unidade,
        ativo=body.ativo,
        material_mestre_id=resolved_mestre.id if resolved_mestre is not None else body.material_mestre_id,
    )
    session.add(item)
    await session.flush()
    return _to_material_grade_read(item)


async def update_material_grade(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
    body: RdoMaterialGradeUpdate,
) -> RdoMaterialGradeRead:
    item = (
        await session.execute(
            select(RdoMaterialGrade).where(
                RdoMaterialGrade.id == item_id,
                RdoMaterialGrade.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundException(message="Item da grade de materiais não encontrado.")

    fields = body.model_fields_set
    if "tipo" in fields and body.tipo is not None:
        item.tipo = _clean_req_str(body.tipo, "tipo").lower()
    if "ordem" in fields and body.ordem is not None:
        item.ordem = body.ordem
    if "excel_row" in fields and body.excel_row is not None:
        item.excel_row = body.excel_row
    if "col_qtd" in fields and body.col_qtd is not None:
        item.col_qtd = body.col_qtd.strip()
    if "codigo_sap" in fields and body.codigo_sap is not None:
        item.codigo_sap = _clean_req_str(body.codigo_sap, "codigo_sap")
    if "descricao" in fields and body.descricao is not None:
        item.descricao = _clean_req_str(body.descricao, "descricao")
    if "unidade" in fields and body.unidade is not None:
        item.unidade = _clean_req_str(body.unidade, "unidade")
    if "ativo" in fields and body.ativo is not None:
        item.ativo = body.ativo
    if "material_mestre_id" in fields:
        item.material_mestre_id = body.material_mestre_id

    await session.flush()
    return _to_material_grade_read(item)


async def delete_material_grade(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
) -> RdoDeleteResponse:
    item = (
        await session.execute(
            select(RdoMaterialGrade).where(
                RdoMaterialGrade.id == item_id,
                RdoMaterialGrade.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundException(message="Item da grade de materiais não encontrado.")

    await session.delete(item)
    await session.flush()
    return RdoDeleteResponse(ok=True, id=item_id)


async def _build_servicos_grade_read(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    servicos: Sequence[RdoServicoGrade],
) -> list[RdoServicoGradeRead]:
    if not servicos:
        return []

    svc_ids = [s.id for s in servicos]
    links = (
        await session.execute(
            select(RdoServicoGradeMaterial)
            .where(
                RdoServicoGradeMaterial.workspace_id == workspace_id,
                RdoServicoGradeMaterial.servico_id.in_(svc_ids),
            )
            .order_by(RdoServicoGradeMaterial.ordem.asc(), RdoServicoGradeMaterial.codigo_sap.asc())
        )
    ).scalars().all()

    mat_by_id, mat_by_sap = await _load_materiais_mestre_map(session, workspace_id)
    links_by_svc: dict[uuid.UUID, list[RdoServicoGradeMaterialRead]] = defaultdict(list)
    for link in links:
        mestre = _resolve_material_mestre(link.codigo_sap, link.material_mestre_id, mat_by_id, mat_by_sap)
        links_by_svc[link.servico_id].append(
            RdoServicoGradeMaterialRead(
                id=link.id,
                codigo_sap=link.codigo_sap,
                quantidade=link.quantidade,
                ordem=link.ordem,
                material_mestre_id=link.material_mestre_id,
                descricao=mestre.descricao if mestre is not None else None,
                unidade=mestre.unidade if mestre is not None else None,
            )
        )

    return [
        RdoServicoGradeRead(
            id=svc.id,
            tipo=svc.tipo,
            ordem=svc.ordem,
            excel_row=svc.excel_row,
            col_qtd=svc.col_qtd,
            lpu=svc.lpu,
            descricao=svc.descricao,
            unidade=svc.unidade,
            ativo=svc.ativo,
            servico_mestre_id=svc.servico_mestre_id,
            materiais_vinculados=links_by_svc.get(svc.id, []),
        )
        for svc in servicos
    ]


async def _reconcile_servico_grade_materiais(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    servico_id: uuid.UUID,
    materiais: Sequence[RdoServicoGradeMaterialInput],
) -> None:
    mat_by_id, mat_by_sap = await _load_materiais_mestre_map(session, workspace_id)
    existing_rows = (
        await session.execute(
            select(RdoServicoGradeMaterial).where(
                RdoServicoGradeMaterial.workspace_id == workspace_id,
                RdoServicoGradeMaterial.servico_id == servico_id,
            )
        )
    ).scalars().all()
    existing_by_key = {row.codigo_sap.strip().upper(): row for row in existing_rows}

    desired_keys: set[str] = set()
    for idx, inp in enumerate(materiais, start=1):
        sap = _clean_req_str(inp.codigo_sap, "codigo_sap")
        qty = _validate_non_negative_qty("quantidade", inp.quantidade)
        ordem = inp.ordem if inp.ordem is not None else idx
        key = sap.upper()
        if key in desired_keys:
            continue
        desired_keys.add(key)
        resolved = _resolve_material_mestre(sap, inp.material_mestre_id, mat_by_id, mat_by_sap)
        resolved_id = resolved.id if resolved is not None else inp.material_mestre_id

        if key in existing_by_key:
            row = existing_by_key[key]
            row.codigo_sap = sap
            row.quantidade = qty
            row.ordem = ordem
            row.material_mestre_id = resolved_id
        else:
            session.add(
                RdoServicoGradeMaterial(
                    workspace_id=workspace_id,
                    servico_id=servico_id,
                    codigo_sap=sap,
                    quantidade=qty,
                    ordem=ordem,
                    material_mestre_id=resolved_id,
                )
            )

    for key, row in existing_by_key.items():
        if key not in desired_keys:
            await session.delete(row)

    await session.flush()


async def list_servicos_grade(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    tipo: str | None = None,
    ativo: bool | None = None,
) -> list[RdoServicoGradeRead]:
    stmt = select(RdoServicoGrade).where(RdoServicoGrade.workspace_id == workspace_id)
    if tipo:
        stmt = stmt.where(func.lower(RdoServicoGrade.tipo) == tipo.strip().lower())
    if ativo is not None:
        stmt = stmt.where(RdoServicoGrade.ativo.is_(ativo))
    rows = (
        await session.execute(
            stmt.order_by(
                RdoServicoGrade.tipo.asc(),
                RdoServicoGrade.ordem.asc(),
                RdoServicoGrade.excel_row.asc(),
            )
        )
    ).scalars().all()
    return await _build_servicos_grade_read(session, workspace_id, rows)


async def create_servico_grade(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    body: RdoServicoGradeCreate,
) -> RdoServicoGradeRead:
    tipo = _clean_req_str(body.tipo, "tipo").lower()
    descricao = _clean_req_str(body.descricao, "descricao")
    unidade = _clean_req_str(body.unidade, "unidade")
    lpu = _clean_opt_str(body.lpu)

    ordem = body.ordem
    if ordem is None:
        max_ordem = (
            await session.execute(
                select(func.coalesce(func.max(RdoServicoGrade.ordem), 0)).where(
                    RdoServicoGrade.workspace_id == workspace_id,
                    RdoServicoGrade.tipo == tipo,
                )
            )
        ).scalar_one()
        ordem = int(max_ordem) + 1

    svc_by_id, svc_by_lpu = await _load_servicos_mestre_map(session, workspace_id)
    resolved_mestre = _resolve_servico_mestre(lpu, body.servico_mestre_id, svc_by_id, svc_by_lpu)

    item = RdoServicoGrade(
        workspace_id=workspace_id,
        tipo=tipo,
        ordem=ordem,
        excel_row=body.excel_row,
        col_qtd=body.col_qtd.strip(),
        lpu=lpu,
        descricao=descricao,
        unidade=unidade,
        ativo=body.ativo,
        servico_mestre_id=resolved_mestre.id if resolved_mestre is not None else body.servico_mestre_id,
    )
    session.add(item)
    await session.flush()

    if body.materiais_vinculados:
        await _reconcile_servico_grade_materiais(session, workspace_id, item.id, body.materiais_vinculados)

    items = await _build_servicos_grade_read(session, workspace_id, [item])
    return items[0]


async def update_servico_grade(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
    body: RdoServicoGradeUpdate,
) -> RdoServicoGradeRead:
    item = (
        await session.execute(
            select(RdoServicoGrade).where(
                RdoServicoGrade.id == item_id,
                RdoServicoGrade.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundException(message="Item da grade de serviços não encontrado.")

    fields = body.model_fields_set
    if "tipo" in fields and body.tipo is not None:
        item.tipo = _clean_req_str(body.tipo, "tipo").lower()
    if "ordem" in fields and body.ordem is not None:
        item.ordem = body.ordem
    if "excel_row" in fields and body.excel_row is not None:
        item.excel_row = body.excel_row
    if "col_qtd" in fields and body.col_qtd is not None:
        item.col_qtd = body.col_qtd.strip()
    if "lpu" in fields:
        item.lpu = _clean_opt_str(body.lpu)
    if "descricao" in fields and body.descricao is not None:
        item.descricao = _clean_req_str(body.descricao, "descricao")
    if "unidade" in fields and body.unidade is not None:
        item.unidade = _clean_req_str(body.unidade, "unidade")
    if "ativo" in fields and body.ativo is not None:
        item.ativo = body.ativo
    if "servico_mestre_id" in fields:
        item.servico_mestre_id = body.servico_mestre_id

    await session.flush()
    if "materiais_vinculados" in fields and body.materiais_vinculados is not None:
        await _reconcile_servico_grade_materiais(session, workspace_id, item.id, body.materiais_vinculados)

    items = await _build_servicos_grade_read(session, workspace_id, [item])
    return items[0]


async def replace_servico_grade_materiais(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
    materiais: Sequence[RdoServicoGradeMaterialInput],
) -> RdoServicoGradeRead:
    item = (
        await session.execute(
            select(RdoServicoGrade).where(
                RdoServicoGrade.id == item_id,
                RdoServicoGrade.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundException(message="Item da grade de serviços não encontrado.")

    await _reconcile_servico_grade_materiais(session, workspace_id, item.id, materiais)
    items = await _build_servicos_grade_read(session, workspace_id, [item])
    return items[0]


async def delete_servico_grade(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
) -> RdoDeleteResponse:
    item = (
        await session.execute(
            select(RdoServicoGrade).where(
                RdoServicoGrade.id == item_id,
                RdoServicoGrade.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundException(message="Item da grade de serviços não encontrado.")

    await session.delete(item)
    await session.flush()
    return RdoDeleteResponse(ok=True, id=item_id)


# =============================================================================
# 5. PESSOAS / PRESTADORES (ZERO-MEMBER + PESSOAS_PERSONS + PRESTADORES RDO)
# =============================================================================


async def _ensure_prestadores_rdo_group(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> PessoasGroup:
    group = (
        await session.execute(
            select(PessoasGroup)
            .where(
                PessoasGroup.workspace_id == workspace_id,
                func.upper(PessoasGroup.name) == PRESTADORES_RDO_GROUP_NAME,
                PessoasGroup.is_trashed.is_(False),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if group is not None:
        return group

    group = PessoasGroup(
        workspace_id=workspace_id,
        name=PRESTADORES_RDO_GROUP_NAME,
        description="PRESTADORES DE SERVICO DO MODULO RDO",
        color="#0f766e",
        status=True,
    )
    session.add(group)
    await session.flush()
    return group


async def _ensure_person_group_link(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    group_id: uuid.UUID,
) -> None:
    existing = (
        await session.execute(
            select(PessoasPersonGroupLink.id).where(
                PessoasPersonGroupLink.workspace_id == workspace_id,
                PessoasPersonGroupLink.person_id == person_id,
                PessoasPersonGroupLink.group_id == group_id,
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        session.add(
            PessoasPersonGroupLink(
                workspace_id=workspace_id,
                person_id=person_id,
                group_id=group_id,
            )
        )
        await session.flush()


async def _reconcile_or_create_person(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    nome_civil: str,
    apelido_rdo: str | None,
    email: str | None,
    whatsapp: str | None,
) -> PessoasPerson:
    person: PessoasPerson | None = None
    phone_key = normalize_br_phone_key(whatsapp)
    email_lower = email.strip().lower() if email else None

    if phone_key:
        candidates = (
            await session.execute(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.is_trashed.is_(False),
                )
            )
        ).scalars().all()
        for cand in candidates:
            if phone_key in {
                normalize_br_phone_key(cand.ct_whatsapp_phone),
                normalize_br_phone_key(cand.ct_mobile_phone),
            }:
                person = cand
                break

    if person is None and email_lower:
        person = (
            await session.execute(
                select(PessoasPerson)
                .where(
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.is_trashed.is_(False),
                    func.lower(PessoasPerson.ct_main_email) == email_lower,
                )
                .limit(1)
            )
        ).scalar_one_or_none()

    if person is not None:
        person.is_outsourced = True
        person.is_user = True
        person.is_contact = True
        if whatsapp and not person.ct_whatsapp_phone:
            person.ct_whatsapp_phone = whatsapp
        if email_lower and not person.ct_main_email:
            person.ct_main_email = email_lower
        if apelido_rdo and not person.profile_name:
            person.profile_name = apelido_rdo
        await session.flush()
    else:
        max_code = (
            await session.execute(
                select(func.coalesce(func.max(PessoasPerson.code), 0)).where(
                    PessoasPerson.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        slug = await generate_unique_slug(
            session,
            PessoasPerson,
            raw_value=apelido_rdo or nome_civil,
            scope_filters=(PessoasPerson.workspace_id == workspace_id,),
            fallback="prestador",
            max_length=180,
        )
        person = PessoasPerson(
            workspace_id=workspace_id,
            code=int(max_code) + 1,
            name=nome_civil,
            profile_name=apelido_rdo,
            slug=slug,
            person_type="PF",
            status="active",
            ct_main_email=email_lower,
            ct_whatsapp_phone=whatsapp,
            ct_mobile_phone=whatsapp,
            is_outsourced=True,
            is_user=True,
            is_contact=True,
        )
        session.add(person)
        await session.flush()

    group = await _ensure_prestadores_rdo_group(session, workspace_id)
    await _ensure_person_group_link(session, workspace_id, person.id, group.id)
    return person


async def _generate_unique_synthetic_email(
    session: AsyncSession,
    base_label: str,
) -> str:
    prefix = slugify_kebab(base_label, max_length=60, fallback="prestador")
    for _ in range(10):
        suffix = secrets.token_hex(3)
        candidate = f"{prefix}-{suffix}@prestador.{settings.email_domain}"
        exists = (
            await session.execute(select(User.id).where(func.lower(User.email) == candidate))
        ).scalar_one_or_none()
        if exists is None:
            return candidate
    return f"prestador-{uuid.uuid4().hex[:10]}@prestador.{settings.email_domain}"


async def _validate_workspace_obra_ids(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_ids: Sequence[uuid.UUID],
) -> list[uuid.UUID]:
    unique_ids = list(dict.fromkeys(obra_ids))
    if not unique_ids:
        return []
    found_ids = set(
        (
            await session.execute(
                select(RdoObra.id).where(
                    RdoObra.workspace_id == workspace_id,
                    RdoObra.id.in_(unique_ids),
                )
            )
        )
        .scalars()
        .all()
    )
    missing = [oid for oid in unique_ids if oid not in found_ids]
    if missing:
        raise NotFoundException(message="Uma ou mais obras informadas não foram encontradas no workspace.")
    return unique_ids


async def _reconcile_pessoa_obras(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    profile_id: uuid.UUID,
    obra_ids: Sequence[uuid.UUID],
) -> None:
    valid_ids = await _validate_workspace_obra_ids(session, workspace_id, obra_ids)
    desired_set = set(valid_ids)

    existing = (
        await session.execute(
            select(RdoPessoaObra).where(
                RdoPessoaObra.workspace_id == workspace_id,
                RdoPessoaObra.profile_id == profile_id,
            )
        )
    ).scalars().all()
    existing_by_obra = {row.obra_id: row for row in existing}

    for oid in valid_ids:
        if oid not in existing_by_obra:
            session.add(
                RdoPessoaObra(
                    workspace_id=workspace_id,
                    obra_id=oid,
                    profile_id=profile_id,
                )
            )

    for oid, row in existing_by_obra.items():
        if oid not in desired_set:
            await session.delete(row)

    await session.flush()


async def _build_pessoas_read(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    profiles: Sequence[RdoUserProfile],
    *,
    include_prices: bool,
) -> list[RdoPessoaRead]:
    if not profiles:
        return []

    profile_ids = [p.id for p in profiles]
    user_ids = [p.user_id for p in profiles]
    person_ids = [p.person_id for p in profiles if p.person_id is not None]

    users_map = {
        u.id: u
        for u in (await session.execute(select(User).where(User.id.in_(user_ids)))).scalars().all()
    }
    persons_map: dict[uuid.UUID, PessoasPerson] = {}
    if person_ids:
        persons_map = {
            pe.id: pe
            for pe in (
                await session.execute(select(PessoasPerson).where(PessoasPerson.id.in_(person_ids)))
            )
            .scalars()
            .all()
        }

    # Vínculos de obras
    obra_links_rows = (
        await session.execute(
            select(RdoPessoaObra.profile_id, RdoObra.id, RdoObra.nome)
            .join(RdoObra, RdoObra.id == RdoPessoaObra.obra_id)
            .where(
                RdoPessoaObra.workspace_id == workspace_id,
                RdoPessoaObra.profile_id.in_(profile_ids),
            )
            .order_by(RdoObra.nome.asc())
        )
    ).all()
    obras_by_profile: dict[uuid.UUID, list[RdoPessoaObraItem]] = defaultdict(list)
    for prof_id, oid, onome in obra_links_rows:
        obras_by_profile[prof_id].append(RdoPessoaObraItem(obra_id=oid, obra_nome=onome))

    # Vínculos de grupos WhatsApp
    grupo_rows = (
        await session.execute(
            select(RdoPessoaObraGrupo, RdoObra.nome)
            .join(RdoObra, RdoObra.id == RdoPessoaObraGrupo.obra_id)
            .where(
                RdoPessoaObraGrupo.workspace_id == workspace_id,
                RdoPessoaObraGrupo.profile_id.in_(profile_ids),
            )
            .order_by(RdoObra.nome.asc(), RdoPessoaObraGrupo.secao.asc(), RdoPessoaObraGrupo.group_name.asc())
        )
    ).all()
    grupos_by_profile: dict[uuid.UUID, list[RdoPessoaGrupoItem]] = defaultdict(list)
    for grp, onome in grupo_rows:
        grupos_by_profile[grp.profile_id].append(
            RdoPessoaGrupoItem(
                id=grp.id,
                obra_id=grp.obra_id,
                obra_nome=onome,
                secao=grp.secao,
                group_jid=grp.group_jid,
                group_name=grp.group_name,
                instance_name=grp.instance_name,
                ativo=grp.ativo,
            )
        )

    result: list[RdoPessoaRead] = []
    for prof in profiles:
        user = users_map.get(prof.user_id)
        person = persons_map.get(prof.person_id) if prof.person_id is not None else None
        nome_civil = (
            (person.name if person is not None and person.name else None)
            or (user.full_name if user is not None else None)
            or prof.apelido_rdo
            or ""
        )
        whatsapp = (
            (person.ct_whatsapp_phone or person.ct_mobile_phone)
            if person is not None
            else None
        )
        result.append(
            RdoPessoaRead(
                id=prof.id,
                user_id=prof.user_id,
                person_id=prof.person_id,
                nome_civil=nome_civil,
                apelido_rdo=prof.apelido_rdo,
                email=user.email if user is not None else "",
                login_alias=prof.login_alias,
                whatsapp=whatsapp,
                ativo=prof.ativo,
                preco_cto=prof.preco_cto if include_prices else None,
                preco_sp=prof.preco_sp if include_prices else None,
                preco_lr=prof.preco_lr if include_prices else None,
                preco_fusao=prof.preco_fusao if include_prices else None,
                preco_metro_lancamento=prof.preco_metro_lancamento if include_prices else None,
                obras=obras_by_profile.get(prof.id, []),
                grupos=grupos_by_profile.get(prof.id, []),
            )
        )
    return result


async def list_pessoas(
    session: AsyncSession,
    ctx: RdoActorContext,
    *,
    q: str | None = None,
    ativo: bool | None = None,
) -> list[RdoPessoaRead]:
    stmt = select(RdoUserProfile).where(
        RdoUserProfile.workspace_id == ctx.workspace.id,
        RdoUserProfile.perfil == "prestador",
    )
    if ativo is not None:
        stmt = stmt.where(RdoUserProfile.ativo.is_(ativo))
    profiles = (
        await session.execute(stmt.order_by(RdoUserProfile.apelido_rdo.asc(), RdoUserProfile.created_at.asc()))
    ).scalars().all()

    items = await _build_pessoas_read(session, ctx.workspace.id, profiles, include_prices=ctx.is_admin)
    clean_q = (q or "").strip().lower()
    if clean_q:
        items = [
            it
            for it in items
            if clean_q in it.nome_civil.lower()
            or clean_q in (it.apelido_rdo or "").lower()
            or clean_q in (it.login_alias or "").lower()
            or clean_q in it.email.lower()
            or clean_q in (it.whatsapp or "").lower()
        ]
    return items


async def create_pessoa(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    body: RdoPessoaCreate,
) -> RdoPessoaRead:
    nome_civil = _clean_req_str(body.nome_civil, "nome_civil")
    apelido_rdo = _clean_opt_str(body.apelido_rdo)
    email_opt = _clean_opt_str(body.email)
    email_lower = email_opt.lower() if email_opt is not None else None
    login_alias = _clean_opt_str(body.login_alias)
    whatsapp = _clean_opt_str(body.whatsapp)

    preco_cto = _validate_non_negative_price("preco_cto", body.preco_cto)
    preco_sp = _validate_non_negative_price("preco_sp", body.preco_sp)
    preco_lr = _validate_non_negative_price("preco_lr", body.preco_lr)
    preco_fusao = _validate_non_negative_price("preco_fusao", body.preco_fusao)
    preco_metro_lancamento = _validate_non_negative_price(
        "preco_metro_lancamento", body.preco_metro_lancamento
    )

    if login_alias is not None:
        dup_alias = (
            await session.execute(
                select(RdoUserProfile.id).where(
                    RdoUserProfile.workspace_id == workspace_id,
                    func.lower(RdoUserProfile.login_alias) == login_alias.lower(),
                )
            )
        ).scalar_one_or_none()
        if dup_alias is not None:
            raise AppException(
                message=f"O login_alias '{login_alias}' já está em uso neste workspace.",
                status_code=409,
                code="RDO_LOGIN_ALIAS_DUPLICATE",
            )

    person = await _reconcile_or_create_person(
        session,
        workspace_id,
        nome_civil=nome_civil,
        apelido_rdo=apelido_rdo,
        email=email_lower,
        whatsapp=whatsapp,
    )

    user: User | None = None
    if person.user_id is not None:
        user = (
            await session.execute(select(User).where(User.id == person.user_id))
        ).scalar_one_or_none()
        if user is not None:
            existing_prof = (
                await session.execute(
                    select(RdoUserProfile.id).where(
                        RdoUserProfile.workspace_id == workspace_id,
                        RdoUserProfile.user_id == user.id,
                    )
                )
            ).scalar_one_or_none()
            if existing_prof is not None:
                raise AppException(
                    message="Esta pessoa já possui um perfil RDO cadastrado neste workspace.",
                    status_code=409,
                    code="RDO_PROFILE_DUPLICATE",
                )

    if user is None:
        if email_lower is not None:
            existing_user = (
                await session.execute(select(User).where(func.lower(User.email) == email_lower))
            ).scalar_one_or_none()
            if existing_user is not None:
                raise AppException(
                    message=f"Já existe um usuário cadastrado com o e-mail '{email_lower}'.",
                    status_code=409,
                    code="RDO_EMAIL_DUPLICATE",
                )
            effective_email = email_lower
        else:
            effective_email = await _generate_unique_synthetic_email(session, apelido_rdo or nome_civil)

        raw_password = _clean_opt_str(body.senha) or secrets.token_urlsafe(16)
        if body.senha is not None and len(raw_password) < 4:
            raise AppException(
                message="A senha deve ter pelo menos 4 caracteres.",
                status_code=400,
                code="RDO_WEAK_PASSWORD",
            )

        # Zero-Member: cria User SEM inserir em workspace_members
        user = User(
            email=effective_email,
            hashed_password=get_password_hash(raw_password),
            full_name=nome_civil,
            is_active=body.ativo,
            is_superuser=False,
        )
        session.add(user)
        await session.flush()
        person.user_id = user.id
        await session.flush()
    else:
        if body.senha is not None and body.senha.strip():
            if len(body.senha.strip()) < 4:
                raise AppException(
                    message="A senha deve ter pelo menos 4 caracteres.",
                    status_code=400,
                    code="RDO_WEAK_PASSWORD",
                )
            user.hashed_password = get_password_hash(body.senha.strip())
            await session.flush()

    profile = RdoUserProfile(
        workspace_id=workspace_id,
        user_id=user.id,
        person_id=person.id,
        perfil="prestador",
        login_alias=login_alias,
        apelido_rdo=apelido_rdo,
        preco_cto=preco_cto,
        preco_sp=preco_sp,
        preco_lr=preco_lr,
        preco_fusao=preco_fusao,
        preco_metro_lancamento=preco_metro_lancamento,
        ativo=body.ativo,
    )
    session.add(profile)
    await session.flush()

    if body.obra_ids:
        await _reconcile_pessoa_obras(session, workspace_id, profile.id, body.obra_ids)

    items = await _build_pessoas_read(session, workspace_id, [profile], include_prices=True)
    return items[0]


async def update_pessoa(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    profile_id: uuid.UUID,
    body: RdoPessoaUpdate,
) -> RdoPessoaRead:
    profile = (
        await session.execute(
            select(RdoUserProfile).where(
                RdoUserProfile.id == profile_id,
                RdoUserProfile.workspace_id == workspace_id,
                RdoUserProfile.perfil == "prestador",
            )
        )
    ).scalar_one_or_none()
    if profile is None:
        raise NotFoundException(message="Prestador RDO não encontrado.")

    user = (await session.execute(select(User).where(User.id == profile.user_id))).scalar_one()
    person: PessoasPerson | None = None
    if profile.person_id is not None:
        person = (
            await session.execute(select(PessoasPerson).where(PessoasPerson.id == profile.person_id))
        ).scalar_one_or_none()

    fields = body.model_fields_set

    # Tarifas: respeitar model_fields_set (preserva se omitido, limpa com null, rejeita < 0 com 400)
    for field_name in PRICE_FIELDS:
        if field_name in fields:
            val: float | None = getattr(body, field_name)
            validated = _validate_non_negative_price(field_name, val)
            setattr(profile, field_name, validated)

    if "nome_civil" in fields and body.nome_civil is not None:
        novo_nome = _clean_req_str(body.nome_civil, "nome_civil")
        user.full_name = novo_nome
        if person is not None:
            person.name = novo_nome

    if "apelido_rdo" in fields:
        novo_apelido = _clean_opt_str(body.apelido_rdo)
        profile.apelido_rdo = novo_apelido
        if person is not None:
            person.profile_name = novo_apelido

    if "email" in fields and body.email is not None:
        novo_email = _clean_req_str(body.email, "email").lower()
        if novo_email != user.email.lower():
            dup_email = (
                await session.execute(
                    select(User.id).where(
                        func.lower(User.email) == novo_email,
                        User.id != user.id,
                    )
                )
            ).scalar_one_or_none()
            if dup_email is not None:
                raise AppException(
                    message=f"O e-mail '{novo_email}' já está em uso por outro usuário.",
                    status_code=409,
                    code="RDO_EMAIL_DUPLICATE",
                )
            user.email = novo_email
        if person is not None:
            person.ct_main_email = novo_email

    if "login_alias" in fields:
        novo_alias = _clean_opt_str(body.login_alias)
        if novo_alias is not None:
            dup_alias = (
                await session.execute(
                    select(RdoUserProfile.id).where(
                        RdoUserProfile.workspace_id == workspace_id,
                        func.lower(RdoUserProfile.login_alias) == novo_alias.lower(),
                        RdoUserProfile.id != profile.id,
                    )
                )
            ).scalar_one_or_none()
            if dup_alias is not None:
                raise AppException(
                    message=f"O login_alias '{novo_alias}' já está em uso neste workspace.",
                    status_code=409,
                    code="RDO_LOGIN_ALIAS_DUPLICATE",
                )
        profile.login_alias = novo_alias

    if "whatsapp" in fields:
        novo_wa = _clean_opt_str(body.whatsapp)
        if person is None:
            person = await _reconcile_or_create_person(
                session,
                workspace_id,
                nome_civil=user.full_name,
                apelido_rdo=profile.apelido_rdo,
                email=user.email,
                whatsapp=novo_wa,
            )
            person.user_id = user.id
            profile.person_id = person.id
        else:
            person.ct_whatsapp_phone = novo_wa
            if novo_wa and not person.ct_mobile_phone:
                person.ct_mobile_phone = novo_wa

    if "ativo" in fields and body.ativo is not None:
        profile.ativo = body.ativo
        is_ws_member = (
            await session.execute(
                select(WorkspaceMember.id).where(
                    WorkspaceMember.workspace_id == workspace_id,
                    WorkspaceMember.user_id == user.id,
                )
            )
        ).scalar_one_or_none()
        if is_ws_member is None:
            user.is_active = body.ativo

    if "nova_senha" in fields and body.nova_senha is not None:
        clean_pass = body.nova_senha.strip()
        if clean_pass:
            if len(clean_pass) < 4:
                raise AppException(
                    message="A nova senha deve ter pelo menos 4 caracteres.",
                    status_code=400,
                    code="RDO_WEAK_PASSWORD",
                )
            user.hashed_password = get_password_hash(clean_pass)

    await session.flush()

    if "obra_ids" in fields and body.obra_ids is not None:
        await _reconcile_pessoa_obras(session, workspace_id, profile.id, body.obra_ids)

    items = await _build_pessoas_read(session, workspace_id, [profile], include_prices=True)
    return items[0]


async def add_pessoa_grupo(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    profile_id: uuid.UUID,
    body: RdoPessoaGrupoCreate,
) -> RdoPessoaGrupoItem:
    profile = (
        await session.execute(
            select(RdoUserProfile).where(
                RdoUserProfile.id == profile_id,
                RdoUserProfile.workspace_id == workspace_id,
                RdoUserProfile.perfil == "prestador",
            )
        )
    ).scalar_one_or_none()
    if profile is None:
        raise NotFoundException(message="Prestador RDO não encontrado.")

    obra = (
        await session.execute(
            select(RdoObra).where(
                RdoObra.id == body.obra_id,
                RdoObra.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if obra is None:
        raise NotFoundException(message="Obra RDO não encontrada.")

    secao = body.secao.strip().lower()
    if secao not in VALID_SECOES_GRUPO:
        raise AppException(
            message="Seção inválida. Utilize 'fusao' ou 'lancamento'.",
            status_code=400,
            code="RDO_INVALID_SECAO",
        )

    group_jid = _clean_req_str(body.group_jid, "group_jid")
    group_name = _clean_req_str(body.group_name, "group_name")
    instance_name = _clean_opt_str(body.instance_name)

    existing = (
        await session.execute(
            select(RdoPessoaObraGrupo.id).where(
                RdoPessoaObraGrupo.profile_id == profile.id,
                RdoPessoaObraGrupo.obra_id == obra.id,
                RdoPessoaObraGrupo.secao == secao,
                RdoPessoaObraGrupo.group_jid == group_jid,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise AppException(
            message="Este grupo já está vinculado ao prestador para esta obra e seção.",
            status_code=409,
            code="RDO_PESSOA_GRUPO_DUPLICATE",
        )

    grp = RdoPessoaObraGrupo(
        workspace_id=workspace_id,
        obra_id=obra.id,
        profile_id=profile.id,
        secao=secao,
        group_jid=group_jid,
        group_name=group_name,
        instance_name=instance_name,
        ativo=body.ativo,
    )
    session.add(grp)
    await session.flush()

    return RdoPessoaGrupoItem(
        id=grp.id,
        obra_id=obra.id,
        obra_nome=obra.nome,
        secao=grp.secao,
        group_jid=grp.group_jid,
        group_name=grp.group_name,
        instance_name=grp.instance_name,
        ativo=grp.ativo,
    )


async def remove_pessoa_grupo(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    profile_id: uuid.UUID,
    grupo_id: uuid.UUID,
) -> RdoDeleteResponse:
    grp = (
        await session.execute(
            select(RdoPessoaObraGrupo).where(
                RdoPessoaObraGrupo.id == grupo_id,
                RdoPessoaObraGrupo.profile_id == profile_id,
                RdoPessoaObraGrupo.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if grp is None:
        raise NotFoundException(message="Vínculo de grupo WhatsApp não encontrado.")

    await session.delete(grp)
    await session.flush()
    return RdoDeleteResponse(ok=True, id=grupo_id)


async def list_whatsapp_grupos(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[RdoWhatsappGrupoOption]:
    """Consulta somente-leitura de grupos `@g.us` disponíveis no workspace (fatias whatsapp/conversa)."""
    by_jid: dict[str, RdoWhatsappGrupoOption] = {}

    # 1. Conversas `@g.us` na fatia whatsapp
    wa_rows = (
        await session.execute(
            select(
                WhatsAppConversation.contact_phone,
                WhatsAppConversation.contact_name,
                WhatsAppInstance.name,
            )
            .join(WhatsAppInstance, WhatsAppInstance.id == WhatsAppConversation.instance_id)
            .where(
                WhatsAppConversation.workspace_id == workspace_id,
                WhatsAppConversation.contact_phone.ilike("%@g.us"),
            )
        )
    ).all()
    for contact_phone, contact_name, instance_name in wa_rows:
        jid = (contact_phone or "").strip()
        if not jid:
            continue
        by_jid[jid] = RdoWhatsappGrupoOption(
            group_jid=jid,
            group_name=(contact_name or "").strip() or jid,
            instance_name=instance_name,
            participant_count=None,
            is_monitored=True,
            source="whatsapp",
        )

    # 2. Grupos monitorados no App Conversa (quando fatia conversa estiver presente)
    if _ConversaWhatsAppGroup is not None:
        conv_rows = (
            await session.execute(
                select(_ConversaWhatsAppGroup).where(
                    _ConversaWhatsAppGroup.workspace_id == workspace_id,
                    _ConversaWhatsAppGroup.group_jid.ilike("%@g.us"),
                )
            )
        ).scalars().all()
        for cg in conv_rows:
            jid = cg.group_jid.strip()
            if not jid:
                continue
            by_jid[jid] = RdoWhatsappGrupoOption(
                group_jid=jid,
                group_name=cg.subject.strip() or jid,
                instance_name=cg.instance_name,
                participant_count=cg.participant_count,
                is_monitored=cg.is_monitored,
                source="conversa",
            )

    return sorted(by_jid.values(), key=lambda g: (g.group_name.lower(), g.group_jid))


# =============================================================================
# 6. TIPOS DE CABO E LOTES (BOBINAS)
# =============================================================================


async def _build_tipos_cabo_read(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    tipos: Sequence[RdoTipoCabo],
) -> list[RdoTipoCaboRead]:
    if not tipos:
        return []

    tipo_ids = [t.id for t in tipos]
    links = (
        await session.execute(
            select(RdoTipoCaboMaterial)
            .where(
                RdoTipoCaboMaterial.workspace_id == workspace_id,
                RdoTipoCaboMaterial.tipo_cabo_id.in_(tipo_ids),
            )
            .order_by(RdoTipoCaboMaterial.ordem.asc(), RdoTipoCaboMaterial.codigo_sap.asc())
        )
    ).scalars().all()

    mat_by_id, mat_by_sap = await _load_materiais_mestre_map(session, workspace_id)
    mats_by_tipo: dict[uuid.UUID, list[RdoTipoCaboMaterialRead]] = defaultdict(list)
    for link in links:
        mestre = _resolve_material_mestre(link.codigo_sap, link.material_mestre_id, mat_by_id, mat_by_sap)
        mats_by_tipo[link.tipo_cabo_id].append(
            RdoTipoCaboMaterialRead(
                id=link.id,
                codigo_sap=link.codigo_sap,
                ordem=link.ordem,
                material_mestre_id=link.material_mestre_id,
                descricao=mestre.descricao if mestre is not None else None,
                unidade=mestre.unidade if mestre is not None else None,
            )
        )

    return [
        RdoTipoCaboRead(
            id=tc.id,
            nome=tc.nome,
            categoria=tc.categoria,
            servico_lpu=tc.servico_lpu,
            ativo=tc.ativo,
            servico_mestre_id=tc.servico_mestre_id,
            materiais=mats_by_tipo.get(tc.id, []),
        )
        for tc in tipos
    ]


async def _reconcile_tipo_cabo_materiais(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    tipo_cabo_id: uuid.UUID,
    materiais: Sequence[RdoTipoCaboMaterialInput],
) -> None:
    mat_by_id, mat_by_sap = await _load_materiais_mestre_map(session, workspace_id)
    existing_rows = (
        await session.execute(
            select(RdoTipoCaboMaterial).where(
                RdoTipoCaboMaterial.workspace_id == workspace_id,
                RdoTipoCaboMaterial.tipo_cabo_id == tipo_cabo_id,
            )
        )
    ).scalars().all()
    existing_by_key = {row.codigo_sap.strip().upper(): row for row in existing_rows}

    desired_keys: set[str] = set()
    for idx, inp in enumerate(materiais, start=1):
        sap = _clean_req_str(inp.codigo_sap, "codigo_sap")
        ordem = inp.ordem if inp.ordem is not None else idx
        key = sap.upper()
        if key in desired_keys:
            continue
        desired_keys.add(key)
        resolved = _resolve_material_mestre(sap, inp.material_mestre_id, mat_by_id, mat_by_sap)
        resolved_id = resolved.id if resolved is not None else inp.material_mestre_id

        if key in existing_by_key:
            row = existing_by_key[key]
            row.codigo_sap = sap
            row.ordem = ordem
            row.material_mestre_id = resolved_id
        else:
            session.add(
                RdoTipoCaboMaterial(
                    workspace_id=workspace_id,
                    tipo_cabo_id=tipo_cabo_id,
                    codigo_sap=sap,
                    ordem=ordem,
                    material_mestre_id=resolved_id,
                )
            )

    for key, row in existing_by_key.items():
        if key not in desired_keys:
            await session.delete(row)

    await session.flush()


async def list_tipos_cabo(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    ativo: bool | None = None,
) -> list[RdoTipoCaboRead]:
    stmt = select(RdoTipoCabo).where(RdoTipoCabo.workspace_id == workspace_id)
    if ativo is not None:
        stmt = stmt.where(RdoTipoCabo.ativo.is_(ativo))
    rows = (await session.execute(stmt.order_by(RdoTipoCabo.nome.asc()))).scalars().all()
    return await _build_tipos_cabo_read(session, workspace_id, rows)


async def create_tipo_cabo(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    body: RdoTipoCaboCreate,
) -> RdoTipoCaboRead:
    nome = _clean_req_str(body.nome, "nome")
    servico_lpu = _clean_opt_str(body.servico_lpu)

    dup = (
        await session.execute(
            select(RdoTipoCabo.id).where(
                RdoTipoCabo.workspace_id == workspace_id,
                func.lower(RdoTipoCabo.nome) == nome.lower(),
            )
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppException(
            message=f"Já existe tipo de cabo cadastrado com o nome '{nome}'.",
            status_code=409,
            code="RDO_TIPO_CABO_DUPLICATE",
        )

    svc_by_id, svc_by_lpu = await _load_servicos_mestre_map(session, workspace_id)
    resolved_svc = _resolve_servico_mestre(servico_lpu, body.servico_mestre_id, svc_by_id, svc_by_lpu)

    tc = RdoTipoCabo(
        workspace_id=workspace_id,
        nome=nome,
        categoria=_clean_opt_str(body.categoria) or "cabo",
        servico_lpu=servico_lpu,
        ativo=body.ativo,
        servico_mestre_id=resolved_svc.id if resolved_svc is not None else body.servico_mestre_id,
    )
    session.add(tc)
    await session.flush()

    if body.materiais:
        await _reconcile_tipo_cabo_materiais(session, workspace_id, tc.id, body.materiais)

    items = await _build_tipos_cabo_read(session, workspace_id, [tc])
    return items[0]


async def update_tipo_cabo(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
    body: RdoTipoCaboUpdate,
) -> RdoTipoCaboRead:
    tc = (
        await session.execute(
            select(RdoTipoCabo).where(
                RdoTipoCabo.id == item_id,
                RdoTipoCabo.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if tc is None:
        raise NotFoundException(message="Tipo de cabo não encontrado.")

    fields = body.model_fields_set
    if "nome" in fields and body.nome is not None:
        novo_nome = _clean_req_str(body.nome, "nome")
        if novo_nome.lower() != tc.nome.lower():
            dup = (
                await session.execute(
                    select(RdoTipoCabo.id).where(
                        RdoTipoCabo.workspace_id == workspace_id,
                        func.lower(RdoTipoCabo.nome) == novo_nome.lower(),
                        RdoTipoCabo.id != tc.id,
                    )
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise AppException(
                    message=f"Já existe tipo de cabo cadastrado com o nome '{novo_nome}'.",
                    status_code=409,
                    code="RDO_TIPO_CABO_DUPLICATE",
                )
        tc.nome = novo_nome
    if "categoria" in fields:
        tc.categoria = _clean_opt_str(body.categoria)
    if "servico_lpu" in fields:
        tc.servico_lpu = _clean_opt_str(body.servico_lpu)
    if "ativo" in fields and body.ativo is not None:
        tc.ativo = body.ativo
    if "servico_mestre_id" in fields:
        tc.servico_mestre_id = body.servico_mestre_id

    await session.flush()
    if "materiais" in fields and body.materiais is not None:
        await _reconcile_tipo_cabo_materiais(session, workspace_id, tc.id, body.materiais)

    items = await _build_tipos_cabo_read(session, workspace_id, [tc])
    return items[0]


async def delete_tipo_cabo(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
) -> RdoDeleteResponse:
    tc = (
        await session.execute(
            select(RdoTipoCabo).where(
                RdoTipoCabo.id == item_id,
                RdoTipoCabo.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if tc is None:
        raise NotFoundException(message="Tipo de cabo não encontrado.")

    await session.delete(tc)
    await session.flush()
    return RdoDeleteResponse(ok=True, id=item_id)


async def list_lotes_cabo(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    ativo: bool | None = None,
    tipo_cabo_id: uuid.UUID | None = None,
) -> list[RdoLoteCaboRead]:
    stmt = (
        select(RdoLoteCabo, RdoTipoCabo.nome)
        .outerjoin(RdoTipoCabo, RdoTipoCabo.id == RdoLoteCabo.tipo_cabo_id)
        .where(RdoLoteCabo.workspace_id == workspace_id)
    )
    if ativo is not None:
        stmt = stmt.where(RdoLoteCabo.ativo.is_(ativo))
    if tipo_cabo_id is not None:
        stmt = stmt.where(RdoLoteCabo.tipo_cabo_id == tipo_cabo_id)
    rows = (await session.execute(stmt.order_by(RdoLoteCabo.lote.asc()))).all()
    return [
        RdoLoteCaboRead(
            id=lote.id,
            lote=lote.lote,
            tipo_cabo_id=lote.tipo_cabo_id,
            tipo_cabo_nome=tipo_nome,
            ativo=lote.ativo,
        )
        for lote, tipo_nome in rows
    ]


async def create_lote_cabo(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    body: RdoLoteCaboCreate,
) -> RdoLoteCaboRead:
    lote_code = _clean_req_str(body.lote, "lote")
    dup = (
        await session.execute(
            select(RdoLoteCabo.id).where(
                RdoLoteCabo.workspace_id == workspace_id,
                func.lower(RdoLoteCabo.lote) == lote_code.lower(),
            )
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppException(
            message=f"Já existe lote/bobina cadastrado com o código '{lote_code}'.",
            status_code=409,
            code="RDO_LOTE_CABO_DUPLICATE",
        )

    tipo_nome: str | None = None
    if body.tipo_cabo_id is not None:
        tc = (
            await session.execute(
                select(RdoTipoCabo).where(
                    RdoTipoCabo.id == body.tipo_cabo_id,
                    RdoTipoCabo.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if tc is None:
            raise NotFoundException(message="Tipo de cabo informado não encontrado.")
        tipo_nome = tc.nome

    item = RdoLoteCabo(
        workspace_id=workspace_id,
        lote=lote_code,
        tipo_cabo_id=body.tipo_cabo_id,
        ativo=body.ativo,
    )
    session.add(item)
    await session.flush()

    return RdoLoteCaboRead(
        id=item.id,
        lote=item.lote,
        tipo_cabo_id=item.tipo_cabo_id,
        tipo_cabo_nome=tipo_nome,
        ativo=item.ativo,
    )


async def update_lote_cabo(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
    body: RdoLoteCaboUpdate,
) -> RdoLoteCaboRead:
    item = (
        await session.execute(
            select(RdoLoteCabo).where(
                RdoLoteCabo.id == item_id,
                RdoLoteCabo.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundException(message="Lote/bobina de cabo não encontrado.")

    lote_antigo = item.lote
    fields = body.model_fields_set
    if "lote" in fields and body.lote is not None:
        novo_lote = _clean_req_str(body.lote, "lote")
        if novo_lote.lower() != item.lote.lower():
            dup = (
                await session.execute(
                    select(RdoLoteCabo.id).where(
                        RdoLoteCabo.workspace_id == workspace_id,
                        func.lower(RdoLoteCabo.lote) == novo_lote.lower(),
                        RdoLoteCabo.id != item.id,
                    )
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise AppException(
                    message=f"Já existe lote/bobina cadastrado com o código '{novo_lote}'.",
                    status_code=409,
                    code="RDO_LOTE_CABO_DUPLICATE",
                )
        item.lote = novo_lote

    if "tipo_cabo_id" in fields:
        if body.tipo_cabo_id is not None:
            tc = (
                await session.execute(
                    select(RdoTipoCabo.id).where(
                        RdoTipoCabo.id == body.tipo_cabo_id,
                        RdoTipoCabo.workspace_id == workspace_id,
                    )
                )
            ).scalar_one_or_none()
            if tc is None:
                raise NotFoundException(message="Tipo de cabo informado não encontrado.")
        item.tipo_cabo_id = body.tipo_cabo_id

    if "ativo" in fields and body.ativo is not None:
        item.ativo = body.ativo

    await session.flush()
    if fields & {"lote", "tipo_cabo_id"}:
        await propagar_bobina(session, item, lote_antigo=lote_antigo)

    tipo_nome: str | None = None
    if item.tipo_cabo_id is not None:
        tipo_nome = (
            await session.execute(
                select(RdoTipoCabo.nome).where(RdoTipoCabo.id == item.tipo_cabo_id)
            )
        ).scalar_one_or_none()

    return RdoLoteCaboRead(
        id=item.id,
        lote=item.lote,
        tipo_cabo_id=item.tipo_cabo_id,
        tipo_cabo_nome=tipo_nome,
        ativo=item.ativo,
    )


async def delete_lote_cabo(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
) -> RdoDeleteResponse:
    item = (
        await session.execute(
            select(RdoLoteCabo).where(
                RdoLoteCabo.id == item_id,
                RdoLoteCabo.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundException(message="Lote/bobina de cabo não encontrado.")

    await session.delete(item)
    await session.flush()
    return RdoDeleteResponse(ok=True, id=item_id)


# =============================================================================
# 7. KITS FUSÃO
# =============================================================================


async def _build_kits_fusao_read(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    kits: Sequence[RdoKitFusao],
) -> list[RdoKitFusaoRead]:
    if not kits:
        return []

    kit_ids = [k.id for k in kits]
    mat_rows = (
        await session.execute(
            select(RdoKitFusaoMaterial)
            .where(
                RdoKitFusaoMaterial.workspace_id == workspace_id,
                RdoKitFusaoMaterial.kit_id.in_(kit_ids),
            )
            .order_by(RdoKitFusaoMaterial.ordem.asc(), RdoKitFusaoMaterial.codigo_sap.asc())
        )
    ).scalars().all()
    svc_rows = (
        await session.execute(
            select(RdoKitFusaoServico)
            .where(
                RdoKitFusaoServico.workspace_id == workspace_id,
                RdoKitFusaoServico.kit_id.in_(kit_ids),
            )
            .order_by(RdoKitFusaoServico.ordem.asc(), RdoKitFusaoServico.servico_lpu.asc())
        )
    ).scalars().all()

    mat_by_id, mat_by_sap = await _load_materiais_mestre_map(session, workspace_id)
    svc_by_id, svc_by_lpu = await _load_servicos_mestre_map(session, workspace_id)

    mats_by_kit: dict[uuid.UUID, list[RdoKitFusaoMaterialRead]] = defaultdict(list)
    for m in mat_rows:
        mestre = _resolve_material_mestre(m.codigo_sap, m.material_mestre_id, mat_by_id, mat_by_sap)
        mats_by_kit[m.kit_id].append(
            RdoKitFusaoMaterialRead(
                id=m.id,
                codigo_sap=m.codigo_sap,
                quantidade=m.quantidade,
                ordem=m.ordem,
                material_mestre_id=m.material_mestre_id,
                descricao=mestre.descricao if mestre is not None else None,
                unidade=mestre.unidade if mestre is not None else None,
            )
        )

    svcs_by_kit: dict[uuid.UUID, list[RdoKitFusaoServicoRead]] = defaultdict(list)
    for s in svc_rows:
        mestre_s = _resolve_servico_mestre(s.servico_lpu, s.servico_mestre_id, svc_by_id, svc_by_lpu)
        svcs_by_kit[s.kit_id].append(
            RdoKitFusaoServicoRead(
                id=s.id,
                servico_lpu=s.servico_lpu,
                quantidade=s.quantidade,
                ordem=s.ordem,
                servico_mestre_id=s.servico_mestre_id,
                descricao=mestre_s.descricao if mestre_s is not None else None,
                unidade=mestre_s.unidade if mestre_s is not None else None,
            )
        )

    return [
        RdoKitFusaoRead(
            id=kit.id,
            elemento=kit.elemento,
            categoria=kit.categoria,
            servico_lpu=kit.servico_lpu,
            qtd_servico=kit.qtd_servico,
            ativo=kit.ativo,
            servico_mestre_id=kit.servico_mestre_id,
            materiais=mats_by_kit.get(kit.id, []),
            servicos=svcs_by_kit.get(kit.id, []),
        )
        for kit in kits
    ]


async def _reconcile_kit_fusao_materiais(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    kit_id: uuid.UUID,
    materiais: Sequence[RdoKitFusaoMaterialInput],
) -> None:
    mat_by_id, mat_by_sap = await _load_materiais_mestre_map(session, workspace_id)
    existing = (
        await session.execute(
            select(RdoKitFusaoMaterial).where(
                RdoKitFusaoMaterial.workspace_id == workspace_id,
                RdoKitFusaoMaterial.kit_id == kit_id,
            )
        )
    ).scalars().all()
    existing_by_key = {row.codigo_sap.strip().upper(): row for row in existing}

    desired_keys: set[str] = set()
    for idx, inp in enumerate(materiais, start=1):
        sap = _clean_req_str(inp.codigo_sap, "codigo_sap")
        qty = _validate_non_negative_qty("quantidade", inp.quantidade)
        ordem = inp.ordem if inp.ordem is not None else idx
        key = sap.upper()
        if key in desired_keys:
            continue
        desired_keys.add(key)
        resolved = _resolve_material_mestre(sap, inp.material_mestre_id, mat_by_id, mat_by_sap)
        resolved_id = resolved.id if resolved is not None else inp.material_mestre_id

        if key in existing_by_key:
            row = existing_by_key[key]
            row.codigo_sap = sap
            row.quantidade = qty
            row.ordem = ordem
            row.material_mestre_id = resolved_id
        else:
            session.add(
                RdoKitFusaoMaterial(
                    workspace_id=workspace_id,
                    kit_id=kit_id,
                    codigo_sap=sap,
                    quantidade=qty,
                    ordem=ordem,
                    material_mestre_id=resolved_id,
                )
            )

    for key, row in existing_by_key.items():
        if key not in desired_keys:
            await session.delete(row)

    await session.flush()


async def _reconcile_kit_fusao_servicos(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    kit_id: uuid.UUID,
    servicos: Sequence[RdoKitFusaoServicoInput],
) -> None:
    svc_by_id, svc_by_lpu = await _load_servicos_mestre_map(session, workspace_id)
    existing = (
        await session.execute(
            select(RdoKitFusaoServico).where(
                RdoKitFusaoServico.workspace_id == workspace_id,
                RdoKitFusaoServico.kit_id == kit_id,
            )
        )
    ).scalars().all()
    existing_by_key = {row.servico_lpu.strip().upper(): row for row in existing}

    desired_keys: set[str] = set()
    for idx, inp in enumerate(servicos, start=1):
        lpu = _clean_req_str(inp.servico_lpu, "servico_lpu")
        qty = _validate_non_negative_qty("quantidade", inp.quantidade)
        ordem = inp.ordem if inp.ordem is not None else idx
        key = lpu.upper()
        if key in desired_keys:
            continue
        desired_keys.add(key)
        resolved = _resolve_servico_mestre(lpu, inp.servico_mestre_id, svc_by_id, svc_by_lpu)
        resolved_id = resolved.id if resolved is not None else inp.servico_mestre_id

        if key in existing_by_key:
            row = existing_by_key[key]
            row.servico_lpu = lpu
            row.quantidade = qty
            row.ordem = ordem
            row.servico_mestre_id = resolved_id
        else:
            session.add(
                RdoKitFusaoServico(
                    workspace_id=workspace_id,
                    kit_id=kit_id,
                    servico_lpu=lpu,
                    quantidade=qty,
                    ordem=ordem,
                    servico_mestre_id=resolved_id,
                )
            )

    for key, row in existing_by_key.items():
        if key not in desired_keys:
            await session.delete(row)

    await session.flush()


async def list_kits_fusao(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    ativo: bool | None = None,
) -> list[RdoKitFusaoRead]:
    stmt = select(RdoKitFusao).where(RdoKitFusao.workspace_id == workspace_id)
    if ativo is not None:
        stmt = stmt.where(RdoKitFusao.ativo.is_(ativo))
    rows = (await session.execute(stmt.order_by(RdoKitFusao.elemento.asc()))).scalars().all()
    return await _build_kits_fusao_read(session, workspace_id, rows)


async def create_kit_fusao(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    body: RdoKitFusaoCreate,
) -> RdoKitFusaoRead:
    elemento = _clean_req_str(body.elemento, "elemento")
    categoria = _clean_req_str(body.categoria, "categoria")
    servico_lpu = _clean_opt_str(body.servico_lpu)
    qtd_servico = _validate_non_negative_qty("qtd_servico", body.qtd_servico)

    dup = (
        await session.execute(
            select(RdoKitFusao.id).where(
                RdoKitFusao.workspace_id == workspace_id,
                func.lower(RdoKitFusao.elemento) == elemento.lower(),
            )
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppException(
            message=f"Já existe kit de fusão cadastrado para o elemento '{elemento}'.",
            status_code=409,
            code="RDO_KIT_FUSAO_DUPLICATE",
        )

    svc_by_id, svc_by_lpu = await _load_servicos_mestre_map(session, workspace_id)
    resolved_svc = _resolve_servico_mestre(servico_lpu, body.servico_mestre_id, svc_by_id, svc_by_lpu)

    kit = RdoKitFusao(
        workspace_id=workspace_id,
        elemento=elemento,
        categoria=categoria,
        servico_lpu=servico_lpu,
        qtd_servico=qtd_servico,
        ativo=body.ativo,
        servico_mestre_id=resolved_svc.id if resolved_svc is not None else body.servico_mestre_id,
    )
    session.add(kit)
    await session.flush()

    if body.materiais:
        await _reconcile_kit_fusao_materiais(session, workspace_id, kit.id, body.materiais)
    if body.servicos:
        await _reconcile_kit_fusao_servicos(session, workspace_id, kit.id, body.servicos)

    items = await _build_kits_fusao_read(session, workspace_id, [kit])
    return items[0]


async def update_kit_fusao(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
    body: RdoKitFusaoUpdate,
) -> RdoKitFusaoRead:
    kit = (
        await session.execute(
            select(RdoKitFusao).where(
                RdoKitFusao.id == item_id,
                RdoKitFusao.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if kit is None:
        raise NotFoundException(message="Kit de fusão não encontrado.")

    fields = body.model_fields_set
    if "elemento" in fields and body.elemento is not None:
        novo_elem = _clean_req_str(body.elemento, "elemento")
        if novo_elem.lower() != kit.elemento.lower():
            dup = (
                await session.execute(
                    select(RdoKitFusao.id).where(
                        RdoKitFusao.workspace_id == workspace_id,
                        func.lower(RdoKitFusao.elemento) == novo_elem.lower(),
                        RdoKitFusao.id != kit.id,
                    )
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise AppException(
                    message=f"Já existe kit de fusão cadastrado para o elemento '{novo_elem}'.",
                    status_code=409,
                    code="RDO_KIT_FUSAO_DUPLICATE",
                )
        kit.elemento = novo_elem
    if "categoria" in fields and body.categoria is not None:
        kit.categoria = _clean_req_str(body.categoria, "categoria")
    if "servico_lpu" in fields:
        kit.servico_lpu = _clean_opt_str(body.servico_lpu)
    if "qtd_servico" in fields and body.qtd_servico is not None:
        kit.qtd_servico = _validate_non_negative_qty("qtd_servico", body.qtd_servico)
    if "ativo" in fields and body.ativo is not None:
        kit.ativo = body.ativo
    if "servico_mestre_id" in fields:
        kit.servico_mestre_id = body.servico_mestre_id

    await session.flush()
    if "materiais" in fields and body.materiais is not None:
        await _reconcile_kit_fusao_materiais(session, workspace_id, kit.id, body.materiais)
    if "servicos" in fields and body.servicos is not None:
        await _reconcile_kit_fusao_servicos(session, workspace_id, kit.id, body.servicos)

    items = await _build_kits_fusao_read(session, workspace_id, [kit])
    return items[0]


async def delete_kit_fusao(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
) -> RdoDeleteResponse:
    kit = (
        await session.execute(
            select(RdoKitFusao).where(
                RdoKitFusao.id == item_id,
                RdoKitFusao.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if kit is None:
        raise NotFoundException(message="Kit de fusão não encontrado.")

    await session.delete(kit)
    await session.flush()
    return RdoDeleteResponse(ok=True, id=item_id)


# =============================================================================
# 8. KITS LANÇAMENTO (COM VAO_METROS E CONSIDERA_VAO)
# =============================================================================


async def _build_kits_lancamento_read(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    kits: Sequence[RdoKitLancamento],
) -> list[RdoKitLancamentoRead]:
    if not kits:
        return []

    kit_ids = [k.id for k in kits]
    mat_rows = (
        await session.execute(
            select(RdoKitLancamentoMaterial)
            .where(
                RdoKitLancamentoMaterial.workspace_id == workspace_id,
                RdoKitLancamentoMaterial.kit_id.in_(kit_ids),
            )
            .order_by(RdoKitLancamentoMaterial.ordem.asc(), RdoKitLancamentoMaterial.codigo_sap.asc())
        )
    ).scalars().all()
    svc_rows = (
        await session.execute(
            select(RdoKitLancamentoServico)
            .where(
                RdoKitLancamentoServico.workspace_id == workspace_id,
                RdoKitLancamentoServico.kit_id.in_(kit_ids),
            )
            .order_by(RdoKitLancamentoServico.ordem.asc(), RdoKitLancamentoServico.servico_lpu.asc())
        )
    ).scalars().all()

    mat_by_id, mat_by_sap = await _load_materiais_mestre_map(session, workspace_id)
    svc_by_id, svc_by_lpu = await _load_servicos_mestre_map(session, workspace_id)

    mats_by_kit: dict[uuid.UUID, list[RdoKitLancamentoMaterialRead]] = defaultdict(list)
    for m in mat_rows:
        mestre = _resolve_material_mestre(m.codigo_sap, m.material_mestre_id, mat_by_id, mat_by_sap)
        mats_by_kit[m.kit_id].append(
            RdoKitLancamentoMaterialRead(
                id=m.id,
                codigo_sap=m.codigo_sap,
                quantidade=m.quantidade,
                ordem=m.ordem,
                considera_vao=m.considera_vao,
                material_mestre_id=m.material_mestre_id,
                descricao=mestre.descricao if mestre is not None else None,
                unidade=mestre.unidade if mestre is not None else None,
            )
        )

    svcs_by_kit: dict[uuid.UUID, list[RdoKitLancamentoServicoRead]] = defaultdict(list)
    for s in svc_rows:
        mestre_s = _resolve_servico_mestre(s.servico_lpu, s.servico_mestre_id, svc_by_id, svc_by_lpu)
        svcs_by_kit[s.kit_id].append(
            RdoKitLancamentoServicoRead(
                id=s.id,
                servico_lpu=s.servico_lpu,
                quantidade=s.quantidade,
                ordem=s.ordem,
                considera_vao=s.considera_vao,
                servico_mestre_id=s.servico_mestre_id,
                descricao=mestre_s.descricao if mestre_s is not None else None,
                unidade=mestre_s.unidade if mestre_s is not None else None,
            )
        )

    return [
        RdoKitLancamentoRead(
            id=kit.id,
            elemento=kit.elemento,
            categoria=kit.categoria,
            vao_metros=kit.vao_metros,
            servico_lpu=kit.servico_lpu,
            qtd_servico=kit.qtd_servico,
            ativo=kit.ativo,
            servico_mestre_id=kit.servico_mestre_id,
            materiais=mats_by_kit.get(kit.id, []),
            servicos=svcs_by_kit.get(kit.id, []),
        )
        for kit in kits
    ]


async def _reconcile_kit_lancamento_materiais(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    kit_id: uuid.UUID,
    materiais: Sequence[RdoKitLancamentoMaterialInput],
) -> None:
    mat_by_id, mat_by_sap = await _load_materiais_mestre_map(session, workspace_id)
    existing = (
        await session.execute(
            select(RdoKitLancamentoMaterial).where(
                RdoKitLancamentoMaterial.workspace_id == workspace_id,
                RdoKitLancamentoMaterial.kit_id == kit_id,
            )
        )
    ).scalars().all()
    existing_by_key = {row.codigo_sap.strip().upper(): row for row in existing}

    desired_keys: set[str] = set()
    for idx, inp in enumerate(materiais, start=1):
        sap = _clean_req_str(inp.codigo_sap, "codigo_sap")
        qty = _validate_non_negative_qty("quantidade", inp.quantidade)
        ordem = inp.ordem if inp.ordem is not None else idx
        key = sap.upper()
        if key in desired_keys:
            continue
        desired_keys.add(key)
        resolved = _resolve_material_mestre(sap, inp.material_mestre_id, mat_by_id, mat_by_sap)
        resolved_id = resolved.id if resolved is not None else inp.material_mestre_id

        if key in existing_by_key:
            row = existing_by_key[key]
            row.codigo_sap = sap
            row.quantidade = qty
            row.ordem = ordem
            row.considera_vao = inp.considera_vao
            row.material_mestre_id = resolved_id
        else:
            session.add(
                RdoKitLancamentoMaterial(
                    workspace_id=workspace_id,
                    kit_id=kit_id,
                    codigo_sap=sap,
                    quantidade=qty,
                    ordem=ordem,
                    considera_vao=inp.considera_vao,
                    material_mestre_id=resolved_id,
                )
            )

    for key, row in existing_by_key.items():
        if key not in desired_keys:
            await session.delete(row)

    await session.flush()


async def _reconcile_kit_lancamento_servicos(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    kit_id: uuid.UUID,
    servicos: Sequence[RdoKitLancamentoServicoInput],
) -> None:
    svc_by_id, svc_by_lpu = await _load_servicos_mestre_map(session, workspace_id)
    existing = (
        await session.execute(
            select(RdoKitLancamentoServico).where(
                RdoKitLancamentoServico.workspace_id == workspace_id,
                RdoKitLancamentoServico.kit_id == kit_id,
            )
        )
    ).scalars().all()
    existing_by_key = {row.servico_lpu.strip().upper(): row for row in existing}

    desired_keys: set[str] = set()
    for idx, inp in enumerate(servicos, start=1):
        lpu = _clean_req_str(inp.servico_lpu, "servico_lpu")
        qty = _validate_non_negative_qty("quantidade", inp.quantidade)
        ordem = inp.ordem if inp.ordem is not None else idx
        key = lpu.upper()
        if key in desired_keys:
            continue
        desired_keys.add(key)
        resolved = _resolve_servico_mestre(lpu, inp.servico_mestre_id, svc_by_id, svc_by_lpu)
        resolved_id = resolved.id if resolved is not None else inp.servico_mestre_id

        if key in existing_by_key:
            row = existing_by_key[key]
            row.servico_lpu = lpu
            row.quantidade = qty
            row.ordem = ordem
            row.considera_vao = inp.considera_vao
            row.servico_mestre_id = resolved_id
        else:
            session.add(
                RdoKitLancamentoServico(
                    workspace_id=workspace_id,
                    kit_id=kit_id,
                    servico_lpu=lpu,
                    quantidade=qty,
                    ordem=ordem,
                    considera_vao=inp.considera_vao,
                    servico_mestre_id=resolved_id,
                )
            )

    for key, row in existing_by_key.items():
        if key not in desired_keys:
            await session.delete(row)

    await session.flush()


async def list_kits_lancamento(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    ativo: bool | None = None,
) -> list[RdoKitLancamentoRead]:
    stmt = select(RdoKitLancamento).where(RdoKitLancamento.workspace_id == workspace_id)
    if ativo is not None:
        stmt = stmt.where(RdoKitLancamento.ativo.is_(ativo))
    rows = (await session.execute(stmt.order_by(RdoKitLancamento.elemento.asc()))).scalars().all()
    return await _build_kits_lancamento_read(session, workspace_id, rows)


async def create_kit_lancamento(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    body: RdoKitLancamentoCreate,
) -> RdoKitLancamentoRead:
    elemento = _clean_req_str(body.elemento, "elemento")
    categoria = _clean_req_str(body.categoria, "categoria")
    servico_lpu = _clean_opt_str(body.servico_lpu)
    qtd_servico = _validate_non_negative_qty("qtd_servico", body.qtd_servico)
    if body.vao_metros <= 0:
        raise AppException(
            message="O parâmetro 'vao_metros' deve ser maior que zero.",
            status_code=400,
            code="RDO_INVALID_VAO",
        )

    dup = (
        await session.execute(
            select(RdoKitLancamento.id).where(
                RdoKitLancamento.workspace_id == workspace_id,
                func.lower(RdoKitLancamento.elemento) == elemento.lower(),
            )
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppException(
            message=f"Já existe kit de lançamento cadastrado para o elemento '{elemento}'.",
            status_code=409,
            code="RDO_KIT_LANCAMENTO_DUPLICATE",
        )

    svc_by_id, svc_by_lpu = await _load_servicos_mestre_map(session, workspace_id)
    resolved_svc = _resolve_servico_mestre(servico_lpu, body.servico_mestre_id, svc_by_id, svc_by_lpu)

    kit = RdoKitLancamento(
        workspace_id=workspace_id,
        elemento=elemento,
        categoria=categoria,
        vao_metros=float(body.vao_metros),
        servico_lpu=servico_lpu,
        qtd_servico=qtd_servico,
        ativo=body.ativo,
        servico_mestre_id=resolved_svc.id if resolved_svc is not None else body.servico_mestre_id,
    )
    session.add(kit)
    await session.flush()

    if body.materiais:
        await _reconcile_kit_lancamento_materiais(session, workspace_id, kit.id, body.materiais)
    if body.servicos:
        await _reconcile_kit_lancamento_servicos(session, workspace_id, kit.id, body.servicos)

    items = await _build_kits_lancamento_read(session, workspace_id, [kit])
    return items[0]


async def update_kit_lancamento(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
    body: RdoKitLancamentoUpdate,
) -> RdoKitLancamentoRead:
    kit = (
        await session.execute(
            select(RdoKitLancamento).where(
                RdoKitLancamento.id == item_id,
                RdoKitLancamento.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if kit is None:
        raise NotFoundException(message="Kit de lançamento não encontrado.")

    fields = body.model_fields_set
    if "elemento" in fields and body.elemento is not None:
        novo_elem = _clean_req_str(body.elemento, "elemento")
        if novo_elem.lower() != kit.elemento.lower():
            dup = (
                await session.execute(
                    select(RdoKitLancamento.id).where(
                        RdoKitLancamento.workspace_id == workspace_id,
                        func.lower(RdoKitLancamento.elemento) == novo_elem.lower(),
                        RdoKitLancamento.id != kit.id,
                    )
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise AppException(
                    message=f"Já existe kit de lançamento cadastrado para o elemento '{novo_elem}'.",
                    status_code=409,
                    code="RDO_KIT_LANCAMENTO_DUPLICATE",
                )
        kit.elemento = novo_elem
    if "categoria" in fields and body.categoria is not None:
        kit.categoria = _clean_req_str(body.categoria, "categoria")
    if "vao_metros" in fields and body.vao_metros is not None:
        if body.vao_metros <= 0:
            raise AppException(
                message="O parâmetro 'vao_metros' deve ser maior que zero.",
                status_code=400,
                code="RDO_INVALID_VAO",
            )
        kit.vao_metros = float(body.vao_metros)
    if "servico_lpu" in fields:
        kit.servico_lpu = _clean_opt_str(body.servico_lpu)
    if "qtd_servico" in fields and body.qtd_servico is not None:
        kit.qtd_servico = _validate_non_negative_qty("qtd_servico", body.qtd_servico)
    if "ativo" in fields and body.ativo is not None:
        kit.ativo = body.ativo
    if "servico_mestre_id" in fields:
        kit.servico_mestre_id = body.servico_mestre_id

    await session.flush()
    if "materiais" in fields and body.materiais is not None:
        await _reconcile_kit_lancamento_materiais(session, workspace_id, kit.id, body.materiais)
    if "servicos" in fields and body.servicos is not None:
        await _reconcile_kit_lancamento_servicos(session, workspace_id, kit.id, body.servicos)

    items = await _build_kits_lancamento_read(session, workspace_id, [kit])
    return items[0]


async def delete_kit_lancamento(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
) -> RdoDeleteResponse:
    kit = (
        await session.execute(
            select(RdoKitLancamento).where(
                RdoKitLancamento.id == item_id,
                RdoKitLancamento.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if kit is None:
        raise NotFoundException(message="Kit de lançamento não encontrado.")

    await session.delete(kit)
    await session.flush()
    return RdoDeleteResponse(ok=True, id=item_id)


# =============================================================================
# 9. USUÁRIOS (EQUIPE INTERNA)
# =============================================================================


async def _build_usuarios_read(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    profiles: Sequence[RdoUserProfile],
) -> list[RdoUsuarioRead]:
    if not profiles:
        return []

    user_ids = [p.user_id for p in profiles]
    users_map = {
        u.id: u
        for u in (await session.execute(select(User).where(User.id.in_(user_ids)))).scalars().all()
    }
    members_map = {
        m.user_id: m
        for m in (
            await session.execute(
                select(WorkspaceMember).where(
                    WorkspaceMember.workspace_id == workspace_id,
                    WorkspaceMember.user_id.in_(user_ids),
                )
            )
        )
        .scalars()
        .all()
    }

    result: list[RdoUsuarioRead] = []
    for prof in profiles:
        user = users_map.get(prof.user_id)
        member = members_map.get(prof.user_id)
        result.append(
            RdoUsuarioRead(
                id=prof.id,
                user_id=prof.user_id,
                person_id=prof.person_id,
                nome=user.full_name if user is not None else (prof.apelido_rdo or ""),
                email=user.email if user is not None else "",
                login_alias=prof.login_alias,
                apelido_rdo=prof.apelido_rdo,
                perfil=prof.perfil,
                ativo=prof.ativo,
                workspace_role=member.role.value if member is not None else None,
                allowed_modules=list(member.allowed_modules)
                if member is not None and member.allowed_modules is not None
                else None,
            )
        )
    return result


async def list_usuarios(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    ativo: bool | None = None,
) -> list[RdoUsuarioRead]:
    stmt = select(RdoUserProfile).where(
        RdoUserProfile.workspace_id == workspace_id,
        RdoUserProfile.perfil.in_(sorted(STAFF_PERFIS)),
    )
    if ativo is not None:
        stmt = stmt.where(RdoUserProfile.ativo.is_(ativo))
    profiles = (
        await session.execute(stmt.order_by(RdoUserProfile.perfil.asc(), RdoUserProfile.created_at.asc()))
    ).scalars().all()
    return await _build_usuarios_read(session, workspace_id, profiles)


async def create_usuario(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    body: RdoUsuarioCreate,
) -> RdoUsuarioRead:
    nome = _clean_req_str(body.nome, "nome")
    email = _clean_req_str(body.email, "email").lower()
    perfil = body.perfil.strip().lower()
    if perfil not in STAFF_PERFIS:
        raise AppException(
            message="Perfil inválido para equipe interna. Use 'admin', 'encarregado' ou 'operador'.",
            status_code=400,
            code="RDO_INVALID_STAFF_PERFIL",
        )

    login_alias = _clean_opt_str(body.login_alias)
    apelido_rdo = _clean_opt_str(body.apelido_rdo)

    if login_alias is not None:
        dup_alias = (
            await session.execute(
                select(RdoUserProfile.id).where(
                    RdoUserProfile.workspace_id == workspace_id,
                    func.lower(RdoUserProfile.login_alias) == login_alias.lower(),
                )
            )
        ).scalar_one_or_none()
        if dup_alias is not None:
            raise AppException(
                message=f"O login_alias '{login_alias}' já está em uso neste workspace.",
                status_code=409,
                code="RDO_LOGIN_ALIAS_DUPLICATE",
            )

    user = (
        await session.execute(select(User).where(func.lower(User.email) == email))
    ).scalar_one_or_none()
    if user is not None:
        existing_prof = (
            await session.execute(
                select(RdoUserProfile.id).where(
                    RdoUserProfile.workspace_id == workspace_id,
                    RdoUserProfile.user_id == user.id,
                )
            )
        ).scalar_one_or_none()
        if existing_prof is not None:
            raise AppException(
                message=f"O usuário '{email}' já possui um perfil RDO neste workspace.",
                status_code=409,
                code="RDO_USUARIO_DUPLICATE",
            )
    else:
        user = User(
            email=email,
            hashed_password=get_password_hash(body.senha),
            full_name=nome,
            is_active=body.ativo,
            is_superuser=False,
        )
        session.add(user)
        await session.flush()

    member = (
        await session.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if member is None:
        member = WorkspaceMember(
            workspace_id=workspace_id,
            user_id=user.id,
            role=WorkspaceRole.ADMIN if perfil == "admin" else WorkspaceRole.MEMBER,
            allowed_modules=[RDO_ALLOWED_MODULE],
        )
        session.add(member)
        await session.flush()
    elif member.allowed_modules is not None and RDO_ALLOWED_MODULE not in member.allowed_modules:
        member.allowed_modules = [*member.allowed_modules, RDO_ALLOWED_MODULE]
        await session.flush()

    profile = RdoUserProfile(
        workspace_id=workspace_id,
        user_id=user.id,
        perfil=perfil,
        login_alias=login_alias,
        apelido_rdo=apelido_rdo,
        ativo=body.ativo,
    )
    session.add(profile)
    await session.flush()

    items = await _build_usuarios_read(session, workspace_id, [profile])
    return items[0]


async def update_usuario(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    profile_id: uuid.UUID,
    body: RdoUsuarioUpdate,
) -> RdoUsuarioRead:
    profile = (
        await session.execute(
            select(RdoUserProfile).where(
                RdoUserProfile.id == profile_id,
                RdoUserProfile.workspace_id == workspace_id,
                RdoUserProfile.perfil.in_(sorted(STAFF_PERFIS)),
            )
        )
    ).scalar_one_or_none()
    if profile is None:
        raise NotFoundException(message="Usuário interno RDO não encontrado.")

    user = (await session.execute(select(User).where(User.id == profile.user_id))).scalar_one()
    member = (
        await session.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == user.id,
            )
        )
    ).scalar_one_or_none()

    fields = body.model_fields_set
    if "nome" in fields and body.nome is not None:
        user.full_name = _clean_req_str(body.nome, "nome")

    if "email" in fields and body.email is not None:
        novo_email = _clean_req_str(body.email, "email").lower()
        if novo_email != user.email.lower():
            dup_email = (
                await session.execute(
                    select(User.id).where(
                        func.lower(User.email) == novo_email,
                        User.id != user.id,
                    )
                )
            ).scalar_one_or_none()
            if dup_email is not None:
                raise AppException(
                    message=f"O e-mail '{novo_email}' já está em uso por outro usuário.",
                    status_code=409,
                    code="RDO_EMAIL_DUPLICATE",
                )
            user.email = novo_email

    if "perfil" in fields and body.perfil is not None:
        novo_perfil = body.perfil.strip().lower()
        if novo_perfil not in STAFF_PERFIS:
            raise AppException(
                message="Perfil inválido para equipe interna. Use 'admin', 'encarregado' ou 'operador'.",
                status_code=400,
                code="RDO_INVALID_STAFF_PERFIL",
            )
        profile.perfil = novo_perfil
        if member is not None and member.role != WorkspaceRole.OWNER:
            member.role = WorkspaceRole.ADMIN if novo_perfil == "admin" else WorkspaceRole.MEMBER

    if "login_alias" in fields:
        novo_alias = _clean_opt_str(body.login_alias)
        if novo_alias is not None:
            dup_alias = (
                await session.execute(
                    select(RdoUserProfile.id).where(
                        RdoUserProfile.workspace_id == workspace_id,
                        func.lower(RdoUserProfile.login_alias) == novo_alias.lower(),
                        RdoUserProfile.id != profile.id,
                    )
                )
            ).scalar_one_or_none()
            if dup_alias is not None:
                raise AppException(
                    message=f"O login_alias '{novo_alias}' já está em uso neste workspace.",
                    status_code=409,
                    code="RDO_LOGIN_ALIAS_DUPLICATE",
                )
        profile.login_alias = novo_alias

    if "apelido_rdo" in fields:
        profile.apelido_rdo = _clean_opt_str(body.apelido_rdo)

    if "ativo" in fields and body.ativo is not None:
        profile.ativo = body.ativo

    if "nova_senha" in fields and body.nova_senha is not None:
        clean_pass = body.nova_senha.strip()
        if clean_pass:
            if len(clean_pass) < 4:
                raise AppException(
                    message="A nova senha deve ter pelo menos 4 caracteres.",
                    status_code=400,
                    code="RDO_WEAK_PASSWORD",
                )
            user.hashed_password = get_password_hash(clean_pass)

    await session.flush()
    items = await _build_usuarios_read(session, workspace_id, [profile])
    return items[0]
