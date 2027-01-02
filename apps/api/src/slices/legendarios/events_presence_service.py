from __future__ import annotations

import base64
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

import segno
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, NotFoundException
from src.core.slugs import generate_unique_slug
from src.slices.legendarios.catalog_service import (
    WEEKDAY_NAMES,
    _resolve_effective_base_id,
    ensure_tz,
    format_duration_label,
    format_event_schedule_label,
    resolve_next_occurrence_dt,
)
from src.slices.legendarios.deps import (
    SAO_PAULO_TZ,
    LegendarioActorContext,
    clean_display_name,
    format_top_label,
    parse_date_flexible,
    parse_datetime_flexible,
    parse_uuid_or_none,
)
from src.slices.legendarios.models import (
    LegendarioCidade,
    LegendarioEvento,
    LegendarioEventoPessoa,
    LegendarioPresenca,
    LegendarioPresencaPessoa,
    LegendarioProfile,
)
from src.slices.legendarios.people_service import assemble_person_payload
from src.slices.legendarios.schemas import (
    EventoUpsertRequest,
    PresencaConfirmRequest,
    PresencaCreateRequest,
    PresencaGenerateOccurrenceRequest,
    PresencaManualStoreRequest,
    PresencaRecurringUpdateRequest,
    PresencaReopenRequest,
)
from src.slices.pessoas.models import PessoasPerson
from src.slices.storage.models import StoredFile
from src.slices.storage.service import build_download_url


def _get_presenca_expiracao_min(pres: LegendarioPresenca) -> int:
    start = ensure_tz(pres.data_inicio)
    end = ensure_tz(pres.data_fim)
    if start and end and end > start:
        return max(1, int((end - start).total_seconds() // 60))
    return 120


def format_presenca_schedule_label(
    pres: LegendarioPresenca,
    evento: LegendarioEvento | None = None,
) -> str | None:
    if not pres.recorrente:
        return None
    dia = evento.recorrencia_dia_semana if evento and evento.recorrencia_dia_semana is not None else None
    hora = (evento.recorrencia_hora_inicio if evento else None) or "06:00"
    day_name = WEEKDAY_NAMES.get(dia) if dia is not None else None
    dur = format_duration_label(
        int(evento.recorrencia_duracao_minutos or 120) if evento else _get_presenca_expiracao_min(pres)
    )
    return f"Toda {day_name} às {hora} ({dur})" if day_name else f"Recorrente às {hora} ({dur})"


def is_single_presenca_open(pres: LegendarioPresenca, now: datetime | None = None) -> bool:
    if not pres.is_open:
        return False
    ref_now = ensure_tz(now or datetime.now(UTC))
    assert ref_now is not None
    exp_end = ensure_tz(pres.data_fim)
    if exp_end is not None and ref_now > exp_end:
        return False
    return True


def _resolve_active_scheduled_window(
    master: LegendarioPresenca,
    evento: LegendarioEvento | None,
    now: datetime | None = None,
) -> tuple[date, datetime, datetime] | None:
    if not master.recorrente or not master.is_open or not evento:
        return None
    if evento.recorrencia_dia_semana is None or not evento.recorrencia_hora_inicio:
        return None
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

    for offset in (0, -1):
        cand_day = base_day + timedelta(days=offset)
        py_sun0 = (cand_day.weekday() + 1) % 7
        if py_sun0 != int(evento.recorrencia_dia_semana):
            continue
        w_start = cand_day.replace(hour=hour, minute=minute, second=0, microsecond=0)
        w_end = w_start + timedelta(minutes=dur_minutes)
        if w_start <= ref_sp <= w_end:
            return w_start.date(), w_start.astimezone(UTC), w_end.astimezone(UTC)
    return None


def _event_list_candidates(
    listas: Sequence[LegendarioPresenca],
    now: datetime | None = None,
) -> list[LegendarioPresenca]:
    """Listas que podem valer como a presença atual do evento, na ordem de preferência.

    Com lista fixa ativa, ela vem primeiro, e uma avulsa sem prazo só vale no dia em que abriu: esquecida
    aberta, ela recebia as presenças dos encontros seguintes. O link direto da avulsa continua funcionando.
    """
    fixed = [p for p in listas if p.recorrente and p.is_open]
    if not fixed:
        return list(listas)
    ref_now = ensure_tz(now or datetime.now(UTC))
    assert ref_now is not None
    today = ref_now.astimezone(SAO_PAULO_TZ).date()

    def is_forgotten(p: LegendarioPresenca) -> bool:
        if p.recorrente or p.data_fim is not None:
            return False
        opened = ensure_tz(p.data_inicio or p.created_at)
        return opened is None or opened.astimezone(SAO_PAULO_TZ).date() != today

    return fixed + [p for p in listas if p not in fixed and not is_forgotten(p)]


async def _find_event_occurrence(
    session: AsyncSession,
    master: LegendarioPresenca,
    ref_date: date,
) -> LegendarioPresenca | None:
    """Encontro do evento na data, criado por qualquer link fixo dele: dois links não dividem as presenças."""
    return (
        await session.execute(
            select(LegendarioPresenca)
            .where(
                LegendarioPresenca.workspace_id == master.workspace_id,
                LegendarioPresenca.evento_id == master.evento_id,
                LegendarioPresenca.presenca_pai_id.is_not(None),
                LegendarioPresenca.data_referencia == ref_date,
            )
            .order_by(LegendarioPresenca.created_at, LegendarioPresenca.id)
            .limit(1)
        )
    ).scalar_one_or_none()


async def _event_fixed_lists(session: AsyncSession, evento_id: uuid.UUID) -> list[LegendarioPresenca]:
    """Listas fixas do evento. A primeira é a do link único; as demais são duplicatas antigas."""
    return list(
        (
            await session.execute(
                select(LegendarioPresenca)
                .where(LegendarioPresenca.evento_id == evento_id, LegendarioPresenca.recorrente.is_(True))
                .order_by(LegendarioPresenca.created_at, LegendarioPresenca.id)
            )
        ).scalars().all()
    )


async def resolve_link_presence(session: AsyncSession, pres: LegendarioPresenca) -> LegendarioPresenca:
    """Presença cujo link, QR Code e cartaz devem ser divulgados.

    O evento recorrente tem um link só: o da lista fixa mais antiga, que é o dos cartazes já impressos.
    Encontros por data e listas fixas duplicadas apontam para ele. Lista avulsa usa o próprio link.
    """
    if not pres.recorrente and pres.presenca_pai_id is None:
        return pres
    fixed = await _event_fixed_lists(session, pres.evento_id)
    return fixed[0] if fixed else pres


async def _lock_event(session: AsyncSession, evento_id: uuid.UUID) -> None:
    """Evita que dois acessos simultâneos criem a mesma lista."""
    await session.execute(select(LegendarioEvento.id).where(LegendarioEvento.id == evento_id).with_for_update())


async def ensure_current_window_occurrence(
    session: AsyncSession,
    master: LegendarioPresenca,
    evento: LegendarioEvento | None,
    now: datetime | None = None,
) -> LegendarioPresenca | None:
    win = _resolve_active_scheduled_window(master, evento, now)
    if win is None:
        return None
    ref_date, w_start, w_end = win

    existing = await _find_event_occurrence(session, master, ref_date)
    if existing is None:
        await _lock_event(session, master.evento_id)
        existing = await _find_event_occurrence(session, master, ref_date)
    if existing:
        if not existing.is_open and existing.data_inicio is None:
            # Data preparada antes e nunca aberta: abre no horário do encontro.
            existing.is_open = True
            existing.data_inicio = w_start
            existing.data_fim = w_end
            await session.flush()
        return existing

    day_name = WEEKDAY_NAMES.get((ref_date.weekday() + 1) % 7) or "Encontro"
    occ = LegendarioPresenca(
        workspace_id=master.workspace_id,
        base_id=master.base_id,
        evento_id=master.evento_id,
        presenca_pai_id=master.id,
        data_referencia=ref_date,
        is_open=True,
        recorrente=False,
        data_inicio=w_start,
        data_fim=w_end,
        observacoes=f"{day_name} • {ref_date.strftime('%d/%m/%Y')}",
    )
    session.add(occ)
    await session.flush()
    return occ


async def resolve_effective_active_presence(
    session: AsyncSession,
    presenca: LegendarioPresenca,
    evento: LegendarioEvento | None = None,
    now: datetime | None = None,
    *,
    preloaded_children: Sequence[LegendarioPresenca] | None = None,
) -> LegendarioPresenca | None:
    if not presenca.recorrente:
        return presenca if is_single_presenca_open(presenca, now) else None

    if evento is None:
        evento = (
            await session.execute(
                select(LegendarioEvento).where(LegendarioEvento.id == presenca.evento_id)
            )
        ).scalar_one_or_none()

    win_occ = await ensure_current_window_occurrence(session, presenca, evento, now)
    if win_occ and is_single_presenca_open(win_occ, now):
        return win_occ

    if preloaded_children is not None:
        children = sorted(
            (ch for ch in preloaded_children if ch.is_open),
            key=lambda c: (
                c.data_referencia or date.min,
                c.created_at or datetime.min.replace(tzinfo=UTC),
            ),
            reverse=True,
        )
    else:
        children = list(
            (
                await session.execute(
                    select(LegendarioPresenca)
                    .where(
                        LegendarioPresenca.workspace_id == presenca.workspace_id,
                        LegendarioPresenca.evento_id == presenca.evento_id,
                        LegendarioPresenca.presenca_pai_id.is_not(None),
                        LegendarioPresenca.is_open.is_(True),
                    )
                    .order_by(LegendarioPresenca.data_referencia.desc(), LegendarioPresenca.created_at.desc())
                )
            ).scalars().all()
        )
    for ch in children:
        if is_single_presenca_open(ch, now):
            return ch
    return None


async def resolve_presenca_by_ref(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    lista_ref: str | int,
) -> LegendarioPresenca:
    raw = str(lista_ref).strip()
    uid = parse_uuid_or_none(raw)
    stmt = select(LegendarioPresenca).where(LegendarioPresenca.workspace_id == workspace_id)
    if uid is not None:
        stmt = stmt.where(LegendarioPresenca.id == uid)
    elif raw.isdigit():
        stmt = stmt.where(LegendarioPresenca.legacy_id == int(raw))
    else:
        raise NotFoundException(message="Lista de presença não encontrada.")

    pres = (await session.execute(stmt)).scalar_one_or_none()
    if not pres:
        raise NotFoundException(message="Lista de presença não encontrada.")
    return pres


def _serialize_evento_dict(
    ev: LegendarioEvento,
    *,
    cidade: LegendarioCidade | None = None,
    imagem: StoredFile | None = None,
) -> dict[str, Any]:
    dt_ini = ensure_tz(ev.data_inicio or ev.data_evento)
    dt_fim = ensure_tz(ev.data_fim)
    return {
        "id": str(ev.id),
        "nome": ev.nome,
        "slug": ev.slug,
        "tipo": ev.tipo,
        "numero_top": ev.numero_top,
        "sem_numero": bool(ev.sem_numero),
        "label": format_top_label(ev, short=True) or ev.nome,
        "recorrente": bool(ev.recorrente),
        "recorrencia_dia_semana": ev.recorrencia_dia_semana,
        "recorrencia_hora_inicio": ev.recorrencia_hora_inicio,
        "recorrencia_duracao_minutos": ev.recorrencia_duracao_minutos,
        "recorrencia_label": format_event_schedule_label(ev),
        "evento_pai_id": str(ev.evento_pai_id) if ev.evento_pai_id else None,
        "data_inicio": dt_ini.isoformat() if dt_ini else None,
        "data_fim": dt_fim.isoformat() if dt_fim else None,
        "data_evento": dt_ini.isoformat() if dt_ini else None,
        "capacidade": ev.capacidade,
        "local": ev.local,
        "cidade_id": str(ev.cidade_id) if ev.cidade_id else None,
        "cidade": {"id": str(cidade.id), "nome": cidade.nome, "uf": cidade.uf} if cidade else None,
        "imagem_id": str(ev.imagem_id) if ev.imagem_id else None,
        "imagem": (
            {"id": str(imagem.id), "url": build_download_url(imagem.id, imagem.checksum_sha256)}
            if imagem
            else None
        ),
        "patch_servico_imagem_id": str(ev.patch_servico_imagem_id) if ev.patch_servico_imagem_id else None,
        "descricao": ev.descricao,
    }


def _serialize_presenca_dict(
    p: LegendarioPresenca,
    *,
    is_effective_open: bool,
    evento: LegendarioEvento | None = None,
    confirmados_count: int = 0,
    ocorrencias_count: int = 0,
) -> dict[str, Any]:
    dt_ini = ensure_tz(p.data_inicio)
    dt_fim = ensure_tz(p.data_fim)
    return {
        "id": str(p.id),
        "legacy_id": p.legacy_id,
        "evento_id": str(p.evento_id),
        "presenca_pai_id": str(p.presenca_pai_id) if p.presenca_pai_id else None,
        "data_referencia": p.data_referencia.isoformat() if p.data_referencia else None,
        "status": bool(p.is_open),
        "is_open": is_effective_open,
        "recorrente": bool(p.recorrente),
        "recorrencia_label": format_presenca_schedule_label(p, evento),
        "expiracao": _get_presenca_expiracao_min(p),
        "expiracao_data": dt_fim.isoformat() if dt_fim and not p.recorrente else None,
        "data_inicio": dt_ini.isoformat() if dt_ini else None,
        "data_fim": dt_fim.isoformat() if dt_fim else None,
        "descricao": p.observacoes or format_presenca_schedule_label(p, evento),
        "observacoes": p.observacoes,
        "lista_count": confirmados_count,
        "ocorrencias_count": ocorrencias_count,
    }


async def _load_events_aux_maps(
    session: AsyncSession,
    events: Sequence[LegendarioEvento],
) -> tuple[dict[uuid.UUID, LegendarioCidade], dict[uuid.UUID, StoredFile]]:
    cids = {e.cidade_id for e in events if e.cidade_id is not None}
    imgs = {e.imagem_id for e in events if e.imagem_id is not None}
    c_map: dict[uuid.UUID, LegendarioCidade] = {}
    i_map: dict[uuid.UUID, StoredFile] = {}
    if cids:
        rows = (await session.execute(select(LegendarioCidade).where(LegendarioCidade.id.in_(cids)))).scalars().all()
        c_map = {c.id: c for c in rows}
    if imgs:
        frows = (await session.execute(select(StoredFile).where(StoredFile.id.in_(imgs)))).scalars().all()
        i_map = {f.id: f for f in frows}
    return c_map, i_map


async def list_dashboard_eventos(
    session: AsyncSession,
    ctx: LegendarioActorContext,
) -> dict[str, Any]:
    events = (
        await session.execute(
            select(LegendarioEvento)
            .where(
                LegendarioEvento.workspace_id == ctx.workspace.id,
                LegendarioEvento.base_id == ctx.base.id,
            )
            .order_by(LegendarioEvento.created_at.desc())
        )
    ).scalars().all()
    events = [ev for ev in events if not (ev.tipo == "top_service" and ev.evento_pai_id is None)]
    c_map, i_map = await _load_events_aux_maps(session, events)

    pres_rows = (
        await session.execute(
            select(LegendarioPresenca)
            .where(
                LegendarioPresenca.workspace_id == ctx.workspace.id,
                LegendarioPresenca.base_id == ctx.base.id,
            )
            .order_by(LegendarioPresenca.created_at.desc())
        )
    ).scalars().all()
    pres_by_event: dict[uuid.UUID, list[LegendarioPresenca]] = {}
    occurrences_by_event: dict[uuid.UUID, list[LegendarioPresenca]] = {}
    for p in pres_rows:
        pres_by_event.setdefault(p.evento_id, []).append(p)
        if p.presenca_pai_id is not None:
            occurrences_by_event.setdefault(p.evento_id, []).append(p)

    confirmed_pres_ids = set(
        (
            await session.execute(
                select(LegendarioPresencaPessoa.presenca_id).where(
                    LegendarioPresencaPessoa.workspace_id == ctx.workspace.id,
                    LegendarioPresencaPessoa.person_id == ctx.person.id,
                )
            )
        )
        .scalars()
        .all()
    )

    payload: list[dict[str, Any]] = []
    for ev in events:
        item = _serialize_evento_dict(ev, cidade=c_map.get(ev.cidade_id) if ev.cidade_id else None, imagem=i_map.get(ev.imagem_id) if ev.imagem_id else None)
        listas = pres_by_event.get(ev.id, [])
        active: LegendarioPresenca | None = None
        for p in _event_list_candidates(listas):
            eff = await resolve_effective_active_presence(
                session,
                p,
                ev,
                preloaded_children=occurrences_by_event.get(ev.id, []) if p.recorrente else None,
            )
            if eff is not None:
                active = eff
                break
        item["active_presenca_id"] = str(active.id) if active else None
        item["has_open_presence"] = active is not None
        item["user_confirmed_presence"] = (
            active.id in confirmed_pres_ids
            if active is not None
            else any(p.id in confirmed_pres_ids for p in listas)
        )
        payload.append(item)
    return {"eventos": payload}


async def show_evento(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    evento_ref: str,
) -> dict[str, Any]:
    uid = parse_uuid_or_none(evento_ref)
    stmt = select(LegendarioEvento).where(
        LegendarioEvento.workspace_id == ctx.workspace.id,
        LegendarioEvento.base_id == ctx.base.id,
    )
    stmt = stmt.where(LegendarioEvento.id == uid) if uid is not None else stmt.where(LegendarioEvento.slug == evento_ref)
    ev = (await session.execute(stmt)).scalar_one_or_none()
    if not ev:
        raise NotFoundException(message="Evento não encontrado.")

    c_map, i_map = await _load_events_aux_maps(session, [ev])
    listas = (
        await session.execute(
            select(LegendarioPresenca)
            .where(
                LegendarioPresenca.workspace_id == ctx.workspace.id,
                LegendarioPresenca.evento_id == ev.id,
            )
            .order_by(LegendarioPresenca.created_at.desc())
        )
    ).scalars().all()

    active: LegendarioPresenca | None = None
    for p in _event_list_candidates(listas):
        eff = await resolve_effective_active_presence(session, p, ev)
        if eff is not None:
            active = eff
            break
    fixed = await _event_fixed_lists(session, ev.id)
    link_pres = fixed[0] if fixed else None
    # O link a divulgar é o fixo, quando está ativo; senão, o da lista aberta.
    qr_pres = link_pres if link_pres and link_pres.is_open else active
    if qr_pres is not None:
        qr_pres = await resolve_link_presence(session, qr_pres)

    confirmed_active_row = (
        (
            await session.execute(
                select(LegendarioPresencaPessoa).where(
                    LegendarioPresencaPessoa.workspace_id == ctx.workspace.id,
                    LegendarioPresencaPessoa.presenca_id == active.id,
                    LegendarioPresencaPessoa.person_id == ctx.person.id,
                )
            )
        ).scalar_one_or_none()
        if active is not None
        else None
    )

    pres_ids = [p.id for p in listas]
    counts_map: dict[uuid.UUID, int] = {}
    if pres_ids:
        crows = (
            await session.execute(
                select(LegendarioPresencaPessoa.presenca_id, func.count(LegendarioPresencaPessoa.id))
                .where(LegendarioPresencaPessoa.presenca_id.in_(pres_ids))
                .group_by(LegendarioPresencaPessoa.presenca_id)
            )
        ).all()
        counts_map = {r[0]: int(r[1]) for r in crows}

    presencas_list: list[dict[str, Any]] = []
    if ctx.is_manager:
        for p in listas:
            if p.recorrente and p is not link_pres:
                continue  # duplicata antiga: o evento mostra um link só
            eff = await resolve_effective_active_presence(session, p, ev)
            presencas_list.append(
                _serialize_presenca_dict(
                    p,
                    is_effective_open=eff is not None,
                    evento=ev,
                    confirmados_count=counts_map.get(p.id, 0),
                )
            )

    user_confirmed_any = confirmed_active_row is not None or (
        bool(pres_ids)
        and (
            await session.execute(
                select(LegendarioPresencaPessoa.id)
                .where(
                    LegendarioPresencaPessoa.workspace_id == ctx.workspace.id,
                    LegendarioPresencaPessoa.person_id == ctx.person.id,
                    LegendarioPresencaPessoa.presenca_id.in_(pres_ids),
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        is not None
    )

    return {
        "evento": _serialize_evento_dict(
            ev,
            cidade=c_map.get(ev.cidade_id) if ev.cidade_id else None,
            imagem=i_map.get(ev.imagem_id) if ev.imagem_id else None,
        ),
        "activePresenca": (
            _serialize_presenca_dict(active, is_effective_open=True, evento=ev, confirmados_count=counts_map.get(active.id, 0))
            if active
            else None
        ),
        "qrPresenca": (
            {"id": str(qr_pres.id), "recorrente": bool(qr_pres.recorrente), "descricao": qr_pres.observacoes}
            if ctx.is_manager and qr_pres
            else None
        ),
        "userHasConfirmedActive": confirmed_active_row is not None,
        "userConfirmedAt": confirmed_active_row.created_at.isoformat() if confirmed_active_row else None,
        "userConfirmedAny": user_confirmed_any,
        "canManage": ctx.is_manager,
        "presencas": presencas_list,
    }


async def create_evento(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: EventoUpsertRequest,
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    effective_base_id = await _resolve_effective_base_id(session, workspace_id, base_id)
    nome = clean_display_name(req.nome)
    slug = await generate_unique_slug(
        session,
        LegendarioEvento,
        raw_value=req.slug or nome,
        scope_filters=(
            LegendarioEvento.workspace_id == workspace_id,
            LegendarioEvento.base_id == effective_base_id,
        ),
        fallback="evento",
    )
    numero_top = req.numero_top if (req.tipo == "top" and not req.sem_numero) else None
    dt_ini = parse_datetime_flexible(req.data_inicio) or parse_datetime_flexible(req.data_evento)
    dt_fim = parse_datetime_flexible(req.data_fim)

    ev = LegendarioEvento(
        workspace_id=workspace_id,
        base_id=effective_base_id,
        nome=nome,
        slug=slug,
        tipo=req.tipo.strip().lower(),
        numero_top=numero_top,
        sem_numero=bool(req.sem_numero),
        recorrente=bool(req.recorrente),
        recorrencia_dia_semana=req.recorrencia_dia_semana if req.recorrente else None,
        recorrencia_hora_inicio=req.recorrencia_hora_inicio if req.recorrente else None,
        recorrencia_duracao_minutos=req.recorrencia_duracao_minutos if req.recorrente else None,
        evento_pai_id=req.evento_pai_id,
        data_inicio=dt_ini,
        data_fim=dt_fim,
        data_evento=dt_ini,
        capacidade=req.capacidade,
        local=clean_display_name(req.local) if req.local else None,
        cidade_id=req.cidade_id,
        imagem_id=req.imagem_id,
        patch_servico_imagem_id=req.patch_servico_imagem_id,
        descricao=req.descricao,
    )
    session.add(ev)
    await session.flush()

    if ev.recorrente and ev.recorrencia_dia_semana is not None and ev.recorrencia_hora_inicio:
        master = LegendarioPresenca(
            workspace_id=workspace_id,
            base_id=effective_base_id,
            evento_id=ev.id,
            recorrente=True,
            is_open=True,
            observacoes=format_event_schedule_label(ev),
        )
        session.add(master)
        await session.flush()
        await ensure_current_window_occurrence(session, master, ev)

    c_map, i_map = await _load_events_aux_maps(session, [ev])
    return {
        "message": "Evento cadastrado com sucesso!",
        "evento": _serialize_evento_dict(
            ev,
            cidade=c_map.get(ev.cidade_id) if ev.cidade_id else None,
            imagem=i_map.get(ev.imagem_id) if ev.imagem_id else None,
        ),
    }


async def update_evento(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    evento_id: uuid.UUID,
    req: EventoUpsertRequest,
) -> dict[str, Any]:
    ev = (
        await session.execute(
            select(LegendarioEvento).where(
                LegendarioEvento.workspace_id == workspace_id,
                LegendarioEvento.id == evento_id,
            )
        )
    ).scalar_one_or_none()
    if not ev:
        raise NotFoundException(message="Evento não encontrado.")

    ev.nome = clean_display_name(req.nome)
    if req.slug:
        ev.slug = await generate_unique_slug(
            session,
            LegendarioEvento,
            raw_value=req.slug,
            scope_filters=(LegendarioEvento.workspace_id == workspace_id,),
            fallback="evento",
            exclude_id=ev.id,
        )
    ev.tipo = req.tipo.strip().lower()
    ev.sem_numero = bool(req.sem_numero)
    ev.numero_top = req.numero_top if (ev.tipo == "top" and not ev.sem_numero) else None
    ev.recorrente = bool(req.recorrente)
    ev.recorrencia_dia_semana = req.recorrencia_dia_semana if req.recorrente else None
    ev.recorrencia_hora_inicio = req.recorrencia_hora_inicio if req.recorrente else None
    ev.recorrencia_duracao_minutos = req.recorrencia_duracao_minutos if req.recorrente else None
    ev.evento_pai_id = req.evento_pai_id
    dt_ini = parse_datetime_flexible(req.data_inicio) or parse_datetime_flexible(req.data_evento)
    if dt_ini is not None or "data_inicio" in req.model_fields_set or "data_evento" in req.model_fields_set:
        ev.data_inicio = dt_ini
        ev.data_evento = dt_ini
    if "data_fim" in req.model_fields_set:
        ev.data_fim = parse_datetime_flexible(req.data_fim)
    ev.capacidade = req.capacidade
    ev.local = clean_display_name(req.local) if req.local else None
    ev.cidade_id = req.cidade_id
    ev.imagem_id = req.imagem_id
    ev.patch_servico_imagem_id = req.patch_servico_imagem_id
    ev.descricao = req.descricao
    await session.flush()

    c_map, i_map = await _load_events_aux_maps(session, [ev])
    return {
        "message": "Evento atualizado com sucesso!",
        "evento": _serialize_evento_dict(
            ev,
            cidade=c_map.get(ev.cidade_id) if ev.cidade_id else None,
            imagem=i_map.get(ev.imagem_id) if ev.imagem_id else None,
        ),
    }


async def delete_evento(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    evento_id: uuid.UUID,
) -> dict[str, str]:
    ev = (
        await session.execute(
            select(LegendarioEvento).where(
                LegendarioEvento.workspace_id == workspace_id,
                LegendarioEvento.id == evento_id,
            )
        )
    ).scalar_one_or_none()
    if not ev:
        raise NotFoundException(message="Evento não encontrado.")
    await session.delete(ev)
    await session.flush()
    return {"message": "Evento deletado com sucesso!"}


async def list_presencas_admin(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    ev_stmt = select(LegendarioEvento).where(LegendarioEvento.workspace_id == workspace_id)
    if base_id is not None:
        ev_stmt = ev_stmt.where(LegendarioEvento.base_id == base_id)
    events = (
        await session.execute(ev_stmt.order_by(LegendarioEvento.created_at.desc()))
    ).scalars().all()
    ev_map = {e.id: e for e in events}
    c_map, i_map = await _load_events_aux_maps(session, events)

    pres_stmt = select(LegendarioPresenca).where(LegendarioPresenca.workspace_id == workspace_id)
    if base_id is not None:
        pres_stmt = pres_stmt.where(LegendarioPresenca.base_id == base_id)
    presencas = (
        await session.execute(pres_stmt.order_by(LegendarioPresenca.created_at.desc()))
    ).scalars().all()

    counts_rows = (
        await session.execute(
            select(LegendarioPresencaPessoa.presenca_id, func.count(LegendarioPresencaPessoa.id))
            .where(LegendarioPresencaPessoa.workspace_id == workspace_id)
            .group_by(LegendarioPresencaPessoa.presenca_id)
        )
    ).all()
    counts = {r[0]: int(r[1]) for r in counts_rows}

    occ_rows = (
        await session.execute(
            select(LegendarioPresenca.presenca_pai_id, func.count(LegendarioPresenca.id))
            .where(
                LegendarioPresenca.workspace_id == workspace_id,
                LegendarioPresenca.presenca_pai_id.is_not(None),
            )
            .group_by(LegendarioPresenca.presenca_pai_id)
        )
    ).all()
    occ_counts = {r[0]: int(r[1]) for r in occ_rows if r[0] is not None}

    pres_payload = []
    for p in presencas:
        ev = ev_map.get(p.evento_id)
        eff = await resolve_effective_active_presence(session, p, ev)
        item = _serialize_presenca_dict(
            p,
            is_effective_open=eff is not None,
            evento=ev,
            confirmados_count=counts.get(p.id, 0),
            ocorrencias_count=occ_counts.get(p.id, 0),
        )
        if ev:
            item["evento"] = _serialize_evento_dict(
                ev,
                cidade=c_map.get(ev.cidade_id) if ev.cidade_id else None,
                imagem=i_map.get(ev.imagem_id) if ev.imagem_id else None,
            )
        pres_payload.append(item)

    return {
        "eventos": [
            _serialize_evento_dict(
                ev,
                cidade=c_map.get(ev.cidade_id) if ev.cidade_id else None,
                imagem=i_map.get(ev.imagem_id) if ev.imagem_id else None,
            )
            for ev in events
        ],
        "presencas": pres_payload,
    }


async def list_open_presences(
    session: AsyncSession,
    ctx: LegendarioActorContext,
) -> dict[str, Any]:
    events = (
        await session.execute(
            select(LegendarioEvento)
            .where(
                LegendarioEvento.workspace_id == ctx.workspace.id,
                LegendarioEvento.base_id == ctx.base.id,
            )
            .order_by(LegendarioEvento.created_at.desc())
        )
    ).scalars().all()
    c_map, i_map = await _load_events_aux_maps(session, events)

    presencas = (
        await session.execute(
            select(LegendarioPresenca)
            .where(
                LegendarioPresenca.workspace_id == ctx.workspace.id,
                LegendarioPresenca.base_id == ctx.base.id,
            )
            .order_by(LegendarioPresenca.created_at.desc())
        )
    ).scalars().all()
    pres_by_ev: dict[uuid.UUID, list[LegendarioPresenca]] = {}
    for p in presencas:
        pres_by_ev.setdefault(p.evento_id, []).append(p)

    confirmed_ids = set(
        (
            await session.execute(
                select(LegendarioPresencaPessoa.presenca_id).where(
                    LegendarioPresencaPessoa.workspace_id == ctx.workspace.id,
                    LegendarioPresencaPessoa.person_id == ctx.person.id,
                )
            )
        )
        .scalars()
        .all()
    )

    abertos: list[dict[str, Any]] = []
    for ev in events:
        if ev.tipo == "top_service" and ev.evento_pai_id is None:
            continue
        for p in _event_list_candidates(pres_by_ev.get(ev.id, [])):
            eff = await resolve_effective_active_presence(session, p, ev)
            if eff is None:
                continue
            item = _serialize_evento_dict(
                ev,
                cidade=c_map.get(ev.cidade_id) if ev.cidade_id else None,
                imagem=i_map.get(ev.imagem_id) if ev.imagem_id else None,
            )
            item["active_presenca_id"] = str(eff.id)
            item["presenca_descricao"] = eff.observacoes or format_presenca_schedule_label(p, ev)
            item["user_confirmed_presence"] = eff.id in confirmed_ids
            abertos.append(item)
            break

    return {"eventos": abertos}


async def create_presenca(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: PresencaCreateRequest,
) -> dict[str, Any]:
    ev = (
        await session.execute(
            select(LegendarioEvento).where(
                LegendarioEvento.workspace_id == workspace_id,
                LegendarioEvento.id == req.evento_id,
            )
        )
    ).scalar_one_or_none()
    if not ev:
        raise NotFoundException(message="Evento não encontrado.")

    now_utc = datetime.now(UTC)
    obs = clean_display_name(req.descricao or req.observacoes) if (req.descricao or req.observacoes) else None

    if req.recorrente:
        await _lock_event(session, ev.id)
        has_fixed = (
            await session.execute(
                select(LegendarioPresenca.id)
                .where(LegendarioPresenca.evento_id == ev.id, LegendarioPresenca.recorrente.is_(True))
                .limit(1)
            )
        ).scalar_one_or_none()
        if has_fixed is not None:
            raise AppException(
                message="Este evento já tem um link fixo. Use Gerar Data para abrir uma lista ou mude o horário do link fixo.",
                status_code=422,
                code="RECURRING_PRESENCE_EXISTS",
            )
        dia = req.recorrencia_dia_semana if req.recorrencia_dia_semana is not None else ev.recorrencia_dia_semana
        hora = req.recorrencia_hora_inicio or ev.recorrencia_hora_inicio or "06:00"
        ev.recorrente = True
        ev.recorrencia_dia_semana = dia
        ev.recorrencia_hora_inicio = hora
        ev.recorrencia_duracao_minutos = max(1, req.expiracao or 120)
        if not obs:
            obs = format_event_schedule_label(ev)
        pres = LegendarioPresenca(
            workspace_id=workspace_id,
            base_id=ev.base_id,
            evento_id=ev.id,
            legacy_id=req.legacy_id,
            is_open=req.status,
            recorrente=True,
            observacoes=obs,
        )
        session.add(pres)
        await session.flush()
        if pres.is_open:
            await ensure_current_window_occurrence(session, pres, ev)
    else:
        data_inicio = now_utc if req.status else None
        data_fim = (now_utc + timedelta(minutes=req.expiracao)) if (req.status and req.expiracao > 0) else None
        pres = LegendarioPresenca(
            workspace_id=workspace_id,
            base_id=ev.base_id,
            evento_id=ev.id,
            legacy_id=req.legacy_id,
            is_open=req.status,
            recorrente=False,
            data_inicio=data_inicio,
            data_fim=data_fim,
            observacoes=obs,
        )
        session.add(pres)
        await session.flush()

    return {
        "message": "Lista de presença cadastrada com sucesso!",
        "presenca_id": str(pres.id),
        "lastCreatedPresencaId": str(pres.id),
    }


async def reopen_presenca(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    presenca_ref: str,
    req: PresencaReopenRequest,
) -> dict[str, str]:
    pres = await resolve_presenca_by_ref(session, workspace_id, presenca_ref)
    now_utc = datetime.now(UTC)
    if pres.recorrente:
        ev = (await session.execute(select(LegendarioEvento).where(LegendarioEvento.id == pres.evento_id))).scalar_one_or_none()
        if ev and req.expiracao > 0:
            ev.recorrencia_duracao_minutos = req.expiracao
        for fixed in await _event_fixed_lists(session, pres.evento_id):
            fixed.is_open = True
        await session.flush()
        await ensure_current_window_occurrence(session, pres, ev)
        return {"message": "Agendamento recorrente ativado com sucesso!"}

    pres.is_open = True
    pres.data_inicio = now_utc
    pres.data_fim = (now_utc + timedelta(minutes=req.expiracao)) if req.expiracao > 0 else None
    await session.flush()
    return {"message": "Lista de presença atualizada com sucesso!"}


async def close_presenca(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    presenca_ref: str,
) -> dict[str, str]:
    pres = await resolve_presenca_by_ref(session, workspace_id, presenca_ref)
    pres.is_open = False
    if pres.recorrente:
        for fixed in await _event_fixed_lists(session, pres.evento_id):
            fixed.is_open = False
    await session.flush()
    return {
        "message": (
            "Recorrência pausada com sucesso!" if pres.recorrente else "Lista de presença fechada com sucesso!"
        )
    }


async def generate_recurring_occurrence(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    presenca_ref: str,
    req: PresencaGenerateOccurrenceRequest,
) -> dict[str, str]:
    master = await resolve_presenca_by_ref(session, workspace_id, presenca_ref)
    if not master.recorrente:
        raise AppException(
            message="Apenas listas fixas recorrentes permitem gerar listas por data.",
            status_code=422,
            code="NOT_RECURRING_PRESENCE",
        )
    ref_date = parse_date_flexible(req.data_referencia)
    if not ref_date:
        raise AppException(
            message="Informe uma data válida no formato DD/MM/AAAA.",
            status_code=422,
            code="INVALID_REFERENCE_DATE",
        )

    await _lock_event(session, master.evento_id)
    existing = await _find_event_occurrence(session, master, ref_date)

    now_utc = datetime.now(UTC)
    dur_min = req.expiracao if req.expiracao is not None else 120
    exp_end = (now_utc + timedelta(minutes=dur_min)) if (req.abrir_agora and dur_min > 0) else None

    if existing:
        if req.abrir_agora:
            existing.is_open = True
            existing.data_inicio = now_utc
            existing.data_fim = exp_end
            await session.flush()
        occ = existing
    else:
        occ = LegendarioPresenca(
            workspace_id=workspace_id,
            base_id=master.base_id,
            evento_id=master.evento_id,
            presenca_pai_id=master.id,
            data_referencia=ref_date,
            is_open=bool(req.abrir_agora),
            recorrente=False,
            data_inicio=now_utc if req.abrir_agora else None,
            data_fim=exp_end,
            observacoes=f"Encontro • {ref_date.strftime('%d/%m/%Y')}",
        )
        session.add(occ)
        await session.flush()

    short_ref = str(occ.legacy_id) if occ.legacy_id else str(occ.id)[:8].upper()
    return {
        "message": f"Lista da data {ref_date.strftime('%d/%m/%Y')} pronta (#{short_ref})!",
        "occurrence_id": str(occ.id),
        "lastCreatedPresencaId": str(occ.id),
    }


async def update_recurring_presence(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    presenca_ref: str,
    req: PresencaRecurringUpdateRequest,
) -> dict[str, str]:
    master = await resolve_presenca_by_ref(session, workspace_id, presenca_ref)
    if not master.recorrente:
        raise AppException(
            message="Esta lista de presença não é uma regra fixa recorrente.",
            status_code=422,
            code="NOT_RECURRING_PRESENCE",
        )
    ev = (await session.execute(select(LegendarioEvento).where(LegendarioEvento.id == master.evento_id))).scalar_one_or_none()
    if ev:
        ev.recorrente = True
        ev.recorrencia_dia_semana = req.recorrencia_dia_semana
        ev.recorrencia_hora_inicio = req.recorrencia_hora_inicio
        ev.recorrencia_duracao_minutos = req.expiracao
    for fixed in await _event_fixed_lists(session, master.evento_id):
        fixed.is_open = bool(req.status)
    master.observacoes = clean_display_name(req.descricao) if req.descricao else (format_event_schedule_label(ev) if ev else None)
    await session.flush()
    if master.is_open:
        await ensure_current_window_occurrence(session, master, ev)
    return {"message": "Agendamento recorrente atualizado com sucesso!"}


async def delete_presenca(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    presenca_ref: str,
) -> dict[str, str]:
    pres = await resolve_presenca_by_ref(session, workspace_id, presenca_ref)
    linked = int(
        (
            await session.execute(
                select(func.count(LegendarioPresencaPessoa.id)).where(
                    LegendarioPresencaPessoa.presenca_id == pres.id
                )
            )
        ).scalar_one()
        or 0
    )
    if linked > 0:
        raise AppException(
            message=f"Não é possível excluir esta lista de presença pois ela possui {linked} registro(s) de presença vinculado(s).",
            status_code=422,
            code="PRESENCE_HAS_RECORDS",
        )
    if pres.recorrente:
        child_with_people = (
            await session.execute(
                select(LegendarioPresenca.id)
                .join(LegendarioPresencaPessoa, LegendarioPresencaPessoa.presenca_id == LegendarioPresenca.id)
                .where(LegendarioPresenca.presenca_pai_id == pres.id)
                .limit(1)
            )
        ).scalar_one_or_none()
        if child_with_people is not None:
            raise AppException(
                message="Não é possível excluir esta lista fixa recorrente pois já possui datas com presenças confirmadas.",
                status_code=422,
                code="RECURRING_HAS_CONFIRMED_RECORDS",
            )
    await session.delete(pres)
    await session.flush()
    return {"message": "Lista de presença deletada com sucesso!"}


def _build_qr_svg_data_uri(url: str) -> tuple[str, str]:
    import io

    qr = segno.make(url, error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="svg", xmldecl=False, scale=8, border=2)
    svg_str = buf.getvalue().decode("utf-8")
    data_uri = "data:image/svg+xml;base64," + base64.b64encode(svg_str.encode("utf-8")).decode("ascii")
    return svg_str, data_uri


async def get_qrcode_info(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    lista_ref: str,
    public_origin: str,
) -> dict[str, Any]:
    pres = await resolve_link_presence(session, await resolve_presenca_by_ref(session, workspace_id, lista_ref))
    ev = (await session.execute(select(LegendarioEvento).where(LegendarioEvento.id == pres.evento_id))).scalar_one_or_none()
    eff = await resolve_effective_active_presence(session, pres, ev)
    expired = eff is None
    confirm_url = f"{public_origin.rstrip('/')}/presenca/confirmacao/{pres.id}"
    svg_str, data_uri = _build_qr_svg_data_uri(confirm_url)

    target_pres = eff or pres
    count = int(
        (
            await session.execute(
                select(func.count(LegendarioPresencaPessoa.id)).where(
                    LegendarioPresencaPessoa.presenca_id == target_pres.id
                )
            )
        ).scalar_one()
        or 0
    )

    c_map, i_map = await _load_events_aux_maps(session, [ev] if ev else [])
    cidade = c_map.get(ev.cidade_id) if ev and ev.cidade_id else None
    imagem = i_map.get(ev.imagem_id) if ev and ev.imagem_id else None
    next_dt = resolve_next_occurrence_dt(ev) if ev else None

    data_fim_tz = ensure_tz(target_pres.data_fim)
    ev_fim_tz = ensure_tz(ev.data_fim) if ev else None
    return {
        "presenca": {
            "id": str(pres.id),
            "legacy_id": pres.legacy_id,
            "effective_id": str(eff.id) if eff else None,
            "descricao": target_pres.observacoes or format_presenca_schedule_label(pres, ev),
            "recorrente": bool(pres.recorrente),
            "schedule_label": format_presenca_schedule_label(pres, ev),
            "status": bool(pres.is_open),
            "expiracao": _get_presenca_expiracao_min(target_pres),
            "expiracao_data": data_fim_tz.isoformat() if data_fim_tz else None,
            "expired": expired,
            "confirmados_count": count,
        },
        "evento": {
            "id": str(ev.id) if ev else None,
            "nome": ev.nome if ev else "Evento Bora Legendário",
            "local": ev.local if ev else None,
            "cidade": f"{cidade.nome}/{cidade.uf}" if cidade else None,
            "imagem_url": build_download_url(imagem.id, imagem.checksum_sha256) if imagem else None,
            "data_inicio": next_dt.isoformat() if next_dt else None,
            "data_fim": ev_fim_tz.isoformat() if ev_fim_tz else None,
        },
        "confirmUrl": confirm_url,
        "statusUrl": f"/api/v1/legendarios/presenca/qrcode/{pres.id}/status",
        "pdfUrl": f"/api/v1/legendarios/presenca/qrcode/{pres.id}/pdf",
        "qrDataUri": data_uri,
        "qrSvg": svg_str,
        "serverNow": datetime.now(UTC).isoformat(),
    }


async def get_qrcode_status(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    lista_ref: str,
) -> dict[str, Any]:
    pres = await resolve_link_presence(session, await resolve_presenca_by_ref(session, workspace_id, lista_ref))
    ev = (await session.execute(select(LegendarioEvento).where(LegendarioEvento.id == pres.evento_id))).scalar_one_or_none()
    eff = await resolve_effective_active_presence(session, pres, ev)
    target = eff or pres
    count = int(
        (
            await session.execute(
                select(func.count(LegendarioPresencaPessoa.id)).where(
                    LegendarioPresencaPessoa.presenca_id == target.id
                )
            )
        ).scalar_one()
        or 0
    )
    target_fim_tz = ensure_tz(target.data_fim)
    return {
        "id": str(pres.id),
        "effective_id": str(eff.id) if eff else None,
        "active": eff is not None,
        "expired": eff is None,
        "recorrente": bool(pres.recorrente),
        "schedule_label": format_presenca_schedule_label(pres, ev),
        "descricao": target.observacoes or format_presenca_schedule_label(pres, ev),
        "status": bool(pres.is_open),
        "expiracao": _get_presenca_expiracao_min(target),
        "expiracao_data": target_fim_tz.isoformat() if target_fim_tz else None,
        "confirmados_count": count,
        "server_now": datetime.now(UTC).isoformat(),
    }


async def get_public_confirmation_info(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    lista_ref: str,
    actor: LegendarioActorContext | None,
) -> dict[str, Any]:
    pres = await resolve_presenca_by_ref(session, workspace_id, lista_ref)
    ev = (await session.execute(select(LegendarioEvento).where(LegendarioEvento.id == pres.evento_id))).scalar_one_or_none()
    eff = await resolve_effective_active_presence(session, pres, ev)
    schedule_label = format_presenca_schedule_label(pres, ev)

    if eff is None:
        return {
            "state": "expired",
            "recorrente": bool(pres.recorrente),
            "scheduleLabel": schedule_label,
            "eventoNome": ev.nome if ev else None,
            "eventoSlug": ev.slug if ev else None,
            "eventoId": str(ev.id) if ev else None,
        }

    next_dt = resolve_next_occurrence_dt(ev) if ev else None
    if actor is None:
        return {
            "state": "auth_required",
            "presencaId": str(pres.id),
            "eventoNome": ev.nome if ev else "Evento Bora Legendário",
            "eventoDataHora": next_dt.astimezone(SAO_PAULO_TZ).strftime("%d/%m/%Y às %H:%M") if next_dt else None,
        }

    has_confirmed = (
        await session.execute(
            select(LegendarioPresencaPessoa.id).where(
                LegendarioPresencaPessoa.workspace_id == workspace_id,
                LegendarioPresencaPessoa.presenca_id == eff.id,
                LegendarioPresencaPessoa.person_id == actor.person.id,
            )
        )
    ).scalar_one_or_none() is not None

    c_map, i_map = await _load_events_aux_maps(session, [ev] if ev else [])
    return {
        "state": "ready",
        "evento": (
            _serialize_evento_dict(
                ev,
                cidade=c_map.get(ev.cidade_id) if ev.cidade_id else None,
                imagem=i_map.get(ev.imagem_id) if ev.imagem_id else None,
            )
            if ev
            else None
        ),
        "eventoSlug": ev.slug if ev else None,
        "presenca": str(eff.id),
        "hasConfirmed": has_confirmed,
    }


async def confirm_presence_authenticated(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    req: PresencaConfirmRequest,
) -> dict[str, Any]:
    pres = await resolve_presenca_by_ref(session, ctx.workspace.id, str(req.presenca_id))
    ev = (await session.execute(select(LegendarioEvento).where(LegendarioEvento.id == pres.evento_id))).scalar_one_or_none()
    eff = await resolve_effective_active_presence(session, pres, ev)
    if eff is None:
        raise AppException(message="Lista de Presença Expirada", status_code=422, code="PRESENCE_EXPIRED")

    target_person = ctx.person
    if req.user_id is not None and req.user_id != ctx.person.id and req.user_id != ctx.user.id:
        found = (
            await session.execute(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == ctx.workspace.id,
                    PessoasPerson.is_trashed.is_(False),
                    or_(PessoasPerson.id == req.user_id, PessoasPerson.user_id == req.user_id),
                )
            )
        ).scalar_one_or_none()
        if not found:
            raise NotFoundException(message="Pessoa não encontrada.")
        target_person = found

    prof = (
        await session.execute(
            select(LegendarioProfile).where(
                LegendarioProfile.workspace_id == ctx.workspace.id,
                LegendarioProfile.person_id == target_person.id,
            )
        )
    ).scalar_one_or_none()
    if prof and (prof.papel == "senderista" or not prof.papel):
        prof.papel = "legendario"

    record = (
        await session.execute(
            select(LegendarioPresencaPessoa).where(
                LegendarioPresencaPessoa.workspace_id == ctx.workspace.id,
                LegendarioPresencaPessoa.presenca_id == eff.id,
                LegendarioPresencaPessoa.person_id == target_person.id,
            )
        )
    ).scalar_one_or_none()
    if not record:
        record = LegendarioPresencaPessoa(
            workspace_id=ctx.workspace.id,
            presenca_id=eff.id,
            person_id=target_person.id,
        )
        session.add(record)
        await session.flush()

    ev_link = (
        await session.execute(
            select(LegendarioEventoPessoa).where(
                LegendarioEventoPessoa.workspace_id == ctx.workspace.id,
                LegendarioEventoPessoa.evento_id == eff.evento_id,
                LegendarioEventoPessoa.person_id == target_person.id,
            )
        )
    ).scalar_one_or_none()
    if not ev_link:
        session.add(
            LegendarioEventoPessoa(
                workspace_id=ctx.workspace.id,
                evento_id=eff.evento_id,
                person_id=target_person.id,
            )
        )
    await session.flush()

    return {
        "message": "Presença confirmada com sucesso!",
        "hasConfirmed": True,
        "confirmedAt": record.created_at.isoformat() if record.created_at else datetime.now(UTC).isoformat(),
    }


async def manual_store_presence(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: PresencaManualStoreRequest,
) -> dict[str, str]:
    pres = await resolve_presenca_by_ref(session, workspace_id, str(req.presenca_id))
    people = (
        await session.execute(
            select(PessoasPerson).where(
                PessoasPerson.workspace_id == workspace_id,
                PessoasPerson.is_trashed.is_(False),
                PessoasPerson.id.in_(req.users),
            )
        )
    ).scalars().all()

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
            if prof.papel == "senderista" or not prof.papel:
                prof.papel = "legendario"
        else:
            session.add(LegendarioProfile(workspace_id=workspace_id, person_id=person.id, papel="legendario"))

        exists_pres = (
            await session.execute(
                select(LegendarioPresencaPessoa.id).where(
                    LegendarioPresencaPessoa.workspace_id == workspace_id,
                    LegendarioPresencaPessoa.presenca_id == pres.id,
                    LegendarioPresencaPessoa.person_id == person.id,
                )
            )
        ).scalar_one_or_none()
        if not exists_pres:
            session.add(
                LegendarioPresencaPessoa(
                    workspace_id=workspace_id,
                    presenca_id=pres.id,
                    person_id=person.id,
                )
            )

        exists_ev = (
            await session.execute(
                select(LegendarioEventoPessoa.id).where(
                    LegendarioEventoPessoa.workspace_id == workspace_id,
                    LegendarioEventoPessoa.evento_id == pres.evento_id,
                    LegendarioEventoPessoa.person_id == person.id,
                )
            )
        ).scalar_one_or_none()
        if not exists_ev:
            session.add(
                LegendarioEventoPessoa(
                    workspace_id=workspace_id,
                    evento_id=pres.evento_id,
                    person_id=person.id,
                )
            )

    await session.flush()
    return {"message": "Presenças confirmadas com sucesso!"}


async def get_presence_list(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    presenca_ref: str,
) -> dict[str, Any]:
    pres = await resolve_presenca_by_ref(session, workspace_id, presenca_ref)
    ev = (await session.execute(select(LegendarioEvento).where(LegendarioEvento.id == pres.evento_id))).scalar_one_or_none()
    eff = await resolve_effective_active_presence(session, pres, ev)

    rows = (
        await session.execute(
            select(LegendarioPresencaPessoa, PessoasPerson, LegendarioProfile)
            .join(PessoasPerson, PessoasPerson.id == LegendarioPresencaPessoa.person_id)
            .outerjoin(
                LegendarioProfile,
                (LegendarioProfile.person_id == PessoasPerson.id)
                & (LegendarioProfile.workspace_id == workspace_id),
            )
            .where(
                LegendarioPresencaPessoa.workspace_id == workspace_id,
                LegendarioPresencaPessoa.presenca_id == pres.id,
            )
            .order_by(PessoasPerson.name.asc())
        )
    ).all()

    base = _serialize_presenca_dict(
        pres,
        is_effective_open=eff is not None,
        evento=ev,
        confirmados_count=len(rows),
    )
    base["lista"] = [
        {
            "id": str(pu.id),
            "presenca_id": str(pu.presenca_id),
            "person_id": str(pu.person_id),
            "created_at": pu.created_at.isoformat() if pu.created_at else None,
            "user": assemble_person_payload(person, profile),
        }
        for pu, person, profile in rows
    ]
    return base


async def delete_presence_person(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    record_id: uuid.UUID,
) -> dict[str, Any]:
    rec = (
        await session.execute(
            select(LegendarioPresencaPessoa).where(
                LegendarioPresencaPessoa.workspace_id == workspace_id,
                LegendarioPresencaPessoa.id == record_id,
            )
        )
    ).scalar_one_or_none()
    if not rec:
        raise NotFoundException(message="Registro de presença não encontrado.")
    presenca_id = str(rec.presenca_id)
    await session.delete(rec)
    await session.flush()
    return {
        "success": True,
        "message": "Presença removida com sucesso!",
        "presenca_id": presenca_id,
    }


async def selectable_presence_users(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[dict[str, Any]]:
    rows = (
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
            )
            .order_by(PessoasPerson.name.asc())
        )
    ).all()
    return [assemble_person_payload(person, profile) for person, profile in rows]
