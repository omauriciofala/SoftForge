from __future__ import annotations

import uuid
from datetime import date
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, ForbiddenException, NotFoundException
from src.core.phone_utils import digits_only, normalize_br_phone_canonical
from src.core.security import get_password_hash
from src.core.slugs import generate_unique_slug
from src.core.text import unaccent_ilike
from src.slices.auth.models import OAuthAccount, User
from src.slices.legendarios.auth_service import (
    format_numero_legendario,
    is_placeholder_email,
    normalize_cpf,
    placeholder_email_for_uuid,
    verify_legacy_bcrypt_password,
)
from src.slices.legendarios.base_service import ensure_person_in_legendarios_group
from src.slices.legendarios.catalog_service import (
    format_event_schedule_label,
    get_dashboard_modules_visibility,
)
from src.slices.legendarios.deps import (
    LegendarioActorContext,
    clean_display_name,
    format_cep,
    format_top_label,
    parse_date_flexible,
    parse_uuid_or_none,
    strip_accents_lower,
)
from src.slices.legendarios.models import (
    LegendarioCidade,
    LegendarioEvento,
    LegendarioEventoPessoa,
    LegendarioIgreja,
    LegendarioMissao,
    LegendarioMissaoPessoa,
    LegendarioPresenca,
    LegendarioPresencaPessoa,
    LegendarioProfile,
    LegendarioServo,
)
from src.slices.legendarios.schemas import (
    CompleteBirthdateRequest,
    LegendarioAdminUpsertRequest,
    UserProfileUpdateRequest,
)
from src.slices.pessoas.models import PessoasPerson
from src.slices.storage.service import build_download_url, upload_workspace_file
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole


def assemble_person_payload(
    person: PessoasPerson,
    profile: LegendarioProfile | None,
    *,
    user: User | None = None,
    has_google: bool = False,
    evento_top: LegendarioEvento | None = None,
    igreja_reg: LegendarioIgreja | None = None,
    igreja_cidade: LegendarioCidade | None = None,
    servos_count: int = 0,
) -> dict[str, Any]:
    """Serializa Pessoa + Profile + User no contrato unificado consumido pelo frontend."""
    email = user.email if user and not is_placeholder_email(user.email) else None
    if email is None and not is_placeholder_email(person.ct_main_email):
        email = person.ct_main_email

    role = (profile.papel if profile else None) or "senderista"
    avatar = (profile.avatar_url if profile and profile.avatar_url else None) or (user.avatar_url if user else None)

    top_numero_id: int | str | None = None
    if evento_top is not None:
        if evento_top.numero_top is not None and not evento_top.sem_numero:
            top_numero_id = int(evento_top.numero_top)
        else:
            top_numero_id = str(evento_top.id)
    elif profile and profile.evento_top_id:
        top_numero_id = str(profile.evento_top_id)

    igreja_cidade_summary = (
        {
            "id": str(igreja_cidade.id),
            "nome": igreja_cidade.nome,
            "uf": igreja_cidade.uf,
        }
        if igreja_cidade
        else None
    )

    userdata = {
        "id": str(profile.id) if profile else str(person.id),
        "workspace_id": str(person.workspace_id),
        "person_id": str(person.id),
        "user_id": str(person.user_id) if person.user_id else None,
        "papel": role,
        "avatar_url": profile.avatar_url if profile else None,
        "cpf": person.doc_num,
        "data_nascimento": person.pf_birth_date.isoformat() if person.pf_birth_date else None,
        "telefone": person.ct_mobile_phone,
        "numero_id": profile.numero_id if profile else None,
        "evento_top_id": str(profile.evento_top_id) if profile and profile.evento_top_id else None,
        "top_numero_id": top_numero_id,
        "evento_top": (
            {
                "id": str(evento_top.id),
                "numero_top": int(evento_top.numero_top) if evento_top.numero_top is not None else None,
                "nome": evento_top.nome,
                "tipo": evento_top.tipo,
                "sem_numero": bool(evento_top.sem_numero),
            }
            if evento_top
            else None
        ),
        "cep_residencial": person.addr_postcode,
        "logradouro_residencial": person.addr_street,
        "numero_residencial": person.addr_number,
        "complemento_residencial": person.addr_complement,
        "bairro_residencial": person.addr_neighborhood,
        "municipio_residencial": person.addr_city,
        "uf_residencial": person.addr_state,
        "endereco_residencial": profile.endereco_residencial if profile else None,
        "comercial_mesmo_residencial": bool(profile.comercial_mesmo_residencial) if profile else False,
        "cep_comercial": profile.cep_comercial if profile else None,
        "logradouro_comercial": profile.logradouro_comercial if profile else None,
        "numero_comercial": profile.numero_comercial if profile else None,
        "complemento_comercial": profile.complemento_comercial if profile else None,
        "bairro_comercial": profile.bairro_comercial if profile else None,
        "municipio_comercial": profile.municipio_comercial if profile else None,
        "uf_comercial": profile.uf_comercial if profile else None,
        "endereco_comercial": profile.endereco_comercial if profile else None,
        "nome_esposa": profile.nome_esposa if profile else None,
        "telefone_esposa": profile.telefone_esposa if profile else None,
        "igreja_id": str(profile.igreja_id) if profile and profile.igreja_id else None,
        "igreja": (igreja_reg.nome if igreja_reg else (profile.igreja if profile else None)),
        "igreja_cidade": igreja_cidade_summary,
        "lider_espiritual": profile.lider_espiritual if profile else None,
        "contato_lider": profile.contato_lider if profile else None,
        "pastor_cobertura": profile.pastor_cobertura if profile else None,
        "contato_pastor": profile.contato_pastor if profile else None,
        "celula": profile.celula if profile else None,
        "ministerios": profile.ministerios if profile else None,
        "cpf_revisao_pendente": profile.cpf_revisao_pendente if profile else None,
    }

    return {
        "id": str(person.id),
        "slug": person.slug,
        "name": person.name,
        "email": email,
        "role": role,
        "avatar": avatar,
        "google_id": "linked" if has_google else None,
        "has_user": user is not None,
        "is_servo": servos_count > 0,
        "servos_tops_count": servos_count,
        "created_at": person.created_at.isoformat() if person.created_at else None,
        "updated_at": person.updated_at.isoformat() if person.updated_at else None,
        "userdata": userdata,
    }


async def _hydrate_person_relations(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    person: PessoasPerson,
    profile: LegendarioProfile | None,
) -> dict[str, Any]:
    user = (
        await session.execute(select(User).where(User.id == person.user_id))
        if person.user_id
        else None
    )
    user_obj = user.scalar_one_or_none() if user is not None else None
    has_google = False
    if user_obj is not None:
        has_google = (
            await session.execute(
                select(OAuthAccount.id).where(
                    OAuthAccount.user_id == user_obj.id,
                    OAuthAccount.provider == "google",
                )
            )
        ).scalar_one_or_none() is not None

    evento_top = (
        (
            await session.execute(
                select(LegendarioEvento).where(LegendarioEvento.id == profile.evento_top_id)
            )
        ).scalar_one_or_none()
        if profile and profile.evento_top_id
        else None
    )
    igreja_reg = (
        (
            await session.execute(
                select(LegendarioIgreja).where(LegendarioIgreja.id == profile.igreja_id)
            )
        ).scalar_one_or_none()
        if profile and profile.igreja_id
        else None
    )
    igreja_cidade = (
        (
            await session.execute(
                select(LegendarioCidade).where(LegendarioCidade.id == igreja_reg.cidade_id)
            )
        ).scalar_one_or_none()
        if igreja_reg and igreja_reg.cidade_id
        else None
    )
    servos_count = int(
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

    return assemble_person_payload(
        person,
        profile,
        user=user_obj,
        has_google=has_google,
        evento_top=evento_top,
        igreja_reg=igreja_reg,
        igreja_cidade=igreja_cidade,
        servos_count=servos_count,
    )


async def _resolve_top_evento_from_input(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    raw_value: str | uuid.UUID | None,
) -> LegendarioEvento | None:
    if raw_value is None or str(raw_value).strip() == "":
        return None
    uid = parse_uuid_or_none(raw_value)
    if uid is not None:
        return (
            await session.execute(
                select(LegendarioEvento).where(
                    LegendarioEvento.workspace_id == workspace_id,
                    LegendarioEvento.id == uid,
                    LegendarioEvento.tipo == "top",
                )
            )
        ).scalar_one_or_none()

    digits = digits_only(str(raw_value))
    if digits:
        return (
            await session.execute(
                select(LegendarioEvento).where(
                    LegendarioEvento.workspace_id == workspace_id,
                    LegendarioEvento.tipo == "top",
                    LegendarioEvento.sem_numero.is_(False),
                    LegendarioEvento.numero_top == int(digits),
                )
            )
        ).scalar_one_or_none()
    return None


async def _apply_profile_fields(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    person: PessoasPerson,
    profile: LegendarioProfile,
    req: UserProfileUpdateRequest,
    *,
    is_admin_or_self: bool = True,
) -> None:
    if "cpf" in req.model_fields_set:
        if req.cpf and req.cpf.strip():
            cpf = normalize_cpf(req.cpf)
            conflict = (
                await session.execute(
                    select(PessoasPerson).where(
                        PessoasPerson.workspace_id == workspace_id,
                        PessoasPerson.doc_num == cpf,
                        PessoasPerson.id != person.id,
                        PessoasPerson.is_trashed.is_(False),
                    )
                )
            ).scalar_one_or_none()
            if conflict:
                raise AppException(
                    message="Este CPF já está vinculado a outro cadastro.",
                    status_code=422,
                    code="DUPLICATE_CPF",
                )
            person.doc_num = cpf
        elif is_admin_or_self:
            person.doc_num = None

    if "data_nascimento" in req.model_fields_set:
        if req.data_nascimento and req.data_nascimento.strip():
            parsed = parse_date_flexible(req.data_nascimento)
            if not parsed:
                raise AppException(
                    message="Informe uma data de nascimento válida (DD/MM/AAAA).",
                    status_code=422,
                    code="INVALID_BIRTHDATE",
                )
            person.pf_birth_date = parsed
        else:
            person.pf_birth_date = None

    if "telefone" in req.model_fields_set:
        digits = digits_only(req.telefone)
        person.ct_mobile_phone = digits or None
        person.ct_whatsapp_phone = normalize_br_phone_canonical(digits)

    if "name" in req.model_fields_set and req.name:
        person.name = clean_display_name(req.name)

    for attr, req_attr in (
        ("addr_street", "logradouro_residencial"),
        ("addr_number", "numero_residencial"),
        ("addr_complement", "complemento_residencial"),
        ("addr_neighborhood", "bairro_residencial"),
        ("addr_city", "municipio_residencial"),
    ):
        if req_attr in req.model_fields_set:
            val = getattr(req, req_attr)
            setattr(person, attr, clean_display_name(val) if val else None)

    if "cep_residencial" in req.model_fields_set:
        person.addr_postcode = format_cep(req.cep_residencial)
    if "uf_residencial" in req.model_fields_set:
        person.addr_state = req.uf_residencial.strip().upper()[:10] if req.uf_residencial else None

    if "numero_id" in req.model_fields_set:
        num = format_numero_legendario(req.numero_id)
        if num:
            dup_num = (
                await session.execute(
                    select(LegendarioProfile)
                    .join(PessoasPerson, PessoasPerson.id == LegendarioProfile.person_id)
                    .where(
                        LegendarioProfile.workspace_id == workspace_id,
                        LegendarioProfile.numero_id == num,
                        LegendarioProfile.person_id != person.id,
                        PessoasPerson.is_trashed.is_(False),
                    )
                )
            ).scalar_one_or_none()
            if dup_num:
                raise AppException(
                    message=f"Este Número do Legendário (#{num}) já está vinculado a outro cadastro.",
                    status_code=422,
                    code="DUPLICATE_NUMERO_ID",
                )
        profile.numero_id = num
        if num and profile.papel == "senderista":
            profile.papel = "legendario"

    if "evento_top_id" in req.model_fields_set or "top_numero_id" in req.model_fields_set:
        top_ev = await _resolve_top_evento_from_input(
            session,
            workspace_id,
            req.evento_top_id or req.top_numero_id,
        )
        profile.evento_top_id = top_ev.id if top_ev else None
        if top_ev:
            existing_link = (
                await session.execute(
                    select(LegendarioEventoPessoa).where(
                        LegendarioEventoPessoa.workspace_id == workspace_id,
                        LegendarioEventoPessoa.evento_id == top_ev.id,
                        LegendarioEventoPessoa.person_id == person.id,
                    )
                )
            ).scalar_one_or_none()
            if not existing_link:
                session.add(
                    LegendarioEventoPessoa(
                        workspace_id=workspace_id,
                        evento_id=top_ev.id,
                        person_id=person.id,
                    )
                )

    if "igreja_id" in req.model_fields_set or "igreja" in req.model_fields_set:
        if req.igreja_id is not None:
            igr = (
                await session.execute(
                    select(LegendarioIgreja).where(
                        LegendarioIgreja.workspace_id == workspace_id,
                        LegendarioIgreja.id == req.igreja_id,
                    )
                )
            ).scalar_one_or_none()
            if not igr:
                raise AppException(message="Igreja selecionada não encontrada.", status_code=422, code="IGREJA_NOT_FOUND")
            profile.igreja_id = igr.id
            profile.igreja = igr.nome
        elif "igreja_id" in req.model_fields_set and req.igreja_id is None and not req.igreja:
            profile.igreja_id = None
            profile.igreja = None
        elif "igreja" in req.model_fields_set:
            profile.igreja = clean_display_name(req.igreja) if req.igreja else None

    profile.comercial_mesmo_residencial = bool(req.comercial_mesmo_residencial)
    if req.comercial_mesmo_residencial:
        profile.cep_comercial = person.addr_postcode
        profile.logradouro_comercial = person.addr_street
        profile.numero_comercial = person.addr_number
        profile.complemento_comercial = person.addr_complement
        profile.bairro_comercial = person.addr_neighborhood
        profile.municipio_comercial = person.addr_city
        profile.uf_comercial = person.addr_state
    else:
        if "cep_comercial" in req.model_fields_set:
            profile.cep_comercial = format_cep(req.cep_comercial)
        for p_attr in (
            "logradouro_comercial",
            "numero_comercial",
            "complemento_comercial",
            "bairro_comercial",
            "municipio_comercial",
        ):
            if p_attr in req.model_fields_set:
                val = getattr(req, p_attr)
                setattr(profile, p_attr, clean_display_name(val) if val else None)
        if "uf_comercial" in req.model_fields_set:
            profile.uf_comercial = req.uf_comercial.strip().upper()[:4] if req.uf_comercial else None

    if "endereco_residencial" in req.model_fields_set:
        profile.endereco_residencial = req.endereco_residencial
    elif person.addr_street:
        partes_res = [
            p
            for p in [
                f"{person.addr_street}{', ' + person.addr_number if person.addr_number else ''}",
                person.addr_complement,
                person.addr_neighborhood,
                f"{person.addr_city or ''}{'/' + person.addr_state if person.addr_state else ''}".strip("/"),
                f"CEP: {person.addr_postcode}" if person.addr_postcode else None,
            ]
            if p
        ]
        profile.endereco_residencial = " - ".join(partes_res)

    if "endereco_comercial" in req.model_fields_set:
        profile.endereco_comercial = req.endereco_comercial
    elif profile.logradouro_comercial:
        partes_com = [
            p
            for p in [
                f"{profile.logradouro_comercial}{', ' + profile.numero_comercial if profile.numero_comercial else ''}",
                profile.complemento_comercial,
                profile.bairro_comercial,
                f"{profile.municipio_comercial or ''}{'/' + profile.uf_comercial if profile.uf_comercial else ''}".strip("/"),
                f"CEP: {profile.cep_comercial}" if profile.cep_comercial else None,
            ]
            if p
        ]
        profile.endereco_comercial = " - ".join(partes_com)

    for p_attr in (
        "nome_esposa",
        "lider_espiritual",
        "contato_lider",
        "pastor_cobertura",
        "contato_pastor",
        "celula",
        "ministerios",
    ):
        if p_attr in req.model_fields_set:
            val = getattr(req, p_attr)
            setattr(profile, p_attr, clean_display_name(val) if val else None)

    if "telefone_esposa" in req.model_fields_set:
        d = digits_only(req.telefone_esposa)
        profile.telefone_esposa = d or None

    await session.flush()


async def get_dashboard_summary(
    session: AsyncSession,
    ctx: LegendarioActorContext,
) -> dict[str, Any]:
    modules = await get_dashboard_modules_visibility(
        session, ctx.workspace.id, base_id=ctx.base.id
    )
    person_payload = await _hydrate_person_relations(session, ctx.workspace.id, ctx.person, ctx.profile)
    return {
        "user": person_payload,
        "dashboardModules": modules,
    }


async def get_meu_perfil_payload(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    person: PessoasPerson,
    profile: LegendarioProfile,
    viewer_user: User | None = None,
) -> dict[str, Any]:
    from src.slices.legendarios.servos_patches_service import build_patches_for_person

    presence_ev_rows = (
        await session.execute(
            select(LegendarioPresenca.evento_id, func.count(LegendarioPresencaPessoa.id))
            .join(
                LegendarioPresencaPessoa,
                LegendarioPresencaPessoa.presenca_id == LegendarioPresenca.id,
            )
            .where(
                LegendarioPresencaPessoa.workspace_id == workspace_id,
                LegendarioPresencaPessoa.person_id == person.id,
            )
            .group_by(LegendarioPresenca.evento_id)
        )
    ).all()
    counts_by_evento: dict[uuid.UUID, int] = {r[0]: int(r[1]) for r in presence_ev_rows}
    presence_event_ids = [str(eid) for eid in counts_by_evento]

    # Sincroniza eventos com presença confirmada ou 1º TOP
    required_ids = set(counts_by_evento.keys())
    if profile.evento_top_id:
        required_ids.add(profile.evento_top_id)
    if required_ids:
        existing_links = set(
            (
                await session.execute(
                    select(LegendarioEventoPessoa.evento_id).where(
                        LegendarioEventoPessoa.workspace_id == workspace_id,
                        LegendarioEventoPessoa.person_id == person.id,
                        LegendarioEventoPessoa.evento_id.in_(required_ids),
                    )
                )
            )
            .scalars()
            .all()
        )
        for missing_id in required_ids - existing_links:
            session.add(
                LegendarioEventoPessoa(
                    workspace_id=workspace_id,
                    evento_id=missing_id,
                    person_id=person.id,
                )
            )
        await session.flush()

    person_events = (
        await session.execute(
            select(LegendarioEvento)
            .join(
                LegendarioEventoPessoa,
                LegendarioEventoPessoa.evento_id == LegendarioEvento.id,
            )
            .where(
                LegendarioEventoPessoa.workspace_id == workspace_id,
                LegendarioEventoPessoa.person_id == person.id,
            )
            .order_by(LegendarioEvento.created_at.desc())
        )
    ).scalars().all()

    all_events = (
        await session.execute(
            select(LegendarioEvento)
            .where(LegendarioEvento.workspace_id == workspace_id)
            .order_by(LegendarioEvento.numero_top.desc().nullslast(), LegendarioEvento.created_at.desc())
        )
    ).scalars().all()

    user_payload = await _hydrate_person_relations(session, workspace_id, person, profile)
    user_payload["eventos"] = [
        {
            "id": str(ev.id),
            "nome": ev.nome,
            "slug": ev.slug,
            "tipo": ev.tipo,
            "numero_top": ev.numero_top,
            "sem_numero": bool(ev.sem_numero),
            "recorrente": bool(ev.recorrente),
            "recorrencia_label": format_event_schedule_label(ev),
            "presencas_confirmadas_count": counts_by_evento.get(ev.id, 0),
        }
        for ev in person_events
    ]

    person_missoes = (
        await session.execute(
            select(LegendarioMissao)
            .join(
                LegendarioMissaoPessoa,
                LegendarioMissaoPessoa.missao_id == LegendarioMissao.id,
            )
            .where(
                LegendarioMissaoPessoa.workspace_id == workspace_id,
                LegendarioMissaoPessoa.person_id == person.id,
            )
        )
    ).scalars().all()
    user_payload["missoes"] = [{"id": str(m.id), "nome": m.nome, "status": m.status} for m in person_missoes]

    patches = await build_patches_for_person(session, workspace_id, person)
    has_pw = bool(viewer_user and viewer_user.hashed_password)

    return {
        "user": user_payload,
        "eventos": [
            {
                "id": str(ev.id),
                "nome": ev.nome,
                "slug": ev.slug,
                "tipo": ev.tipo,
                "numero_top": ev.numero_top,
                "sem_numero": bool(ev.sem_numero),
                "recorrente": bool(ev.recorrente),
                "recorrencia_label": format_event_schedule_label(ev),
            }
            for ev in all_events
        ],
        "missoes": [],
        "patches": patches,
        "presencaEventIds": presence_event_ids,
        "hasPassword": has_pw,
    }


async def update_own_profile(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    req: UserProfileUpdateRequest,
) -> dict[str, Any]:
    if req.password or req.remover_senha:
        if ctx.user.hashed_password:
            if not req.current_password or not verify_legacy_bcrypt_password(
                req.current_password, ctx.user.hashed_password
            ):
                raise AppException(
                    message="Informe sua senha atual correta para alterar ou remover a senha.",
                    status_code=422,
                    code="INVALID_CURRENT_PASSWORD",
                )
        if req.password:
            if req.password_confirmation is not None and req.password != req.password_confirmation:
                raise AppException(
                    message="A confirmação da nova senha não confere.",
                    status_code=422,
                    code="PASSWORD_CONFIRMATION_MISMATCH",
                )
            ctx.user.hashed_password = get_password_hash(req.password)
        elif req.remover_senha:
            ctx.user.hashed_password = None

    if req.name:
        ctx.user.full_name = clean_display_name(req.name)

    await _apply_profile_fields(session, ctx.workspace.id, ctx.person, ctx.profile, req)
    await session.flush()
    payload = await get_meu_perfil_payload(session, ctx.workspace.id, ctx.person, ctx.profile, ctx.user)
    return {"message": "Dados atualizados com sucesso!", "user": payload["user"]}


async def complete_birthdate(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    req: CompleteBirthdateRequest,
) -> dict[str, Any]:
    parsed = parse_date_flexible(req.data_nascimento)
    if not parsed:
        raise AppException(
            message="Informe uma data de nascimento válida (DD/MM/AAAA).",
            status_code=422,
            code="INVALID_BIRTHDATE",
        )
    ctx.person.pf_birth_date = parsed
    await session.flush()
    return {
        "message": "Data de nascimento salva com sucesso!",
        "redirect": "/dashboard",
        "user": await _hydrate_person_relations(session, ctx.workspace.id, ctx.person, ctx.profile),
    }


async def update_person_avatar(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    target_ref: uuid.UUID | None,
    filename: str,
    content_type: str,
    data: bytes,
) -> dict[str, Any]:
    target_person = ctx.person
    if target_ref is not None and target_ref != ctx.person.id and target_ref != ctx.user.id:
        if not ctx.is_manager:
            raise ForbiddenException(message="Acesso não autorizado para alterar avatar de outro cadastro.")
        found = (
            await session.execute(
                select(PessoasPerson).where(
                    PessoasPerson.workspace_id == ctx.workspace.id,
                    PessoasPerson.is_trashed.is_(False),
                    or_(PessoasPerson.id == target_ref, PessoasPerson.user_id == target_ref),
                )
            )
        ).scalar_one_or_none()
        if not found:
            raise NotFoundException(message="Legendário não encontrado.")
        target_person = found

    stored = await upload_workspace_file(
        session=session,
        workspace_id=ctx.workspace.id,
        user_id=ctx.user.id,
        filename=filename,
        content_type=content_type or "image/png",
        data=data,
        is_public=True,
        entity_type="legendarios_avatar",
        entity_id=str(target_person.id),
        category="avatar",
        description=f"Avatar de {target_person.name}",
        deduplicate_module_checksum=False,
    )
    url = build_download_url(stored.id, stored.checksum_sha256)

    profile = (
        await session.execute(
            select(LegendarioProfile).where(
                LegendarioProfile.workspace_id == ctx.workspace.id,
                LegendarioProfile.person_id == target_person.id,
            )
        )
    ).scalar_one_or_none()
    if profile:
        profile.avatar_url = url
    else:
        session.add(
            LegendarioProfile(
                workspace_id=ctx.workspace.id,
                person_id=target_person.id,
                papel="senderista",
                avatar_url=url,
            )
        )
    if target_person.user_id:
        u = (await session.execute(select(User).where(User.id == target_person.user_id))).scalar_one_or_none()
        if u:
            u.avatar_url = url
    await session.flush()

    return {
        "message": "Foto de perfil atualizada com sucesso!",
        "image": url,
        "avatar": url,
    }


async def search_legendarios(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    q: str,
) -> dict[str, Any]:
    raw = clean_display_name(q)
    digits = digits_only(raw)
    if not raw or (len(raw) < 2 and not digits):
        return {"results": [], "isOperator": ctx.is_manager}

    escaped = raw.replace("%", r"\%").replace("_", r"\_")
    stmt = (
        select(PessoasPerson, LegendarioProfile)
        .join(
            LegendarioProfile,
            (LegendarioProfile.person_id == PessoasPerson.id)
            & (LegendarioProfile.workspace_id == ctx.workspace.id),
        )
        .outerjoin(LegendarioEvento, LegendarioEvento.id == LegendarioProfile.evento_top_id)
        .where(
            PessoasPerson.workspace_id == ctx.workspace.id,
            PessoasPerson.is_trashed.is_(False),
        )
    )
    if not ctx.is_manager:
        stmt = stmt.where(
            or_(LegendarioProfile.papel.is_(None), LegendarioProfile.papel != "senderista")
        )

    filters = [
        unaccent_ilike(PessoasPerson.name, raw),
        unaccent_ilike(PessoasPerson.addr_city, raw),
        unaccent_ilike(LegendarioProfile.igreja, raw),
        unaccent_ilike(LegendarioEvento.nome, raw),
    ]
    if digits:
        filters.append(LegendarioProfile.numero_id.ilike(f"%{digits}%"))
        filters.append(PessoasPerson.ct_mobile_phone.ilike(f"%{digits}%"))
        if ctx.is_manager:
            filters.append(PessoasPerson.doc_num.ilike(f"%{digits}%"))
    if ctx.is_manager:
        filters.append(PessoasPerson.ct_main_email.ilike(f"%{escaped}%"))

    rows = (await session.execute(stmt.where(or_(*filters)).limit(40))).all()

    scored: list[tuple[int, str, dict[str, Any]]] = []
    norm_raw = strip_accents_lower(raw)
    seen_ids: set[uuid.UUID] = set()
    for person, profile in rows:
        if person.id in seen_ids:
            continue
        seen_ids.add(person.id)
        num = (profile.numero_id if profile else None) or ""
        priority = 50
        if digits:
            if num == digits:
                priority = 0
            elif num.startswith(digits):
                priority = 1
            elif digits in num:
                priority = 2
            elif ctx.is_manager and person.doc_num == digits:
                priority = 3
        elif norm_raw and strip_accents_lower(person.name).startswith(norm_raw):
            priority = 10

        payload = await _hydrate_person_relations(session, ctx.workspace.id, person, profile)
        top_label = None
        if payload["userdata"]["evento_top"]:
            top_ev = payload["userdata"]["evento_top"]
            top_label = (
                f"TOP #{top_ev['numero_top']}"
                if not top_ev["sem_numero"] and top_ev["numero_top"] is not None
                else top_ev["nome"]
            )
        municipio = (
            f"{person.addr_city}/{person.addr_state}"
            if person.addr_city and person.addr_state
            else person.addr_city
        )
        item: dict[str, Any] = {
            "id": str(person.id),
            "slug": person.slug,
            "name": payload["name"],
            "avatar": payload["avatar"],
            "role": payload["role"],
            "numero_id": payload["userdata"]["numero_id"],
            "top_numero_id": payload["userdata"]["top_numero_id"],
            "top_label": top_label,
            "municipio": municipio,
            "igreja": payload["userdata"]["igreja"],
            "telefone": payload["userdata"]["telefone"],
        }
        if ctx.is_manager:
            item["email"] = payload["email"]
            item["cpf"] = payload["userdata"]["cpf"]
        scored.append((priority, strip_accents_lower(person.name), item))

    scored.sort(key=lambda t: (t[0], t[1]))
    return {"results": [item for _, _, item in scored[:15]], "isOperator": ctx.is_manager}


async def resolve_person_by_ref(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    slug_or_id: str,
) -> tuple[PessoasPerson, LegendarioProfile]:
    uid = parse_uuid_or_none(slug_or_id)
    stmt = select(PessoasPerson).where(
        PessoasPerson.workspace_id == workspace_id,
        PessoasPerson.is_trashed.is_(False),
    )
    if uid is not None:
        stmt = stmt.where(or_(PessoasPerson.id == uid, PessoasPerson.user_id == uid))
    else:
        stmt = stmt.where(PessoasPerson.slug == slug_or_id.strip())

    person = (await session.execute(stmt)).scalar_one_or_none()
    if not person:
        raise NotFoundException(message="Legendário não encontrado.")

    profile = (
        await session.execute(
            select(LegendarioProfile).where(
                LegendarioProfile.workspace_id == workspace_id,
                LegendarioProfile.person_id == person.id,
            )
        )
    ).scalar_one_or_none()
    if not profile:
        profile = LegendarioProfile(workspace_id=workspace_id, person_id=person.id, papel="senderista")
        session.add(profile)
        await session.flush()
    return person, profile


async def get_unified_profile(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    slug_or_id: str,
) -> dict[str, Any]:
    person, profile = await resolve_person_by_ref(session, ctx.workspace.id, slug_or_id)

    if person.id == ctx.person.id:
        payload = await get_meu_perfil_payload(session, ctx.workspace.id, person, profile, ctx.user)
        payload["isReadOnly"] = False
        payload["isOperatorEdit"] = False
        return payload

    if ctx.is_manager:
        payload = await get_meu_perfil_payload(session, ctx.workspace.id, person, profile, None)
        payload["isReadOnly"] = False
        payload["isOperatorEdit"] = True
        return payload

    if profile.papel == "senderista":
        raise NotFoundException(message="Perfil não disponível para visualização.")

    payload = await get_meu_perfil_payload(session, ctx.workspace.id, person, profile, None)
    # Remove dados privados de outro membro em visualização pública autenticada
    full_user = payload["user"]
    ud = full_user.get("userdata") or {}
    payload["user"] = {
        "id": full_user["id"],
        "slug": full_user["slug"],
        "name": full_user["name"],
        "avatar": full_user["avatar"],
        "role": full_user["role"],
        "userdata": {
            "numero_id": ud.get("numero_id"),
            "evento_top_id": ud.get("evento_top_id"),
            "top_numero_id": ud.get("top_numero_id"),
            "evento_top": ud.get("evento_top"),
            "telefone": ud.get("telefone"),
            "municipio_residencial": ud.get("municipio_residencial"),
            "uf_residencial": ud.get("uf_residencial"),
            "igreja": ud.get("igreja"),
            "celula": ud.get("celula"),
            "lider_espiritual": ud.get("lider_espiritual"),
            "pastor_cobertura": ud.get("pastor_cobertura"),
            "ministerios": ud.get("ministerios"),
        },
        "eventos": full_user.get("eventos", []),
        "missoes": full_user.get("missoes", []),
    }
    payload["isReadOnly"] = True
    payload["isOperatorEdit"] = False
    return payload


async def list_legendarios_admin(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    from src.slices.legendarios.catalog_service import list_igrejas_catalog

    stmt = (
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
    )
    if base_id is not None:
        stmt = stmt.where(LegendarioProfile.base_id == base_id)
    rows = (await session.execute(stmt.order_by(PessoasPerson.name.asc()))).all()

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

    tops_stmt = select(LegendarioEvento).where(LegendarioEvento.workspace_id == workspace_id)
    if base_id is not None:
        tops_stmt = tops_stmt.where(LegendarioEvento.base_id == base_id)
    tops_rows = (await session.execute(tops_stmt)).scalars().all()
    events_map = {e.id: e for e in tops_rows}

    servos_counts_rows = (
        await session.execute(
            select(LegendarioServo.person_id, func.count(LegendarioServo.id))
            .where(LegendarioServo.workspace_id == workspace_id)
            .group_by(LegendarioServo.person_id)
        )
    ).all()
    servos_counts = {r[0]: int(r[1]) for r in servos_counts_rows}

    legendarios = []
    for person, profile in rows:
        ev_top = events_map.get(profile.evento_top_id) if profile and profile.evento_top_id else None
        igr = igrejas_map.get(profile.igreja_id) if profile and profile.igreja_id else None
        icid = cidades_map.get(igr.cidade_id) if igr and igr.cidade_id else None
        legendarios.append(
            assemble_person_payload(
                person,
                profile,
                evento_top=ev_top,
                igreja_reg=igr,
                igreja_cidade=icid,
                servos_count=servos_counts.get(person.id, 0),
            )
        )

    return {
        "legendarios": legendarios,
        "eventos": [
            {
                "id": str(ev.id),
                "nome": ev.nome,
                "slug": ev.slug,
                "tipo": ev.tipo,
                "numero_top": ev.numero_top,
                "sem_numero": bool(ev.sem_numero),
                "label": format_top_label(ev, short=True) or ev.nome,
            }
            for ev in tops_rows
        ],
        "igrejas": await list_igrejas_catalog(session, workspace_id),
    }


async def create_legendario_admin(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: LegendarioAdminUpsertRequest,
    *,
    base_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    raw_name = clean_display_name(req.name or "LEGENDÁRIO")
    papel = (req.role or "senderista").strip().lower()
    email = req.email.strip().lower() if req.email else None

    if email:
        existing_u = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if existing_u:
            raise AppException(message="Já existe um usuário com este e-mail.", status_code=422, code="DUPLICATE_EMAIL")

    max_code = (
        await session.execute(select(func.max(PessoasPerson.code)).where(PessoasPerson.workspace_id == workspace_id))
    ).scalar_one_or_none()
    person_id = uuid.uuid4()
    slug = await generate_unique_slug(
        session,
        PessoasPerson,
        raw_value=raw_name,
        scope_filters=(PessoasPerson.workspace_id == workspace_id,),
        fallback=f"legendario-{person_id.hex[:8]}",
    )

    user: User | None = None
    if email or req.password:
        uid = uuid.uuid4()
        user = User(
            id=uid,
            email=email or placeholder_email_for_uuid(uid),
            hashed_password=get_password_hash(req.password) if req.password else None,
            full_name=raw_name,
            is_active=True,
            is_superuser=False,
        )
        session.add(user)
        await session.flush()

    person = PessoasPerson(
        id=person_id,
        workspace_id=workspace_id,
        user_id=user.id if user else None,
        code=int(max_code or 0) + 1,
        name=raw_name,
        slug=slug,
        person_type="PF",
        status="active",
        register_date=date.today(),
        ct_main_email=email,
        is_user=user is not None,
        is_contact=True,
    )
    session.add(person)
    await session.flush()

    profile = LegendarioProfile(
        workspace_id=workspace_id,
        base_id=base_id,
        person_id=person.id,
        papel=papel,
    )
    session.add(profile)
    await session.flush()

    await _apply_profile_fields(session, workspace_id, person, profile, req)

    if req.eventos:
        for ev_id in dict.fromkeys(req.eventos):
            session.add(
                LegendarioEventoPessoa(workspace_id=workspace_id, evento_id=ev_id, person_id=person.id)
            )
    await ensure_person_in_legendarios_group(session, workspace_id, person.id)
    await session.flush()

    return {
        "message": "Legendário cadastrado com sucesso!",
        "user": await _hydrate_person_relations(session, workspace_id, person, profile),
    }


async def update_legendario_admin(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    legendario_ref: str,
    req: LegendarioAdminUpsertRequest,
) -> dict[str, Any]:
    person, profile = await resolve_person_by_ref(session, ctx.workspace.id, legendario_ref)
    if profile.papel == "administrador" and not ctx.is_admin:
        raise ForbiddenException(message="Somente Administradores podem alterar cadastro de Administrador.")

    await _apply_profile_fields(session, ctx.workspace.id, person, profile, req)

    if "role" in req.model_fields_set and req.role:
        profile.papel = req.role.strip().lower()
        if person.user_id:
            member = (
                await session.execute(
                    select(WorkspaceMember).where(
                        WorkspaceMember.workspace_id == ctx.workspace.id,
                        WorkspaceMember.user_id == person.user_id,
                    )
                )
            ).scalar_one_or_none()
            if member and member.role != WorkspaceRole.OWNER:
                member.custom_role_key = profile.papel

    if person.user_id:
        u = (await session.execute(select(User).where(User.id == person.user_id))).scalar_one_or_none()
        if u:
            if req.name:
                u.full_name = clean_display_name(req.name)
            if "email" in req.model_fields_set and req.email:
                u.email = req.email.strip().lower()
                person.ct_main_email = u.email
            if req.password:
                u.hashed_password = get_password_hash(req.password)
            elif req.remover_senha:
                u.hashed_password = None

    if "eventos" in req.model_fields_set and req.eventos is not None:
        desired = set(req.eventos)
        if profile.evento_top_id:
            desired.add(profile.evento_top_id)
        existing = (
            await session.execute(
                select(LegendarioEventoPessoa).where(
                    LegendarioEventoPessoa.workspace_id == ctx.workspace.id,
                    LegendarioEventoPessoa.person_id == person.id,
                )
            )
        ).scalars().all()
        existing_ids = {e.evento_id for e in existing}
        for e in existing:
            if e.evento_id not in desired:
                await session.delete(e)
        for ev_id in desired - existing_ids:
            session.add(
                LegendarioEventoPessoa(workspace_id=ctx.workspace.id, evento_id=ev_id, person_id=person.id)
            )

    await session.flush()
    return {
        "message": "Legendário atualizado com sucesso!",
        "user": await _hydrate_person_relations(session, ctx.workspace.id, person, profile),
    }


async def delete_legendario_admin(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    legendario_ref: str,
) -> dict[str, str]:
    person, profile = await resolve_person_by_ref(session, ctx.workspace.id, legendario_ref)
    if profile.papel == "administrador" and not ctx.is_admin:
        raise ForbiddenException(message="Somente Administradores podem remover cadastro de Administrador.")
    person.is_trashed = True
    person.deleted_by_name = ctx.person.name
    await session.flush()
    return {"message": "Legendário deletado com sucesso!"}


async def unlink_google_admin(
    session: AsyncSession,
    ctx: LegendarioActorContext,
    legendario_ref: str,
) -> dict[str, Any]:
    person, profile = await resolve_person_by_ref(session, ctx.workspace.id, legendario_ref)
    if profile.papel == "administrador" and not ctx.is_admin:
        raise ForbiddenException(message="Você não tem permissão para alterar as credenciais de um administrador.")

    if person.user_id:
        oauth_rows = (
            await session.execute(
                select(OAuthAccount).where(
                    OAuthAccount.user_id == person.user_id,
                    OAuthAccount.provider == "google",
                )
            )
        ).scalars().all()
        for row in oauth_rows:
            await session.delete(row)

        user_obj = (await session.execute(select(User).where(User.id == person.user_id))).scalar_one_or_none()
        if user_obj:
            user_obj.email = placeholder_email_for_uuid(user_obj.id)
            if _is_google_hosted_avatar_url(user_obj.avatar_url):
                user_obj.avatar_url = None

    person.ct_main_email = None
    if _is_google_hosted_avatar_url(profile.avatar_url):
        profile.avatar_url = None
    await session.flush()

    return {
        "message": "Conta Google desvinculada com sucesso!",
        "user": await _hydrate_person_relations(session, ctx.workspace.id, person, profile),
    }


def _is_google_hosted_avatar_url(raw_url: str | None) -> bool:
    if not raw_url:
        return False
    host = (urlparse(raw_url.strip()).hostname or "").lower().rstrip(".")
    return host in ("googleusercontent.com", "google.com") or host.endswith(
        (".googleusercontent.com", ".google.com")
    )


async def get_legendario_details(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    legendario_ref: str,
) -> dict[str, Any]:
    person, profile = await resolve_person_by_ref(session, workspace_id, legendario_ref)
    return await get_meu_perfil_payload(session, workspace_id, person, profile)
