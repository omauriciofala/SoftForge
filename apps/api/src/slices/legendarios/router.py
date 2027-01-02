from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.errors import AppException
from src.core.phone_utils import digits_only
from src.core.ratelimit import check_rate_limit
from src.slices.auth.cookies import clear_auth_cookies, set_auth_cookies
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.auth.oauth import (
    extract_request_origin,
    get_oauth_provider,
    is_allowed_oauth_return_origin,
    resolve_central_oauth_redirect_uri,
    sanitize_relative_return_path,
    sign_auth_oauth_state,
)
from src.slices.auth.schemas import OAuthAuthorizeResponse, TokenResponse
from src.slices.legendarios.auth_schemas import (
    CpfCheckRequest,
    CpfCheckResponse,
    CpfLoginRequest,
    CpfRegisterRequest,
    LegendarioAuthResponse,
    LegendarioGoogleLinkRequest,
    LegendarioMeResponse,
)
from src.slices.legendarios.auth_service import (
    check_cpf,
    get_authenticated_legendario_me,
    login_with_cpf,
    register_with_cpf,
)
from src.slices.legendarios.base_service import (
    create_workspace_base,
    list_active_base_domains,
    list_workspace_bases,
    resolve_legendario_base,
    serialize_base,
    update_workspace_base,
)
from src.slices.legendarios.catalog_service import (
    attach_igreja_legendarios,
    create_igreja,
    create_setor,
    delete_galeria_imagem,
    delete_igreja,
    delete_setor,
    detach_igreja_legendario,
    ensure_tz,
    get_configuracoes_payload,
    get_galeria_file_download,
    get_site_home,
    list_cidades,
    list_galeria_imagens,
    list_igreja_legendarios,
    list_igrejas_catalog,
    list_setores_catalog,
    lookup_legendario_cep,
    merge_igrejas,
    merge_setores,
    search_cidades,
    update_dashboard_modules_visibility,
    update_galeria_imagem,
    update_igreja,
    update_setor,
    upload_galeria_imagem,
)
from src.slices.legendarios.deps import (
    SAO_PAULO_TZ,
    LegendarioActorContext,
    format_br_phone_display,
    format_top_label,
    get_optional_legendario_actor,
    parse_uuid_or_none,
    require_legendario_admin,
    require_legendario_authenticated,
    require_legendario_manager,
    require_legendario_member,
)
from src.slices.legendarios.events_presence_service import (
    close_presenca,
    confirm_presence_authenticated,
    create_evento,
    create_presenca,
    delete_evento,
    delete_presenca,
    delete_presence_person,
    format_presenca_schedule_label,
    generate_recurring_occurrence,
    get_presence_list,
    get_public_confirmation_info,
    get_qrcode_info,
    get_qrcode_status,
    list_dashboard_eventos,
    list_open_presences,
    list_presencas_admin,
    manual_store_presence,
    reopen_presenca,
    resolve_effective_active_presence,
    resolve_link_presence,
    resolve_presenca_by_ref,
    selectable_presence_users,
    show_evento,
    update_evento,
    update_recurring_presence,
)
from src.slices.legendarios.forms_reports_service import (
    FORMULARIO_TIPOS,
    build_churches_report_data,
    censo_igreja_identificar,
    censo_igreja_opcoes,
    censo_igreja_registrar,
    censo_servos_identificar,
    censo_servos_opcoes,
    censo_servos_registrar,
    close_formulario,
    create_formulario,
    delete_formulario_resposta,
    get_followup_reports,
    get_formulario_qrcode,
    get_formulario_qrcode_status,
    get_public_formulario,
    list_formulario_respostas,
    list_formularios,
    reopen_formulario,
    submit_public_formulario,
    update_formulario_slug,
)
from src.slices.legendarios.models import (
    LegendarioCidade,
    LegendarioEvento,
    LegendarioFormulario,
    LegendarioPresencaPessoa,
    LegendarioProfile,
)
from src.slices.legendarios.pdf_service import (
    generate_churches_report_pdf,
    generate_presence_report_pdf,
    generate_qrcode_poster_pdf,
)
from src.slices.legendarios.people_service import (
    complete_birthdate,
    create_legendario_admin,
    delete_legendario_admin,
    get_dashboard_summary,
    get_legendario_details,
    get_meu_perfil_payload,
    get_unified_profile,
    list_legendarios_admin,
    search_legendarios,
    unlink_google_admin,
    update_legendario_admin,
    update_own_profile,
    update_person_avatar,
)
from src.slices.legendarios.schemas import (
    CensoIdentificarRequest,
    CensoIgrejaRegistrarRequest,
    CensoServosRegistrarRequest,
    CompleteBirthdateRequest,
    DashboardModulesUpdateRequest,
    EventoUpsertRequest,
    FormularioCreateRequest,
    FormularioReopenRequest,
    FormularioSlugUpdateRequest,
    FormularioSubmitRequest,
    GaleriaItemUpdateRequest,
    IgrejaAttachLegendariosRequest,
    IgrejaCreateRequest,
    IgrejaMergeRequest,
    IgrejaUpdateRequest,
    LegendarioAdminUpsertRequest,
    PatchCatalogoUpsertRequest,
    PatchClaimNumeroRequest,
    PatchClaimOutroRequest,
    PatchClaimPrimeiroTopRequest,
    PatchClaimServicoRequest,
    PatchUpdateArteRequest,
    PatchUpdateServicoRequest,
    PatchValidarRequest,
    PresencaConfirmRequest,
    PresencaCreateRequest,
    PresencaGenerateOccurrenceRequest,
    PresencaManualStoreRequest,
    PresencaRecurringUpdateRequest,
    PresencaReopenRequest,
    ServoUpdateRequest,
    ServoUpsertRequest,
    SetorCreateRequest,
    SetorMergeRequest,
    SetorUpdateRequest,
    UserProfileUpdateRequest,
)
from src.slices.legendarios.servos_patches_service import (
    build_patches_app_payload,
    build_servos_dashboard_payload,
    claim_numero_patch,
    claim_outro_patch,
    claim_primeiro_top_patch,
    claim_servico_patch,
    create_servo,
    delete_servo,
    destroy_patch_catalogo,
    remove_outro_patch,
    remove_primeiro_top_patch,
    remove_servico_patch,
    store_patch_catalogo,
    update_patch_arte,
    update_patch_catalogo,
    update_servico_patch,
    update_servo,
    validar_patch,
)
from src.slices.pessoas.models import PessoasPerson
from src.slices.storage.service import build_efficient_file_response

router = APIRouter(prefix="/legendarios", tags=["Legendários"])


# ---------------------------------------------------------------------------
# Health & Autenticação (Fase 1)
# ---------------------------------------------------------------------------


@router.get("/health", summary="Healthcheck da fatia Legendários")
async def legendarios_health() -> dict[str, str]:
    """Verifica se a fatia vertical Legendários está montada e operacional."""
    return {"status": "ok", "slice": "legendarios"}


@router.get("/base/atual", summary="Resolve Base Legendários ativa pelo domínio ou parâmetro")
async def base_atual(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> dict[str, Any]:
    base, _ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )
    return serialize_base(base)


@router.get("/bases", summary="Lista todas as Bases Legendários do workspace")
async def list_bases_endpoint(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    bases = await list_workspace_bases(session, ctx.workspace.id)
    return {"bases": bases, "active_base_id": str(ctx.base.id)}


@router.post("/bases", status_code=status.HTTP_201_CREATED, summary="Cria nova Base Legendários")
async def create_base_endpoint(
    body: dict[str, Any],
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    from src.slices.legendarios.schemas import LegendarioBaseCreateRequest

    req = LegendarioBaseCreateRequest.model_validate(body)
    base = await create_workspace_base(
        session,
        ctx.workspace.id,
        nome=req.nome,
        slug=req.slug,
        cidade=req.cidade,
        uf=req.uf,
        descricao=req.descricao,
        domains=req.domains,
        ativo=req.ativo,
        is_default=req.is_default,
    )
    await session.commit()
    return {"message": "Base criada com sucesso!", "base": base}


@router.put("/bases/{target_base_id}", summary="Atualiza Base Legendários")
async def update_base_endpoint(
    target_base_id: uuid.UUID,
    body: dict[str, Any],
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    from src.slices.legendarios.schemas import LegendarioBaseUpdateRequest

    req = LegendarioBaseUpdateRequest.model_validate(body)
    base = await update_workspace_base(
        session,
        ctx.workspace.id,
        target_base_id,
        nome=req.nome,
        slug=req.slug,
        cidade=req.cidade,
        uf=req.uf,
        descricao=req.descricao,
        domains=req.domains,
        ativo=req.ativo,
        is_default=req.is_default,
    )
    await session.commit()
    return {"message": "Base atualizada com sucesso!", "base": base}


@router.post(
    "/auth/cpf/check",
    response_model=CpfCheckResponse,
    summary="Verifica cadastro por CPF",
    dependencies=[
        Depends(check_rate_limit(requests=20, window_seconds=60, by="ip", action="legendarios_cpf_check"))
    ],
)
async def auth_cpf_check(
    body: CpfCheckRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CpfCheckResponse:
    return await check_cpf(
        session,
        body.cpf,
        body.workspace_slug,
        request=request,
        base_id=body.base_id,
        base_slug=body.base_slug,
    )


@router.post(
    "/auth/cpf/login",
    response_model=LegendarioAuthResponse,
    summary="Login CPF + senha/nascimento",
    dependencies=[
        Depends(check_rate_limit(requests=20, window_seconds=60, by="ip", action="legendarios_cpf_login"))
    ],
)
async def auth_cpf_login(
    body: CpfLoginRequest,
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> LegendarioAuthResponse:
    result = await login_with_cpf(session, body, request=request)
    await session.commit()
    set_auth_cookies(
        response,
        request,
        TokenResponse(
            access_token=result.access_token,
            refresh_token=result.refresh_token,
            token_type=result.token_type,
        ),
    )
    return result


@router.post(
    "/auth/cpf/register",
    response_model=LegendarioAuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastro rápido por CPF",
    dependencies=[
        Depends(check_rate_limit(requests=15, window_seconds=60, by="ip", action="legendarios_cpf_register"))
    ],
)
async def auth_cpf_register(
    body: CpfRegisterRequest,
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> LegendarioAuthResponse:
    result = await register_with_cpf(session, body, request=request)
    await session.commit()
    set_auth_cookies(
        response,
        request,
        TokenResponse(
            access_token=result.access_token,
            refresh_token=result.refresh_token,
            token_type=result.token_type,
        ),
    )
    return result


@router.get(
    "/auth/oauth/{provider}/authorize",
    response_model=OAuthAuthorizeResponse,
    summary="Gerar URL de autorização OAuth2 centralizada para Legendários",
    description="Inicia login OAuth2 usando o broker central em FRONTEND_URL com retorno via ticket one-time.",
)
async def legendarios_oauth_authorize(
    provider: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    return_to: str | None = Query(default="/dashboard", description="Destino relativo após login"),
    error_return_to: str | None = Query(
        default="/login?error=google_failed",
        description="Destino relativo em caso de erro",
    ),
    response_mode: Literal["redirect", "json"] = Query(default="redirect"),
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> OAuthAuthorizeResponse:
    clean_provider = provider.strip().lower()
    oauth_provider = get_oauth_provider(clean_provider)
    base, _ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )

    caller_origin = extract_request_origin(request)
    if caller_origin is not None:
        allowed_domains = await list_active_base_domains(session)
        if not is_allowed_oauth_return_origin(caller_origin, extra_hosts=allowed_domains):
            raise AppException(
                message="Origem não autorizada para autenticação OAuth neste projeto.",
                status_code=400,
                code="OAUTH_ORIGIN_NOT_ALLOWED",
            )

    safe_return = sanitize_relative_return_path(return_to, "/dashboard")
    safe_error_return = sanitize_relative_return_path(error_return_to, "/login?error=google_failed")
    state = sign_auth_oauth_state(
        {
            "mode": "legendarios_login",
            "provider": clean_provider,
            "base_id": str(base.id),
            "return_origin": caller_origin,
            "return_to": safe_return,
            "error_return_to": safe_error_return,
            "response_mode": response_mode,
        }
    )
    callback_redirect = resolve_central_oauth_redirect_uri(request, clean_provider)
    auth_url = oauth_provider.get_authorization_url(
        state=state,
        redirect_uri=callback_redirect,
    )
    return OAuthAuthorizeResponse(
        authorization_url=auth_url,
        state=state,
        provider=clean_provider,
    )


@router.post("/auth/google/link", response_model=LegendarioAuthResponse, summary="Login/vínculo Google por CPF (desativado)")
async def auth_google_link(
    body: LegendarioGoogleLinkRequest,
) -> LegendarioAuthResponse:
    _ = body
    raise AppException(
        message="Vínculo direto Google desativado por segurança. Utilize o login OAuth oficial (/api/v1/legendarios/auth/oauth/google/authorize).",
        status_code=status.HTTP_410_GONE,
        code="LEGACY_UNVERIFIED_OAUTH_LINK_DISABLED",
    )


@router.get("/auth/me", response_model=LegendarioMeResponse, summary="Dados do Legendário autenticado")
async def auth_me(
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> LegendarioMeResponse:
    return await get_authenticated_legendario_me(
        session,
        current_user,
        workspace_slug,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
    )


@router.post("/auth/logout", summary="Encerra sessão limpando cookies HttpOnly")
async def auth_logout(request: Request, response: Response) -> dict[str, str]:
    clear_auth_cookies(response, request)
    return {"message": "Sessão encerrada com sucesso."}


# ---------------------------------------------------------------------------
# Rotas Públicas (Site Home, Cidades, Presença QR, Formulários QR, Censos)
# ---------------------------------------------------------------------------


@router.get("/site/home", summary="Próximos eventos públicos para a landing page")
async def site_home(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> dict[str, Any]:
    base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )
    return await get_site_home(session, ws.id, base_id=base.id)


@router.get("/cidades/buscar", summary="Autocomplete público de cidades IBGE")
async def cidades_buscar(
    session: Annotated[AsyncSession, Depends(get_db)],
    q: str = Query(default=""),
    uf: str = Query(default=""),
) -> list[dict[str, Any]]:
    return await search_cidades(session, q=q, uf=uf)


@router.get("/presenca/confirmacao/{lista}", summary="Dados públicos para confirmação de presença")
async def presenca_public_confirmation(
    lista: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    actor: Annotated[LegendarioActorContext | None, Depends(get_optional_legendario_actor)],
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> dict[str, Any]:
    _base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )
    res = await get_public_confirmation_info(session, ws.id, lista, actor)
    await session.commit()
    return res


@router.get("/presenca/qrcode/{lista}", summary="Payload do telão QR Code de presença")
async def presenca_qrcode(
    lista: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> dict[str, Any]:
    _base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )
    origin = str(request.base_url).rstrip("/")
    res = await get_qrcode_info(session, ws.id, lista, public_origin=origin)
    await session.commit()
    return res


@router.get("/presenca/qrcode/{lista}/status", summary="Status ao vivo do QR Code de presença")
async def presenca_qrcode_status(
    lista: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> dict[str, Any]:
    _base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )
    res = await get_qrcode_status(session, ws.id, lista)
    await session.commit()
    return res


@router.get("/presenca/qrcode/{lista}/pdf", summary="Cartaz A4 Paisagem com QR Code de presença")
async def presenca_qrcode_pdf(
    lista: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> Response:
    _base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )
    pres = await resolve_link_presence(session, await resolve_presenca_by_ref(session, ws.id, lista))
    ev = (
        await session.execute(select(LegendarioEvento).where(LegendarioEvento.id == pres.evento_id))
    ).scalar_one_or_none()
    cidade = (
        (await session.execute(select(LegendarioCidade).where(LegendarioCidade.id == ev.cidade_id))).scalar_one_or_none()
        if ev and ev.cidade_id
        else None
    )
    origin = str(request.base_url).rstrip("/")
    confirm_url = f"{origin}/presenca/confirmacao/{pres.id}"
    local_parts = [p for p in [ev.local if ev else None, f"{cidade.nome}/{cidade.uf}" if cidade else None] if p]
    local_cidade = " • ".join(local_parts) or "Base Vale das Mesas"
    sched = format_presenca_schedule_label(pres, ev)
    if pres.recorrente:
        periodo = sched or "Evento Fixo Recorrente"
    else:
        dt_ini = ensure_tz(ev.data_inicio or ev.data_evento) if ev else None
        dt_fim = ensure_tz(ev.data_fim) if ev else None
        periodo = (
            f"{dt_ini.astimezone(SAO_PAULO_TZ).strftime('%d/%m/%Y %H:%M')}"
            + (f" até {dt_fim.astimezone(SAO_PAULO_TZ).strftime('%d/%m/%Y %H:%M')}" if dt_fim else "")
            if dt_ini
            else "Consulte a Coordenação"
        )
    ref_display = str(pres.legacy_id) if pres.legacy_id else str(pres.id)[:8].upper()
    pdf_bytes = generate_qrcode_poster_pdf(
        titulo_evento=ev.nome if ev else "EVENTO BORA LEGENDÁRIO",
        badge_title="Confirmação de Presença",
        confirm_url=confirm_url,
        local_cidade=local_cidade,
        periodo_ou_agenda=periodo,
        presenca_ref=ref_display,
        descricao=pres.observacoes,
        is_recorrente=bool(pres.recorrente),
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="cartaz-qrcode-{ref_display}.pdf"'},
    )


@router.get("/form/{slug}", summary="Exibe formulário público")
async def form_public_show(
    slug: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    actor: Annotated[LegendarioActorContext | None, Depends(get_optional_legendario_actor)],
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> dict[str, Any]:
    base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )
    return await get_public_formulario(session, ws.id, slug, actor, base_id=base.id)


@router.get("/form/{slug}/qrcode", summary="QR Code do formulário público")
async def form_qrcode(
    slug: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> dict[str, Any]:
    base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )
    origin = str(request.base_url).rstrip("/")
    return await get_formulario_qrcode(session, ws.id, slug, public_origin=origin, base_id=base.id)


@router.get("/form/{slug}/qrcode/status", summary="Status do QR Code de formulário")
async def form_qrcode_status(
    slug: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> dict[str, Any]:
    base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )
    return await get_formulario_qrcode_status(session, ws.id, slug, base_id=base.id)


@router.get("/form/{slug}/qrcode/pdf", summary="Cartaz PDF do QR Code de formulário")
async def form_qrcode_pdf(
    slug: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> Response:
    base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )
    form = (
        await session.execute(
            select(LegendarioFormulario).where(
                LegendarioFormulario.workspace_id == ws.id,
                LegendarioFormulario.base_id == base.id,
                LegendarioFormulario.slug == slug.strip(),
            )
        )
    ).scalar_one_or_none()
    if not form:
        raise AppException(message="Formulário não encontrado.", status_code=404, code="FORM_NOT_FOUND")
    origin = str(request.base_url).rstrip("/")
    confirm_url = f"{origin}/form/{form.slug}"
    tipo_lbl = FORMULARIO_TIPOS.get(form.tipo, form.tipo.title())
    ref = str(form.id)[:8].upper()
    pdf_bytes = generate_qrcode_poster_pdf(
        titulo_evento=form.titulo,
        badge_title=f"Formulário • {tipo_lbl}",
        confirm_url=confirm_url,
        local_cidade=f"Tipo: {tipo_lbl}",
        periodo_ou_agenda="Número do Legendário • CPF • Nascimento",
        presenca_ref=ref,
        descricao=form.descricao,
        footer_label=f"Plataforma BoraLegendário • Formulário #{ref} • Link e QR Code Fixo",
        is_recorrente=True,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="cartaz-formulario-{ref}.pdf"'},
    )


@router.get("/censo-igreja/opcoes", summary="Opções públicas do Censo por Igreja")
async def censo_igreja_opcoes_endpoint(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    igreja: str = Query(default=""),
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> dict[str, Any]:
    _base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )
    return await censo_igreja_opcoes(session, ws.id, igreja)


@router.post("/censo-igreja/identificar", summary="Identifica cadastro no Censo por Igreja")
async def censo_igreja_identificar_endpoint(
    body: CensoIdentificarRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> dict[str, Any]:
    _base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )
    return await censo_igreja_identificar(session, ws.id, body)


@router.post("/censo-igreja/registrar", summary="Registra/higieniza vínculo com Igreja no Censo")
async def censo_igreja_registrar_endpoint(
    body: CensoIgrejaRegistrarRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> dict[str, Any]:
    base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )
    res = await censo_igreja_registrar(session, ws.id, body, base_id=base.id)
    await session.commit()
    return res


@router.get("/censo-servos/opcoes", summary="Opções públicas do Censo de Servos")
async def censo_servos_opcoes_endpoint(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    setor: str = Query(default=""),
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> dict[str, Any]:
    base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )
    return await censo_servos_opcoes(session, ws.id, setor, base_id=base.id)


@router.post("/censo-servos/identificar", summary="Identifica cadastro no Censo de Servos")
async def censo_servos_identificar_endpoint(
    body: CensoIdentificarRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> dict[str, Any]:
    _base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )
    return await censo_servos_identificar(session, ws.id, body)


@router.post("/censo-servos/registrar", summary="Registra atuação de Servo no Censo público")
async def censo_servos_registrar_endpoint(
    body: CensoServosRegistrarRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    base_id: uuid.UUID | None = Query(default=None),
    base_slug: str | None = Query(default=None),
    workspace_slug: str | None = Query(default=None),
) -> dict[str, Any]:
    base, ws = await resolve_legendario_base(
        session,
        request=request,
        base_id=base_id,
        base_slug=base_slug,
        workspace_slug=workspace_slug,
    )
    res = await censo_servos_registrar(session, ws.id, body, base_id=base.id)
    await session.commit()
    return res


# ---------------------------------------------------------------------------
# Rotas Autenticadas — Usuário / Utilitários / Presença / Formulário
# ---------------------------------------------------------------------------


@router.get("/cep/{cep}", summary="Consulta CEP via BrasilAPI nativa")
async def consultar_cep(
    cep: str,
    _ctx: Annotated[LegendarioActorContext, Depends(require_legendario_authenticated)],
) -> dict[str, Any]:
    return await lookup_legendario_cep(cep)


@router.get("/cidades", summary="Lista catálogo completo de cidades IBGE")
async def listar_cidades(
    session: Annotated[AsyncSession, Depends(get_db)],
    _ctx: Annotated[LegendarioActorContext, Depends(require_legendario_authenticated)],
) -> list[dict[str, Any]]:
    return await list_cidades(session)


@router.post("/form/{slug}/responder", summary="Envia resposta autenticada ao formulário")
async def responder_formulario(
    slug: str,
    body: FormularioSubmitRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_authenticated)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await submit_public_formulario(session, ctx, slug, body)
    await session.commit()
    return res


@router.post("/user/update", summary="Atualiza próprio perfil do usuário")
async def user_update(
    body: UserProfileUpdateRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_authenticated)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await update_own_profile(session, ctx, body)
    await session.commit()
    return res


@router.post("/user/update/avatar", summary="Atualiza foto de perfil via Storage")
async def user_update_avatar(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_authenticated)],
    session: Annotated[AsyncSession, Depends(get_db)],
    imagem: UploadFile = File(...),
) -> dict[str, Any]:
    data = await imagem.read()
    res = await update_person_avatar(
        session,
        ctx,
        target_ref=None,
        filename=imagem.filename or "avatar.png",
        content_type=imagem.content_type or "image/png",
        data=data,
    )
    await session.commit()
    return res


@router.post("/user/update/avatar/{target_id}", summary="Atualiza foto de perfil de outro Legendário (Gestor)")
async def user_update_avatar_target(
    target_id: uuid.UUID,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_authenticated)],
    session: Annotated[AsyncSession, Depends(get_db)],
    imagem: UploadFile = File(...),
) -> dict[str, Any]:
    data = await imagem.read()
    res = await update_person_avatar(
        session,
        ctx,
        target_ref=target_id,
        filename=imagem.filename or "avatar.png",
        content_type=imagem.content_type or "image/png",
        data=data,
    )
    await session.commit()
    return res


# ---------------------------------------------------------------------------
# Dashboard — Membro Autenticado
# ---------------------------------------------------------------------------


@router.get("/dashboard", summary="Resumo do painel e módulos visíveis")
async def dashboard_index(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_authenticated)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await get_dashboard_summary(session, ctx)


@router.post("/dashboard/completar-nascimento", summary="Completa data de nascimento após login Google/CPF")
async def dashboard_complete_birthdate(
    body: CompleteBirthdateRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_authenticated)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await complete_birthdate(session, ctx, body)
    await session.commit()
    return res


@router.get("/dashboard/meu-perfil", summary="Dados completos do meu perfil")
async def dashboard_meu_perfil(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_authenticated)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await get_meu_perfil_payload(session, ctx.workspace.id, ctx.person, ctx.profile, ctx.user)
    await session.commit()
    return res


@router.get("/dashboard/presenca/abertas", summary="Listas de presença abertas agora")
async def dashboard_presencas_abertas(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_authenticated)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await list_open_presences(session, ctx)
    await session.commit()
    return res


@router.post("/dashboard/presenca/confirm", summary="Confirma presença autenticada")
async def dashboard_presenca_confirm(
    body: PresencaConfirmRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_authenticated)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await confirm_presence_authenticated(session, ctx, body)
    await session.commit()
    return res


@router.get("/dashboard/igrejas", summary="Catálogo de igrejas do workspace")
async def dashboard_igrejas_index(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_authenticated)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return {"igrejas": await list_igrejas_catalog(session, ctx.workspace.id)}


@router.get("/dashboard/setores", summary="Catálogo de setores do workspace")
async def dashboard_setores_index(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_authenticated)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return {"setores": await list_setores_catalog(session, ctx.workspace.id)}


@router.get("/dashboard/legendarios/buscar", summary="Busca rápida de Legendários")
async def dashboard_legendarios_search(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_member)],
    session: Annotated[AsyncSession, Depends(get_db)],
    q: str = Query(default=""),
) -> dict[str, Any]:
    return await search_legendarios(session, ctx, q=q)


@router.get("/dashboard/perfil/{slug_or_id}", summary="Perfil unificado do Legendário")
async def dashboard_unified_profile(
    slug_or_id: str,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_member)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await get_unified_profile(session, ctx, slug_or_id)
    await session.commit()
    return res


# ---------------------------------------------------------------------------
# Patches (Membro + Gestão)
# ---------------------------------------------------------------------------


@router.get("/dashboard/patches", summary="Lista coleção e catálogo de Patches")
async def dashboard_patches_index(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_member)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await build_patches_app_payload(
        session, ctx.workspace.id, ctx.person, ctx.is_manager, base_id=ctx.base.id
    )


@router.post("/dashboard/patches/numero", summary="Aciona Patch de Número do Legendário")
async def dashboard_patches_numero(
    body: PatchClaimNumeroRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_member)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await claim_numero_patch(session, ctx, body)
    await session.commit()
    return res


@router.post("/dashboard/patches/primeiro-top", summary="Aciona Patch de 1º TOP / Montanha")
async def dashboard_patches_primeiro_top(
    body: PatchClaimPrimeiroTopRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_member)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await claim_primeiro_top_patch(session, ctx, body)
    await session.commit()
    return res


@router.delete("/dashboard/patches/primeiro-top", summary="Remove Patch de 1º TOP autodeclarado")
async def dashboard_patches_remove_primeiro_top(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_member)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await remove_primeiro_top_patch(session, ctx)
    await session.commit()
    return res


@router.post("/dashboard/patches/servicos", status_code=status.HTTP_201_CREATED, summary="Aciona Patch de Serviço")
async def dashboard_patches_claim_servico(
    body: PatchClaimServicoRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_member)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await claim_servico_patch(session, ctx, body)
    await session.commit()
    return res


@router.put("/dashboard/patches/servicos/{servo_id}", summary="Atualiza setor/função de Patch de Serviço")
async def dashboard_patches_update_servico(
    servo_id: uuid.UUID,
    body: PatchUpdateServicoRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_member)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await update_servico_patch(session, ctx, servo_id, body)
    await session.commit()
    return res


@router.delete("/dashboard/patches/servicos/{servo_id}", summary="Remove Patch de Serviço autodeclarado")
async def dashboard_patches_remove_servico(
    servo_id: uuid.UUID,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_member)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await remove_servico_patch(session, ctx, servo_id)
    await session.commit()
    return res


@router.post("/dashboard/patches/outros/{patch_id}/acionar", summary="Aciona Outro Patch")
async def dashboard_patches_claim_outro(
    patch_id: uuid.UUID,
    body: PatchClaimOutroRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_member)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await claim_outro_patch(session, ctx, patch_id, body)
    await session.commit()
    return res


@router.delete("/dashboard/patches/outros/{patch_id}/remover", summary="Remove Outro Patch autodeclarado")
async def dashboard_patches_remove_outro(
    patch_id: uuid.UUID,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_member)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await remove_outro_patch(session, ctx, patch_id)
    await session.commit()
    return res


@router.post("/dashboard/patches/catalogo", status_code=status.HTTP_201_CREATED, summary="Cria Outro Patch (Gestor)")
async def dashboard_patches_catalogo_store(
    body: PatchCatalogoUpsertRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await store_patch_catalogo(session, ctx, body)
    await session.commit()
    return res


@router.put("/dashboard/patches/catalogo/{patch_id}", summary="Atualiza Outro Patch (Gestor)")
async def dashboard_patches_catalogo_update(
    patch_id: uuid.UUID,
    body: PatchCatalogoUpsertRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await update_patch_catalogo(session, ctx, patch_id, body)
    await session.commit()
    return res


@router.delete("/dashboard/patches/catalogo/{patch_id}", summary="Exclui Outro Patch (Gestor)")
async def dashboard_patches_catalogo_delete(
    patch_id: uuid.UUID,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await destroy_patch_catalogo(session, ctx, patch_id)
    await session.commit()
    return res


@router.put("/dashboard/patches/artes", summary="Vincula arte oficial a Patch/TOP/Setor (Gestor)")
async def dashboard_patches_artes_update(
    body: PatchUpdateArteRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await update_patch_arte(session, ctx, body)
    await session.commit()
    return res


@router.post("/dashboard/patches/artes/upload", summary="Envia imagem de arte oficial (Gestor)")
async def dashboard_patches_artes_upload(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
    alvo_tipo: str = Form(...),
    alvo_id: str | None = Form(default=None),
    imagem: UploadFile = File(...),
) -> dict[str, Any]:
    parsed_alvo = parse_uuid_or_none(alvo_id)
    req = PatchUpdateArteRequest(alvo_tipo=alvo_tipo, alvo_id=parsed_alvo, remover=False)
    data = await imagem.read()
    res = await update_patch_arte(
        session,
        ctx,
        req,
        uploaded_file=(imagem.filename or "arte.png", imagem.content_type or "image/png", data),
    )
    await session.commit()
    return res


@router.post("/dashboard/patches/validar", summary="Valida patch autodeclarado (Gestor)")
async def dashboard_patches_validar(
    body: PatchValidarRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await validar_patch(session, ctx, body)
    await session.commit()
    return res


# ---------------------------------------------------------------------------
# Eventos & Presenças
# ---------------------------------------------------------------------------


@router.get("/dashboard/eventos", summary="Lista eventos do painel")
async def dashboard_eventos_index(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_member)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await list_dashboard_eventos(session, ctx)
    await session.commit()
    return res


@router.get("/dashboard/eventos/{evento_ref}", summary="Detalhes de um evento por UUID ou slug")
async def dashboard_eventos_show(
    evento_ref: str,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_member)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await show_evento(session, ctx, evento_ref)
    await session.commit()
    return res


@router.post("/dashboard/eventos/store", status_code=status.HTTP_201_CREATED, summary="Cria novo evento (Gestor)")
async def dashboard_eventos_store(
    body: EventoUpsertRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await create_evento(session, ctx.workspace.id, body, base_id=ctx.base.id)
    await session.commit()
    return res


@router.put("/dashboard/eventos/update/{evento_id}", summary="Atualiza evento (Gestor)")
async def dashboard_eventos_update(
    evento_id: uuid.UUID,
    body: EventoUpsertRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await update_evento(session, ctx.workspace.id, evento_id, body)
    await session.commit()
    return res


@router.delete("/dashboard/eventos/{evento_id}", summary="Exclui evento (Gestor)")
async def dashboard_eventos_delete(
    evento_id: uuid.UUID,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    res = await delete_evento(session, ctx.workspace.id, evento_id)
    await session.commit()
    return res


@router.get("/dashboard/presenca", summary="Listas de presença e eventos para gestão")
async def dashboard_presenca_index(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await list_presencas_admin(session, ctx.workspace.id, base_id=ctx.base.id)
    await session.commit()
    return res


@router.post("/dashboard/presenca/store", status_code=status.HTTP_201_CREATED, summary="Cria lista de presença (Gestor)")
async def dashboard_presenca_store(
    body: PresencaCreateRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await create_presenca(session, ctx.workspace.id, body)
    await session.commit()
    return res


@router.put("/dashboard/presenca/{presenca_ref}/reopen", summary="Reabre lista de presença")
async def dashboard_presenca_reopen(
    presenca_ref: str,
    body: PresencaReopenRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    res = await reopen_presenca(session, ctx.workspace.id, presenca_ref, body)
    await session.commit()
    return res


@router.put("/dashboard/presenca/{presenca_ref}/close", summary="Fecha lista de presença")
async def dashboard_presenca_close(
    presenca_ref: str,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    res = await close_presenca(session, ctx.workspace.id, presenca_ref)
    await session.commit()
    return res


@router.post("/dashboard/presenca/{presenca_ref}/gerar-data", summary="Gera ocorrência para data específica")
async def dashboard_presenca_generate_occurrence(
    presenca_ref: str,
    body: PresencaGenerateOccurrenceRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    res = await generate_recurring_occurrence(session, ctx.workspace.id, presenca_ref, body)
    await session.commit()
    return res


@router.put("/dashboard/presenca/{presenca_ref}/recorrencia", summary="Atualiza regra fixa recorrente")
async def dashboard_presenca_update_recurring(
    presenca_ref: str,
    body: PresencaRecurringUpdateRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    res = await update_recurring_presence(session, ctx.workspace.id, presenca_ref, body)
    await session.commit()
    return res


@router.post("/dashboard/presenca/manualstore", summary="Confirma presenças manualmente em lote (Gestor)")
async def dashboard_presenca_manual_store(
    body: PresencaManualStoreRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    res = await manual_store_presence(session, ctx.workspace.id, body)
    await session.commit()
    return res


@router.get("/dashboard/presenca/presencelist/{presenca_ref}", summary="Lista confirmados de uma presença")
async def dashboard_presenca_list(
    presenca_ref: str,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await get_presence_list(session, ctx.workspace.id, presenca_ref)
    await session.commit()
    return res


@router.get("/dashboard/presenca/usuarios-opcoes", summary="Opções de legendários para lançamento manual")
async def dashboard_presenca_selectable_users(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[dict[str, Any]]:
    return await selectable_presence_users(session, ctx.workspace.id)


@router.delete("/dashboard/presenca/usuario/{record_id}", summary="Remove confirmação individual")
async def dashboard_presenca_usuario_delete(
    record_id: uuid.UUID,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await delete_presence_person(session, ctx.workspace.id, record_id)
    await session.commit()
    return res


@router.get("/dashboard/presenca/{presenca_ref}/relatorio-pdf", summary="Gera PDF da lista de presença")
async def dashboard_presenca_report_pdf(
    presenca_ref: str,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    pres = await resolve_presenca_by_ref(session, ctx.workspace.id, presenca_ref)
    ev = (
        await session.execute(select(LegendarioEvento).where(LegendarioEvento.id == pres.evento_id))
    ).scalar_one_or_none()
    eff = await resolve_effective_active_presence(session, pres, ev)
    cidade = (
        (await session.execute(select(LegendarioCidade).where(LegendarioCidade.id == ev.cidade_id))).scalar_one_or_none()
        if ev and ev.cidade_id
        else None
    )

    rows = (
        await session.execute(
            select(LegendarioPresencaPessoa, PessoasPerson, LegendarioProfile)
            .join(PessoasPerson, PessoasPerson.id == LegendarioPresencaPessoa.person_id)
            .outerjoin(
                LegendarioProfile,
                (LegendarioProfile.person_id == PessoasPerson.id)
                & (LegendarioProfile.workspace_id == ctx.workspace.id),
            )
            .where(
                LegendarioPresencaPessoa.workspace_id == ctx.workspace.id,
                LegendarioPresencaPessoa.presenca_id == pres.id,
            )
            .order_by(PessoasPerson.name.asc())
        )
    ).all()

    tops_map = {
        e.id: e
        for e in (
            await session.execute(select(LegendarioEvento).where(LegendarioEvento.workspace_id == ctx.workspace.id))
        ).scalars().all()
    }

    participantes: list[dict[str, Any]] = []
    for pu, person, profile in rows:
        num = digits_only(profile.numero_id) if profile and profile.numero_id else ""
        top_ev = tops_map.get(profile.evento_top_id) if profile and profile.evento_top_id else None
        mun = person.addr_city or ""
        uf = (person.addr_state or "").upper()
        cidade_uf = f"{mun}/{uf}" if mun and uf else (mun or "—")
        conf_dt = ensure_tz(pu.created_at)
        participantes.append(
            {
                "numero_lgnd": f"#{num}" if num else "Sem Nº",
                "possui_numero": bool(num),
                "top": format_top_label(top_ev, short=True) or "—",
                "nome": person.name,
                "telefone": format_br_phone_display(person.ct_mobile_phone) or "—",
                "cidade_uf": cidade_uf,
                "igreja": (profile.igreja if profile and profile.igreja else None) or "—",
                "confirmado_em": conf_dt.astimezone(SAO_PAULO_TZ).strftime("%d/%m/%Y %H:%M") if conf_dt else "—",
            }
        )

    dt_ini = ensure_tz(ev.data_inicio or ev.data_evento) if ev else None
    dt_fim = ensure_tz(ev.data_fim) if ev else None
    periodo = (
        f"{dt_ini.astimezone(SAO_PAULO_TZ).strftime('%d/%m/%Y %H:%M')}"
        + (f" até {dt_fim.astimezone(SAO_PAULO_TZ).strftime('%d/%m/%Y %H:%M')}" if dt_fim else "")
        if dt_ini
        else "—"
    )
    local_parts = [p for p in [ev.local if ev else None, f"{cidade.nome}/{cidade.uf}" if cidade else None] if p]
    ref_display = str(pres.legacy_id) if pres.legacy_id else str(pres.id)[:8].upper()
    pdf_bytes = generate_presence_report_pdf(
        presenca_ref=ref_display,
        status_label="Ativa" if eff is not None else "Encerrada / Inativa",
        descricao=pres.observacoes or "—",
        evento_nome=ev.nome if ev else "EVENTO BORA LEGENDÁRIO",
        evento_tipo_label=ev.tipo if ev else "generico",
        periodo_evento=periodo,
        local_cidade=" • ".join(local_parts) or "—",
        emitido_por=ctx.person.name,
        participantes=participantes,
    )
    await session.commit()
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="relatorio-presenca-{ref_display}.pdf"'},
    )


@router.delete("/dashboard/presenca/{presenca_ref}", summary="Exclui lista de presença sem vínculos")
async def dashboard_presenca_delete(
    presenca_ref: str,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    res = await delete_presenca(session, ctx.workspace.id, presenca_ref)
    await session.commit()
    return res


# ---------------------------------------------------------------------------
# Servos, Legendários (Gestão), Galeria, Igrejas, Formulários, Relatórios, Config
# ---------------------------------------------------------------------------


@router.get("/dashboard/servos", summary="Lista servos, setores e resumo")
async def dashboard_servos_index(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await build_servos_dashboard_payload(session, ctx.workspace.id, base_id=ctx.base.id)


@router.post("/dashboard/servos", status_code=status.HTTP_201_CREATED, summary="Registra atuação de Servo")
async def dashboard_servos_store(
    body: ServoUpsertRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await create_servo(session, ctx, body)
    await session.commit()
    return res


@router.put("/dashboard/servos/{servo_id}", summary="Atualiza atuação de Servo")
async def dashboard_servos_update(
    servo_id: uuid.UUID,
    body: ServoUpdateRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await update_servo(session, ctx.workspace.id, servo_id, body)
    await session.commit()
    return res


@router.delete("/dashboard/servos/{servo_id}", summary="Remove atuação de Servo")
async def dashboard_servos_delete(
    servo_id: uuid.UUID,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await delete_servo(session, ctx.workspace.id, servo_id)
    await session.commit()
    return res


@router.get("/dashboard/legendarios", summary="Lista todos os Legendários/Senderistas")
async def dashboard_legendarios_index(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await list_legendarios_admin(session, ctx.workspace.id, base_id=ctx.base.id)


@router.get("/dashboard/legendarios/{legendario_ref}/details", summary="Detalhes completos de Legendário")
async def dashboard_legendarios_details(
    legendario_ref: str,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await get_legendario_details(session, ctx.workspace.id, legendario_ref)
    await session.commit()
    return res


@router.post("/dashboard/legendarios/store", status_code=status.HTTP_201_CREATED, summary="Cria Legendário (Gestor)")
async def dashboard_legendarios_store(
    body: LegendarioAdminUpsertRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await create_legendario_admin(session, ctx.workspace.id, body, base_id=ctx.base.id)
    await session.commit()
    return res


@router.put("/dashboard/legendarios/update/{legendario_ref}", summary="Atualiza Legendário (Gestor)")
async def dashboard_legendarios_update(
    legendario_ref: str,
    body: LegendarioAdminUpsertRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await update_legendario_admin(session, ctx, legendario_ref, body)
    await session.commit()
    return res


@router.delete("/dashboard/legendarios/{legendario_ref}", summary="Remove (soft-delete) Legendário (Gestor)")
async def dashboard_legendarios_delete(
    legendario_ref: str,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    res = await delete_legendario_admin(session, ctx, legendario_ref)
    await session.commit()
    return res


@router.post("/dashboard/legendarios/{legendario_ref}/desvincular-google", summary="Desvincula conta Google")
async def dashboard_legendarios_unlink_google(
    legendario_ref: str,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await unlink_google_admin(session, ctx, legendario_ref)
    await session.commit()
    return res


@router.get("/dashboard/galeria-imagens", summary="Lista imagens da galeria no Storage")
async def dashboard_galeria_index(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return {"imagens": await list_galeria_imagens(session, ctx.workspace.id)}


@router.post("/dashboard/galeria-imagens", status_code=status.HTTP_201_CREATED, summary="Upload de imagem na galeria")
async def dashboard_galeria_store(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
    imagem: UploadFile = File(...),
    title: str | None = Form(default=None),
    description: str | None = Form(default=None),
) -> dict[str, Any]:
    data = await imagem.read()
    res = await upload_galeria_imagem(
        session,
        ctx.workspace.id,
        ctx.user.id,
        filename=imagem.filename or "imagem.png",
        content_type=imagem.content_type or "image/png",
        data=data,
        title=title,
        description=description,
    )
    await session.commit()
    return res


@router.put("/dashboard/galeria-imagens/{file_id}", summary="Atualiza metadados da imagem")
async def dashboard_galeria_update(
    file_id: uuid.UUID,
    body: GaleriaItemUpdateRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await update_galeria_imagem(session, ctx.workspace.id, file_id, body)
    await session.commit()
    return res


@router.delete("/dashboard/galeria-imagens/{file_id}", summary="Remove imagem da galeria")
async def dashboard_galeria_delete(
    file_id: uuid.UUID,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await delete_galeria_imagem(
        session, ctx.workspace.id, file_id, ctx.member, ctx.user.id, user=ctx.user
    )
    await session.commit()
    return res


@router.get("/dashboard/galeria-imagens/{file_id}/download", summary="Download direto da imagem da galeria")
async def dashboard_galeria_download(
    file_id: uuid.UUID,
    request: Request,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Any:
    stored = await get_galeria_file_download(session, ctx.workspace.id, file_id)
    return build_efficient_file_response(request=request, file=stored, disposition="inline")


@router.get("/dashboard/igrejas/usuarios-opcoes", summary="Opções de legendários para vínculo em Igreja")
async def dashboard_igrejas_users(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[dict[str, Any]]:
    return await selectable_presence_users(session, ctx.workspace.id)


@router.get("/dashboard/igrejas/{igreja_id}/legendarios", summary="Lista legendários vinculados à Igreja")
async def dashboard_igreja_legendarios(
    igreja_id: uuid.UUID,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await list_igreja_legendarios(session, ctx.workspace.id, igreja_id)


@router.post("/dashboard/igrejas/{igreja_id}/legendarios", summary="Vincula legendários à Igreja")
async def dashboard_igreja_attach(
    igreja_id: uuid.UUID,
    body: IgrejaAttachLegendariosRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await attach_igreja_legendarios(session, ctx.workspace.id, igreja_id, body.users)
    await session.commit()
    return res


@router.delete("/dashboard/igrejas/{igreja_id}/legendarios/{person_id}", summary="Desvincula legendário da Igreja")
async def dashboard_igreja_detach(
    igreja_id: uuid.UUID,
    person_id: uuid.UUID,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await detach_igreja_legendario(session, ctx.workspace.id, igreja_id, person_id)
    await session.commit()
    return res


@router.get("/dashboard/formularios", summary="Lista formulários externos (Gestor)")
async def dashboard_formularios_index(
    request: Request,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await list_formularios(session, ctx.workspace.id, str(request.base_url), base_id=ctx.base.id)


@router.post("/dashboard/formularios", status_code=status.HTTP_201_CREATED, summary="Cria formulário externo (Gestor)")
async def dashboard_formularios_store(
    request: Request,
    body: FormularioCreateRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await create_formulario(session, ctx.workspace.id, body, str(request.base_url), base_id=ctx.base.id)
    await session.commit()
    return res


@router.put("/dashboard/formularios/{formulario_id}/reopen", summary="Abre/reabre formulário")
async def dashboard_formularios_reopen(
    formulario_id: uuid.UUID,
    body: FormularioReopenRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    res = await reopen_formulario(session, ctx.workspace.id, formulario_id, body)
    await session.commit()
    return res


@router.put("/dashboard/formularios/{formulario_id}/close", summary="Fecha formulário")
async def dashboard_formularios_close(
    formulario_id: uuid.UUID,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    res = await close_formulario(session, ctx.workspace.id, formulario_id)
    await session.commit()
    return res


@router.put("/dashboard/formularios/{formulario_id}/slug", summary="Atualiza slug do formulário")
async def dashboard_formularios_slug(
    formulario_id: uuid.UUID,
    body: FormularioSlugUpdateRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    res = await update_formulario_slug(session, ctx.workspace.id, formulario_id, body)
    await session.commit()
    return res


@router.get("/dashboard/formularios/{formulario_id}/respostas", summary="Lista respostas de formulário")
async def dashboard_formularios_respostas(
    formulario_id: uuid.UUID,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[dict[str, Any]]:
    return await list_formulario_respostas(session, ctx.workspace.id, formulario_id)


@router.delete(
    "/dashboard/formularios/{formulario_id}/respostas/{resposta_id}",
    summary="Exclui resposta de formulário",
)
async def dashboard_formularios_delete_resposta(
    formulario_id: uuid.UUID,
    resposta_id: uuid.UUID,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    res = await delete_formulario_resposta(session, ctx.workspace.id, formulario_id, resposta_id)
    await session.commit()
    return res


@router.get("/dashboard/acompanhamento", summary="Indicadores de acompanhamento (alias)")
async def dashboard_acompanhamento(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await get_followup_reports(session, ctx)


@router.get("/dashboard/relatorios", summary="Relatórios e KPIs gerais")
async def dashboard_relatorios(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await get_followup_reports(session, ctx)


@router.get("/dashboard/relatorios/por-igreja/pdf", summary="Gera PDF do Relatório por Igreja")
async def dashboard_relatorios_por_igreja_pdf(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_manager)],
    session: Annotated[AsyncSession, Depends(get_db)],
    escopo: str = Query(default="todos"),
    municipio: str = Query(default=""),
    igreja_id: str = Query(default=""),
    q: str = Query(default=""),
) -> Response:
    relatorio = await build_churches_report_data(
        session,
        ctx.workspace.id,
        base_id=ctx.base.id,
        escopo=escopo,
        municipio=municipio,
        igreja_id=igreja_id,
        q=q,
    )
    pdf_bytes = generate_churches_report_pdf(relatorio=relatorio, emitido_por=ctx.person.name)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="relatorio-por-igreja.pdf"'},
    )


# ---------------------------------------------------------------------------
# Configurações Exclusivas do Administrador
# ---------------------------------------------------------------------------


@router.get("/dashboard/configuracoes", summary="Configurações gerais (Admin)")
async def dashboard_configuracoes_index(
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await get_configuracoes_payload(session, ctx.workspace.id, base_id=ctx.base.id)


@router.put("/dashboard/configuracoes/modulos", summary="Ativa/desativa módulos do painel (Admin)")
async def dashboard_configuracoes_modulos(
    body: DashboardModulesUpdateRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await update_dashboard_modules_visibility(
        session, ctx.workspace.id, body.modules, base_id=ctx.base.id
    )
    await session.commit()
    return res


@router.post("/dashboard/configuracoes/igrejas", status_code=status.HTTP_201_CREATED, summary="Cria Igreja (Admin)")
async def dashboard_configuracoes_igrejas_store(
    body: IgrejaCreateRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await create_igreja(session, ctx.workspace.id, body)
    await session.commit()
    return res


@router.post("/dashboard/configuracoes/igrejas/mesclar", summary="Mescla Igrejas duplicadas (Admin)")
async def dashboard_configuracoes_igrejas_merge(
    body: IgrejaMergeRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await merge_igrejas(session, ctx.workspace.id, body)
    await session.commit()
    return res


@router.put("/dashboard/configuracoes/igrejas/{igreja_id}", summary="Atualiza Igreja (Admin)")
async def dashboard_configuracoes_igrejas_update(
    igreja_id: uuid.UUID,
    body: IgrejaUpdateRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await update_igreja(session, ctx.workspace.id, igreja_id, body)
    await session.commit()
    return res


@router.delete("/dashboard/configuracoes/igrejas/{igreja_id}", summary="Exclui Igreja sem vínculos (Admin)")
async def dashboard_configuracoes_igrejas_delete(
    igreja_id: uuid.UUID,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await delete_igreja(session, ctx.workspace.id, igreja_id)
    await session.commit()
    return res


@router.post("/dashboard/configuracoes/setores", status_code=status.HTTP_201_CREATED, summary="Cria Setor (Admin)")
async def dashboard_configuracoes_setores_store(
    body: SetorCreateRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await create_setor(session, ctx.workspace.id, body)
    await session.commit()
    return res


@router.post("/dashboard/configuracoes/setores/mesclar", summary="Mescla Setores duplicados (Admin)")
async def dashboard_configuracoes_setores_merge(
    body: SetorMergeRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await merge_setores(session, ctx.workspace.id, body)
    await session.commit()
    return res


@router.put("/dashboard/configuracoes/setores/{setor_id}", summary="Atualiza Setor (Admin)")
async def dashboard_configuracoes_setores_update(
    setor_id: uuid.UUID,
    body: SetorUpdateRequest,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await update_setor(session, ctx.workspace.id, setor_id, body)
    await session.commit()
    return res


@router.delete("/dashboard/configuracoes/setores/{setor_id}", summary="Exclui Setor sem vínculos (Admin)")
async def dashboard_configuracoes_setores_delete(
    setor_id: uuid.UUID,
    ctx: Annotated[LegendarioActorContext, Depends(require_legendario_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    res = await delete_setor(session, ctx.workspace.id, setor_id)
    await session.commit()
    return res
