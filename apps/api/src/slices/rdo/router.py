from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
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
from src.slices.rdo.deps import (
    RdoActorContext,
    require_rdo_admin,
    require_rdo_prestador_or_staff,
    require_rdo_staff,
)
from src.slices.rdo.schemas import (
    RdoAuthResponse,
    RdoDeleteResponse,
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
    RdoMeResponse,
    RdoObraCreate,
    RdoObraRead,
    RdoObraUpdate,
    RdoPessoaCreate,
    RdoPessoaGrupoCreate,
    RdoPessoaGrupoItem,
    RdoPessoaRead,
    RdoPessoaUpdate,
    RdoPrestadorMeResponse,
    RdoServicoGradeCreate,
    RdoServicoGradeMateriaisUpdate,
    RdoServicoGradeRead,
    RdoServicoGradeUpdate,
    RdoServicoMestreCreate,
    RdoServicoMestreRead,
    RdoServicoMestreUpdate,
    RdoTipoCaboCreate,
    RdoTipoCaboRead,
    RdoTipoCaboUpdate,
    RdoUsuarioCreate,
    RdoUsuarioRead,
    RdoUsuarioUpdate,
    RdoWhatsappGrupoOption,
)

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
