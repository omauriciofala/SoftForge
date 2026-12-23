from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, ForbiddenException, NotFoundException
from src.core.slugs import generate_unique_slug
from src.slices.legendarios.auth_service import format_numero_legendario
from src.slices.legendarios.catalog_service import (
    _resolve_effective_base_id,
    find_or_create_setor_by_nome,
    list_galeria_imagens,
    list_setores_catalog,
)
from src.slices.legendarios.deps import (
    CATEGORIAS_PATCH,
    FUNCOES_SERVO,
    LegendarioActorContext,
    clean_display_name,
    format_br_phone_display,
    format_top_label,
    format_whatsapp_url,
    strip_accents_lower,
)
from src.slices.legendarios.models import (
    LegendarioConfiguracao,
    LegendarioEvento,
    LegendarioEventoPessoa,
    LegendarioPatch,
    LegendarioPatchPessoa,
    LegendarioPresenca,
    LegendarioPresencaPessoa,
    LegendarioProfile,
    LegendarioServo,
    LegendarioSetor,
)
from src.slices.legendarios.schemas import (
    NovoTopInput,
    PatchCatalogoUpsertRequest,
    PatchClaimNumeroRequest,
    PatchClaimOutroRequest,
    PatchClaimPrimeiroTopRequest,
    PatchClaimServicoRequest,
    PatchUpdateArteRequest,
    PatchUpdateServicoRequest,
    PatchValidarRequest,
    ServoUpdateRequest,
    ServoUpsertRequest,
)
from src.slices.pessoas.models import PessoasPerson
from src.slices.storage.models import StoredFile
from src.slices.storage.service import build_download_url, upload_workspace_file

CONFIG_NUMERO_IMAGEM_KEY = "patch_numero_imagem_id"
_UNSET: Any = object()


async def _load_file_urls_by_ids(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    file_ids: Iterable[uuid.UUID | None],
) -> dict[uuid.UUID, str]:
    ids = {fid for fid in file_ids if fid is not None}
    if not ids:
        return {}
    rows = (
        await session.execute(
            select(StoredFile.id, StoredFile.checksum_sha256).where(
                StoredFile.workspace_id == workspace_id,
                StoredFile.is_trashed.is_(False),
                StoredFile.id.in_(ids),
            )
        )
    ).all()
    return {row[0]: build_download_url(row[0], row[1]) for row in rows}


async def sync_legacy_servos_event(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    evento_top_id: uuid.UUID,
) -> None:
    """Sincroniza participação no evento filho `servos` do TOP quando existir."""
    servos_ev = (
        await session.execute(
            select(LegendarioEvento).where(
                LegendarioEvento.workspace_id == workspace_id,
                LegendarioEvento.tipo == "servos",
                LegendarioEvento.evento_pai_id == evento_top_id,
            )
        )
    ).scalar_one_or_none()
    if servos_ev:
        exists = (
            await session.execute(
                select(LegendarioEventoPessoa.id).where(
                    LegendarioEventoPessoa.workspace_id == workspace_id,
                    LegendarioEventoPessoa.evento_id == servos_ev.id,
                    LegendarioEventoPessoa.person_id == person_id,
                )
            )
        ).scalar_one_or_none()
        if not exists:
            session.add(
                LegendarioEventoPessoa(
                    workspace_id=workspace_id,
                    evento_id=servos_ev.id,
                    person_id=person_id,
                )
            )
            await session.flush()


async def build_servos_dashboard_payload(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    servos_rows = (
        await session.execute(
            select(LegendarioServo)
            .where(LegendarioServo.workspace_id == workspace_id)
            .order_by(LegendarioServo.created_at.desc())
        )
    ).scalars().all()

    person_ids_with_servos = {s.person_id for s in servos_rows}
    opcoes_stmt = (
        select(
            PessoasPerson.id,
            PessoasPerson.name,
            LegendarioProfile.numero_id,
            LegendarioProfile.evento_top_id,
        )
        .join(
            LegendarioProfile,
            (LegendarioProfile.person_id == PessoasPerson.id)
            & (LegendarioProfile.workspace_id == workspace_id),
        )
        .where(
            PessoasPerson.workspace_id == workspace_id,
            PessoasPerson.is_trashed.is_(False),
        )
        .order_by(PessoasPerson.name.asc())
    )
    if base_id is not None:
        opcoes_stmt = opcoes_stmt.where(
            or_(LegendarioProfile.base_id == base_id, LegendarioProfile.base_id.is_(None))
        )
    opcoes_rows = (await session.execute(opcoes_stmt)).all()

    all_people: Sequence[Any] = []
    if person_ids_with_servos:
        all_people = (
            await session.execute(
                select(PessoasPerson, LegendarioProfile)
                .join(
                    LegendarioProfile,
                    (LegendarioProfile.person_id == PessoasPerson.id)
                    & (LegendarioProfile.workspace_id == workspace_id),
                )
                .where(
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.is_trashed.is_(False),
                    PessoasPerson.id.in_(person_ids_with_servos),
                )
                .order_by(PessoasPerson.name.asc())
            )
        ).all()

    tops_stmt = select(LegendarioEvento).where(
        LegendarioEvento.workspace_id == workspace_id,
        LegendarioEvento.tipo == "top",
    )
    if base_id is not None:
        tops_stmt = tops_stmt.where(LegendarioEvento.base_id == base_id)
    tops = (
        await session.execute(
            tops_stmt.order_by(
                LegendarioEvento.sem_numero.asc(),
                LegendarioEvento.numero_top.desc().nullslast(),
                LegendarioEvento.nome.asc(),
            )
        )
    ).scalars().all()
    tops_map = {t.id: t for t in tops}

    setores_catalog = await list_setores_catalog(session, workspace_id)
    setores_map = {uuid.UUID(s["id"]): s for s in setores_catalog}

    servos_by_person: dict[uuid.UUID, list[LegendarioServo]] = {}
    total_atuacoes = 0
    total_sem_setor = 0
    setores_ativos: set[uuid.UUID] = set()

    for reg in servos_rows:
        servos_by_person.setdefault(reg.person_id, []).append(reg)
        total_atuacoes += 1
        if reg.setor_id:
            setores_ativos.add(reg.setor_id)
        else:
            total_sem_setor += 1

    servos_list: list[dict[str, Any]] = []
    legendarios_opcoes: list[dict[str, Any]] = []

    for person_id, person_name, raw_num, evento_top_id in opcoes_rows:
        num = format_numero_legendario(raw_num)
        top_ev = tops_map.get(evento_top_id) if evento_top_id else None
        top_label = format_top_label(top_ev, short=True)

        suffix = " • ".join([p for p in [f"#{num}" if num else None, top_label] if p])
        legendarios_opcoes.append(
            {
                "id": str(person_id),
                "name": person_name,
                "numero_id": num,
                "label": f"{person_name} ({suffix})" if suffix else person_name,
            }
        )

    for person, profile in all_people:
        num = format_numero_legendario(profile.numero_id) if profile else None
        top_ev = tops_map.get(profile.evento_top_id) if profile and profile.evento_top_id else None
        top_label = format_top_label(top_ev, short=True)

        if person.id not in person_ids_with_servos:
            continue

        mun = person.addr_city or (profile.municipio_comercial if profile else None)
        uf = person.addr_state if person.addr_city else (profile.uf_comercial if profile else None)
        mun_label = f"{mun}/{uf.upper()}" if mun and uf else mun

        atuacoes_payload: list[dict[str, Any]] = []
        for reg in servos_by_person.get(person.id, []):
            reg_top = tops_map.get(reg.evento_top_id)
            reg_setor = setores_map.get(reg.setor_id) if reg.setor_id else None
            atuacoes_payload.append(
                {
                    "id": str(reg.id),
                    "evento_top_id": str(reg.evento_top_id),
                    "top_label": format_top_label(reg_top, short=True) or (reg_top.nome if reg_top else "TOP"),
                    "top_numero": reg_top.numero_top if reg_top and not reg_top.sem_numero else None,
                    "setor_id": str(reg.setor_id) if reg.setor_id else None,
                    "setor_nome": reg_setor["nome"] if reg_setor else None,
                    "funcao": reg.funcao,
                    "funcao_label": FUNCOES_SERVO.get(reg.funcao, reg.funcao.title()),
                    "observacoes": reg.observacoes,
                    "origem": reg.origem,
                }
            )

        servos_list.append(
            {
                "id": str(person.id),
                "slug": person.slug or str(person.id),
                "name": person.name,
                "numero_id": num,
                "top_origem_label": top_label,
                "municipio": mun_label,
                "telefone": person.ct_mobile_phone,
                "telefone_formatado": format_br_phone_display(person.ct_mobile_phone),
                "whatsapp_url": format_whatsapp_url(person.ct_mobile_phone),
                "igreja": profile.igreja if profile else None,
                "atuacoes": atuacoes_payload,
                "total_tops": len(atuacoes_payload),
            }
        )

    return {
        "servos": servos_list,
        "setores": setores_catalog,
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
        "funcoes": [{"value": k, "label": v} for k, v in FUNCOES_SERVO.items()],
        "legendariosOpcoes": legendarios_opcoes,
        "resumo": {
            "total_servos": len(servos_list),
            "total_atuacoes": total_atuacoes,
            "total_setores_ativos": len(setores_ativos),
            "total_setores_cadastrados": len(setores_catalog),
            "total_sem_setor": total_sem_setor,
        },
    }


async def create_servo(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    req: ServoUpsertRequest,
) -> dict[str, Any]:
    if req.funcao not in FUNCOES_SERVO:
        raise AppException(message="Função de serviço inválida.", status_code=422, code="INVALID_FUNCAO")

    top = (
        await session.execute(
            select(LegendarioEvento).where(
                LegendarioEvento.workspace_id == ctx.workspace.id,
                LegendarioEvento.id == req.evento_top_id,
                LegendarioEvento.tipo == "top",
            )
        )
    ).scalar_one_or_none()
    if not top:
        raise AppException(message="Selecione um evento do tipo TOP válido.", status_code=422, code="INVALID_TOP")

    person = (
        await session.execute(
            select(PessoasPerson).where(
                PessoasPerson.workspace_id == ctx.workspace.id,
                PessoasPerson.id == req.person_id,
                PessoasPerson.is_trashed.is_(False),
            )
        )
    ).scalar_one_or_none()
    if not person:
        raise NotFoundException(message="Legendário não encontrado.")

    existing = (
        await session.execute(
            select(LegendarioServo).where(
                LegendarioServo.workspace_id == ctx.workspace.id,
                LegendarioServo.person_id == person.id,
                LegendarioServo.evento_top_id == top.id,
            )
        )
    ).scalar_one_or_none()

    now_utc = datetime.now(UTC)
    if existing:
        existing.setor_id = req.setor_id
        existing.funcao = req.funcao
        existing.observacoes = req.observacoes
        existing.origem = "oficial"
        existing.validado_em = now_utc
        existing.validado_por_user_id = ctx.user.id
        atuacao = existing
    else:
        atuacao = LegendarioServo(
            workspace_id=ctx.workspace.id,
            person_id=person.id,
            evento_top_id=top.id,
            setor_id=req.setor_id,
            funcao=req.funcao,
            observacoes=req.observacoes,
            origem="oficial",
            validado_em=now_utc,
            validado_por_user_id=ctx.user.id,
        )
        session.add(atuacao)
    await session.flush()
    await sync_legacy_servos_event(session, ctx.workspace.id, person.id, top.id)

    payload = await build_servos_dashboard_payload(session, ctx.workspace.id)
    payload["message"] = "Atuação de Servo registrada com sucesso!"
    payload["atuacao"] = {
        "id": str(atuacao.id),
        "person_id": str(atuacao.person_id),
        "evento_top_id": str(atuacao.evento_top_id),
        "setor_id": str(atuacao.setor_id) if atuacao.setor_id else None,
        "funcao": atuacao.funcao,
    }
    return payload


async def update_servo(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    servo_id: uuid.UUID,
    req: ServoUpdateRequest,
) -> dict[str, Any]:
    servo = (
        await session.execute(
            select(LegendarioServo).where(
                LegendarioServo.workspace_id == workspace_id,
                LegendarioServo.id == servo_id,
            )
        )
    ).scalar_one_or_none()
    if not servo:
        raise NotFoundException(message="Registro de servo não encontrado.")

    target_top_id = req.evento_top_id or servo.evento_top_id
    top = (
        await session.execute(
            select(LegendarioEvento).where(
                LegendarioEvento.workspace_id == workspace_id,
                LegendarioEvento.id == target_top_id,
                LegendarioEvento.tipo == "top",
            )
        )
    ).scalar_one_or_none()
    if not top:
        raise AppException(message="Selecione um evento do tipo TOP válido.", status_code=422, code="INVALID_TOP")

    dup = (
        await session.execute(
            select(LegendarioServo).where(
                LegendarioServo.workspace_id == workspace_id,
                LegendarioServo.person_id == servo.person_id,
                LegendarioServo.evento_top_id == target_top_id,
                LegendarioServo.id != servo.id,
            )
        )
    ).scalar_one_or_none()
    if dup:
        raise AppException(
            message="Este legendário já possui um registro de atuação para este TOP.",
            status_code=422,
            code="DUPLICATE_SERVO_TOP",
        )

    if req.funcao is not None and req.funcao not in FUNCOES_SERVO:
        raise AppException(message="Função de serviço inválida.", status_code=422, code="INVALID_FUNCAO")

    servo.evento_top_id = target_top_id
    if "setor_id" in req.model_fields_set:
        servo.setor_id = req.setor_id
    if req.funcao is not None:
        servo.funcao = req.funcao
    if "observacoes" in req.model_fields_set:
        servo.observacoes = req.observacoes
    await session.flush()
    await sync_legacy_servos_event(session, workspace_id, servo.person_id, target_top_id)

    payload = await build_servos_dashboard_payload(session, workspace_id)
    payload["message"] = "Atuação de Servo atualizada com sucesso!"
    return payload


async def delete_servo(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    servo_id: uuid.UUID,
) -> dict[str, Any]:
    servo = (
        await session.execute(
            select(LegendarioServo).where(
                LegendarioServo.workspace_id == workspace_id,
                LegendarioServo.id == servo_id,
            )
        )
    ).scalar_one_or_none()
    if not servo:
        raise NotFoundException(message="Registro de servo não encontrado.")
    await session.delete(servo)
    await session.flush()
    payload = await build_servos_dashboard_payload(session, workspace_id)
    payload["message"] = "Registro de atuação removido com sucesso!"
    return payload


async def _get_numero_patch_imagem(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, Any] | None:
    stmt = select(LegendarioConfiguracao).where(
        LegendarioConfiguracao.workspace_id == workspace_id,
        LegendarioConfiguracao.chave == CONFIG_NUMERO_IMAGEM_KEY,
    )
    if base_id is not None:
        stmt = stmt.where(LegendarioConfiguracao.base_id == base_id)
    cfg = (await session.execute(stmt.limit(1))).scalar_one_or_none()
    if not cfg or not isinstance(cfg.valor_json, dict):
        return None
    raw_id = cfg.valor_json.get("imagem_id")
    if not raw_id:
        return None
    try:
        fid = uuid.UUID(str(raw_id))
    except ValueError:
        return None
    f = (await session.execute(select(StoredFile).where(StoredFile.id == fid))).scalar_one_or_none()
    if not f or f.is_trashed:
        return None
    meta_title = (f.metadata_json or {}).get("title") if isinstance(f.metadata_json, dict) else None
    return {
        "id": str(f.id),
        "titulo": str(meta_title or f.description or f.filename),
        "url": build_download_url(f.id, f.checksum_sha256),
    }


async def _set_numero_patch_imagem(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    imagem_id: uuid.UUID | None,
    *,
    base_id: uuid.UUID | None = None,
) -> None:
    effective_base_id = await _resolve_effective_base_id(session, workspace_id, base_id)
    cfg = (
        await session.execute(
            select(LegendarioConfiguracao).where(
                LegendarioConfiguracao.workspace_id == workspace_id,
                LegendarioConfiguracao.base_id == effective_base_id,
                LegendarioConfiguracao.chave == CONFIG_NUMERO_IMAGEM_KEY,
            )
        )
    ).scalar_one_or_none()
    val = {"imagem_id": str(imagem_id) if imagem_id else None}
    if cfg:
        cfg.valor_json = val
    else:
        session.add(
            LegendarioConfiguracao(
                workspace_id=workspace_id,
                base_id=effective_base_id,
                chave=CONFIG_NUMERO_IMAGEM_KEY,
                valor_json=val,
            )
        )
    await session.flush()


async def _resolve_or_create_top(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    evento_top_id: uuid.UUID | None,
    novo_top: NovoTopInput | None,
    *,
    base_id: uuid.UUID | None = None,
) -> LegendarioEvento:
    if evento_top_id is not None:
        top = (
            await session.execute(
                select(LegendarioEvento).where(
                    LegendarioEvento.workspace_id == workspace_id,
                    LegendarioEvento.id == evento_top_id,
                    LegendarioEvento.tipo == "top",
                )
            )
        ).scalar_one_or_none()
        if not top:
            raise AppException(message="Selecione um evento do tipo TOP válido.", status_code=422, code="INVALID_TOP")
        return top

    if novo_top is None:
        raise AppException(
            message="Selecione um TOP ou informe os dados do novo TOP.",
            status_code=422,
            code="TOP_REQUIRED",
        )

    effective_base_id = await _resolve_effective_base_id(session, workspace_id, base_id)
    sem_num = bool(novo_top.sem_numero)
    num_top = novo_top.numero_top
    local = clean_display_name(novo_top.local)
    nome_in = clean_display_name(novo_top.nome)

    if not sem_num and (not num_top or num_top <= 0):
        raise AppException(
            message="Informe o número do TOP ou marque como TOP sem número.",
            status_code=422,
            code="TOP_NUMBER_REQUIRED",
        )
    if sem_num and not nome_in:
        raise AppException(message="Informe o nome do TOP especial.", status_code=422, code="TOP_NAME_REQUIRED")

    if not sem_num and num_top is not None:
        existing = (
            await session.execute(
                select(LegendarioEvento).where(
                    LegendarioEvento.workspace_id == workspace_id,
                    LegendarioEvento.base_id == effective_base_id,
                    LegendarioEvento.tipo == "top",
                    LegendarioEvento.numero_top == num_top,
                )
            )
        ).scalar_one_or_none()
        if existing:
            return existing
        nome = nome_in or (f"TOP {num_top} - {local}" if local else f"TOP {num_top}")
        slug = await generate_unique_slug(
            session,
            LegendarioEvento,
            raw_value=nome,
            scope_filters=(
                LegendarioEvento.workspace_id == workspace_id,
                LegendarioEvento.base_id == effective_base_id,
            ),
            fallback=f"top-{num_top}",
        )
        ev = LegendarioEvento(
            workspace_id=workspace_id,
            base_id=effective_base_id,
            numero_top=num_top,
            tipo="top",
            sem_numero=False,
            nome=nome,
            slug=slug,
            data_evento=datetime.now(UTC),
            local=local or "Montanha",
            descricao=f"Evento TOP #{num_top}",
        )
        session.add(ev)
        await session.flush()
        return ev

    existing_sem = (
        await session.execute(
            select(LegendarioEvento).where(
                LegendarioEvento.workspace_id == workspace_id,
                LegendarioEvento.base_id == effective_base_id,
                LegendarioEvento.tipo == "top",
                LegendarioEvento.sem_numero.is_(True),
                func.lower(LegendarioEvento.nome) == nome_in.lower(),
            )
        )
    ).scalar_one_or_none()
    if existing_sem:
        return existing_sem

    slug = await generate_unique_slug(
        session,
        LegendarioEvento,
        raw_value=nome_in,
        scope_filters=(
            LegendarioEvento.workspace_id == workspace_id,
            LegendarioEvento.base_id == effective_base_id,
        ),
        fallback="top-especial",
    )
    ev = LegendarioEvento(
        workspace_id=workspace_id,
        base_id=effective_base_id,
        numero_top=None,
        tipo="top",
        sem_numero=True,
        nome=nome_in,
        slug=slug,
        data_evento=datetime.now(UTC),
        local=local or "Montanha",
        descricao=nome_in,
    )
    session.add(ev)
    await session.flush()
    return ev


async def _presence_event_ids_for_person(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
) -> set[uuid.UUID]:
    rows = (
        await session.execute(
            select(LegendarioPresenca.evento_id)
            .join(
                LegendarioPresencaPessoa,
                LegendarioPresencaPessoa.presenca_id == LegendarioPresenca.id,
            )
            .where(
                LegendarioPresencaPessoa.workspace_id == workspace_id,
                LegendarioPresencaPessoa.person_id == person_id,
            )
        )
    ).scalars().all()
    return set(rows)


async def build_patches_for_person(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    person: PessoasPerson,
    *,
    base_id: uuid.UUID | None = None,
    preloaded_numero_img: Any = _UNSET,
    preloaded_events: Sequence[LegendarioEvento] | None = None,
    preloaded_outros: Sequence[LegendarioPatch] | None = None,
    preloaded_setores: Sequence[LegendarioSetor] | None = None,
    preloaded_files_url: dict[uuid.UUID, str] | None = None,
) -> dict[str, Any]:
    profile = (
        await session.execute(
            select(LegendarioProfile).where(
                LegendarioProfile.workspace_id == workspace_id,
                LegendarioProfile.person_id == person.id,
            )
        )
    ).scalar_one_or_none()

    presence_event_ids = await _presence_event_ids_for_person(session, workspace_id, person.id)
    linked_event_ids = set(
        (
            await session.execute(
                select(LegendarioEventoPessoa.evento_id).where(
                    LegendarioEventoPessoa.workspace_id == workspace_id,
                    LegendarioEventoPessoa.person_id == person.id,
                )
            )
        )
        .scalars()
        .all()
    )
    participated_event_ids = presence_event_ids | linked_event_ids

    numero_img = (
        await _get_numero_patch_imagem(session, workspace_id, base_id=base_id)
        if preloaded_numero_img is _UNSET
        else preloaded_numero_img
    )

    servos_rows = (
        await session.execute(
            select(LegendarioServo)
            .where(
                LegendarioServo.workspace_id == workspace_id,
                LegendarioServo.person_id == person.id,
            )
            .order_by(LegendarioServo.created_at.desc())
        )
    ).scalars().all()

    if preloaded_events is not None:
        all_events = list(preloaded_events)
    else:
        all_events = list(
            (
                await session.execute(
                    select(LegendarioEvento).where(LegendarioEvento.workspace_id == workspace_id)
                )
            )
            .scalars()
            .all()
        )
    events_map = {e.id: e for e in all_events}
    child_servos_by_top: dict[uuid.UUID, list[uuid.UUID]] = {}
    for e in all_events:
        if e.tipo == "servos" and e.evento_pai_id is not None:
            child_servos_by_top.setdefault(e.evento_pai_id, []).append(e.id)

    top_ev: LegendarioEvento | None = None
    if profile and profile.evento_top_id:
        candidate_top = events_map.get(profile.evento_top_id)
        if candidate_top is not None and candidate_top.tipo == "top":
            top_ev = candidate_top
        elif preloaded_events is not None:
            top_ev = (
                await session.execute(
                    select(LegendarioEvento).where(
                        LegendarioEvento.id == profile.evento_top_id,
                        LegendarioEvento.tipo == "top",
                    )
                )
            ).scalar_one_or_none()

    if preloaded_setores is not None:
        setores_rows = list(preloaded_setores)
    else:
        setores_rows = list(
            (
                await session.execute(
                    select(LegendarioSetor).where(LegendarioSetor.workspace_id == workspace_id)
                )
            )
            .scalars()
            .all()
        )
    setores_map = {s.id: s for s in setores_rows}

    if preloaded_outros is not None:
        outros_catalogo = list(preloaded_outros)
    else:
        outros_stmt = select(LegendarioPatch).where(LegendarioPatch.workspace_id == workspace_id)
        if base_id is not None:
            outros_stmt = outros_stmt.where(LegendarioPatch.base_id == base_id)
        outros_catalogo = list((await session.execute(outros_stmt)).scalars().all())
    patches_map = {p.id: p for p in outros_catalogo}

    conquistas = (
        await session.execute(
            select(LegendarioPatchPessoa).where(
                LegendarioPatchPessoa.workspace_id == workspace_id,
                LegendarioPatchPessoa.person_id == person.id,
            )
        )
    ).scalars().all()

    if preloaded_files_url is not None:
        files_url = preloaded_files_url
    else:
        needed_file_ids: list[uuid.UUID | None] = []
        if top_ev is not None:
            needed_file_ids.append(top_ev.imagem_id)
        for sp in servos_rows:
            t_ev = events_map.get(sp.evento_top_id)
            if t_ev is not None:
                needed_file_ids.append(t_ev.patch_servico_imagem_id)
            s_row = setores_map.get(sp.setor_id) if sp.setor_id else None
            if s_row is not None:
                needed_file_ids.append(s_row.imagem_id)
        for c in conquistas:
            p_row = patches_map.get(c.patch_id)
            if p_row is not None:
                needed_file_ids.append(p_row.imagem_id)
        for p_row in outros_catalogo:
            if p_row.ativo and p_row.evento_id and p_row.evento_id in participated_event_ids:
                needed_file_ids.append(p_row.imagem_id)
        files_url = await _load_file_urls_by_ids(session, workspace_id, needed_file_ids)

    num_ativo = bool(profile and profile.numero_id)
    num_origem = (profile.numero_patch_origem if profile else None) or ("oficial" if num_ativo else None)
    num_validado = num_ativo and bool(
        (profile and profile.numero_patch_validado_em is not None) or num_origem == "oficial"
    )
    numero_data = {
        "ativo": num_ativo,
        "numero_id": profile.numero_id if profile and profile.numero_id else None,
        "imagem_id": numero_img["id"] if numero_img else None,
        "imagem_url": numero_img["url"] if numero_img else None,
        "origem": num_origem,
        "validado": num_validado,
        "validado_em": profile.numero_patch_validado_em.isoformat() if profile and profile.numero_patch_validado_em else None,
    }

    top_ativo = top_ev is not None
    top_origem = (profile.top_patch_origem if profile else None) or ("oficial" if top_ativo else None)
    top_validado = top_ativo and bool(
        (profile and profile.top_patch_validado_em is not None) or top_origem == "oficial"
    )
    top_pres_blk = bool(top_ev and top_ev.id in presence_event_ids)
    top_data = {
        "ativo": top_ativo,
        "evento_top_id": str(top_ev.id) if top_ev else None,
        "numero_top": top_ev.numero_top if top_ev and not top_ev.sem_numero else None,
        "sem_numero": bool(top_ev.sem_numero) if top_ev else False,
        "nome": top_ev.nome if top_ev else None,
        "label": format_top_label(top_ev, short=True) if top_ev else None,
        "local": top_ev.local if top_ev else None,
        "imagem_id": str(top_ev.imagem_id) if top_ev and top_ev.imagem_id else None,
        "imagem_url": files_url.get(top_ev.imagem_id) if top_ev and top_ev.imagem_id else None,
        "origem": top_origem,
        "validado": top_validado,
        "validado_em": profile.top_patch_validado_em.isoformat() if profile and profile.top_patch_validado_em else None,
        "bloqueado_por_presenca": top_pres_blk,
        "pode_remover": top_ativo and top_origem == "autodeclarado" and not top_pres_blk,
    }

    setores_unicos_map: dict[uuid.UUID, dict[str, Any]] = {}
    servicos_list: list[dict[str, Any]] = []
    for sp in servos_rows:
        t = events_map.get(sp.evento_top_id)
        if not t:
            continue
        s = setores_map.get(sp.setor_id) if sp.setor_id else None
        child_ids = child_servos_by_top.get(t.id, [])
        pres_blk = any(cid in presence_event_ids for cid in child_ids)
        origem = sp.origem or "oficial"
        validado = sp.validado_em is not None or origem == "oficial"
        funcao_lbl = FUNCOES_SERVO.get(sp.funcao, sp.funcao.title())

        if s:
            if s.id not in setores_unicos_map:
                setores_unicos_map[s.id] = {
                    "id": str(s.id),
                    "nome": s.nome,
                    "imagem_id": str(s.imagem_id) if s.imagem_id else None,
                    "imagem_url": files_url.get(s.imagem_id) if s.imagem_id else None,
                    "vezes_servidas": 0,
                    "funcoes": [],
                }
            setores_unicos_map[s.id]["vezes_servidas"] += 1
            if funcao_lbl not in setores_unicos_map[s.id]["funcoes"]:
                setores_unicos_map[s.id]["funcoes"].append(funcao_lbl)

        servicos_list.append(
            {
                "id": str(sp.id),
                "evento_top_id": str(t.id),
                "top_nome": t.nome,
                "top_label": format_top_label(t, short=True) or t.nome,
                "numero_top": t.numero_top if not t.sem_numero else None,
                "sem_numero": bool(t.sem_numero),
                "patch_servico_imagem_id": str(t.patch_servico_imagem_id) if t.patch_servico_imagem_id else None,
                "patch_servico_imagem_url": files_url.get(t.patch_servico_imagem_id) if t.patch_servico_imagem_id else None,
                "setor_id": str(s.id) if s else None,
                "setor_nome": s.nome if s else "Sem setor definido",
                "setor_imagem_id": str(s.imagem_id) if s and s.imagem_id else None,
                "setor_imagem_url": files_url.get(s.imagem_id) if s and s.imagem_id else None,
                "funcao": sp.funcao,
                "funcao_label": funcao_lbl,
                "observacoes": sp.observacoes,
                "origem": origem,
                "validado": validado,
                "validado_em": sp.validado_em.isoformat() if sp.validado_em else None,
                "bloqueado_por_presenca": pres_blk,
                "pode_remover": origem == "autodeclarado" and not pres_blk,
            }
        )

    outros_by_pid: dict[uuid.UUID, dict[str, Any]] = {}
    for c in conquistas:
        p = patches_map.get(c.patch_id)
        if not p:
            continue
        ev = events_map.get(p.evento_id) if p.evento_id else None
        pres_blk = bool(p.evento_id and p.evento_id in presence_event_ids)
        origem = c.origem or "autodeclarado"
        validado = c.validado_em is not None or origem in {"oficial", "presenca"}
        outros_by_pid[p.id] = {
            "id": str(c.id),
            "patch_id": str(p.id),
            "nome": p.nome,
            "categoria": p.categoria,
            "categoria_label": CATEGORIAS_PATCH.get(p.categoria, p.categoria.title()),
            "descricao": p.descricao,
            "imagem_id": str(p.imagem_id) if p.imagem_id else None,
            "imagem_url": files_url.get(p.imagem_id) if p.imagem_id else None,
            "evento_id": str(p.evento_id) if p.evento_id else None,
            "evento_nome": ev.nome if ev else None,
            "origem": origem,
            "validado": validado,
            "validado_em": c.validado_em.isoformat() if c.validado_em else None,
            "bloqueado_por_presenca": pres_blk,
            "pode_remover": origem == "autodeclarado" and not pres_blk,
        }

    for p in outros_catalogo:
        if p.ativo and p.evento_id and p.evento_id in participated_event_ids and p.id not in outros_by_pid:
            ev = events_map.get(p.evento_id)
            has_pres = p.evento_id in presence_event_ids
            outros_by_pid[p.id] = {
                "id": None,
                "patch_id": str(p.id),
                "nome": p.nome,
                "categoria": p.categoria,
                "categoria_label": CATEGORIAS_PATCH.get(p.categoria, p.categoria.title()),
                "descricao": p.descricao,
                "imagem_id": str(p.imagem_id) if p.imagem_id else None,
                "imagem_url": files_url.get(p.imagem_id) if p.imagem_id else None,
                "evento_id": str(p.evento_id),
                "evento_nome": ev.nome if ev else None,
                "origem": "presenca" if has_pres else "oficial",
                "validado": True,
                "validado_em": None,
                "bloqueado_por_presenca": has_pres,
                "pode_remover": False,
            }

    outros_list = sorted(outros_by_pid.values(), key=lambda x: strip_accents_lower(x["nome"]))
    setores_unicos = sorted(setores_unicos_map.values(), key=lambda x: strip_accents_lower(x["nome"]))

    total_patches = (1 if num_ativo else 0) + (1 if top_ativo else 0) + len(servicos_list) + len(outros_list)
    total_validados = (
        (1 if num_validado else 0)
        + (1 if top_validado else 0)
        + sum(1 for s in servicos_list if s["validado"])
        + sum(1 for o in outros_list if o["validado"])
    )

    return {
        "numero": numero_data,
        "primeiro_top": top_data,
        "servicos": servicos_list,
        "setores_unicos": setores_unicos,
        "outros": outros_list,
        "resumo": {
            "total_patches": total_patches,
            "total_servicos": len(servicos_list),
            "total_setores": len(setores_unicos),
            "total_outros": len(outros_list),
            "total_validados": total_validados,
        },
    }


async def _build_pending_validations(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    base_id: uuid.UUID | None = None,
    preloaded_events_map: dict[uuid.UUID, LegendarioEvento] | None = None,
    preloaded_setores_map: dict[uuid.UUID, LegendarioSetor] | None = None,
    preloaded_patches_map: dict[uuid.UUID, LegendarioPatch] | None = None,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []

    pending_profiles_stmt = select(LegendarioProfile).where(
        LegendarioProfile.workspace_id == workspace_id,
        or_(
            and_(
                LegendarioProfile.numero_id.is_not(None),
                LegendarioProfile.numero_patch_origem == "autodeclarado",
                LegendarioProfile.numero_patch_validado_em.is_(None),
            ),
            and_(
                LegendarioProfile.evento_top_id.is_not(None),
                LegendarioProfile.top_patch_origem == "autodeclarado",
                LegendarioProfile.top_patch_validado_em.is_(None),
            ),
        ),
    )
    if base_id is not None:
        pending_profiles_stmt = pending_profiles_stmt.where(LegendarioProfile.base_id == base_id)
    profiles_rows = (await session.execute(pending_profiles_stmt)).scalars().all()

    servos = (
        await session.execute(
            select(LegendarioServo).where(
                LegendarioServo.workspace_id == workspace_id,
                LegendarioServo.origem == "autodeclarado",
                LegendarioServo.validado_em.is_(None),
            )
        )
    ).scalars().all()

    outros = (
        await session.execute(
            select(LegendarioPatchPessoa).where(
                LegendarioPatchPessoa.workspace_id == workspace_id,
                LegendarioPatchPessoa.origem == "autodeclarado",
                LegendarioPatchPessoa.validado_em.is_(None),
            )
        )
    ).scalars().all()

    pending_person_ids = (
        {p.person_id for p in profiles_rows}
        | {sv.person_id for sv in servos}
        | {reg.person_id for reg in outros}
    )
    if not pending_person_ids:
        return []

    people_rows = (
        await session.execute(
            select(PessoasPerson).where(
                PessoasPerson.workspace_id == workspace_id,
                PessoasPerson.is_trashed.is_(False),
                PessoasPerson.id.in_(pending_person_ids),
            )
        )
    ).scalars().all()
    people_map = {person.id: person for person in people_rows}

    profile_num_by_person: dict[uuid.UUID, str | None] = {
        p.person_id: p.numero_id for p in profiles_rows
    }
    missing_num_pids = pending_person_ids - set(profile_num_by_person.keys())
    if missing_num_pids:
        num_rows = (
            await session.execute(
                select(LegendarioProfile.person_id, LegendarioProfile.numero_id).where(
                    LegendarioProfile.workspace_id == workspace_id,
                    LegendarioProfile.person_id.in_(missing_num_pids),
                )
            )
        ).all()
        for pid, num in num_rows:
            profile_num_by_person[pid] = num

    if preloaded_events_map is not None:
        events_map = preloaded_events_map
    else:
        ev_stmt = select(LegendarioEvento).where(LegendarioEvento.workspace_id == workspace_id)
        if base_id is not None:
            ev_stmt = ev_stmt.where(LegendarioEvento.base_id == base_id)
        events_map = {e.id: e for e in (await session.execute(ev_stmt)).scalars().all()}

    if preloaded_setores_map is not None:
        setores_map = preloaded_setores_map
    elif servos:
        setores_rows = (
            await session.execute(select(LegendarioSetor).where(LegendarioSetor.workspace_id == workspace_id))
        ).scalars().all()
        setores_map = {s.id: s for s in setores_rows}
    else:
        setores_map = {}

    if preloaded_patches_map is not None:
        patches_map = preloaded_patches_map
    elif outros:
        patches_stmt = select(LegendarioPatch).where(LegendarioPatch.workspace_id == workspace_id)
        if base_id is not None:
            patches_stmt = patches_stmt.where(LegendarioPatch.base_id == base_id)
        patches_map = {p.id: p for p in (await session.execute(patches_stmt)).scalars().all()}
    else:
        patches_map = {}

    for prof in profiles_rows:
        person = people_map.get(prof.person_id)
        if not person:
            continue
        if prof.numero_id and prof.numero_patch_origem == "autodeclarado" and prof.numero_patch_validado_em is None:
            items.append(
                {
                    "chave": f"numero:{prof.id}",
                    "tipo": "numero",
                    "target_id": str(prof.id),
                    "person_id": str(prof.person_id),
                    "person_name": person.name,
                    "numero_id": prof.numero_id,
                    "titulo": f"Número de Legendário #{prof.numero_id}",
                    "detalhe": "Patch de Número",
                    "created_at": prof.updated_at.isoformat() if prof.updated_at else None,
                }
            )
        if prof.evento_top_id and prof.top_patch_origem == "autodeclarado" and prof.top_patch_validado_em is None:
            ev = events_map.get(prof.evento_top_id)
            if ev:
                lbl = format_top_label(ev, short=True) or ev.nome
                items.append(
                    {
                        "chave": f"primeiro_top:{prof.id}",
                        "tipo": "primeiro_top",
                        "target_id": str(prof.id),
                        "person_id": str(prof.person_id),
                        "person_name": person.name,
                        "numero_id": prof.numero_id,
                        "titulo": f"1º TOP: {lbl}",
                        "detalhe": ev.nome,
                        "created_at": prof.updated_at.isoformat() if prof.updated_at else None,
                    }
                )

    for sv in servos:
        person = people_map.get(sv.person_id)
        ev = events_map.get(sv.evento_top_id)
        if not person or not ev:
            continue
        setor = setores_map.get(sv.setor_id) if sv.setor_id else None
        lbl = format_top_label(ev, short=True) or ev.nome
        items.append(
            {
                "chave": f"servico:{sv.id}",
                "tipo": "servico",
                "target_id": str(sv.id),
                "person_id": str(sv.person_id),
                "person_name": person.name,
                "numero_id": profile_num_by_person.get(sv.person_id),
                "titulo": f"Serviço em {lbl}",
                "detalhe": f"{setor.nome if setor else 'Sem setor'} • {FUNCOES_SERVO.get(sv.funcao, sv.funcao)}",
                "created_at": sv.created_at.isoformat() if sv.created_at else None,
            }
        )

    for reg in outros:
        person = people_map.get(reg.person_id)
        patch = patches_map.get(reg.patch_id)
        if not person or not patch:
            continue
        items.append(
            {
                "chave": f"outro:{reg.id}",
                "tipo": "outro",
                "target_id": str(reg.id),
                "person_id": str(reg.person_id),
                "person_name": person.name,
                "numero_id": profile_num_by_person.get(reg.person_id),
                "titulo": patch.nome,
                "detalhe": CATEGORIAS_PATCH.get(patch.categoria, patch.categoria),
                "created_at": reg.created_at.isoformat() if reg.created_at else None,
            }
        )

    items.sort(key=lambda x: x.get("created_at") or "", reverse=True)
    return items


async def build_patches_app_payload(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    person: PessoasPerson,
    include_admin: bool,
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    numero_img = await _get_numero_patch_imagem(session, workspace_id, base_id=base_id)

    ev_map_stmt = select(LegendarioEvento).where(LegendarioEvento.workspace_id == workspace_id)
    if base_id is not None:
        ev_map_stmt = ev_map_stmt.where(LegendarioEvento.base_id == base_id)
    all_events = (await session.execute(ev_map_stmt)).scalars().all()
    events_map = {e.id: e for e in all_events}

    tops = sorted(
        (e for e in all_events if e.tipo == "top"),
        key=lambda t: (
            bool(t.sem_numero),
            0 if t.numero_top is not None else 1,
            -(t.numero_top or 0),
            t.nome or "",
        ),
    )

    setores_rows = (
        await session.execute(
            select(LegendarioSetor)
            .where(LegendarioSetor.workspace_id == workspace_id)
            .order_by(LegendarioSetor.nome.asc())
        )
    ).scalars().all()
    setores_map = {s.id: s for s in setores_rows}
    setores_catalog = await list_setores_catalog(session, workspace_id)

    outros_stmt = select(LegendarioPatch).where(LegendarioPatch.workspace_id == workspace_id)
    if base_id is not None:
        outros_stmt = outros_stmt.where(LegendarioPatch.base_id == base_id)
    outros_all = (
        await session.execute(outros_stmt.order_by(LegendarioPatch.nome.asc()))
    ).scalars().all()
    patches_map = {p.id: p for p in outros_all}

    needed_file_ids: list[uuid.UUID | None] = []
    for t in tops:
        needed_file_ids.append(t.imagem_id)
        needed_file_ids.append(t.patch_servico_imagem_id)
    for p in outros_all:
        needed_file_ids.append(p.imagem_id)
    for s in setores_rows:
        needed_file_ids.append(s.imagem_id)
    files_url = await _load_file_urls_by_ids(session, workspace_id, needed_file_ids)

    meus = await build_patches_for_person(
        session,
        workspace_id,
        person,
        base_id=base_id,
        preloaded_numero_img=numero_img,
        preloaded_events=all_events,
        preloaded_outros=outros_all,
        preloaded_setores=setores_rows,
        preloaded_files_url=files_url,
    )
    conq_pids = {o["patch_id"] for o in meus["outros"]}

    outros_serialized = [
        {
            "id": str(p.id),
            "nome": p.nome,
            "categoria": p.categoria,
            "categoria_label": CATEGORIAS_PATCH.get(p.categoria, p.categoria.title()),
            "descricao": p.descricao,
            "evento_id": str(p.evento_id) if p.evento_id else None,
            "evento_nome": events_map[p.evento_id].nome if p.evento_id and p.evento_id in events_map else None,
            "imagem_id": str(p.imagem_id) if p.imagem_id else None,
            "imagem_url": files_url.get(p.imagem_id) if p.imagem_id else None,
            "ativo": bool(p.ativo),
            "conquistado": str(p.id) in conq_pids,
        }
        for p in outros_all
    ]

    payload: dict[str, Any] = {
        "meusPatches": meus,
        "catalogo": {
            "patchNumeroImagem": numero_img,
            "tops": [
                {
                    "id": str(t.id),
                    "numero_top": t.numero_top if not t.sem_numero else None,
                    "sem_numero": bool(t.sem_numero),
                    "nome": t.nome,
                    "label": format_top_label(t, short=True) or t.nome,
                    "local": t.local,
                    "imagem_id": str(t.imagem_id) if t.imagem_id else None,
                    "imagem_url": files_url.get(t.imagem_id) if t.imagem_id else None,
                    "patch_servico_imagem_id": str(t.patch_servico_imagem_id) if t.patch_servico_imagem_id else None,
                    "patch_servico_imagem_url": files_url.get(t.patch_servico_imagem_id) if t.patch_servico_imagem_id else None,
                }
                for t in tops
            ],
            "setores": setores_catalog,
            "outros": [o for o in outros_serialized if o["ativo"]],
            "funcoes": [{"value": k, "label": v} for k, v in FUNCOES_SERVO.items()],
            "categorias": [{"value": k, "label": v} for k, v in CATEGORIAS_PATCH.items()],
        },
    }

    if include_admin:
        eventos_opcoes = [
            {"id": str(ev.id), "nome": ev.nome, "tipo": ev.tipo}
            for ev in events_map.values()
            if not (ev.tipo == "top_service" and ev.evento_pai_id is None)
        ]
        payload["gerenciamento"] = {
            "outrosTodos": outros_serialized,
            "eventosOpcoes": eventos_opcoes,
            "galeriaImagens": await list_galeria_imagens(session, workspace_id),
            "pendentesValidacao": await _build_pending_validations(
                session,
                workspace_id,
                base_id=base_id,
                preloaded_events_map=events_map,
                preloaded_setores_map=setores_map,
                preloaded_patches_map=patches_map,
            ),
        }

    return payload


async def claim_numero_patch(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    req: PatchClaimNumeroRequest,
) -> dict[str, Any]:
    num = format_numero_legendario(req.numero_id)
    if not num:
        raise AppException(
            message="Informe um Número de Legendário válido (somente dígitos).",
            status_code=422,
            code="INVALID_NUMERO_ID",
        )
    conflict = (
        await session.execute(
            select(LegendarioProfile)
            .join(PessoasPerson, PessoasPerson.id == LegendarioProfile.person_id)
            .where(
                LegendarioProfile.workspace_id == ctx.workspace.id,
                LegendarioProfile.numero_id == num,
                LegendarioProfile.person_id != ctx.person.id,
                PessoasPerson.is_trashed.is_(False),
            )
        )
    ).scalar_one_or_none()
    if conflict:
        raise AppException(
            message=f"O Número de Legendário #{num} já está vinculado a outro cadastro.",
            status_code=422,
            code="DUPLICATE_NUMERO_ID",
        )

    if ctx.profile.numero_id != num:
        ctx.profile.numero_id = num
        ctx.profile.numero_patch_origem = "autodeclarado"
        ctx.profile.numero_patch_validado_em = None
        ctx.profile.numero_patch_validado_por_user_id = None
        if not ctx.profile.papel or ctx.profile.papel == "senderista":
            ctx.profile.papel = "legendario"
        await session.flush()

    payload = await build_patches_app_payload(
        session, ctx.workspace.id, ctx.person, ctx.is_manager, base_id=ctx.base.id
    )
    payload["message"] = f"Patch do Número #{num} acionado com sucesso!"
    return payload


async def claim_primeiro_top_patch(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    req: PatchClaimPrimeiroTopRequest,
) -> dict[str, Any]:
    top = await _resolve_or_create_top(
        session, ctx.workspace.id, req.evento_top_id, req.novo_top, base_id=ctx.base.id
    )
    if ctx.profile.evento_top_id != top.id:
        ctx.profile.evento_top_id = top.id
        ctx.profile.top_patch_origem = "autodeclarado"
        ctx.profile.top_patch_validado_em = None
        ctx.profile.top_patch_validado_por_user_id = None
        await session.flush()

    ev_link = (
        await session.execute(
            select(LegendarioEventoPessoa).where(
                LegendarioEventoPessoa.workspace_id == ctx.workspace.id,
                LegendarioEventoPessoa.evento_id == top.id,
                LegendarioEventoPessoa.person_id == ctx.person.id,
            )
        )
    ).scalar_one_or_none()
    if not ev_link:
        session.add(
            LegendarioEventoPessoa(
                workspace_id=ctx.workspace.id,
                evento_id=top.id,
                person_id=ctx.person.id,
            )
        )
        await session.flush()

    payload = await build_patches_app_payload(
        session, ctx.workspace.id, ctx.person, ctx.is_manager, base_id=ctx.base.id
    )
    payload["message"] = f"Patch de 1º TOP ({format_top_label(top, short=True) or top.nome}) acionado com sucesso!"
    return payload


async def remove_primeiro_top_patch(
    session: AsyncSession,
    ctx: LegendarioActorContext,
) -> dict[str, Any]:
    if not ctx.profile.evento_top_id:
        raise NotFoundException(message="Nenhum patch de 1º TOP vinculado.")

    origem = ctx.profile.top_patch_origem or "oficial"
    presence_ev_ids = await _presence_event_ids_for_person(session, ctx.workspace.id, ctx.person.id)
    if origem != "autodeclarado" or ctx.profile.evento_top_id in presence_ev_ids:
        raise AppException(
            message="Este patch possui registro oficial ou presença confirmada e só pode ser alterado por um coordenador.",
            status_code=422,
            code="PATCH_LOCKED",
        )

    ctx.profile.evento_top_id = None
    ctx.profile.top_patch_origem = None
    ctx.profile.top_patch_validado_em = None
    ctx.profile.top_patch_validado_por_user_id = None
    await session.flush()

    payload = await build_patches_app_payload(
        session, ctx.workspace.id, ctx.person, ctx.is_manager, base_id=ctx.base.id
    )
    payload["message"] = "Patch de 1º TOP removido da sua coleção."
    return payload


async def claim_servico_patch(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    req: PatchClaimServicoRequest,
) -> dict[str, Any]:
    if req.funcao not in FUNCOES_SERVO:
        raise AppException(message="Função inválida.", status_code=422, code="INVALID_FUNCAO")

    top = await _resolve_or_create_top(
        session, ctx.workspace.id, req.evento_top_id, req.novo_top, base_id=ctx.base.id
    )
    setor_id = req.setor_id
    if req.novo_setor_nome and req.novo_setor_nome.strip():
        setor = await find_or_create_setor_by_nome(session, ctx.workspace.id, req.novo_setor_nome)
        setor_id = setor.id

    existing = (
        await session.execute(
            select(LegendarioServo).where(
                LegendarioServo.workspace_id == ctx.workspace.id,
                LegendarioServo.person_id == ctx.person.id,
                LegendarioServo.evento_top_id == top.id,
            )
        )
    ).scalar_one_or_none()
    if existing:
        existing.setor_id = setor_id
        existing.funcao = req.funcao
        if "observacoes" in req.model_fields_set:
            existing.observacoes = req.observacoes
    else:
        session.add(
            LegendarioServo(
                workspace_id=ctx.workspace.id,
                person_id=ctx.person.id,
                evento_top_id=top.id,
                setor_id=setor_id,
                funcao=req.funcao,
                observacoes=req.observacoes,
                origem="autodeclarado",
            )
        )
    await session.flush()
    await sync_legacy_servos_event(session, ctx.workspace.id, ctx.person.id, top.id)

    payload = await build_patches_app_payload(
        session, ctx.workspace.id, ctx.person, ctx.is_manager, base_id=ctx.base.id
    )
    payload["message"] = f"Patch de Serviço em {format_top_label(top, short=True) or top.nome} acionado com sucesso!"
    return payload


async def update_servico_patch(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    servo_id: uuid.UUID,
    req: PatchUpdateServicoRequest,
) -> dict[str, Any]:
    servo = (
        await session.execute(
            select(LegendarioServo).where(
                LegendarioServo.workspace_id == ctx.workspace.id,
                LegendarioServo.id == servo_id,
            )
        )
    ).scalar_one_or_none()
    if not servo:
        raise NotFoundException(message="Registro de serviço não encontrado.")
    if servo.person_id != ctx.person.id:
        raise ForbiddenException(message="Acesso negado a este registro.")

    if req.funcao is not None and req.funcao not in FUNCOES_SERVO:
        raise AppException(message="Função inválida.", status_code=422, code="INVALID_FUNCAO")

    if req.novo_setor_nome and req.novo_setor_nome.strip():
        s = await find_or_create_setor_by_nome(session, ctx.workspace.id, req.novo_setor_nome)
        servo.setor_id = s.id
    elif "setor_id" in req.model_fields_set:
        servo.setor_id = req.setor_id

    if req.funcao is not None:
        servo.funcao = req.funcao
    if "observacoes" in req.model_fields_set:
        servo.observacoes = req.observacoes
    await session.flush()

    payload = await build_patches_app_payload(
        session, ctx.workspace.id, ctx.person, ctx.is_manager, base_id=ctx.base.id
    )
    payload["message"] = "Insígnia e função do serviço atualizadas com sucesso!"
    return payload


async def remove_servico_patch(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    servo_id: uuid.UUID,
) -> dict[str, Any]:
    servo = (
        await session.execute(
            select(LegendarioServo).where(
                LegendarioServo.workspace_id == ctx.workspace.id,
                LegendarioServo.id == servo_id,
            )
        )
    ).scalar_one_or_none()
    if not servo:
        raise NotFoundException(message="Registro de serviço não encontrado.")
    if servo.person_id != ctx.person.id:
        raise ForbiddenException(message="Acesso negado a este registro.")

    child_servos_ids = set(
        (
            await session.execute(
                select(LegendarioEvento.id).where(
                    LegendarioEvento.workspace_id == ctx.workspace.id,
                    LegendarioEvento.evento_pai_id == servo.evento_top_id,
                    LegendarioEvento.tipo == "servos",
                )
            )
        )
        .scalars()
        .all()
    )
    presence_ev_ids = await _presence_event_ids_for_person(session, ctx.workspace.id, ctx.person.id)
    origem = servo.origem or "oficial"
    if origem != "autodeclarado" or bool(child_servos_ids & presence_ev_ids):
        raise AppException(
            message="Este patch de serviço possui registro oficial ou presença confirmada e só pode ser removido por um coordenador.",
            status_code=422,
            code="PATCH_LOCKED",
        )

    await session.delete(servo)
    await session.flush()
    payload = await build_patches_app_payload(
        session, ctx.workspace.id, ctx.person, ctx.is_manager, base_id=ctx.base.id
    )
    payload["message"] = "Patch de serviço removido da sua coleção."
    return payload


async def claim_outro_patch(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    patch_id: uuid.UUID,
    req: PatchClaimOutroRequest,
) -> dict[str, Any]:
    patch = (
        await session.execute(
            select(LegendarioPatch).where(
                LegendarioPatch.workspace_id == ctx.workspace.id,
                LegendarioPatch.id == patch_id,
                LegendarioPatch.ativo.is_(True),
            )
        )
    ).scalar_one_or_none()
    if not patch:
        raise NotFoundException(message="Patch indisponível no catálogo.")

    existing = (
        await session.execute(
            select(LegendarioPatchPessoa).where(
                LegendarioPatchPessoa.workspace_id == ctx.workspace.id,
                LegendarioPatchPessoa.patch_id == patch.id,
                LegendarioPatchPessoa.person_id == ctx.person.id,
            )
        )
    ).scalar_one_or_none()
    if not existing:
        session.add(
            LegendarioPatchPessoa(
                workspace_id=ctx.workspace.id,
                patch_id=patch.id,
                person_id=ctx.person.id,
                origem="autodeclarado",
                observacoes=req.observacoes,
            )
        )
        await session.flush()

    if patch.evento_id:
        ev_link = (
            await session.execute(
                select(LegendarioEventoPessoa.id).where(
                    LegendarioEventoPessoa.workspace_id == ctx.workspace.id,
                    LegendarioEventoPessoa.evento_id == patch.evento_id,
                    LegendarioEventoPessoa.person_id == ctx.person.id,
                )
            )
        ).scalar_one_or_none()
        if not ev_link:
            session.add(
                LegendarioEventoPessoa(
                    workspace_id=ctx.workspace.id,
                    evento_id=patch.evento_id,
                    person_id=ctx.person.id,
                )
            )
            await session.flush()

    payload = await build_patches_app_payload(
        session, ctx.workspace.id, ctx.person, ctx.is_manager, base_id=ctx.base.id
    )
    payload["message"] = f'Patch "{patch.nome}" acionado com sucesso!'
    return payload


async def remove_outro_patch(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    patch_id: uuid.UUID,
) -> dict[str, Any]:
    patch = (
        await session.execute(
            select(LegendarioPatch).where(
                LegendarioPatch.workspace_id == ctx.workspace.id,
                LegendarioPatch.id == patch_id,
            )
        )
    ).scalar_one_or_none()
    if not patch:
        raise NotFoundException(message="Patch não encontrado.")

    conq = (
        await session.execute(
            select(LegendarioPatchPessoa).where(
                LegendarioPatchPessoa.workspace_id == ctx.workspace.id,
                LegendarioPatchPessoa.patch_id == patch.id,
                LegendarioPatchPessoa.person_id == ctx.person.id,
            )
        )
    ).scalar_one_or_none()
    if not conq:
        raise AppException(
            message="Este patch foi concedido automaticamente por participação oficial em evento e não pode ser removido por aqui.",
            status_code=422,
            code="PATCH_LOCKED",
        )

    presence_ev_ids = await _presence_event_ids_for_person(session, ctx.workspace.id, ctx.person.id)
    origem = conq.origem or "autodeclarado"
    if origem != "autodeclarado" or (patch.evento_id is not None and patch.evento_id in presence_ev_ids):
        raise AppException(
            message="Este patch possui validação oficial ou presença confirmada e só pode ser alterado por um coordenador.",
            status_code=422,
            code="PATCH_LOCKED",
        )

    await session.delete(conq)
    await session.flush()

    payload = await build_patches_app_payload(
        session, ctx.workspace.id, ctx.person, ctx.is_manager, base_id=ctx.base.id
    )
    payload["message"] = f'Patch "{patch.nome}" removido da sua coleção.'
    return payload


async def store_patch_catalogo(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    req: PatchCatalogoUpsertRequest,
) -> dict[str, Any]:
    nome = clean_display_name(req.nome)
    norm = strip_accents_lower(nome)
    if not nome or not norm:
        raise AppException(message="Informe um nome válido para o patch.", status_code=422, code="INVALID_PATCH_NAME")
    if req.categoria not in CATEGORIAS_PATCH:
        raise AppException(message="Categoria inválida.", status_code=422, code="INVALID_PATCH_CATEGORY")

    dup = (
        await session.execute(
            select(LegendarioPatch).where(
                LegendarioPatch.workspace_id == ctx.workspace.id,
                LegendarioPatch.base_id == ctx.base.id,
                LegendarioPatch.nome_normalizado == norm,
            )
        )
    ).scalar_one_or_none()
    if dup:
        raise AppException(
            message=f'Já existe um patch cadastrado com o nome "{nome}".',
            status_code=422,
            code="DUPLICATE_PATCH",
        )

    patch = LegendarioPatch(
        workspace_id=ctx.workspace.id,
        base_id=ctx.base.id,
        nome=nome,
        nome_normalizado=norm,
        categoria=req.categoria,
        descricao=req.descricao,
        evento_id=req.evento_id,
        imagem_id=req.imagem_id,
        ativo=req.ativo,
    )
    session.add(patch)
    await session.flush()

    payload = await build_patches_app_payload(
        session, ctx.workspace.id, ctx.person, True, base_id=ctx.base.id
    )
    payload["message"] = f'Patch "{patch.nome}" adicionado ao catálogo!'
    return payload


async def update_patch_catalogo(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    patch_id: uuid.UUID,
    req: PatchCatalogoUpsertRequest,
) -> dict[str, Any]:
    patch = (
        await session.execute(
            select(LegendarioPatch).where(
                LegendarioPatch.workspace_id == ctx.workspace.id,
                LegendarioPatch.base_id == ctx.base.id,
                LegendarioPatch.id == patch_id,
            )
        )
    ).scalar_one_or_none()
    if not patch:
        raise NotFoundException(message="Patch não encontrado.")

    nome = clean_display_name(req.nome)
    norm = strip_accents_lower(nome)
    if not nome or not norm:
        raise AppException(message="Informe um nome válido para o patch.", status_code=422, code="INVALID_PATCH_NAME")

    dup = (
        await session.execute(
            select(LegendarioPatch).where(
                LegendarioPatch.workspace_id == ctx.workspace.id,
                LegendarioPatch.base_id == ctx.base.id,
                LegendarioPatch.nome_normalizado == norm,
                LegendarioPatch.id != patch.id,
            )
        )
    ).scalar_one_or_none()
    if dup:
        raise AppException(
            message=f'Já existe outro patch cadastrado com o nome "{nome}".',
            status_code=422,
            code="DUPLICATE_PATCH",
        )

    patch.nome = nome
    patch.nome_normalizado = norm
    patch.categoria = req.categoria if req.categoria in CATEGORIAS_PATCH else patch.categoria
    patch.descricao = req.descricao
    patch.evento_id = req.evento_id
    patch.imagem_id = req.imagem_id
    patch.ativo = req.ativo
    await session.flush()

    payload = await build_patches_app_payload(
        session, ctx.workspace.id, ctx.person, True, base_id=ctx.base.id
    )
    payload["message"] = f'Patch "{patch.nome}" atualizado!'
    return payload


async def destroy_patch_catalogo(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    patch_id: uuid.UUID,
) -> dict[str, Any]:
    patch = (
        await session.execute(
            select(LegendarioPatch).where(
                LegendarioPatch.workspace_id == ctx.workspace.id,
                LegendarioPatch.base_id == ctx.base.id,
                LegendarioPatch.id == patch_id,
            )
        )
    ).scalar_one_or_none()
    if not patch:
        raise NotFoundException(message="Patch não encontrado.")
    nome = patch.nome
    await session.delete(patch)
    await session.flush()

    payload = await build_patches_app_payload(
        session, ctx.workspace.id, ctx.person, True, base_id=ctx.base.id
    )
    payload["message"] = f'Patch "{nome}" excluído do catálogo.'
    return payload


async def update_patch_arte(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    req: PatchUpdateArteRequest,
    uploaded_file: tuple[str, str, bytes] | None = None,
) -> dict[str, Any]:
    if req.alvo_tipo != "numero" and req.alvo_id is None:
        raise AppException(
            message="Informe o registro de destino para vincular a arte oficial.",
            status_code=422,
            code="TARGET_REQUIRED",
        )

    imagem_id = None if req.remover else req.imagem_id
    if not req.remover and uploaded_file is not None:
        fname, ctype, data = uploaded_file
        stored = await upload_workspace_file(
            session=session,
            workspace_id=ctx.workspace.id,
            user_id=ctx.user.id,
            filename=fname,
            content_type=ctype or "image/png",
            data=data,
            is_public=True,
            entity_type="legendarios_galeria",
            entity_id=str(ctx.workspace.id),
            category="patch_arte",
            description=f"Arte oficial {req.alvo_tipo}",
            deduplicate_module_checksum=False,
        )
        imagem_id = stored.id

    if req.alvo_tipo == "numero":
        await _set_numero_patch_imagem(session, ctx.workspace.id, imagem_id, base_id=ctx.base.id)
    elif req.alvo_tipo in {"top_montanha", "top_servico"}:
        top = (
            await session.execute(
                select(LegendarioEvento).where(
                    LegendarioEvento.workspace_id == ctx.workspace.id,
                    LegendarioEvento.id == req.alvo_id,
                    LegendarioEvento.tipo == "top",
                )
            )
        ).scalar_one_or_none()
        if not top:
            raise NotFoundException(message="Evento TOP não encontrado.")
        if req.alvo_tipo == "top_montanha":
            top.imagem_id = imagem_id
        else:
            top.patch_servico_imagem_id = imagem_id
    elif req.alvo_tipo == "setor":
        setor = (
            await session.execute(
                select(LegendarioSetor).where(
                    LegendarioSetor.workspace_id == ctx.workspace.id,
                    LegendarioSetor.id == req.alvo_id,
                )
            )
        ).scalar_one_or_none()
        if not setor:
            raise NotFoundException(message="Setor não encontrado.")
        setor.imagem_id = imagem_id
    elif req.alvo_tipo == "outro":
        patch = (
            await session.execute(
                select(LegendarioPatch).where(
                    LegendarioPatch.workspace_id == ctx.workspace.id,
                    LegendarioPatch.id == req.alvo_id,
                )
            )
        ).scalar_one_or_none()
        if not patch:
            raise NotFoundException(message="Patch não encontrado.")
        patch.imagem_id = imagem_id

    await session.flush()
    payload = await build_patches_app_payload(
        session, ctx.workspace.id, ctx.person, True, base_id=ctx.base.id
    )
    payload["message"] = (
        "Arte oficial desvinculada com sucesso." if req.remover else "Arte oficial atualizada com sucesso!"
    )
    return payload


async def validar_patch(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    req: PatchValidarRequest,
) -> dict[str, Any]:
    now_utc = datetime.now(UTC)
    if req.tipo == "numero":
        prof = (
            await session.execute(
                select(LegendarioProfile).where(
                    LegendarioProfile.workspace_id == ctx.workspace.id,
                    LegendarioProfile.id == req.target_id,
                )
            )
        ).scalar_one_or_none()
        if not prof:
            raise NotFoundException(message="Perfil não encontrado.")
        prof.numero_patch_origem = "oficial"
        prof.numero_patch_validado_em = now_utc
        prof.numero_patch_validado_por_user_id = ctx.user.id
    elif req.tipo == "primeiro_top":
        prof = (
            await session.execute(
                select(LegendarioProfile).where(
                    LegendarioProfile.workspace_id == ctx.workspace.id,
                    LegendarioProfile.id == req.target_id,
                )
            )
        ).scalar_one_or_none()
        if not prof:
            raise NotFoundException(message="Perfil não encontrado.")
        prof.top_patch_origem = "oficial"
        prof.top_patch_validado_em = now_utc
        prof.top_patch_validado_por_user_id = ctx.user.id
    elif req.tipo == "servico":
        servo = (
            await session.execute(
                select(LegendarioServo).where(
                    LegendarioServo.workspace_id == ctx.workspace.id,
                    LegendarioServo.id == req.target_id,
                )
            )
        ).scalar_one_or_none()
        if not servo:
            raise NotFoundException(message="Registro de serviço não encontrado.")
        servo.origem = "oficial"
        servo.validado_em = now_utc
        servo.validado_por_user_id = ctx.user.id
    elif req.tipo == "outro":
        reg = (
            await session.execute(
                select(LegendarioPatchPessoa).where(
                    LegendarioPatchPessoa.workspace_id == ctx.workspace.id,
                    LegendarioPatchPessoa.id == req.target_id,
                )
            )
        ).scalar_one_or_none()
        if not reg:
            raise NotFoundException(message="Conquista não encontrada.")
        reg.origem = "oficial"
        reg.validado_em = now_utc
        reg.validado_por_user_id = ctx.user.id

    await session.flush()
    payload = await build_patches_app_payload(
        session, ctx.workspace.id, ctx.person, True, base_id=ctx.base.id
    )
    payload["message"] = "Patch validado pela coordenação com sucesso!"
    return payload
