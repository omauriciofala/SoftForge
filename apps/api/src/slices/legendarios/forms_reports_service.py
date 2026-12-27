from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, NotFoundException
from src.core.phone_utils import digits_only, normalize_br_phone_canonical
from src.core.slugs import generate_unique_slug
from src.slices.legendarios.auth_service import format_numero_legendario, normalize_cpf
from src.slices.legendarios.base_service import ensure_person_in_legendarios_group
from src.slices.legendarios.catalog_service import (
    _resolve_effective_base_id,
    ensure_tz,
    find_or_create_igreja_by_nome,
    list_igrejas_catalog,
    list_setores_catalog,
)
from src.slices.legendarios.deps import (
    FUNCOES_SERVO,
    SAO_PAULO_TZ,
    LegendarioActorContext,
    clean_display_name,
    format_br_phone_display,
    format_top_label,
    format_whatsapp_url,
    parse_date_flexible,
    strip_accents_lower,
)
from src.slices.legendarios.events_presence_service import _build_qr_svg_data_uri
from src.slices.legendarios.models import (
    LegendarioCidade,
    LegendarioEvento,
    LegendarioFormulario,
    LegendarioFormularioResposta,
    LegendarioIgreja,
    LegendarioPatch,
    LegendarioPresenca,
    LegendarioPresencaPessoa,
    LegendarioProfile,
    LegendarioServo,
    LegendarioSetor,
)
from src.slices.legendarios.schemas import (
    CensoIdentificarRequest,
    CensoIgrejaRegistrarRequest,
    CensoServosRegistrarRequest,
    FormularioCreateRequest,
    FormularioReopenRequest,
    FormularioSlugUpdateRequest,
    FormularioSubmitRequest,
)
from src.slices.legendarios.servos_patches_service import sync_legacy_servos_event
from src.slices.pessoas.models import PessoasPerson

FORMULARIO_TIPOS: dict[str, str] = {
    "captura_numeros": "Captura de Números",
    "censo": "Censo / Recenseamento",
    "generico": "Formulário Geral",
}


def _is_formulario_effective_open(form: LegendarioFormulario, now: datetime | None = None) -> bool:
    if not form.is_open:
        return False
    ref_now = ensure_tz(now or datetime.now(UTC))
    assert ref_now is not None
    dfim = ensure_tz(form.data_fim)
    if dfim is not None and ref_now > dfim:
        return False
    return True


def _serialize_formulario(
    form: LegendarioFormulario,
    respostas_count: int,
    public_origin: str,
) -> dict[str, Any]:
    is_eff_open = _is_formulario_effective_open(form)
    dfim = ensure_tz(form.data_fim)
    exp_min = int((form.config_json or {}).get("expiracao") or 0)
    return {
        "id": str(form.id),
        "codigo": form.codigo,
        "slug": form.slug,
        "titulo": form.titulo,
        "tipo": form.tipo,
        "tipo_label": FORMULARIO_TIPOS.get(form.tipo, form.tipo.replace("_", " ").title()),
        "descricao": form.descricao,
        "status": bool(form.is_open),
        "is_open": is_eff_open,
        "expiracao": exp_min,
        "expiracao_data": dfim.isoformat() if dfim else None,
        "respostas_count": respostas_count,
        "public_url": f"{public_origin.rstrip('/')}/form/{form.slug}",
        "qrcode_url": f"{public_origin.rstrip('/')}/form/{form.slug}/qrcode",
        "pdf_url": f"/api/v1/legendarios/form/{form.slug}/qrcode/pdf",
    }


async def list_formularios(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    public_origin: str,
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    stmt = select(LegendarioFormulario).where(LegendarioFormulario.workspace_id == workspace_id)
    if base_id is not None:
        stmt = stmt.where(LegendarioFormulario.base_id == base_id)
    forms = (
        await session.execute(stmt.order_by(LegendarioFormulario.created_at.asc()))
    ).scalars().all()

    counts_rows = (
        await session.execute(
            select(LegendarioFormularioResposta.formulario_id, func.count(LegendarioFormularioResposta.id))
            .where(LegendarioFormularioResposta.workspace_id == workspace_id)
            .group_by(LegendarioFormularioResposta.formulario_id)
        )
    ).all()
    counts = {r[0]: int(r[1]) for r in counts_rows}
    return {
        "formularios": [_serialize_formulario(f, counts.get(f.id, 0), public_origin) for f in forms],
    }


async def create_formulario(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: FormularioCreateRequest,
    public_origin: str,
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    effective_base_id = await _resolve_effective_base_id(session, workspace_id, base_id)
    clean_slug = await generate_unique_slug(
        session,
        LegendarioFormulario,
        raw_value=req.slug,
        scope_filters=(
            LegendarioFormulario.workspace_id == workspace_id,
            LegendarioFormulario.base_id == effective_base_id,
        ),
        fallback="form",
    )
    now_utc = datetime.now(UTC)
    dfim = (now_utc + timedelta(minutes=req.expiracao)) if (req.is_open and req.expiracao > 0) else None
    cfg = dict(req.config_json or {})
    cfg["expiracao"] = req.expiracao
    form = LegendarioFormulario(
        workspace_id=workspace_id,
        base_id=effective_base_id,
        slug=clean_slug,
        tipo=req.tipo,
        titulo=clean_display_name(req.titulo),
        descricao=req.descricao,
        is_open=req.is_open,
        data_inicio=now_utc if req.is_open else None,
        data_fim=dfim,
        config_json=cfg,
    )
    session.add(form)
    await session.flush()
    return {"message": "Formulário criado com sucesso!", "formulario": _serialize_formulario(form, 0, public_origin)}


async def reopen_formulario(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    formulario_id: uuid.UUID,
    req: FormularioReopenRequest,
) -> dict[str, str]:
    form = (
        await session.execute(
            select(LegendarioFormulario).where(
                LegendarioFormulario.workspace_id == workspace_id,
                LegendarioFormulario.id == formulario_id,
            )
        )
    ).scalar_one_or_none()
    if not form:
        raise NotFoundException(message="Formulário não encontrado.")
    now_utc = datetime.now(UTC)
    form.is_open = True
    form.data_inicio = now_utc
    form.data_fim = (now_utc + timedelta(minutes=req.expiracao)) if req.expiracao > 0 else None
    cfg = dict(form.config_json or {})
    cfg["expiracao"] = req.expiracao
    form.config_json = cfg
    await session.flush()
    return {"message": "Formulário aberto e atualizado com sucesso!"}


async def close_formulario(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    formulario_id: uuid.UUID,
) -> dict[str, str]:
    form = (
        await session.execute(
            select(LegendarioFormulario).where(
                LegendarioFormulario.workspace_id == workspace_id,
                LegendarioFormulario.id == formulario_id,
            )
        )
    ).scalar_one_or_none()
    if not form:
        raise NotFoundException(message="Formulário não encontrado.")
    form.is_open = False
    await session.flush()
    return {"message": "Formulário fechado com sucesso!"}


async def update_formulario_slug(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    formulario_id: uuid.UUID,
    req: FormularioSlugUpdateRequest,
) -> dict[str, str]:
    form = (
        await session.execute(
            select(LegendarioFormulario).where(
                LegendarioFormulario.workspace_id == workspace_id,
                LegendarioFormulario.id == formulario_id,
            )
        )
    ).scalar_one_or_none()
    if not form:
        raise NotFoundException(message="Formulário não encontrado.")

    clean_slug = req.slug.strip().lower()
    dup = (
        await session.execute(
            select(LegendarioFormulario.id).where(
                LegendarioFormulario.workspace_id == workspace_id,
                LegendarioFormulario.base_id == form.base_id,
                LegendarioFormulario.slug == clean_slug,
                LegendarioFormulario.id != form.id,
            )
        )
    ).scalar_one_or_none()
    if dup:
        raise AppException(
            message="Este slug já está sendo usado por outro formulário.",
            status_code=422,
            code="DUPLICATE_SLUG",
        )
    form.slug = clean_slug
    await session.flush()
    return {"message": "Link (slug) do formulário atualizado com sucesso!", "slug": form.slug}


async def list_formulario_respostas(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    formulario_id: uuid.UUID,
) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            select(LegendarioFormularioResposta, PessoasPerson)
            .join(PessoasPerson, PessoasPerson.id == LegendarioFormularioResposta.person_id)
            .where(
                LegendarioFormularioResposta.workspace_id == workspace_id,
                LegendarioFormularioResposta.formulario_id == formulario_id,
            )
            .order_by(LegendarioFormularioResposta.created_at.desc())
        )
    ).all()
    items: list[dict[str, Any]] = []
    for resp, person in rows:
        data = dict(resp.respostas_json or {})
        items.append(
            {
                "id": str(resp.id),
                "user_id": str(resp.person_id),
                "user_name": person.name,
                "user_email": person.ct_main_email,
                "numero_id": data.get("numero_id"),
                "cpf": data.get("cpf"),
                "data_nascimento": data.get("data_nascimento"),
                "acao": data.get("acao"),
                "respondido_em": resp.created_at.isoformat() if resp.created_at else None,
            }
        )
    return items


async def delete_formulario_resposta(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    formulario_id: uuid.UUID,
    resposta_id: uuid.UUID,
) -> dict[str, str]:
    resp = (
        await session.execute(
            select(LegendarioFormularioResposta).where(
                LegendarioFormularioResposta.workspace_id == workspace_id,
                LegendarioFormularioResposta.formulario_id == formulario_id,
                LegendarioFormularioResposta.id == resposta_id,
            )
        )
    ).scalar_one_or_none()
    if not resp:
        raise NotFoundException(message="Resposta não encontrada.")
    await session.delete(resp)
    await session.flush()
    return {"message": "Resposta excluída com sucesso! O Legendário já pode responder novamente."}


async def get_public_formulario(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    slug: str,
    actor: LegendarioActorContext | None,
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    stmt = select(LegendarioFormulario).where(
        LegendarioFormulario.workspace_id == workspace_id,
        LegendarioFormulario.slug == slug.strip(),
    )
    if base_id is not None:
        stmt = stmt.where(LegendarioFormulario.base_id == base_id)
    form = (await session.execute(stmt.limit(1))).scalar_one_or_none()
    if not form:
        raise NotFoundException(message="Formulário não encontrado.")

    is_open = _is_formulario_effective_open(form)
    form_info = {
        "id": str(form.id),
        "slug": form.slug,
        "titulo": form.titulo,
        "tipo_label": FORMULARIO_TIPOS.get(form.tipo, form.tipo.replace("_", " ").title()),
        "descricao": form.descricao,
        "submit_url": f"/api/v1/legendarios/form/{form.slug}/responder",
    }

    if actor is not None:
        ja_respondeu = (
            await session.execute(
                select(LegendarioFormularioResposta.id).where(
                    LegendarioFormularioResposta.workspace_id == workspace_id,
                    LegendarioFormularioResposta.formulario_id == form.id,
                    LegendarioFormularioResposta.person_id == actor.person.id,
                )
            )
        ).scalar_one_or_none() is not None
        if ja_respondeu:
            return {
                "state": "already_submitted",
                "expired": False,
                "formulario": form_info,
                "userSummary": {
                    "id": str(actor.person.id),
                    "name": actor.person.name,
                    "email": actor.user.email,
                    "avatar": actor.profile.avatar_url or actor.user.avatar_url,
                },
                "prefill": {},
                "alreadySubmitted": True,
                "justSubmitted": False,
            }

    if not is_open:
        return {"state": "expired", "expired": True, "formulario": form_info}

    if actor is None:
        return {
            "state": "auth_required",
            "eventoNome": form.titulo,
            "eventoDataHora": f"Formulário • {form_info['tipo_label']}",
            "promptTitle": "Para preencher o formulário, identifique-se abaixo:",
        }

    return {
        "state": "ready",
        "expired": False,
        "formulario": form_info,
        "userSummary": {
            "id": str(actor.person.id),
            "name": actor.person.name,
            "email": actor.user.email,
            "avatar": actor.profile.avatar_url or actor.user.avatar_url,
        },
        "prefill": {
            "numero_id": actor.profile.numero_id or "",
            "cpf": actor.person.doc_num or "",
            "data_nascimento": actor.person.pf_birth_date.isoformat() if actor.person.pf_birth_date else None,
        },
        "alreadySubmitted": False,
        "justSubmitted": False,
    }


async def submit_public_formulario(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    slug: str,
    req: FormularioSubmitRequest,
) -> dict[str, Any]:
    form = (
        await session.execute(
            select(LegendarioFormulario).where(
                LegendarioFormulario.workspace_id == ctx.workspace.id,
                LegendarioFormulario.base_id == ctx.base.id,
                LegendarioFormulario.slug == slug.strip(),
            )
        )
    ).scalar_one_or_none()
    if not form:
        raise NotFoundException(message="Formulário não encontrado.")
    if not _is_formulario_effective_open(form):
        raise AppException(message="Este formulário está encerrado ou expirou.", status_code=422, code="FORM_CLOSED")

    dup_resp = (
        await session.execute(
            select(LegendarioFormularioResposta.id).where(
                LegendarioFormularioResposta.workspace_id == ctx.workspace.id,
                LegendarioFormularioResposta.formulario_id == form.id,
                LegendarioFormularioResposta.person_id == ctx.person.id,
            )
        )
    ).scalar_one_or_none()
    if dup_resp:
        raise AppException(message="Você já respondeu a este formulário.", status_code=422, code="ALREADY_SUBMITTED")

    clean_num = format_numero_legendario(req.numero_id)
    if not clean_num:
        raise AppException(
            message="Informe um Número do Legendário válido (apenas números).",
            status_code=422,
            code="INVALID_NUMERO_ID",
        )
    clean_cpf = normalize_cpf(req.cpf)
    parsed_birth = parse_date_flexible(req.data_nascimento)
    if not parsed_birth:
        raise AppException(
            message="Informe uma Data de Nascimento válida (DD/MM/AAAA).",
            status_code=422,
            code="INVALID_BIRTHDATE",
        )

    other_cpf = (
        await session.execute(
            select(PessoasPerson.id).where(
                PessoasPerson.workspace_id == ctx.workspace.id,
                PessoasPerson.doc_num == clean_cpf,
                PessoasPerson.id != ctx.person.id,
                PessoasPerson.is_trashed.is_(False),
            )
        )
    ).scalar_one_or_none()
    if other_cpf:
        raise AppException(
            message="Este CPF já está vinculado a outro cadastro no sistema.",
            status_code=422,
            code="DUPLICATE_CPF",
        )

    other_num = (
        await session.execute(
            select(LegendarioProfile.id)
            .join(PessoasPerson, PessoasPerson.id == LegendarioProfile.person_id)
            .where(
                LegendarioProfile.workspace_id == ctx.workspace.id,
                LegendarioProfile.numero_id == clean_num,
                LegendarioProfile.person_id != ctx.person.id,
                PessoasPerson.is_trashed.is_(False),
            )
        )
    ).scalar_one_or_none()
    if other_num:
        raise AppException(
            message="Este Número do Legendário já está vinculado a outro CPF.",
            status_code=422,
            code="DUPLICATE_NUMERO_ID",
        )

    prev_num = ctx.profile.numero_id
    ctx.person.doc_num = clean_cpf
    ctx.person.pf_birth_date = parsed_birth
    ctx.profile.numero_id = clean_num
    if not ctx.profile.papel or ctx.profile.papel == "senderista":
        ctx.profile.papel = "legendario"

    acao = "cadastrado" if not prev_num else "atualizado"
    session.add(
        LegendarioFormularioResposta(
            workspace_id=ctx.workspace.id,
            formulario_id=form.id,
            person_id=ctx.person.id,
            respostas_json={
                "numero_id": clean_num,
                "cpf": clean_cpf,
                "data_nascimento": parsed_birth.isoformat(),
                "numero_id_anterior": prev_num,
                "acao": acao,
            },
        )
    )
    await session.flush()

    return {
        "message": "Seus dados foram registrados com sucesso!",
        "acao": acao,
        "alreadySubmitted": True,
        "justSubmitted": True,
    }


async def get_formulario_qrcode(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    slug: str,
    public_origin: str,
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    stmt = select(LegendarioFormulario).where(
        LegendarioFormulario.workspace_id == workspace_id,
        LegendarioFormulario.slug == slug.strip(),
    )
    if base_id is not None:
        stmt = stmt.where(LegendarioFormulario.base_id == base_id)
    form = (await session.execute(stmt.limit(1))).scalar_one_or_none()
    if not form:
        raise NotFoundException(message="Formulário não encontrado.")

    count = int(
        (
            await session.execute(
                select(func.count(LegendarioFormularioResposta.id)).where(
                    LegendarioFormularioResposta.formulario_id == form.id
                )
            )
        ).scalar_one()
        or 0
    )
    expired = not _is_formulario_effective_open(form)
    confirm_url = f"{public_origin.rstrip('/')}/form/{form.slug}"
    svg_str, data_uri = _build_qr_svg_data_uri(confirm_url)
    info = _serialize_formulario(form, count, public_origin)
    return {
        "presenca": {
            "id": str(form.id),
            "effective_id": None if expired else str(form.id),
            "descricao": form.descricao,
            "recorrente": False,
            "status": bool(form.is_open),
            "expiracao": info["expiracao"],
            "expiracao_data": info["expiracao_data"],
            "expired": expired,
            "confirmados_count": count,
        },
        "evento": {
            "id": str(form.id),
            "nome": form.titulo,
            "local": f"Tipo: {info['tipo_label']}",
        },
        "confirmUrl": confirm_url,
        "statusUrl": f"/api/v1/legendarios/form/{form.slug}/qrcode/status",
        "pdfUrl": f"/api/v1/legendarios/form/{form.slug}/qrcode/pdf",
        "qrDataUri": data_uri,
        "qrSvg": svg_str,
        "serverNow": datetime.now(UTC).isoformat(),
    }


async def get_formulario_qrcode_status(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    slug: str,
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    stmt = select(LegendarioFormulario).where(
        LegendarioFormulario.workspace_id == workspace_id,
        LegendarioFormulario.slug == slug.strip(),
    )
    if base_id is not None:
        stmt = stmt.where(LegendarioFormulario.base_id == base_id)
    form = (await session.execute(stmt.limit(1))).scalar_one_or_none()
    if not form:
        raise NotFoundException(message="Formulário não encontrado.")
    count = int(
        (
            await session.execute(
                select(func.count(LegendarioFormularioResposta.id)).where(
                    LegendarioFormularioResposta.formulario_id == form.id
                )
            )
        ).scalar_one()
        or 0
    )
    expired = not _is_formulario_effective_open(form)
    dfim = ensure_tz(form.data_fim)
    return {
        "id": str(form.id),
        "effective_id": None if expired else str(form.id),
        "confirmados_count": count,
        "expired": expired,
        "status": bool(form.is_open),
        "expiracao_data": dfim.isoformat() if dfim else None,
        "server_now": datetime.now(UTC).isoformat(),
    }


async def _locate_person_for_censo(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    cpf: str,
    numero_id: str | None,
) -> tuple[PessoasPerson | None, LegendarioProfile | None, str | None]:
    by_cpf = (
        await session.execute(
            select(PessoasPerson).where(
                PessoasPerson.workspace_id == workspace_id,
                PessoasPerson.is_trashed.is_(False),
                PessoasPerson.doc_num == cpf,
            )
        )
    ).scalar_one_or_none()
    if by_cpf:
        prof = (
            await session.execute(
                select(LegendarioProfile).where(
                    LegendarioProfile.workspace_id == workspace_id,
                    LegendarioProfile.person_id == by_cpf.id,
                )
            )
        ).scalar_one_or_none()
        return by_cpf, prof, "cpf"

    if numero_id:
        row = (
            await session.execute(
                select(PessoasPerson, LegendarioProfile)
                .join(LegendarioProfile, LegendarioProfile.person_id == PessoasPerson.id)
                .where(
                    LegendarioProfile.workspace_id == workspace_id,
                    LegendarioProfile.numero_id == numero_id,
                    PessoasPerson.is_trashed.is_(False),
                    or_(PessoasPerson.doc_num.is_(None), PessoasPerson.doc_num == ""),
                )
            )
        ).first()
        if row:
            return row[0], row[1], "numero_id"

    return None, None, None


async def censo_igreja_opcoes(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    igreja_param: str = "",
) -> dict[str, Any]:
    igrejas = await list_igrejas_catalog(session, workspace_id)
    pre = next((i for i in igrejas if i["id"] == igreja_param.strip()), None) if igreja_param.strip() else None
    return {"igrejas": igrejas, "igrejaPreselecionada": pre}


async def censo_igreja_identificar(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: CensoIdentificarRequest,
) -> dict[str, Any]:
    cpf = normalize_cpf(req.cpf)
    num = format_numero_legendario(req.numero_id)
    person, prof, matched_by = await _locate_person_for_censo(session, workspace_id, cpf, num)
    if not person:
        return {
            "encontrado": False,
            "matched_by": None,
            "primeiro_nome": None,
            "possui_numero_id": False,
            "possui_igreja": False,
            "possui_municipio": False,
        }
    first_name = (person.name.split(" ")[0] if person.name else "") or "Legendário"
    return {
        "encontrado": True,
        "matched_by": matched_by,
        "primeiro_nome": first_name,
        "possui_numero_id": bool(prof and prof.numero_id),
        "possui_igreja": bool(prof and (prof.igreja_id or prof.igreja)),
        "possui_municipio": bool(person.addr_city),
    }


async def censo_igreja_registrar(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: CensoIgrejaRegistrarRequest,
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    cpf = normalize_cpf(req.cpf)
    num = format_numero_legendario(req.numero_id)
    cidade = (await session.execute(select(LegendarioCidade).where(LegendarioCidade.id == req.cidade_id))).scalar_one_or_none()
    if not cidade:
        raise AppException(message="Município selecionado é inválido.", status_code=422, code="INVALID_CIDADE")

    clean_igreja = clean_display_name(req.igreja_nome)
    if not req.sem_igreja and req.igreja_id is None and not clean_igreja:
        raise AppException(
            message='Informe o nome da igreja ou marque "Não frequento igreja no momento".',
            status_code=422,
            code="IGREJA_REQUIRED",
        )

    person, prof, _ = await _locate_person_for_censo(session, workspace_id, cpf, num)
    clean_name = clean_display_name(req.nome)
    if not person and len(clean_name) < 3:
        raise AppException(
            message="CPF ainda não localizado na base. Informe seu nome completo para concluir o cadastro.",
            status_code=422,
            code="NEEDS_REGISTRATION",
        )

    if num:
        conflict_stmt = (
            select(LegendarioProfile)
            .join(PessoasPerson, PessoasPerson.id == LegendarioProfile.person_id)
            .where(
                LegendarioProfile.workspace_id == workspace_id,
                LegendarioProfile.numero_id == num,
                PessoasPerson.is_trashed.is_(False),
            )
        )
        if person:
            conflict_stmt = conflict_stmt.where(LegendarioProfile.person_id != person.id)
        if (await session.execute(conflict_stmt)).scalar_one_or_none():
            raise AppException(
                message=f"O Número de Legendário #{num} já está vinculado a outro cadastro.",
                status_code=422,
                code="DUPLICATE_NUMERO_ID",
            )

    igreja_reg: LegendarioIgreja | None = None
    if not req.sem_igreja:
        if req.igreja_id is not None:
            igreja_reg = (
                await session.execute(
                    select(LegendarioIgreja).where(
                        LegendarioIgreja.workspace_id == workspace_id,
                        LegendarioIgreja.id == req.igreja_id,
                    )
                )
            ).scalar_one_or_none()
        if igreja_reg is None:
            igreja_reg = await find_or_create_igreja_by_nome(session, workspace_id, clean_igreja, cidade.id)

    phone_digits = digits_only(req.telefone)
    if person:
        acao = "atualizado"
        if not person.doc_num:
            person.doc_num = cpf
        if not person.addr_city:
            person.addr_city = cidade.nome
            person.addr_state = cidade.uf
            person.addr_ibge_code = cidade.codigo_ibge
        if not person.ct_mobile_phone and len(phone_digits) >= 10:
            person.ct_mobile_phone = phone_digits
            person.ct_whatsapp_phone = normalize_br_phone_canonical(phone_digits)
        if prof is None:
            prof = LegendarioProfile(
                workspace_id=workspace_id,
                base_id=base_id,
                person_id=person.id,
                papel="legendario" if num else "senderista",
            )
            session.add(prof)
        prof.igreja_id = None if req.sem_igreja else (igreja_reg.id if igreja_reg else None)
        prof.igreja = None if req.sem_igreja else (igreja_reg.nome if igreja_reg else None)
        if not prof.numero_id and num:
            prof.numero_id = num
            if not prof.papel or prof.papel == "senderista":
                prof.papel = "legendario"
    else:
        acao = "criado"
        max_code = (
            await session.execute(select(func.max(PessoasPerson.code)).where(PessoasPerson.workspace_id == workspace_id))
        ).scalar_one_or_none()
        pid = uuid.uuid4()
        person = PessoasPerson(
            id=pid,
            workspace_id=workspace_id,
            code=int(max_code or 0) + 1,
            name=clean_name,
            slug=f"legendario-{pid.hex[:8]}",
            doc_num=cpf,
            person_type="PF",
            status="active",
            register_date=date.today(),
            ct_mobile_phone=phone_digits if len(phone_digits) >= 10 else None,
            ct_whatsapp_phone=normalize_br_phone_canonical(phone_digits) if len(phone_digits) >= 10 else None,
            addr_city=cidade.nome,
            addr_state=cidade.uf,
            addr_ibge_code=cidade.codigo_ibge,
            is_user=False,
            is_contact=True,
        )
        session.add(person)
        await session.flush()
        session.add(
            LegendarioProfile(
                workspace_id=workspace_id,
                base_id=base_id,
                person_id=person.id,
                papel="legendario" if num else "senderista",
                numero_id=num,
                igreja_id=None if req.sem_igreja else (igreja_reg.id if igreja_reg else None),
                igreja=None if req.sem_igreja else (igreja_reg.nome if igreja_reg else None),
            )
        )
    await ensure_person_in_legendarios_group(session, workspace_id, person.id)
    await session.flush()
    first_name = (person.name.split(" ")[0] if person.name else "") or "Legendário"
    return {
        "acao": acao,
        "message": (
            "Cadastro realizado e vinculado ao recenseamento com sucesso!"
            if acao == "criado"
            else "Dados atualizados e vinculados ao recenseamento com sucesso!"
        ),
        "primeiro_nome": first_name,
        "sem_igreja": req.sem_igreja,
        "igreja_label": f"{igreja_reg.nome} • {cidade.nome}/{cidade.uf}" if igreja_reg else None,
        "municipio_label": f"{cidade.nome}/{cidade.uf}",
    }


async def censo_servos_opcoes(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    setor_param: str = "",
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    ev_stmt = select(LegendarioEvento).where(
        LegendarioEvento.workspace_id == workspace_id,
        LegendarioEvento.tipo == "top",
    )
    if base_id is not None:
        ev_stmt = ev_stmt.where(LegendarioEvento.base_id == base_id)
    tops = (
        await session.execute(
            ev_stmt.order_by(LegendarioEvento.sem_numero.asc(), LegendarioEvento.numero_top.desc().nullslast())
        )
    ).scalars().all()
    setores = await list_setores_catalog(session, workspace_id)
    pre = next((s for s in setores if s["id"] == setor_param.strip()), None) if setor_param.strip() else None
    return {
        "tops": [
            {
                "id": str(ev.id),
                "numero_top": ev.numero_top if not ev.sem_numero else None,
                "sem_numero": bool(ev.sem_numero),
                "nome": ev.nome,
                "label": format_top_label(ev, short=True) or ev.nome,
            }
            for ev in tops
        ],
        "setores": [{"id": s["id"], "nome": s["nome"]} for s in setores],
        "funcoes": [{"value": k, "label": v} for k, v in FUNCOES_SERVO.items()],
        "setorPreselecionado": pre,
    }


async def censo_servos_identificar(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: CensoIdentificarRequest,
) -> dict[str, Any]:
    cpf = normalize_cpf(req.cpf)
    num = format_numero_legendario(req.numero_id)
    person, prof, matched_by = await _locate_person_for_censo(session, workspace_id, cpf, num)
    if not person:
        return {
            "encontrado": False,
            "matched_by": None,
            "primeiro_nome": None,
            "possui_numero_id": False,
            "atuacoes_count": 0,
        }
    count = int(
        (
            await session.execute(
                select(func.count(LegendarioServo.id)).where(
                    LegendarioServo.workspace_id == workspace_id,
                    LegendarioServo.person_id == person.id,
                )
            )
        ).scalar_one()
        or 0
    )
    first_name = (person.name.split(" ")[0] if person.name else "") or "Legendário"
    return {
        "encontrado": True,
        "matched_by": matched_by,
        "primeiro_nome": first_name,
        "possui_numero_id": bool(prof and prof.numero_id),
        "atuacoes_count": count,
    }


async def censo_servos_registrar(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: CensoServosRegistrarRequest,
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    cpf = normalize_cpf(req.cpf)
    num = format_numero_legendario(req.numero_id)

    top_ids = {item.evento_top_id for item in req.atuacoes}
    setor_ids = {item.setor_id for item in req.atuacoes}

    tops = (
        await session.execute(
            select(LegendarioEvento).where(
                LegendarioEvento.workspace_id == workspace_id,
                LegendarioEvento.tipo == "top",
                LegendarioEvento.id.in_(top_ids),
            )
        )
    ).scalars().all()
    tops_map = {t.id: t for t in tops}
    if len(tops_map) != len(top_ids):
        raise AppException(message="Um ou mais eventos TOP selecionados são inválidos.", status_code=422, code="INVALID_TOP")

    setores = (
        await session.execute(
            select(LegendarioSetor).where(
                LegendarioSetor.workspace_id == workspace_id,
                LegendarioSetor.id.in_(setor_ids),
            )
        )
    ).scalars().all()
    setores_map = {s.id: s for s in setores}
    if len(setores_map) != len(setor_ids):
        raise AppException(message="Um ou mais setores selecionados são inválidos.", status_code=422, code="INVALID_SETOR")

    person, prof, _ = await _locate_person_for_censo(session, workspace_id, cpf, num)
    clean_name = clean_display_name(req.nome)
    if not person and len(clean_name) < 3:
        raise AppException(
            message="CPF ainda não localizado na base. Informe seu nome completo para concluir o cadastro.",
            status_code=422,
            code="NEEDS_REGISTRATION",
        )

    phone_digits = digits_only(req.telefone)
    if person:
        acao = "atualizado"
        if not person.doc_num:
            person.doc_num = cpf
        if not person.ct_mobile_phone and len(phone_digits) >= 10:
            person.ct_mobile_phone = phone_digits
            person.ct_whatsapp_phone = normalize_br_phone_canonical(phone_digits)
        if prof is None:
            prof = LegendarioProfile(
                workspace_id=workspace_id,
                base_id=base_id,
                person_id=person.id,
                papel="legendario" if num else "senderista",
            )
            session.add(prof)
        if not prof.numero_id and num:
            prof.numero_id = num
            if not prof.papel or prof.papel == "senderista":
                prof.papel = "legendario"
    else:
        acao = "criado"
        max_code = (
            await session.execute(select(func.max(PessoasPerson.code)).where(PessoasPerson.workspace_id == workspace_id))
        ).scalar_one_or_none()
        pid = uuid.uuid4()
        person = PessoasPerson(
            id=pid,
            workspace_id=workspace_id,
            code=int(max_code or 0) + 1,
            name=clean_name,
            slug=f"legendario-{pid.hex[:8]}",
            doc_num=cpf,
            person_type="PF",
            status="active",
            register_date=date.today(),
            ct_mobile_phone=phone_digits if len(phone_digits) >= 10 else None,
            ct_whatsapp_phone=normalize_br_phone_canonical(phone_digits) if len(phone_digits) >= 10 else None,
            is_user=False,
            is_contact=True,
        )
        session.add(person)
        await session.flush()
        session.add(
            LegendarioProfile(
                workspace_id=workspace_id,
                base_id=base_id,
                person_id=person.id,
                papel="legendario" if num else "senderista",
                numero_id=num,
            )
        )
    await ensure_person_in_legendarios_group(session, workspace_id, person.id)

    resumo: list[dict[str, str]] = []
    for item in req.atuacoes:
        funcao = item.funcao if item.funcao in FUNCOES_SERVO else "servo"
        ex = (
            await session.execute(
                select(LegendarioServo).where(
                    LegendarioServo.workspace_id == workspace_id,
                    LegendarioServo.person_id == person.id,
                    LegendarioServo.evento_top_id == item.evento_top_id,
                )
            )
        ).scalar_one_or_none()
        if ex:
            ex.setor_id = item.setor_id
            ex.funcao = funcao
        else:
            session.add(
                LegendarioServo(
                    workspace_id=workspace_id,
                    person_id=person.id,
                    evento_top_id=item.evento_top_id,
                    setor_id=item.setor_id,
                    funcao=funcao,
                    origem="autodeclarado",
                )
            )
        await sync_legacy_servos_event(session, workspace_id, person.id, item.evento_top_id)
        top_m = tops_map[item.evento_top_id]
        set_m = setores_map[item.setor_id]
        resumo.append(
            {
                "top_label": format_top_label(top_m, short=True) or top_m.nome,
                "setor_nome": set_m.nome,
                "funcao_label": FUNCOES_SERVO.get(funcao, funcao),
            }
        )

    await session.flush()
    first_name = (person.name.split(" ")[0] if person.name else "") or "Legendário"
    return {
        "acao": acao,
        "message": (
            "Cadastro e atuação como Servo registrados com sucesso!"
            if acao == "criado"
            else "Atuação como Servo registrada e dados atualizados com sucesso!"
        ),
        "primeiro_nome": first_name,
        "total_registradas": len(resumo),
        "atuacoes_resumo": resumo,
    }


async def build_churches_report_data(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    base_id: uuid.UUID | None = None,
    escopo: str = "todos",
    municipio: str = "",
    igreja_id: str = "",
    q: str = "",
    preloaded_people_rows: Sequence[Any] | None = None,
    preloaded_events_map: dict[uuid.UUID, LegendarioEvento] | None = None,
) -> dict[str, Any]:
    clean_escopo = (escopo or "todos").strip().lower()
    if clean_escopo not in {"todos", "igrejas", "desigrejados"}:
        clean_escopo = "todos"
    filter_mun = municipio.strip()
    filter_igr = igreja_id.strip()
    if filter_igr == "desigrejados":
        clean_escopo = "desigrejados"
        filter_igr = ""
    search_norm = strip_accents_lower(q)

    igrejas_rows = (
        await session.execute(select(LegendarioIgreja).where(LegendarioIgreja.workspace_id == workspace_id))
    ).scalars().all()
    igrejas_map = {i.id: i for i in igrejas_rows}

    cidade_ids = {i.cidade_id for i in igrejas_rows if i.cidade_id is not None}
    cidades_map: dict[uuid.UUID, LegendarioCidade] = {}
    if cidade_ids:
        cidades_rows = (
            await session.execute(
                select(LegendarioCidade).where(LegendarioCidade.id.in_(cidade_ids))
            )
        ).scalars().all()
        cidades_map = {c.id: c for c in cidades_rows}

    if preloaded_events_map is not None:
        tops_map = preloaded_events_map
    else:
        tops_stmt = select(LegendarioEvento).where(LegendarioEvento.workspace_id == workspace_id)
        if base_id is not None:
            tops_stmt = tops_stmt.where(LegendarioEvento.base_id == base_id)
        tops_map = {
            e.id: e
            for e in (await session.execute(tops_stmt)).scalars().all()
        }

    if preloaded_people_rows is not None:
        people_rows = preloaded_people_rows
    else:
        people_stmt = (
            select(PessoasPerson, LegendarioProfile)
            .join(
                LegendarioProfile,
                (LegendarioProfile.person_id == PessoasPerson.id)
                & (LegendarioProfile.workspace_id == workspace_id),
            )
            .where(PessoasPerson.workspace_id == workspace_id, PessoasPerson.is_trashed.is_(False))
        )
        if base_id is not None:
            people_stmt = people_stmt.where(LegendarioProfile.base_id == base_id)
        people_rows = (await session.execute(people_stmt)).all()

    all_muns_map: dict[str, dict[str, Any]] = {}
    all_igrs_map: dict[str, dict[str, Any]] = {}
    grouped_churches: dict[str, dict[str, Any]] = {}
    desigrejados_all: list[dict[str, Any]] = []
    total_com_igreja = 0
    total_desigrejados = 0

    for igr in igrejas_rows:
        cid = cidades_map.get(igr.cidade_id) if igr.cidade_id else None
        mun_key = str(cid.id) if cid else "sem_municipio"
        mun_lbl = f"{cid.nome}/{cid.uf}" if cid else "Município não informado"
        all_muns_map.setdefault(
            mun_key,
            {"key": mun_key, "label": mun_lbl, "is_sem_municipio": mun_key == "sem_municipio"},
        )
        all_igrs_map[str(igr.id)] = {
            "id": str(igr.id),
            "nome": igr.nome,
            "municipio_key": mun_key,
            "municipio_label": mun_lbl,
            "label": f"{igr.nome} • {mun_lbl}" if cid else igr.nome,
        }

    for person, profile in people_rows:
        igr_id_str = str(profile.igreja_id) if profile and profile.igreja_id else ""
        igr_nome_raw = clean_display_name(profile.igreja) if profile and profile.igreja else ""
        res_city = person.addr_city or (profile.municipio_comercial if profile else None) or ""
        res_state = (person.addr_state if person.addr_city else (profile.uf_comercial if profile else "")) or ""
        res_city_lbl = (
            f"{res_city}/{res_state.upper()}" if res_city and res_state else (res_city or None)
        )
        ev_top = tops_map.get(profile.evento_top_id) if profile and profile.evento_top_id else None

        row = {
            "id": str(person.id),
            "slug": person.slug or str(person.id),
            "name": person.name,
            "numero_id": format_numero_legendario(profile.numero_id) if profile else None,
            "top_label": format_top_label(ev_top, short=True),
            "telefone": person.ct_mobile_phone,
            "telefone_formatado": format_br_phone_display(person.ct_mobile_phone),
            "whatsapp_url": format_whatsapp_url(person.ct_mobile_phone),
            "municipio_residencial": res_city_lbl,
        }

        if not igr_id_str and not igr_nome_raw:
            total_desigrejados += 1
            desigrejados_all.append(row)
            continue

        total_com_igreja += 1
        igr_reg = igrejas_map.get(profile.igreja_id) if profile and profile.igreja_id else None
        cid = cidades_map.get(igr_reg.cidade_id) if igr_reg and igr_reg.cidade_id else None
        mun_key = str(cid.id) if cid else "sem_municipio"
        mun_lbl = f"{cid.nome}/{cid.uf}" if cid else "Município não informado"
        all_muns_map.setdefault(
            mun_key,
            {"key": mun_key, "label": mun_lbl, "is_sem_municipio": mun_key == "sem_municipio"},
        )
        res_igr_nome = igr_reg.nome if igr_reg else igr_nome_raw
        grp_igr_key = str(igr_reg.id) if igr_reg else f"texto:{strip_accents_lower(res_igr_nome)}"
        all_igrs_map.setdefault(
            grp_igr_key,
            {
                "id": grp_igr_key,
                "nome": res_igr_nome,
                "municipio_key": mun_key,
                "municipio_label": mun_lbl,
                "label": f"{res_igr_nome} • {mun_lbl}" if cid else res_igr_nome,
            },
        )
        if mun_key not in grouped_churches:
            grouped_churches[mun_key] = {
                "key": mun_key,
                "label": mun_lbl,
                "is_sem_municipio": mun_key == "sem_municipio",
                "igrejas_map": {},
            }
        if grp_igr_key not in grouped_churches[mun_key]["igrejas_map"]:
            grouped_churches[mun_key]["igrejas_map"][grp_igr_key] = {
                "id": grp_igr_key,
                "nome": res_igr_nome,
                "municipio_key": mun_key,
                "municipio_label": mun_lbl,
                "legendarios": [],
            }
        grouped_churches[mun_key]["igrejas_map"][grp_igr_key]["legendarios"].append(row)

    def _matches(r: dict[str, Any], extra_a: str, extra_b: str) -> bool:
        if not search_norm:
            return True
        hay = strip_accents_lower(
            " ".join(
                str(x)
                for x in [
                    r.get("name") or "",
                    r.get("numero_id") or "",
                    r.get("top_label") or "",
                    r.get("telefone") or "",
                    r.get("municipio_residencial") or "",
                    extra_a,
                    extra_b,
                ]
            )
        )
        return search_norm in hay

    municipios_res: list[dict[str, Any]] = []
    total_igrejas_filt = 0
    total_com_igreja_filt = 0

    if clean_escopo != "desigrejados":
        for mun_grp in grouped_churches.values():
            if filter_mun and mun_grp["key"] != filter_mun:
                continue
            igr_list: list[dict[str, Any]] = []
            for igr_obj in mun_grp["igrejas_map"].values():
                if filter_igr and igr_obj["id"] != filter_igr:
                    continue
                filt_legs = [r for r in igr_obj["legendarios"] if _matches(r, igr_obj["nome"], mun_grp["label"])]
                if not filt_legs:
                    continue
                filt_legs.sort(key=lambda x: strip_accents_lower(x["name"]))
                igr_list.append(
                    {
                        "id": igr_obj["id"],
                        "nome": igr_obj["nome"],
                        "municipio_key": mun_grp["key"],
                        "municipio_label": mun_grp["label"],
                        "total": len(filt_legs),
                        "legendarios": filt_legs,
                    }
                )
                total_igrejas_filt += 1
                total_com_igreja_filt += len(filt_legs)
            if not igr_list:
                continue
            igr_list.sort(key=lambda x: strip_accents_lower(x["nome"]))
            municipios_res.append(
                {
                    "key": mun_grp["key"],
                    "label": mun_grp["label"],
                    "is_sem_municipio": mun_grp["is_sem_municipio"],
                    "total_igrejas": len(igr_list),
                    "total_legendarios": sum(i["total"] for i in igr_list),
                    "igrejas": igr_list,
                }
            )
        municipios_res.sort(key=lambda m: (m["is_sem_municipio"], strip_accents_lower(m["label"])))

    desigrejados_res: list[dict[str, Any]] = []
    if clean_escopo != "igrejas" and not filter_mun and not filter_igr:
        desigrejados_res = [
            r for r in desigrejados_all if _matches(r, "Desigrejados", r.get("municipio_residencial") or "")
        ]
        desigrejados_res.sort(key=lambda x: strip_accents_lower(x["name"]))

    total_global = total_com_igreja + total_desigrejados
    opcoes_muns = sorted(
        all_muns_map.values(),
        key=lambda m: (m["is_sem_municipio"], strip_accents_lower(m["label"])),
    )
    opcoes_igrs = sorted(all_igrs_map.values(), key=lambda i: strip_accents_lower(i["label"]))

    return {
        "resumo": {
            "total_legendarios": total_global,
            "total_com_igreja": total_com_igreja,
            "total_desigrejados": total_desigrejados,
            "percentual_com_igreja": round((total_com_igreja / total_global) * 100, 1) if total_global > 0 else 0,
            "total_igrejas": len(all_igrs_map),
            "total_municipios": sum(1 for m in all_muns_map.values() if not m["is_sem_municipio"]),
            "total_filtrado": total_com_igreja_filt + len(desigrejados_res),
            "total_igrejas_filtradas": total_igrejas_filt,
            "total_desigrejados_filtrado": len(desigrejados_res),
        },
        "municipios": municipios_res,
        "desigrejados": desigrejados_res,
        "opcoes_municipios": opcoes_muns,
        "opcoes_igrejas": opcoes_igrs,
        "filtros_aplicados": {
            "escopo": clean_escopo,
            "municipio": filter_mun or None,
            "igreja_id": filter_igr or None,
            "q": q.strip() or None,
        },
    }


async def get_followup_reports(
    session: AsyncSession,
    ctx: LegendarioActorContext,
) -> dict[str, Any]:
    ws_id = ctx.workspace.id
    base_id = ctx.base.id
    total_eventos = int(
        (
            await session.execute(
                select(func.count(LegendarioEvento.id)).where(
                    LegendarioEvento.workspace_id == ws_id,
                    LegendarioEvento.base_id == base_id,
                )
            )
        ).scalar_one()
        or 0
    )
    total_listas = int(
        (
            await session.execute(
                select(func.count(LegendarioPresenca.id)).where(
                    LegendarioPresenca.workspace_id == ws_id,
                    LegendarioPresenca.base_id == base_id,
                    LegendarioPresenca.recorrente.is_(False),
                )
            )
        ).scalar_one()
        or 0
    )
    total_confirmacoes = int(
        (
            await session.execute(
                select(func.count(LegendarioPresencaPessoa.id))
                .join(
                    LegendarioPresenca,
                    LegendarioPresenca.id == LegendarioPresencaPessoa.presenca_id,
                )
                .where(
                    LegendarioPresencaPessoa.workspace_id == ws_id,
                    LegendarioPresenca.base_id == base_id,
                )
            )
        ).scalar_one()
        or 0
    )
    total_legendarios = int(
        (
            await session.execute(
                select(func.count(PessoasPerson.id))
                .join(
                    LegendarioProfile,
                    (LegendarioProfile.person_id == PessoasPerson.id)
                    & (LegendarioProfile.workspace_id == ws_id),
                )
                .where(
                    PessoasPerson.workspace_id == ws_id,
                    PessoasPerson.is_trashed.is_(False),
                    LegendarioProfile.base_id == base_id,
                )
            )
        ).scalar_one()
        or 0
    )
    total_servos = int(
        (
            await session.execute(
                select(func.count(func.distinct(LegendarioServo.person_id)))
                .join(
                    LegendarioEvento,
                    LegendarioEvento.id == LegendarioServo.evento_top_id,
                )
                .where(
                    LegendarioServo.workspace_id == ws_id,
                    LegendarioEvento.base_id == base_id,
                )
            )
        ).scalar_one()
        or 0
    )
    total_patches_catalogo = int(
        (
            await session.execute(
                select(func.count(LegendarioPatch.id)).where(
                    LegendarioPatch.workspace_id == ws_id,
                    LegendarioPatch.base_id == base_id,
                    LegendarioPatch.ativo.is_(True),
                )
            )
        ).scalar_one()
        or 0
    )

    media_conf = round(total_confirmacoes / total_listas, 1) if total_listas > 0 else 0

    # Histórico do usuário
    user_pres_rows = (
        await session.execute(
            select(LegendarioPresencaPessoa, LegendarioPresenca, LegendarioEvento)
            .join(LegendarioPresenca, LegendarioPresenca.id == LegendarioPresencaPessoa.presenca_id)
            .join(LegendarioEvento, LegendarioEvento.id == LegendarioPresenca.evento_id)
            .where(
                LegendarioPresencaPessoa.workspace_id == ws_id,
                LegendarioPresencaPessoa.person_id == ctx.person.id,
            )
            .order_by(LegendarioPresencaPessoa.created_at.desc())
        )
    ).all()
    historico: list[dict[str, Any]] = []
    for pu, _pr, ev in user_pres_rows:
        dt_ev = ev.data_inicio or ev.data_evento
        historico.append(
            {
                "id": str(pu.id),
                "evento_nome": ev.nome,
                "data_evento": dt_ev.isoformat() if dt_ev else None,
                "confirmado_em": pu.created_at.isoformat() if pu.created_at else None,
            }
        )

    # Carrega pessoas e eventos da base uma única vez para aniversariantes e relatório de igrejas
    all_people_rows = (
        await session.execute(
            select(PessoasPerson, LegendarioProfile)
            .join(
                LegendarioProfile,
                (LegendarioProfile.person_id == PessoasPerson.id)
                & (LegendarioProfile.workspace_id == ws_id),
            )
            .where(
                PessoasPerson.workspace_id == ws_id,
                PessoasPerson.is_trashed.is_(False),
                LegendarioProfile.base_id == base_id,
            )
        )
    ).all()
    tops_map = {
        e.id: e
        for e in (
            await session.execute(
                select(LegendarioEvento).where(
                    LegendarioEvento.workspace_id == ws_id,
                    LegendarioEvento.base_id == base_id,
                )
            )
        ).scalars().all()
    }
    aniversariantes: list[dict[str, Any]] = []
    for p, prof in all_people_rows:
        if not p.pf_birth_date:
            continue
        ev_top = tops_map.get(prof.evento_top_id) if prof and prof.evento_top_id else None
        mun = p.addr_city or (prof.municipio_comercial if prof else None)
        uf = p.addr_state if p.addr_city else (prof.uf_comercial if prof else None)
        aniversariantes.append(
            {
                "id": str(p.id),
                "name": p.name,
                "mes": p.pf_birth_date.month,
                "dia": p.pf_birth_date.day,
                "aniversario": p.pf_birth_date.strftime("%d/%m"),
                "numero_id": prof.numero_id if prof else None,
                "top_label": format_top_label(ev_top, short=True),
                "municipio": f"{mun} - {uf.upper()}" if mun and uf else mun,
                "telefone": p.ct_mobile_phone,
                "whatsapp_url": format_whatsapp_url(p.ct_mobile_phone),
            }
        )
    aniversariantes.sort(key=lambda a: (a["mes"], a["dia"], strip_accents_lower(a["name"])))

    hoje = datetime.now(SAO_PAULO_TZ)
    rel_igrejas = await build_churches_report_data(
        session,
        ws_id,
        base_id=base_id,
        preloaded_people_rows=all_people_rows,
        preloaded_events_map=tops_map,
    )

    return {
        "totalEventos": total_eventos,
        "totalListasPresenca": total_listas,
        "totalConfirmacoesGeral": total_confirmacoes,
        "totalLegendarios": total_legendarios,
        "totalServos": total_servos,
        "totalPatchesCatalogo": total_patches_catalogo,
        "mediaConfirmacoes": media_conf,
        "aniversariantes": aniversariantes,
        "mesAtual": hoje.month,
        "diaAtual": hoje.day,
        "historicoUsuario": historico,
        "totalConfirmadasUsuario": len(historico),
        "taxaParticipacaoUsuario": round((len(historico) / total_eventos) * 100) if total_eventos > 0 else 0,
        "igrejas": await list_igrejas_catalog(session, ws_id),
        "totalComIgreja": rel_igrejas["resumo"]["total_com_igreja"],
        "totalSemIgreja": rel_igrejas["resumo"]["total_desigrejados"],
        "relatorioIgrejas": rel_igrejas,
    }
