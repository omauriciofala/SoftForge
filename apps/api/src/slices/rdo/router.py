from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.ratelimit import check_rate_limit
from src.slices.auth.cookies import clear_auth_cookies, set_auth_cookies
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.auth.schemas import TokenResponse
from src.slices.rdo.auth_service import get_rdo_me, get_rdo_prestador_me, login_rdo
from src.slices.rdo.cadastros_service import (
    add_pessoa_grupo,
    create_kit_fusao,
    create_kit_lancamento,
    create_lote_cabo,
    create_material_grade,
    create_material_mestre,
    create_obra,
    create_pessoa,
    create_servico_grade,
    create_servico_mestre,
    create_tipo_cabo,
    create_usuario,
    delete_kit_fusao,
    delete_kit_lancamento,
    delete_lote_cabo,
    delete_material_grade,
    delete_material_mestre,
    delete_obra,
    delete_servico_grade,
    delete_servico_mestre,
    delete_tipo_cabo,
    list_kits_fusao,
    list_kits_lancamento,
    list_lotes_cabo,
    list_materiais_grade,
    list_materiais_mestre,
    list_obras,
    list_pessoas,
    list_servicos_grade,
    list_servicos_mestre,
    list_tipos_cabo,
    list_usuarios,
    list_whatsapp_grupos,
    remove_pessoa_grupo,
    replace_servico_grade_materiais,
    update_kit_fusao,
    update_kit_lancamento,
    update_lote_cabo,
    update_material_grade,
    update_material_mestre,
    update_obra,
    update_pessoa,
    update_servico_grade,
    update_servico_mestre,
    update_tipo_cabo,
    update_usuario,
)
from src.slices.rdo.cgm_service import (
    create_cgm_painel_item,
    create_documento_fiscal,
    delete_documento_fiscal,
    list_cgm_painel,
    list_documentos_fiscais,
    list_movimentacoes,
    parse_documento_cgm,
    update_cgm_painel_item,
)
from src.slices.rdo.deps import (
    RdoActorContext,
    require_rdo_admin,
    require_rdo_prestador_or_staff,
    require_rdo_staff,
)
from src.slices.rdo.diario_service import (
    create_mensal,
    get_diario,
    list_diarios,
    list_dias_com_registro,
    list_mensais,
    recalcular_diario,
    upsert_diario,
)
from src.slices.rdo.excel_exporter import exportar_diario_excel
from src.slices.rdo.fotos_service import (
    atualizar_evidencia,
    atualizar_fotos_lote,
    auto_organizar_fotos_obra,
    listar_fotos_obra,
    obter_midia_evidencia,
    previa_relatorio_fotografico,
    reordenar_fotos_obra,
    upload_foto_obra,
)
from src.slices.rdo.mesa_service import (
    aprovar_elemento_mesa,
    atualizar_elemento_mesa,
    calcular_relatorio_financeiro_mesa,
    criar_elemento_mesa,
    deletar_elemento_mesa,
    exportar_elementos_pendentes_txt,
    importar_elementos_lote,
    listar_elementos_mesa,
    listar_pendencias_mesa,
    listar_servicos_executados_mesa,
    obter_detalhes_elemento_mesa,
    obter_erp_overview,
    reprovar_elemento_mesa,
)
from src.slices.rdo.pdf_exporter import (
    gerar_pdf_mesa_recusados,
    gerar_pdf_mesa_servicos,
    gerar_pdf_relatorio_financeiro,
    gerar_pdf_relatorio_fotografico,
)
from src.slices.rdo.prestador_service import (
    atualizar_evidencia_prestador,
    listar_evidencias_prestador,
    upload_evidencia_prestador,
)
from src.slices.rdo.schemas import (
    RdoAuthResponse,
    RdoDeleteResponse,
    RdoDiarioDetailRead,
    RdoDiarioListItem,
    RdoDiarioUpsertRequest,
    RdoDiasComRegistroRead,
    RdoDocumentoFiscalCreate,
    RdoDocumentoFiscalRead,
    RdoEvidenciaUpdateRequest,
    RdoFotosAutoOrganizarRequest,
    RdoFotosLoteRequest,
    RdoFotosReordenarRequest,
    RdoKitFusaoCreate,
    RdoKitFusaoRead,
    RdoKitFusaoUpdate,
    RdoKitLancamentoCreate,
    RdoKitLancamentoRead,
    RdoKitLancamentoUpdate,
    RdoLoginRequest,
    RdoLoteCaboCreate,
    RdoLoteCaboRead,
    RdoLoteCaboUpdate,
    RdoMaterialGradeCreate,
    RdoMaterialGradeRead,
    RdoMaterialGradeUpdate,
    RdoMaterialMestreCreate,
    RdoMaterialMestreRead,
    RdoMaterialMestreUpdate,
    RdoMensalCreate,
    RdoMensalRead,
    RdoMeResponse,
    RdoMesaElementoAprovarRequest,
    RdoMesaElementoCreate,
    RdoMesaElementoReprovarRequest,
    RdoMesaElementosLoteRequest,
    RdoMesaElementoUpdate,
    RdoMovimentacaoRead,
    RdoObraCreate,
    RdoObraRead,
    RdoObraUpdate,
    RdoPainelItemCreate,
    RdoPainelItemRead,
    RdoPainelItemUpdate,
    RdoParseDocumentoResponse,
    RdoPessoaCreate,
    RdoPessoaGrupoCreate,
    RdoPessoaGrupoItem,
    RdoPessoaRead,
    RdoPessoaUpdate,
    RdoPrestadorEvidenciaUpdateRequest,
    RdoPrestadorMeResponse,
    RdoRelatorioFotograficoPdfRequest,
    RdoRelatorioFotograficoPreviaRequest,
    RdoServicoGradeCreate,
    RdoServicoGradeMateriaisUpdate,
    RdoServicoGradeRead,
    RdoServicoGradeUpdate,
    RdoServicoMestreCreate,
    RdoServicoMestreRead,
    RdoServicoMestreUpdate,
    RdoSincronizarWhatsappRequest,
    RdoTipoCaboCreate,
    RdoTipoCaboRead,
    RdoTipoCaboUpdate,
    RdoUsuarioCreate,
    RdoUsuarioRead,
    RdoUsuarioUpdate,
    RdoWhatsappGrupoOption,
)
from src.slices.rdo.whatsapp_ingest import sincronizar_whatsapp_obra

router = APIRouter(prefix="/rdo", tags=["RDO"])


@router.get("/health", summary="Healthcheck da fatia RDO")
async def rdo_health() -> dict[str, str]:
    """Verifica se a fatia vertical RDO está montada e operacional."""
    return {"status": "ok", "slice": "rdo"}


@router.post(
    "/auth/login",
    response_model=RdoAuthResponse,
    summary="Login unificado RDO (e-mail, login_alias ou telefone BR)",
    dependencies=[
        Depends(check_rate_limit(requests=20, window_seconds=60, by="ip", action="rdo_login"))
    ],
)
async def rdo_auth_login(
    body: RdoLoginRequest,
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoAuthResponse:
    result = await login_rdo(session, body)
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
    "/auth/me",
    response_model=RdoMeResponse,
    summary="Dados do usuário autenticado no módulo RDO (Staff ou Prestador Zero-Member)",
)
async def rdo_auth_me(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    workspace_slug: str | None = Query(default=None),
) -> RdoMeResponse:
    return await get_rdo_me(session, current_user, workspace_slug=workspace_slug)


@router.post("/auth/logout", summary="Encerra sessão limpando cookies HttpOnly")
async def rdo_auth_logout(request: Request, response: Response) -> dict[str, str]:
    clear_auth_cookies(response, request)
    return {"message": "Sessão encerrada com sucesso."}


@router.get(
    "/prestador/me",
    response_model=RdoPrestadorMeResponse,
    summary="Dados do prestador autenticado e suas obras vinculadas",
)
async def rdo_prestador_me(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_prestador_or_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoPrestadorMeResponse:
    return await get_rdo_prestador_me(session, ctx)


@router.get(
    "/admin/status",
    summary="Status administrativo da fatia RDO (exclusivo admin)",
)
async def rdo_admin_status(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
) -> dict[str, Any]:
    return {
        "status": "ok",
        "workspace_id": str(ctx.workspace.id),
        "workspace_slug": ctx.workspace.slug,
        "perfil": ctx.perfil,
    }


# =============================================================================
# OBRAS
# =============================================================================


@router.get(
    "/obras",
    response_model=list[RdoObraRead],
    summary="Lista obras do workspace com contadores reais e meses disponíveis",
)
async def rdo_list_obras(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    ativa: bool | None = Query(default=None),
) -> list[RdoObraRead]:
    return await list_obras(session, ctx.workspace.id, ativa=ativa)


@router.post(
    "/obras",
    response_model=RdoObraRead,
    status_code=status.HTTP_201_CREATED,
    summary="Cria uma nova obra RDO",
)
async def rdo_create_obra(
    body: RdoObraCreate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoObraRead:
    result = await create_obra(session, ctx.workspace.id, body)
    await session.commit()
    return result


@router.put(
    "/obras/{obra_id}",
    response_model=RdoObraRead,
    summary="Atualiza os dados de uma obra RDO",
)
async def rdo_update_obra(
    obra_id: uuid.UUID,
    body: RdoObraUpdate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoObraRead:
    result = await update_obra(session, ctx.workspace.id, obra_id, body)
    await session.commit()
    return result


@router.delete(
    "/obras/{obra_id}",
    response_model=RdoDeleteResponse,
    summary="Desativa uma obra RDO (ativa=False)",
)
async def rdo_delete_obra(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoDeleteResponse:
    result = await delete_obra(session, ctx.workspace.id, obra_id)
    await session.commit()
    return result


# =============================================================================
# CADASTROS MESTRES — MATERIAIS MESTRE
# =============================================================================


@router.get(
    "/cadastros/materiais-mestre",
    response_model=list[RdoMaterialMestreRead],
    summary="Lista catálogo mestre universal de materiais SAP",
)
async def rdo_list_materiais_mestre(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    q: str | None = Query(default=None),
    ativo: bool | None = Query(default=None),
) -> list[RdoMaterialMestreRead]:
    return await list_materiais_mestre(session, ctx.workspace.id, q=q, ativo=ativo)


@router.post(
    "/cadastros/materiais-mestre",
    response_model=RdoMaterialMestreRead,
    status_code=status.HTTP_201_CREATED,
    summary="Cria material mestre SAP",
)
async def rdo_create_material_mestre(
    body: RdoMaterialMestreCreate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoMaterialMestreRead:
    result = await create_material_mestre(session, ctx.workspace.id, body)
    await session.commit()
    return result


@router.put(
    "/cadastros/materiais-mestre/{item_id}",
    response_model=RdoMaterialMestreRead,
    summary="Atualiza material mestre SAP",
)
async def rdo_update_material_mestre(
    item_id: uuid.UUID,
    body: RdoMaterialMestreUpdate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoMaterialMestreRead:
    result = await update_material_mestre(session, ctx.workspace.id, item_id, body)
    await session.commit()
    return result


@router.delete(
    "/cadastros/materiais-mestre/{item_id}",
    response_model=RdoDeleteResponse,
    summary="Remove material mestre SAP",
)
async def rdo_delete_material_mestre(
    item_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoDeleteResponse:
    result = await delete_material_mestre(session, ctx.workspace.id, item_id)
    await session.commit()
    return result


# =============================================================================
# CADASTROS MESTRES — SERVIÇOS MESTRE LPU
# =============================================================================


@router.get(
    "/cadastros/servicos-mestre",
    response_model=list[RdoServicoMestreRead],
    summary="Lista catálogo mestre universal de serviços LPU",
)
async def rdo_list_servicos_mestre(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    q: str | None = Query(default=None),
    ativo: bool | None = Query(default=None),
) -> list[RdoServicoMestreRead]:
    return await list_servicos_mestre(session, ctx.workspace.id, q=q, ativo=ativo)


@router.post(
    "/cadastros/servicos-mestre",
    response_model=RdoServicoMestreRead,
    status_code=status.HTTP_201_CREATED,
    summary="Cria serviço mestre LPU",
)
async def rdo_create_servico_mestre(
    body: RdoServicoMestreCreate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoServicoMestreRead:
    result = await create_servico_mestre(session, ctx.workspace.id, body)
    await session.commit()
    return result


@router.put(
    "/cadastros/servicos-mestre/{item_id}",
    response_model=RdoServicoMestreRead,
    summary="Atualiza serviço mestre LPU",
)
async def rdo_update_servico_mestre(
    item_id: uuid.UUID,
    body: RdoServicoMestreUpdate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoServicoMestreRead:
    result = await update_servico_mestre(session, ctx.workspace.id, item_id, body)
    await session.commit()
    return result


@router.delete(
    "/cadastros/servicos-mestre/{item_id}",
    response_model=RdoDeleteResponse,
    summary="Remove serviço mestre LPU",
)
async def rdo_delete_servico_mestre(
    item_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoDeleteResponse:
    result = await delete_servico_mestre(session, ctx.workspace.id, item_id)
    await session.commit()
    return result


# =============================================================================
# CADASTROS MESTRES — GRADES (MATERIAIS E SERVIÇOS)
# =============================================================================


@router.get(
    "/cadastros/materiais-grade",
    response_model=list[RdoMaterialGradeRead],
    summary="Lista grade de materiais da planilha RDO",
)
async def rdo_list_materiais_grade(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    tipo: str | None = Query(default=None),
    ativo: bool | None = Query(default=None),
) -> list[RdoMaterialGradeRead]:
    return await list_materiais_grade(session, ctx.workspace.id, tipo=tipo, ativo=ativo)


@router.post(
    "/cadastros/materiais-grade",
    response_model=RdoMaterialGradeRead,
    status_code=status.HTTP_201_CREATED,
    summary="Cria item na grade de materiais RDO",
)
async def rdo_create_material_grade(
    body: RdoMaterialGradeCreate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoMaterialGradeRead:
    result = await create_material_grade(session, ctx.workspace.id, body)
    await session.commit()
    return result


@router.put(
    "/cadastros/materiais-grade/{item_id}",
    response_model=RdoMaterialGradeRead,
    summary="Atualiza item da grade de materiais RDO",
)
async def rdo_update_material_grade(
    item_id: uuid.UUID,
    body: RdoMaterialGradeUpdate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoMaterialGradeRead:
    result = await update_material_grade(session, ctx.workspace.id, item_id, body)
    await session.commit()
    return result


@router.delete(
    "/cadastros/materiais-grade/{item_id}",
    response_model=RdoDeleteResponse,
    summary="Remove item da grade de materiais RDO",
)
async def rdo_delete_material_grade(
    item_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoDeleteResponse:
    result = await delete_material_grade(session, ctx.workspace.id, item_id)
    await session.commit()
    return result


@router.get(
    "/cadastros/servicos-grade",
    response_model=list[RdoServicoGradeRead],
    summary="Lista grade de serviços da planilha RDO com materiais vinculados",
)
async def rdo_list_servicos_grade(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    tipo: str | None = Query(default=None),
    ativo: bool | None = Query(default=None),
) -> list[RdoServicoGradeRead]:
    return await list_servicos_grade(session, ctx.workspace.id, tipo=tipo, ativo=ativo)


@router.post(
    "/cadastros/servicos-grade",
    response_model=RdoServicoGradeRead,
    status_code=status.HTTP_201_CREATED,
    summary="Cria item na grade de serviços RDO",
)
async def rdo_create_servico_grade(
    body: RdoServicoGradeCreate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoServicoGradeRead:
    result = await create_servico_grade(session, ctx.workspace.id, body)
    await session.commit()
    return result


@router.put(
    "/cadastros/servicos-grade/{item_id}",
    response_model=RdoServicoGradeRead,
    summary="Atualiza item da grade de serviços RDO",
)
async def rdo_update_servico_grade(
    item_id: uuid.UUID,
    body: RdoServicoGradeUpdate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoServicoGradeRead:
    result = await update_servico_grade(session, ctx.workspace.id, item_id, body)
    await session.commit()
    return result


@router.put(
    "/cadastros/servicos-grade/{item_id}/materiais",
    response_model=RdoServicoGradeRead,
    summary="Reconcilia in-place os materiais vinculados a um serviço da grade",
)
async def rdo_replace_servico_grade_materiais(
    item_id: uuid.UUID,
    body: RdoServicoGradeMateriaisUpdate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoServicoGradeRead:
    result = await replace_servico_grade_materiais(session, ctx.workspace.id, item_id, body.materiais)
    await session.commit()
    return result


@router.delete(
    "/cadastros/servicos-grade/{item_id}",
    response_model=RdoDeleteResponse,
    summary="Remove item da grade de serviços RDO",
)
async def rdo_delete_servico_grade(
    item_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoDeleteResponse:
    result = await delete_servico_grade(session, ctx.workspace.id, item_id)
    await session.commit()
    return result


# =============================================================================
# CADASTROS MESTRES — PESSOAS / PRESTADORES & GRUPOS WHATSAPP
# =============================================================================


@router.get(
    "/cadastros/pessoas",
    response_model=list[RdoPessoaRead],
    summary="Lista prestadores RDO (tarifas sensíveis visíveis apenas para admin)",
)
async def rdo_list_pessoas(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    q: str | None = Query(default=None),
    ativo: bool | None = Query(default=None),
) -> list[RdoPessoaRead]:
    return await list_pessoas(session, ctx, q=q, ativo=ativo)


@router.post(
    "/cadastros/pessoas",
    response_model=RdoPessoaRead,
    status_code=status.HTTP_201_CREATED,
    summary="Cria ou reconcilia prestador RDO (Zero-Member + PessoasPerson + PRESTADORES RDO)",
)
async def rdo_create_pessoa(
    body: RdoPessoaCreate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoPessoaRead:
    result = await create_pessoa(session, ctx.workspace.id, body)
    await session.commit()
    return result


@router.put(
    "/cadastros/pessoas/{profile_id}",
    response_model=RdoPessoaRead,
    summary="Atualiza prestador RDO (preserva tarifas omitidas, limpa com null, troca senha)",
)
async def rdo_update_pessoa(
    profile_id: uuid.UUID,
    body: RdoPessoaUpdate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoPessoaRead:
    result = await update_pessoa(session, ctx.workspace.id, profile_id, body)
    await session.commit()
    return result


@router.post(
    "/cadastros/pessoas/{profile_id}/grupos",
    response_model=RdoPessoaGrupoItem,
    status_code=status.HTTP_201_CREATED,
    summary="Vincula grupo WhatsApp a um prestador por obra e seção",
)
async def rdo_add_pessoa_grupo(
    profile_id: uuid.UUID,
    body: RdoPessoaGrupoCreate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoPessoaGrupoItem:
    result = await add_pessoa_grupo(session, ctx.workspace.id, profile_id, body)
    await session.commit()
    return result


@router.delete(
    "/cadastros/pessoas/{profile_id}/grupos/{grupo_id}",
    response_model=RdoDeleteResponse,
    summary="Remove vínculo de grupo WhatsApp de um prestador",
)
async def rdo_remove_pessoa_grupo(
    profile_id: uuid.UUID,
    grupo_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoDeleteResponse:
    result = await remove_pessoa_grupo(session, ctx.workspace.id, profile_id, grupo_id)
    await session.commit()
    return result


@router.get(
    "/cadastros/whatsapp-grupos",
    response_model=list[RdoWhatsappGrupoOption],
    summary="Consulta somente-leitura de grupos WhatsApp (@g.us) no workspace",
)
async def rdo_list_whatsapp_grupos(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[RdoWhatsappGrupoOption]:
    return await list_whatsapp_grupos(session, ctx.workspace.id)


# =============================================================================
# CADASTROS MESTRES — CABOS E LOTES (BOBINAS)
# =============================================================================


@router.get(
    "/cadastros/tipos-cabo",
    response_model=list[RdoTipoCaboRead],
    summary="Lista tipos de cabo óptico com materiais vinculados",
)
async def rdo_list_tipos_cabo(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    ativo: bool | None = Query(default=None),
) -> list[RdoTipoCaboRead]:
    return await list_tipos_cabo(session, ctx.workspace.id, ativo=ativo)


@router.post(
    "/cadastros/tipos-cabo",
    response_model=RdoTipoCaboRead,
    status_code=status.HTTP_201_CREATED,
    summary="Cria tipo de cabo óptico",
)
async def rdo_create_tipo_cabo(
    body: RdoTipoCaboCreate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoTipoCaboRead:
    result = await create_tipo_cabo(session, ctx.workspace.id, body)
    await session.commit()
    return result


@router.put(
    "/cadastros/tipos-cabo/{item_id}",
    response_model=RdoTipoCaboRead,
    summary="Atualiza tipo de cabo óptico e reconcilia materiais",
)
async def rdo_update_tipo_cabo(
    item_id: uuid.UUID,
    body: RdoTipoCaboUpdate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoTipoCaboRead:
    result = await update_tipo_cabo(session, ctx.workspace.id, item_id, body)
    await session.commit()
    return result


@router.delete(
    "/cadastros/tipos-cabo/{item_id}",
    response_model=RdoDeleteResponse,
    summary="Remove tipo de cabo óptico",
)
async def rdo_delete_tipo_cabo(
    item_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoDeleteResponse:
    result = await delete_tipo_cabo(session, ctx.workspace.id, item_id)
    await session.commit()
    return result


@router.get(
    "/cadastros/lotes-cabo",
    response_model=list[RdoLoteCaboRead],
    summary="Lista lotes/bobinas de cabo cadastrados",
)
async def rdo_list_lotes_cabo(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    ativo: bool | None = Query(default=None),
    tipo_cabo_id: uuid.UUID | None = Query(default=None),
) -> list[RdoLoteCaboRead]:
    return await list_lotes_cabo(session, ctx.workspace.id, ativo=ativo, tipo_cabo_id=tipo_cabo_id)


@router.post(
    "/cadastros/lotes-cabo",
    response_model=RdoLoteCaboRead,
    status_code=status.HTTP_201_CREATED,
    summary="Cria lote/bobina de cabo",
)
async def rdo_create_lote_cabo(
    body: RdoLoteCaboCreate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoLoteCaboRead:
    result = await create_lote_cabo(session, ctx.workspace.id, body)
    await session.commit()
    return result


@router.put(
    "/cadastros/lotes-cabo/{item_id}",
    response_model=RdoLoteCaboRead,
    summary="Atualiza lote/bobina de cabo",
)
async def rdo_update_lote_cabo(
    item_id: uuid.UUID,
    body: RdoLoteCaboUpdate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoLoteCaboRead:
    result = await update_lote_cabo(session, ctx.workspace.id, item_id, body)
    await session.commit()
    return result


@router.delete(
    "/cadastros/lotes-cabo/{item_id}",
    response_model=RdoDeleteResponse,
    summary="Remove lote/bobina de cabo",
)
async def rdo_delete_lote_cabo(
    item_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoDeleteResponse:
    result = await delete_lote_cabo(session, ctx.workspace.id, item_id)
    await session.commit()
    return result


# =============================================================================
# CADASTROS MESTRES — KITS FUSÃO E LANÇAMENTO
# =============================================================================


@router.get(
    "/cadastros/kits-fusao",
    response_model=list[RdoKitFusaoRead],
    summary="Lista kits de fusão com materiais e serviços",
)
async def rdo_list_kits_fusao(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    ativo: bool | None = Query(default=None),
) -> list[RdoKitFusaoRead]:
    return await list_kits_fusao(session, ctx.workspace.id, ativo=ativo)


@router.post(
    "/cadastros/kits-fusao",
    response_model=RdoKitFusaoRead,
    status_code=status.HTTP_201_CREATED,
    summary="Cria kit de fusão",
)
async def rdo_create_kit_fusao(
    body: RdoKitFusaoCreate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoKitFusaoRead:
    result = await create_kit_fusao(session, ctx.workspace.id, body)
    await session.commit()
    return result


@router.put(
    "/cadastros/kits-fusao/{item_id}",
    response_model=RdoKitFusaoRead,
    summary="Atualiza kit de fusão e reconcilia materiais/serviços",
)
async def rdo_update_kit_fusao(
    item_id: uuid.UUID,
    body: RdoKitFusaoUpdate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoKitFusaoRead:
    result = await update_kit_fusao(session, ctx.workspace.id, item_id, body)
    await session.commit()
    return result


@router.delete(
    "/cadastros/kits-fusao/{item_id}",
    response_model=RdoDeleteResponse,
    summary="Remove kit de fusão",
)
async def rdo_delete_kit_fusao(
    item_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoDeleteResponse:
    result = await delete_kit_fusao(session, ctx.workspace.id, item_id)
    await session.commit()
    return result


@router.get(
    "/cadastros/kits-lancamento",
    response_model=list[RdoKitLancamentoRead],
    summary="Lista kits de lançamento com vao_metros, materiais e serviços",
)
async def rdo_list_kits_lancamento(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    ativo: bool | None = Query(default=None),
) -> list[RdoKitLancamentoRead]:
    return await list_kits_lancamento(session, ctx.workspace.id, ativo=ativo)


@router.post(
    "/cadastros/kits-lancamento",
    response_model=RdoKitLancamentoRead,
    status_code=status.HTTP_201_CREATED,
    summary="Cria kit de lançamento",
)
async def rdo_create_kit_lancamento(
    body: RdoKitLancamentoCreate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoKitLancamentoRead:
    result = await create_kit_lancamento(session, ctx.workspace.id, body)
    await session.commit()
    return result


@router.put(
    "/cadastros/kits-lancamento/{item_id}",
    response_model=RdoKitLancamentoRead,
    summary="Atualiza kit de lançamento e reconcilia materiais/serviços",
)
async def rdo_update_kit_lancamento(
    item_id: uuid.UUID,
    body: RdoKitLancamentoUpdate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoKitLancamentoRead:
    result = await update_kit_lancamento(session, ctx.workspace.id, item_id, body)
    await session.commit()
    return result


@router.delete(
    "/cadastros/kits-lancamento/{item_id}",
    response_model=RdoDeleteResponse,
    summary="Remove kit de lançamento",
)
async def rdo_delete_kit_lancamento(
    item_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoDeleteResponse:
    result = await delete_kit_lancamento(session, ctx.workspace.id, item_id)
    await session.commit()
    return result


# =============================================================================
# CADASTROS MESTRES — USUÁRIOS (EQUIPE INTERNA)
# =============================================================================


@router.get(
    "/cadastros/usuarios",
    response_model=list[RdoUsuarioRead],
    summary="Lista equipe interna (admin, encarregado, operador) do módulo RDO",
)
async def rdo_list_usuarios(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    ativo: bool | None = Query(default=None),
) -> list[RdoUsuarioRead]:
    return await list_usuarios(session, ctx.workspace.id, ativo=ativo)


@router.post(
    "/cadastros/usuarios",
    response_model=RdoUsuarioRead,
    status_code=status.HTTP_201_CREATED,
    summary="Cria usuário interno RDO sincronizado com users e workspace_members",
)
async def rdo_create_usuario(
    body: RdoUsuarioCreate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoUsuarioRead:
    result = await create_usuario(session, ctx.workspace.id, body)
    await session.commit()
    return result


@router.put(
    "/cadastros/usuarios/{profile_id}",
    response_model=RdoUsuarioRead,
    summary="Atualiza usuário interno RDO (incluindo troca de senha e perfil)",
)
async def rdo_update_usuario(
    profile_id: uuid.UUID,
    body: RdoUsuarioUpdate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoUsuarioRead:
    result = await update_usuario(session, ctx.workspace.id, profile_id, body)
    await session.commit()
    return result


# =============================================================================
# ONDA 3 — RDO MENSAL, DIÁRIO E EXPORTAÇÃO EXCEL
# =============================================================================


@router.get(
    "/obras/{obra_id}/mensais",
    response_model=list[RdoMensalRead],
    summary="Lista competências mensais de RDO da obra",
)
async def rdo_list_mensais(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[RdoMensalRead]:
    return await list_mensais(session, ctx.workspace.id, obra_id)


@router.post(
    "/obras/{obra_id}/mensais",
    response_model=RdoMensalRead,
    status_code=status.HTTP_201_CREATED,
    summary="Cria competência mensal de RDO da obra",
)
async def rdo_create_mensal(
    obra_id: uuid.UUID,
    body: RdoMensalCreate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoMensalRead:
    result = await create_mensal(session, ctx.workspace.id, obra_id, body)
    await session.commit()
    return result


@router.get(
    "/obras/{obra_id}/dias-com-registro",
    response_model=RdoDiasComRegistroRead,
    summary="Lista os dias da obra com lançamento, evidência ou sem produção",
)
async def rdo_list_dias_com_registro(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoDiasComRegistroRead:
    return RdoDiasComRegistroRead(
        datas=await list_dias_com_registro(session, ctx.workspace.id, obra_id)
    )


@router.get(
    "/obras/{obra_id}/diarios",
    response_model=list[RdoDiarioListItem],
    summary="Lista RDOs diários da obra com resumos operacionais",
)
async def rdo_list_diarios(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    ano: int | None = Query(default=None, ge=1990, le=2100),
    mes: int | None = Query(default=None, ge=1, le=12),
) -> list[RdoDiarioListItem]:
    return await list_diarios(session, ctx.workspace.id, obra_id, ano=ano, mes=mes)


@router.get(
    "/obras/{obra_id}/diarios/{data_iso}",
    response_model=RdoDiarioDetailRead,
    summary="Obtém payload completo do RDO diário (grades, materiais com saldo CGM, trechos e evidências)",
)
async def rdo_get_diario(
    obra_id: uuid.UUID,
    data_iso: str,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoDiarioDetailRead:
    return await get_diario(session, ctx.workspace.id, obra_id, data_iso)


@router.put(
    "/obras/{obra_id}/diarios/{data_iso}",
    response_model=RdoDiarioDetailRead,
    summary="Salva cabeçalho, reconcilia trechos/valores in-place e opcionalmente recalcula kits",
)
async def rdo_upsert_diario(
    obra_id: uuid.UUID,
    data_iso: str,
    body: RdoDiarioUpsertRequest,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoDiarioDetailRead:
    result = await upsert_diario(
        session,
        ctx.workspace.id,
        obra_id,
        data_iso,
        body,
        user_id=ctx.user.id,
    )
    await session.commit()
    return result


@router.post(
    "/obras/{obra_id}/diarios/{data_iso}/recalcular",
    response_model=RdoDiarioDetailRead,
    summary="Força recálculo completo de kits, serviços (3.1, 1.1) e materiais do dia",
)
async def rdo_recalcular_diario(
    obra_id: uuid.UUID,
    data_iso: str,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoDiarioDetailRead:
    result = await recalcular_diario(
        session,
        ctx.workspace.id,
        obra_id,
        data_iso,
        user_id=ctx.user.id,
    )
    await session.commit()
    return result


@router.get(
    "/obras/{obra_id}/diarios/{data_iso}/exportar-excel",
    summary="Exporta planilha Excel oficial (.xlsx) do RDO diário preservando template",
)
async def rdo_exportar_diario_excel(
    obra_id: uuid.UUID,
    data_iso: str,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    content_bytes, filename = await exportar_diario_excel(
        session,
        ctx.workspace.id,
        obra_id,
        data_iso,
    )
    return Response(
        content=content_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# =============================================================================
# ONDA 3 — CGM (PAINEL DE MATERIAIS, PARSE NF-e/DANFE, DOCUMENTOS E MOVIMENTAÇÕES)
# =============================================================================


@router.get(
    "/obras/{obra_id}/cgm/painel",
    response_model=list[RdoPainelItemRead],
    summary="Lista painel CGM da obra com saldo atual e alerta de déficit",
)
async def rdo_list_cgm_painel(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    q: str | None = Query(default=None),
    somente_deficitarios: bool = Query(default=False),
) -> list[RdoPainelItemRead]:
    return await list_cgm_painel(
        session,
        ctx.workspace.id,
        obra_id,
        q=q,
        somente_deficitarios=somente_deficitarios,
    )


@router.post(
    "/obras/{obra_id}/cgm/painel",
    response_model=RdoPainelItemRead,
    status_code=status.HTTP_201_CREATED,
    summary="Adiciona material ao painel CGM da obra",
)
async def rdo_create_cgm_painel_item(
    obra_id: uuid.UUID,
    body: RdoPainelItemCreate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoPainelItemRead:
    result = await create_cgm_painel_item(session, ctx.workspace.id, obra_id, body)
    await session.commit()
    return result


@router.put(
    "/obras/{obra_id}/cgm/painel/{item_id}",
    response_model=RdoPainelItemRead,
    summary="Atualiza item do painel CGM da obra",
)
async def rdo_update_cgm_painel_item(
    obra_id: uuid.UUID,
    item_id: uuid.UUID,
    body: RdoPainelItemUpdate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoPainelItemRead:
    result = await update_cgm_painel_item(session, ctx.workspace.id, obra_id, item_id, body)
    await session.commit()
    return result


@router.post(
    "/obras/{obra_id}/cgm/parse-documento",
    response_model=RdoParseDocumentoResponse,
    summary="Faz parse de NF-e XML ou DANFE PDF e concilia itens com o catálogo/painel da obra",
)
async def rdo_parse_documento_cgm(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    file: UploadFile = File(...),
) -> RdoParseDocumentoResponse:
    content = await file.read()
    return await parse_documento_cgm(
        session,
        ctx.workspace.id,
        obra_id,
        filename=file.filename or "",
        content=content,
    )


@router.get(
    "/obras/{obra_id}/cgm/documentos",
    response_model=list[RdoDocumentoFiscalRead],
    summary="Lista documentos fiscais registrados no CGM da obra",
)
async def rdo_list_cgm_documentos(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[RdoDocumentoFiscalRead]:
    return await list_documentos_fiscais(session, ctx.workspace.id, obra_id)


@router.post(
    "/obras/{obra_id}/cgm/documentos",
    response_model=RdoDocumentoFiscalRead,
    status_code=status.HTTP_201_CREATED,
    summary="Registra documento fiscal no CGM, cria movimentações e recalcula colunas do painel",
)
async def rdo_create_cgm_documento(
    obra_id: uuid.UUID,
    body: RdoDocumentoFiscalCreate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoDocumentoFiscalRead:
    result = await create_documento_fiscal(session, ctx.workspace.id, obra_id, body)
    await session.commit()
    return result


@router.delete(
    "/obras/{obra_id}/cgm/documentos/{doc_id}",
    response_model=RdoDeleteResponse,
    summary="Estorna documento fiscal e suas movimentações, recalculando colunas do painel",
)
async def rdo_delete_cgm_documento(
    obra_id: uuid.UUID,
    doc_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> RdoDeleteResponse:
    result = await delete_documento_fiscal(session, ctx.workspace.id, obra_id, doc_id)
    await session.commit()
    return result


@router.get(
    "/obras/{obra_id}/cgm/movimentacoes",
    response_model=list[RdoMovimentacaoRead],
    summary="Lista movimentações de materiais do CGM da obra",
)
async def rdo_list_cgm_movimentacoes(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    painel_item_id: uuid.UUID | None = Query(default=None),
    documento_fiscal_id: uuid.UUID | None = Query(default=None),
) -> list[RdoMovimentacaoRead]:
    return await list_movimentacoes(
        session,
        ctx.workspace.id,
        obra_id,
        painel_item_id=painel_item_id,
        documento_fiscal_id=documento_fiscal_id,
    )


# =============================================================================
# ONDA 4 — MESA DE CONFERÊNCIA (ELEMENTOS, SERVIÇOS, PENDÊNCIAS, FINANCEIRO)
# =============================================================================


@router.get(
    "/obras/{obra_id}/mesa/elementos",
    summary="Lista elementos da MESA com conciliação, datas RDO/evidência, prestadores e KPIs",
)
async def rdo_mesa_list_elementos(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    tipo: str | None = Query(default=None),
    status_filtro: str | None = Query(default=None, alias="status"),
    rdo_status: str | None = Query(default=None),
    pop: str | None = Query(default=None),
    area: str | None = Query(default=None),
    porta: str | None = Query(default=None),
    prestador_id: str | None = Query(default=None),
    busca: str | None = Query(default=None),
) -> dict[str, Any]:
    return await listar_elementos_mesa(
        session,
        ctx.workspace.id,
        obra_id,
        tipo=tipo,
        status=status_filtro,
        rdo_status=rdo_status,
        pop=pop,
        area=area,
        porta=porta,
        prestador_id=prestador_id,
        busca=busca,
    )


@router.post(
    "/obras/{obra_id}/mesa/elementos",
    status_code=status.HTTP_201_CREATED,
    summary="Cadastra elemento de projeto na MESA",
)
async def rdo_mesa_create_elemento(
    obra_id: uuid.UUID,
    body: RdoMesaElementoCreate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    result = await criar_elemento_mesa(
        session,
        ctx.workspace.id,
        obra_id,
        codigo=body.codigo,
        tipo=body.tipo,
        observacao=body.observacao,
        qtd_fusoes=body.qtd_fusoes,
    )
    await session.commit()
    return result


@router.post(
    "/obras/{obra_id}/mesa/elementos/lote",
    status_code=status.HTTP_201_CREATED,
    summary="Importa elementos em lote (CODIGO;FUSOES ou TAB)",
)
async def rdo_mesa_import_elementos_lote(
    obra_id: uuid.UUID,
    body: RdoMesaElementosLoteRequest,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    result = await importar_elementos_lote(
        session,
        ctx.workspace.id,
        obra_id,
        texto=body.texto,
        tipo=body.tipo,
        observacao=body.observacao,
        ignorar_duplicados=body.ignorar_duplicados,
    )
    await session.commit()
    return result


@router.get(
    "/obras/{obra_id}/mesa/elementos/exportar-pendentes",
    summary="Exporta relatório .txt de elementos pendentes e reprovados da MESA",
)
async def rdo_mesa_exportar_pendentes(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    tipo: str | None = Query(default=None),
    pop: str | None = Query(default=None),
    area: str | None = Query(default=None),
    porta: str | None = Query(default=None),
    prestador_id: str | None = Query(default=None),
) -> Response:
    content, filename = await exportar_elementos_pendentes_txt(
        session,
        ctx.workspace.id,
        obra_id,
        tipo=tipo,
        pop=pop,
        area=area,
        porta=porta,
        prestador_id=prestador_id,
    )
    return Response(
        content=content,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/obras/{obra_id}/mesa/elementos/{elemento_id}/detalhes",
    summary="Retorna detalhes, data de corte, evidências e histórico cronológico de um elemento da MESA",
)
async def rdo_mesa_get_elemento_detalhes(
    obra_id: uuid.UUID,
    elemento_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await obter_detalhes_elemento_mesa(
        session,
        ctx.workspace.id,
        obra_id,
        elemento_id,
    )


@router.put(
    "/obras/{obra_id}/mesa/elementos/{elemento_id}",
    summary="Atualiza código, tipo, observação e fusões de um elemento da MESA",
)
async def rdo_mesa_update_elemento(
    obra_id: uuid.UUID,
    elemento_id: uuid.UUID,
    body: RdoMesaElementoUpdate,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    result = await atualizar_elemento_mesa(
        session,
        ctx.workspace.id,
        obra_id,
        elemento_id,
        codigo=body.codigo,
        tipo=body.tipo,
        observacao=body.observacao,
        qtd_fusoes=body.qtd_fusoes,
        fields_set=set(body.model_fields_set),
    )
    await session.commit()
    return result


@router.delete(
    "/obras/{obra_id}/mesa/elementos/{elemento_id}",
    summary="Remove um elemento cadastrado da MESA",
)
async def rdo_mesa_delete_elemento(
    obra_id: uuid.UUID,
    elemento_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    result = await deletar_elemento_mesa(session, ctx.workspace.id, obra_id, elemento_id)
    await session.commit()
    return result


@router.post(
    "/obras/{obra_id}/mesa/elementos/{elemento_id}/aprovar",
    summary="Aprova elemento na MESA (ou move para faturado/conciliado)",
)
async def rdo_mesa_aprovar_elemento(
    obra_id: uuid.UUID,
    elemento_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    body: RdoMesaElementoAprovarRequest | None = None,
) -> dict[str, Any]:
    result = await aprovar_elemento_mesa(
        session,
        ctx.workspace.id,
        obra_id,
        elemento_id,
        status_destino=body.status if body is not None else "aprovado",
    )
    await session.commit()
    return result


@router.post(
    "/obras/{obra_id}/mesa/elementos/{elemento_id}/reprovar",
    summary="Reprova elemento na MESA (v1.0.59: oculta fotos, retira do RDO/KPI, grava histórico e data de corte)",
)
async def rdo_mesa_reprovar_elemento(
    obra_id: uuid.UUID,
    elemento_id: uuid.UUID,
    body: RdoMesaElementoReprovarRequest,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    result = await reprovar_elemento_mesa(
        session,
        ctx.workspace.id,
        obra_id,
        elemento_id,
        motivo=body.motivo,
        tipo_pendencia=body.tipo_pendencia,
        usuario_nome=ctx.user.full_name or ctx.user.email,
    )
    await session.commit()
    return result


@router.get(
    "/obras/{obra_id}/mesa/servicos",
    summary="Lista serviços executados na MESA (Lançamento e Fusão) com filtros por prestador e período",
)
async def rdo_mesa_list_servicos(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    rdo_mensal_id: uuid.UUID | None = Query(default=None),
    prestador_id: str | None = Query(default=None),
    data_inicio: str | None = Query(default=None),
    data_fim: str | None = Query(default=None),
) -> dict[str, Any]:
    return await listar_servicos_executados_mesa(
        session,
        ctx.workspace.id,
        obra_id,
        rdo_mensal_id=rdo_mensal_id,
        prestador_id=prestador_id,
        data_inicio=data_inicio,
        data_fim=data_fim,
    )


@router.get(
    "/obras/{obra_id}/mesa/pendencias",
    summary="Lista pendências da MESA (TODAS | ABERTAS | RESOLVIDAS)",
)
async def rdo_mesa_list_pendencias(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    status_filtro: str | None = Query(default="TODAS", alias="status"),
    tipo_pendencia: str | None = Query(default=None),
    prestador_id: str | None = Query(default=None),
    busca: str | None = Query(default=None),
) -> dict[str, Any]:
    return await listar_pendencias_mesa(
        session,
        ctx.workspace.id,
        obra_id,
        prestador_id=prestador_id,
        tipo_pendencia=tipo_pendencia,
        status=status_filtro,
        busca=busca,
    )


@router.get(
    "/obras/{obra_id}/mesa/relatorio-financeiro",
    summary="Calcula fechamento financeiro da MESA em JSON (estritamente admin)",
)
async def rdo_mesa_relatorio_financeiro_json(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
    rdo_mensal_id: uuid.UUID | None = Query(default=None),
    prestador_id: str | None = Query(default=None),
    tipo: str | None = Query(default=None),
    codigo_lpu: str | None = Query(default=None),
    data_inicio: str | None = Query(default=None),
    data_fim: str | None = Query(default=None),
) -> dict[str, Any]:
    return await calcular_relatorio_financeiro_mesa(
        session,
        obra_id,
        prestador_id=prestador_id,
        data_inicio=data_inicio,
        data_fim=data_fim,
        codigo_lpu=codigo_lpu,
        workspace_id=ctx.workspace.id,
        rdo_mensal_id=rdo_mensal_id,
        tipo=tipo,
    )


# =============================================================================
# ONDA 4 — 4 RELATÓRIOS PDF (REPORTLAB PURO + PILLOW)
# =============================================================================


@router.post(
    "/obras/{obra_id}/relatorio-fotografico/previa",
    summary="Calcula prévia ao vivo em 2 níveis do Relatório Fotográfico",
)
async def rdo_previa_relatorio_fotografico(
    obra_id: uuid.UUID,
    body: RdoRelatorioFotograficoPreviaRequest,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await previa_relatorio_fotografico(
        session,
        ctx.workspace.id,
        obra_id,
        modo_periodo=body.modo_periodo,
        ano=body.ano,
        mes=body.mes,
        rdo_mensal_id=body.rdo_mensal_id,
        data_inicio=body.data_inicio,
        data_fim=body.data_fim,
        prestador_id=body.prestador_id,
        secao=body.secao,
        grupos_tipo=body.grupos_tipo,
        subtipos=body.subtipos,
        elementos=body.elementos,
        incluir_ocultas=body.incluir_ocultas,
    )


@router.post(
    "/obras/{obra_id}/relatorio-fotografico/pdf",
    summary="Gera PDF A4 Retrato do Relatório Fotográfico via payload JSON 2 níveis (2/4/6 fotos por página)",
)
async def rdo_exportar_relatorio_fotografico_pdf_post(
    obra_id: uuid.UUID,
    body: RdoRelatorioFotograficoPdfRequest,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    pdf_bytes, filename = await gerar_pdf_relatorio_fotografico(
        session,
        ctx.workspace.id,
        obra_id,
        secao=body.secao,
        elementos=body.elementos,
        grupos_tipo=body.grupos_tipo,
        subtipos=body.subtipos,
        prestador_id=body.prestador_id,
        modo_periodo=body.modo_periodo,
        ano=body.ano,
        mes=body.mes,
        rdo_mensal_id=body.rdo_mensal_id,
        data_inicio=body.data_inicio,
        data_fim=body.data_fim,
        incluir_ocultas=body.incluir_ocultas,
        fotos_por_pagina=body.fotos_por_pagina,
        ordenacao=body.ordenacao,
        mostrar_prestador=body.mostrar_prestador,
        mostrar_legenda=body.mostrar_legenda,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/obras/{obra_id}/relatorio-fotografico/pdf",
    summary="Gera PDF A4 Retrato do Relatório Fotográfico de Evidências (ReportLab)",
)
async def rdo_exportar_relatorio_fotografico_pdf(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    secao: str | None = Query(default=None),
    elementos: list[str] | None = Query(default=None),
    prestador_id: str | None = Query(default=None),
    rdo_mensal_id: uuid.UUID | None = Query(default=None),
    data_inicio: str | None = Query(default=None),
    data_fim: str | None = Query(default=None),
    incluir_ocultas: bool = Query(default=False),
    fotos_por_pagina: int = Query(default=4),
    ordenacao: str = Query(default="data_asc"),
    mostrar_prestador: bool = Query(default=True),
    mostrar_legenda: bool = Query(default=True),
) -> Response:
    pdf_bytes, filename = await gerar_pdf_relatorio_fotografico(
        session,
        ctx.workspace.id,
        obra_id,
        secao=secao,
        elementos=elementos,
        prestador_id=prestador_id,
        rdo_mensal_id=rdo_mensal_id,
        data_inicio=data_inicio,
        data_fim=data_fim,
        incluir_ocultas=incluir_ocultas,
        fotos_por_pagina=fotos_por_pagina,
        ordenacao=ordenacao,
        mostrar_prestador=mostrar_prestador,
        mostrar_legenda=mostrar_legenda,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/obras/{obra_id}/mesa/servicos/pdf",
    summary="Gera PDF A4 Retrato de Serviços Executados da MESA (ReportLab)",
)
async def rdo_exportar_mesa_servicos_pdf(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    rdo_mensal_id: uuid.UUID | None = Query(default=None),
    prestador_id: str | None = Query(default=None),
    tipo: str | None = Query(default=None),
    codigo_lpu: str | None = Query(default=None),
    data_inicio: str | None = Query(default=None),
    data_fim: str | None = Query(default=None),
) -> Response:
    pdf_bytes, filename = await gerar_pdf_mesa_servicos(
        session,
        ctx.workspace.id,
        obra_id,
        rdo_mensal_id=rdo_mensal_id,
        prestador_id=prestador_id,
        tipo=tipo,
        codigo_lpu=codigo_lpu,
        data_inicio=data_inicio,
        data_fim=data_fim,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/obras/{obra_id}/mesa/recusados/pdf",
    summary="Gera PDF A4 Retrato de Elementos Recusados da MESA (ReportLab)",
)
async def rdo_exportar_mesa_recusados_pdf(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    prestador_id: str | None = Query(default=None),
    tipo_pendencia: str | None = Query(default=None),
    somente_abertas: bool = Query(default=True),
    data_inicio: str | None = Query(default=None),
    data_fim: str | None = Query(default=None),
    incluir_fotos: bool = Query(default=True),
) -> Response:
    pdf_bytes, filename = await gerar_pdf_mesa_recusados(
        session,
        ctx.workspace.id,
        obra_id,
        prestador_id=prestador_id,
        tipo_pendencia=tipo_pendencia,
        somente_abertas=somente_abertas,
        data_inicio=data_inicio,
        data_fim=data_fim,
        incluir_fotos=incluir_fotos,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/obras/{obra_id}/mesa/relatorio-financeiro/pdf",
    summary="Gera PDF A4 Retrato do Relatório Financeiro da MESA (estritamente admin)",
)
async def rdo_exportar_relatorio_financeiro_pdf(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_admin)],
    session: Annotated[AsyncSession, Depends(get_db)],
    rdo_mensal_id: uuid.UUID | None = Query(default=None),
    prestador_id: str | None = Query(default=None),
    tipo: str | None = Query(default=None),
    codigo_lpu: str | None = Query(default=None),
    data_inicio: str | None = Query(default=None),
    data_fim: str | None = Query(default=None),
) -> Response:
    pdf_bytes, filename = await gerar_pdf_relatorio_financeiro(
        session,
        ctx.workspace.id,
        obra_id,
        rdo_mensal_id=rdo_mensal_id,
        prestador_id=prestador_id,
        tipo=tipo,
        codigo_lpu=codigo_lpu,
        data_inicio=data_inicio,
        data_fim=data_fim,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# =============================================================================
# ONDA 4 — FOTOS / EVIDÊNCIAS, STREAMING DE MÍDIA E SINCRONIZAÇÃO WHATSAPP
# =============================================================================


@router.get(
    "/obras/{obra_id}/fotos",
    summary="Lista evidências fotográficas da obra com busca #legacy_id, filtros e paginação",
)
async def rdo_list_fotos(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    data: str | None = Query(default=None),
    rdo_mensal_id: uuid.UUID | None = Query(default=None),
    busca: str | None = Query(default=None),
    elemento: str | None = Query(default=None),
    secao: str | None = Query(default=None),
    prestador_id: str | None = Query(default=None),
    origem: str | None = Query(default=None),
    incluir_relatorio: bool | None = Query(default=None),
    lixeira: bool = Query(default=False),
    data_inicio: str | None = Query(default=None),
    data_fim: str | None = Query(default=None),
    sem_caixa: bool = Query(default=False),
    limit: int = Query(default=200, ge=1, le=2500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return await listar_fotos_obra(
        session,
        ctx.workspace.id,
        obra_id,
        data=data,
        rdo_mensal_id=rdo_mensal_id,
        busca=busca,
        elemento=elemento,
        secao=secao,
        prestador_id=prestador_id,
        origem=origem,
        incluir_relatorio=incluir_relatorio,
        lixeira=lixeira,
        data_inicio=data_inicio,
        data_fim=data_fim,
        sem_caixa=sem_caixa,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/obras/{obra_id}/fotos/upload",
    status_code=status.HTTP_201_CREATED,
    summary="Upload de foto deduplicado por SHA-256 no Storage central (ARQ-XXXX) + auto-cadastro MESA",
)
async def rdo_upload_foto(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    file: UploadFile = File(...),
    secao: str = Form("lancamento"),
    data_msg: str | None = Form(None),
    hora_msg: str | None = Form(None),
    legenda: str = Form(""),
    elemento: str | None = Form(None),
    nome_elemento: str | None = Form(None),
    lote: str | None = Form(None),
    funcao_bobina: str | None = Form(None),
    metro: float | None = Form(None),
    qtd_fusoes: int | None = Form(None),
    prestador_profile_id: uuid.UUID | None = Form(None),
    incluir_relatorio: bool = Form(True),
) -> dict[str, Any]:
    raw_bytes = await file.read()
    result = await upload_foto_obra(
        session,
        ctx.workspace.id,
        obra_id,
        filename=file.filename or "foto.jpg",
        raw_bytes=raw_bytes,
        uploader_user_id=ctx.user.id,
        secao=secao,
        data_msg=data_msg,
        hora_msg=hora_msg,
        legenda=legenda,
        elemento=elemento,
        nome_elemento=nome_elemento,
        lote=lote,
        funcao_bobina=funcao_bobina,
        metro=metro,
        qtd_fusoes=qtd_fusoes,
        prestador_profile_id=prestador_profile_id,
        incluir_relatorio=incluir_relatorio,
    )
    await session.commit()
    return result


@router.post(
    "/obras/{obra_id}/fotos/lote",
    summary="Atualiza lote de fotos aplicando regra estrita de data de corte da reprovação",
)
async def rdo_fotos_lote(
    obra_id: uuid.UUID,
    body: RdoFotosLoteRequest,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    result = await atualizar_fotos_lote(
        session,
        ctx.workspace.id,
        obra_id,
        ids=body.ids,
        payload=body.model_dump(),
        fields_set=set(body.model_fields_set),
    )
    await session.commit()
    return result


@router.put(
    "/obras/{obra_id}/fotos/reordenar",
    summary="Reordena manualmente fotos da obra (posicao 1..N in-place)",
)
async def rdo_fotos_reordenar(
    obra_id: uuid.UUID,
    body: RdoFotosReordenarRequest,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    result = await reordenar_fotos_obra(
        session,
        ctx.workspace.id,
        obra_id,
        evidencia_ids=body.evidencia_ids,
    )
    await session.commit()
    return result


@router.post(
    "/obras/{obra_id}/fotos/auto-organizar",
    summary="Reordena fotos por CEOLR -> CEOSP -> CTO preservando nomes com barra `/`",
)
async def rdo_fotos_auto_organizar(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    body: RdoFotosAutoOrganizarRequest | None = None,
) -> dict[str, Any]:
    req = body or RdoFotosAutoOrganizarRequest()
    result = await auto_organizar_fotos_obra(
        session,
        ctx.workspace.id,
        obra_id,
        data=req.data,
        rdo_mensal_id=req.rdo_mensal_id,
        secao=req.secao,
    )
    await session.commit()
    return result


@router.post(
    "/obras/{obra_id}/fotos/sincronizar-whatsapp",
    summary="Sincroniza mídias dos grupos WhatsApp vinculados lendo somente o banco local",
)
async def rdo_fotos_sincronizar_whatsapp(
    obra_id: uuid.UUID,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    body: RdoSincronizarWhatsappRequest | None = None,
) -> dict[str, Any]:
    req = body or RdoSincronizarWhatsappRequest()
    result = await sincronizar_whatsapp_obra(
        session,
        ctx.workspace.id,
        obra_id,
        data_inicio=req.data_inicio,
        data_fim=req.data_fim,
        limit=req.limit,
    )
    await session.commit()
    return result


@router.get(
    "/evidencias/{evidencia_id}/media",
    summary="Serve imagem original ou miniatura WebP/JPEG via Pillow (Staff ou Prestador dono)",
)
async def rdo_get_evidencia_media(
    evidencia_id: uuid.UUID,
    request: Request,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_prestador_or_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    thumb: int = Query(default=0, ge=0, le=1),
) -> Response:
    media = await obter_midia_evidencia(
        session,
        ctx,
        evidencia_id,
        thumb=bool(thumb),
        if_none_match=request.headers.get("if-none-match"),
    )
    headers = {
        "ETag": media["etag"],
        "Cache-Control": media["cache_control"],
    }
    if media["not_modified"]:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    return Response(
        content=media["content"],
        media_type=media["media_type"],
        headers=headers,
    )


@router.put(
    "/evidencias/{evidencia_id}",
    summary="Edita evidência fotográfica individual aplicando regra de data de corte da reprovação",
)
async def rdo_update_evidencia(
    evidencia_id: uuid.UUID,
    body: RdoEvidenciaUpdateRequest,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    result = await atualizar_evidencia(
        session,
        ctx.workspace.id,
        evidencia_id,
        payload=body.model_dump(),
        fields_set=set(body.model_fields_set),
    )
    await session.commit()
    return result


# =============================================================================
# ONDA 4 — PORTAL DO PRESTADOR (ZERO-MEMBER, OWNER-ONLY, SEM TARIFAS)
# =============================================================================


@router.get(
    "/prestador/evidencias",
    summary="Lista evidências do próprio prestador agrupadas por área sem expor tarifas",
)
async def rdo_prestador_list_evidencias(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_prestador_or_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    obra_id: uuid.UUID | None = Query(default=None),
    data_inicio: str | None = Query(default=None),
    data_fim: str | None = Query(default=None),
    area: str | None = Query(default=None),
    q: str | None = Query(default=None),
) -> dict[str, Any]:
    return await listar_evidencias_prestador(
        session,
        ctx,
        obra_id=obra_id,
        data_inicio=data_inicio,
        data_fim=data_fim,
        area=area,
        q=q,
    )


@router.put(
    "/prestador/evidencias/{evidencia_id}",
    summary="Atualiza evidência própria do prestador (owner-only + regra data_msg > data_corte)",
)
async def rdo_prestador_update_evidencia(
    evidencia_id: uuid.UUID,
    body: RdoPrestadorEvidenciaUpdateRequest,
    ctx: Annotated[RdoActorContext, Depends(require_rdo_prestador_or_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    result = await atualizar_evidencia_prestador(
        session,
        ctx,
        evidencia_id,
        payload=body.model_dump(),
        fields_set=set(body.model_fields_set),
    )
    await session.commit()
    return result


@router.post(
    "/prestador/evidencias/upload",
    status_code=status.HTTP_201_CREATED,
    summary="Envia evidência fotográfica do próprio prestador (owner-only + liberação de reprovado)",
)
async def rdo_prestador_upload_evidencia(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_prestador_or_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
    obra_id: uuid.UUID = Form(...),
    file: UploadFile = File(...),
    secao: str = Form("fusao"),
    data_msg: str | None = Form(None),
    hora_msg: str | None = Form(None),
    legenda: str = Form(""),
    elemento: str | None = Form(None),
    nome_elemento: str | None = Form(None),
    lote: str | None = Form(None),
    funcao_bobina: str | None = Form(None),
    metro: float | None = Form(None),
    qtd_fusoes: int | None = Form(None),
) -> dict[str, Any]:
    raw_bytes = await file.read()
    result = await upload_evidencia_prestador(
        session,
        ctx,
        obra_id=obra_id,
        filename=file.filename or "foto.jpg",
        raw_bytes=raw_bytes,
        secao=secao,
        data_msg=data_msg,
        hora_msg=hora_msg,
        legenda=legenda,
        elemento=elemento,
        nome_elemento=nome_elemento,
        lote=lote,
        funcao_bobina=funcao_bobina,
        metro=metro,
        qtd_fusoes=qtd_fusoes,
    )
    await session.commit()
    return result


# =============================================================================
# ONDA 4 — VISÃO EXECUTIVA ERP (/obras)
# =============================================================================


@router.get(
    "/erp/overview",
    summary="Visão executiva consolidada das obras RDO para o App Interno ERP",
)
async def rdo_erp_overview(
    ctx: Annotated[RdoActorContext, Depends(require_rdo_staff)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    return await obter_erp_overview(session, ctx.workspace.id, ctx.workspace.slug)
