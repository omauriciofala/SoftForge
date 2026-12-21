import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.brasilapi.schemas import (
    BrasilApiBankItem,
    BrasilApiBusinessDaysResponse,
    BrasilApiCepResponse,
    BrasilApiCnpjResponse,
    BrasilApiContactEnrichRequest,
    BrasilApiDddResponse,
    BrasilApiFeriadoItem,
    BrasilApiFipeBrandItem,
    BrasilApiFipeDetailResponse,
    BrasilApiFipeModelItem,
    BrasilApiFipePriceItem,
    BrasilApiFipeYearItem,
    BrasilApiIbgeMunicipioItem,
    BrasilApiIbgeUfItem,
    BrasilApiPixParticipantItem,
    BrasilApiStatusResponse,
)
from src.slices.brasilapi.service import (
    enrich_conversa_contact_via_brasilapi,
    get_brasilapi_status,
    lookup_banks,
    lookup_business_days,
    lookup_cep,
    lookup_cnpj,
    lookup_ddd,
    lookup_feriados,
    lookup_fipe_brands,
    lookup_fipe_details,
    lookup_fipe_models,
    lookup_fipe_price,
    lookup_fipe_years,
    lookup_ibge_municipios,
    lookup_ibge_ufs,
    lookup_pix_participants,
)
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(tags=["BrasilAPI (Dados Públicos & Enriquecimento)"])


@router.get(
    "/brasilapi/status",
    response_model=BrasilApiStatusResponse,
    summary="Status e catálogo de serviços da fatia BrasilAPI",
)
async def brasilapi_status_endpoint(
    current_user: Annotated[User, Depends(get_current_user)],
) -> BrasilApiStatusResponse:
    _ = current_user
    return get_brasilapi_status()


@router.get(
    "/brasilapi/cnpj/{cnpj}",
    response_model=BrasilApiCnpjResponse,
    summary="Consultar dados cadastrais e societários de um CNPJ na Receita Federal",
)
async def brasilapi_cnpj_endpoint(
    cnpj: str,
    current_user: Annotated[User, Depends(get_current_user)],
) -> BrasilApiCnpjResponse:
    _ = current_user
    return await lookup_cnpj(cnpj)


@router.get(
    "/brasilapi/cep/{cep}",
    response_model=BrasilApiCepResponse,
    summary="Consultar endereço e coordenadas geográficas de um CEP (v2 Multi-Provider)",
)
async def brasilapi_cep_endpoint(
    cep: str,
    current_user: Annotated[User, Depends(get_current_user)],
) -> BrasilApiCepResponse:
    _ = current_user
    return await lookup_cep(cep)


@router.get(
    "/brasilapi/ddd/{ddd}",
    response_model=BrasilApiDddResponse,
    summary="Consultar Estado (UF) e municípios de um DDD brasileiro",
)
async def brasilapi_ddd_endpoint(
    ddd: str,
    current_user: Annotated[User, Depends(get_current_user)],
) -> BrasilApiDddResponse:
    _ = current_user
    return await lookup_ddd(ddd)


@router.get(
    "/brasilapi/feriados/{ano}",
    response_model=list[BrasilApiFeriadoItem],
    summary="Listar feriados nacionais brasileiros de um ano",
)
async def brasilapi_feriados_endpoint(
    ano: int,
    current_user: Annotated[User, Depends(get_current_user)],
) -> list[BrasilApiFeriadoItem]:
    _ = current_user
    return await lookup_feriados(ano)


@router.get(
    "/brasilapi/banks",
    response_model=list[BrasilApiBankItem],
    summary="Listar bancos brasileiros compensados (COMPE e ISPB)",
)
async def brasilapi_banks_endpoint(
    current_user: Annotated[User, Depends(get_current_user)],
    q: str | None = Query(default=None),
) -> list[BrasilApiBankItem]:
    _ = current_user
    return await lookup_banks(q)


@router.get(
    "/brasilapi/pix/participantes",
    response_model=list[BrasilApiPixParticipantItem],
    summary="Listar participantes do PIX cadastrados no Banco Central",
)
async def brasilapi_pix_participantes_endpoint(
    current_user: Annotated[User, Depends(get_current_user)],
    q: str | None = Query(default=None),
) -> list[BrasilApiPixParticipantItem]:
    _ = current_user
    return await lookup_pix_participants(q)


@router.get(
    "/brasilapi/dias-uteis",
    response_model=BrasilApiBusinessDaysResponse,
    summary="Calcular dias úteis entre duas datas (considerando feriados nacionais)",
)
async def brasilapi_dias_uteis_endpoint(
    current_user: Annotated[User, Depends(get_current_user)],
    data_inicial: str = Query(..., description="Data inicial no formato AAAA-MM-DD"),
    data_final: str = Query(..., description="Data final no formato AAAA-MM-DD"),
) -> BrasilApiBusinessDaysResponse:
    _ = current_user
    return await lookup_business_days(data_inicial, data_final)


@router.get(
    "/brasilapi/ibge/uf",
    response_model=list[BrasilApiIbgeUfItem],
    summary="Listar as 27 Unidades Federativas do Brasil (IBGE)",
)
async def brasilapi_ibge_uf_endpoint(
    current_user: Annotated[User, Depends(get_current_user)],
) -> list[BrasilApiIbgeUfItem]:
    _ = current_user
    return await lookup_ibge_ufs()


@router.get(
    "/brasilapi/ibge/municipios/{uf}",
    response_model=list[BrasilApiIbgeMunicipioItem],
    summary="Listar municípios do IBGE de uma Unidade Federativa",
)
async def brasilapi_ibge_municipios_endpoint(
    uf: str,
    current_user: Annotated[User, Depends(get_current_user)],
) -> list[BrasilApiIbgeMunicipioItem]:
    _ = current_user
    return await lookup_ibge_municipios(uf)


@router.get(
    "/brasilapi/fipe/marcas/{tipo}",
    response_model=list[BrasilApiFipeBrandItem],
    summary="Listar marcas de veículos na Tabela FIPE",
)
async def brasilapi_fipe_marcas_endpoint(
    tipo: str,
    current_user: Annotated[User, Depends(get_current_user)],
    tabela_referencia: int | None = Query(default=None, ge=1),
) -> list[BrasilApiFipeBrandItem]:
    _ = current_user
    return await lookup_fipe_brands(tipo, tabela_referencia=tabela_referencia)


@router.get(
    "/brasilapi/fipe/veiculos/{tipo}/{marca_codigo}",
    response_model=list[BrasilApiFipeModelItem],
    summary="Listar modelos de uma marca na Tabela FIPE",
)
async def brasilapi_fipe_veiculos_endpoint(
    tipo: str,
    marca_codigo: str,
    current_user: Annotated[User, Depends(get_current_user)],
    tabela_referencia: int | None = Query(default=None, ge=1),
) -> list[BrasilApiFipeModelItem]:
    _ = current_user
    return await lookup_fipe_models(tipo, marca_codigo, tabela_referencia=tabela_referencia)


@router.get(
    "/brasilapi/fipe/anos/{tipo}/{marca_codigo}/{modelo_codigo}",
    response_model=list[BrasilApiFipeYearItem],
    summary="Listar anos disponíveis de um modelo na Tabela FIPE",
)
async def brasilapi_fipe_anos_endpoint(
    tipo: str,
    marca_codigo: str,
    modelo_codigo: str,
    current_user: Annotated[User, Depends(get_current_user)],
    tabela_referencia: int | None = Query(default=None, ge=1),
) -> list[BrasilApiFipeYearItem]:
    _ = current_user
    return await lookup_fipe_years(
        tipo,
        marca_codigo,
        modelo_codigo,
        tabela_referencia=tabela_referencia,
    )


@router.get(
    "/brasilapi/fipe/detalhes/{tipo}/{marca_codigo}/{modelo_codigo}/{ano_codigo}",
    response_model=BrasilApiFipeDetailResponse,
    summary="Consultar detalhes, código FIPE e valor de referência por marca, modelo e ano",
)
async def brasilapi_fipe_detalhes_endpoint(
    tipo: str,
    marca_codigo: str,
    modelo_codigo: str,
    ano_codigo: str,
    current_user: Annotated[User, Depends(get_current_user)],
    tabela_referencia: int | None = Query(default=None, ge=1),
) -> BrasilApiFipeDetailResponse:
    _ = current_user
    return await lookup_fipe_details(
        tipo,
        marca_codigo,
        modelo_codigo,
        ano_codigo,
        tabela_referencia=tabela_referencia,
    )


@router.get(
    "/brasilapi/fipe/preco/{codigo_fipe}",
    response_model=list[BrasilApiFipePriceItem],
    summary="Consultar preços por código FIPE na Tabela FIPE",
)
async def brasilapi_fipe_preco_endpoint(
    codigo_fipe: str,
    current_user: Annotated[User, Depends(get_current_user)],
    tabela_referencia: int | None = Query(default=None, ge=1),
) -> list[BrasilApiFipePriceItem]:
    _ = current_user
    return await lookup_fipe_price(codigo_fipe, tabela_referencia=tabela_referencia)


@router.post(
    "/workspaces/{workspace_id}/conversa/contacts/{contact_id}/enrich-brasilapi",
    summary="Enriquecer a Ficha de Qualificação de um contato do Conversa com CNPJ, CEP e DDD",
)
async def brasilapi_enrich_contact_endpoint(
    workspace_id: uuid.UUID,
    contact_id: uuid.UUID,
    req: BrasilApiContactEnrichRequest,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    _ = membership
    return await enrich_conversa_contact_via_brasilapi(session, workspace_id, contact_id, req)
