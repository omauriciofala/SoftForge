"""Serviço de CGM (Controle Geral de Materiais), documentos fiscais, NF-e/DANFE e movimentações."""

from __future__ import annotations

import uuid
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, NotFoundException
from src.slices.rdo.calc_service import calcular_aplicados_painel_obra, normalizar_data_iso_estrita
from src.slices.rdo.models import (
    RdoDocumentoFiscal,
    RdoMaterialMestre,
    RdoMensal,
    RdoMovimentacaoMaterial,
    RdoObra,
    RdoPainelItem,
)
from src.slices.rdo.nfe_parser import (
    parse_danfe_pdf,
    parse_nfe_xml,
    reconciliar_itens_com_catalogo,
)
from src.slices.rdo.schemas import (
    RdoDeleteResponse,
    RdoDocumentoFiscalCreate,
    RdoDocumentoFiscalItemRead,
    RdoDocumentoFiscalRead,
    RdoMovimentacaoRead,
    RdoPainelItemCreate,
    RdoPainelItemRead,
    RdoPainelItemUpdate,
    RdoParseDocumentoResponse,
)

_MAX_DOC_UPLOAD_BYTES = 30 * 1024 * 1024

_TIPO_CANONICO_MOV: dict[str, tuple[str, str]] = {
    "E1": ("E1", "e1"),
    "E2": ("E2", "e2"),
    "E3": ("E3", "e3"),
    "E4": ("E4", "e4"),
    "T_ENT": ("T_ENT1", "t_ent1"),
    "T_ENT1": ("T_ENT1", "t_ent1"),
    "T_ENT2": ("T_ENT2", "t_ent2"),
    "T_SAI": ("T_SAI1", "t_sai1"),
    "T_SAI1": ("T_SAI1", "t_sai1"),
    "T_SAI2": ("T_SAI2", "t_sai2"),
    "DEV": ("DEV", "dev"),
}

_ALIASES_POR_COL_MOV: dict[str, tuple[str, ...]] = {
    "e1": ("E1",),
    "e2": ("E2",),
    "e3": ("E3",),
    "e4": ("E4",),
    "t_ent1": ("T_ENT1", "T_ENT"),
    "t_ent2": ("T_ENT2",),
    "t_sai1": ("T_SAI1", "T_SAI"),
    "t_sai2": ("T_SAI2",),
    "dev": ("DEV",),
}


def normalizar_tipo_movimentacao(tipo: str) -> tuple[str, str]:
    """Valida e normaliza tipo de movimentação CGM para `(TIPO_CANONICO, coluna_painel)`."""
    k = str(tipo or "").strip().upper()
    if k not in _TIPO_CANONICO_MOV:
        raise AppException(
            message=(
                f"Tipo de movimentação inválido: '{tipo}'. "
                "Permitidos: E1..E4, T_ENT1, T_ENT2, T_SAI1, T_SAI2, DEV."
            ),
            status_code=400,
            code="INVALID_MOV_TYPE",
        )
    return _TIPO_CANONICO_MOV[k]


async def _ensure_obra(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
) -> RdoObra:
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
    return obra


def _montar_painel_item_read(
    item: RdoPainelItem,
    aplicados_map: dict[str, float],
    unidades_mestre: dict[uuid.UUID, str],
) -> RdoPainelItemRead:
    sap = (item.codigo_sap or "").strip().upper()
    e1 = float(item.e1 or 0.0)
    e2 = float(item.e2 or 0.0)
    e3 = float(item.e3 or 0.0)
    e4 = float(item.e4 or 0.0)
    t_sai1 = float(item.t_sai1 or 0.0)
    t_sai2 = float(item.t_sai2 or 0.0)
    t_ent1 = float(item.t_ent1 or 0.0)
    t_ent2 = float(item.t_ent2 or 0.0)
    dev = float(item.dev or 0.0)

    e_total = e1 + e2 + e3 + e4
    aplicado = float(aplicados_map.get(sap, 0.0))
    saldo_atual = (e_total + t_ent1 + t_ent2) - (t_sai1 + t_sai2 + dev + aplicado)
    unidade = (
        unidades_mestre.get(item.material_mestre_id, "UND")
        if item.material_mestre_id is not None
        else "UND"
    )
    return RdoPainelItemRead(
        id=item.id,
        obra_id=item.obra_id,
        excel_row=int(item.excel_row or 0),
        codigo_sap=sap,
        descricao=(item.descricao or "").strip(),
        unidade=unidade,
        orcado=float(item.orcado or 0.0),
        e1=e1,
        e2=e2,
        e3=e3,
        e4=e4,
        e_total=e_total,
        t_sai1=t_sai1,
        t_sai2=t_sai2,
        t_ent1=t_ent1,
        t_ent2=t_ent2,
        dev=dev,
        aplicado=aplicado,
        saldo_atual=saldo_atual,
        deficitario=saldo_atual < 0.0,
        observacao=item.observacao,
        material_mestre_id=item.material_mestre_id,
    )


async def _garantir_material_mestre(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    codigo_sap: str,
    descricao: str,
    unidade: str = "UND",
) -> RdoMaterialMestre:
    sap = codigo_sap.strip().upper()
    existente = (
        await session.execute(
            select(RdoMaterialMestre).where(
                RdoMaterialMestre.workspace_id == workspace_id,
                func.upper(func.trim(RdoMaterialMestre.codigo_sap)) == sap,
            )
        )
    ).scalar_one_or_none()
    if existente is not None:
        return existente
    desc_clean = descricao.strip() or sap
    und_clean = (unidade or "").strip().upper() or (
        "M" if ("CABO" in desc_clean.upper() or "FIBRA" in desc_clean.upper()) else "UND"
    )
    novo = RdoMaterialMestre(
        workspace_id=workspace_id,
        codigo_sap=sap,
        descricao=desc_clean,
        unidade=und_clean,
        ativo=True,
    )
    session.add(novo)
    await session.flush()
    return novo


async def _recalcular_painel_item_colunas(
    session: AsyncSession,
    painel_item: RdoPainelItem,
    tipos_afetados: set[str],
) -> None:
    """Recalcula colunas (`e1..e4`, `t_sai1..2`, `t_ent1..2`, `dev`) e observação de tags do item CGM."""
    colunas: set[str] = set()
    for t in tipos_afetados:
        _, col_name = _TIPO_CANONICO_MOV.get(str(t or "").strip().upper(), ("E1", "e1"))
        colunas.add(col_name)

    for col_name in colunas:
        aliases = _ALIASES_POR_COL_MOV[col_name]
        soma = (
            await session.execute(
                select(func.coalesce(func.sum(RdoMovimentacaoMaterial.quantidade), 0.0)).where(
                    RdoMovimentacaoMaterial.painel_item_id == painel_item.id,
                    func.upper(func.trim(RdoMovimentacaoMaterial.tipo)).in_(aliases),
                )
            )
        ).scalar_one()
        setattr(painel_item, col_name, float(soma or 0.0))

    mov_docs = (
        await session.execute(
            select(RdoMovimentacaoMaterial.tipo, RdoMovimentacaoMaterial.documento)
            .where(RdoMovimentacaoMaterial.painel_item_id == painel_item.id)
            .order_by(RdoMovimentacaoMaterial.created_at.asc(), RdoMovimentacaoMaterial.id.asc())
        )
    ).all()
    tags = [f"[{tipo}: {doc}]" for tipo, doc in mov_docs if doc]
    painel_item.observacao = " ".join(tags)


async def list_cgm_painel(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    q: str | None = None,
    somente_deficitarios: bool = False,
) -> list[RdoPainelItemRead]:
    """Lista itens do painel CGM da obra com saldo atual e flag `deficitario`."""
    await _ensure_obra(session, workspace_id, obra_id)
    aplicados_map = await calcular_aplicados_painel_obra(session, obra_id)

    itens_db = list(
        (
            await session.execute(
                select(RdoPainelItem)
                .where(
                    RdoPainelItem.workspace_id == workspace_id,
                    RdoPainelItem.obra_id == obra_id,
                )
                .order_by(RdoPainelItem.excel_row.asc(), RdoPainelItem.id.asc())
            )
        )
        .scalars()
        .all()
    )
    mestre_ids = [it.material_mestre_id for it in itens_db if it.material_mestre_id is not None]
    unidades_mestre: dict[uuid.UUID, str] = {}
    if mestre_ids:
        rows_m = (
            await session.execute(
                select(RdoMaterialMestre.id, RdoMaterialMestre.unidade).where(
                    RdoMaterialMestre.id.in_(mestre_ids)
                )
            )
        ).all()
        unidades_mestre = {mid: str(und or "UND") for mid, und in rows_m}

    q_norm = (q or "").strip().lower()
    resultado: list[RdoPainelItemRead] = []
    for it in itens_db:
        read_item = _montar_painel_item_read(it, aplicados_map, unidades_mestre)
        if q_norm and (
            q_norm not in read_item.codigo_sap.lower()
            and q_norm not in read_item.descricao.lower()
        ):
            continue
        if somente_deficitarios and not read_item.deficitario:
            continue
        resultado.append(read_item)
    return resultado


async def create_cgm_painel_item(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    body: RdoPainelItemCreate,
) -> RdoPainelItemRead:
    """Adiciona um material ao painel CGM da obra."""
    await _ensure_obra(session, workspace_id, obra_id)
    sap = body.codigo_sap.strip().upper()
    desc = body.descricao.strip()

    existente = (
        await session.execute(
            select(RdoPainelItem).where(
                RdoPainelItem.workspace_id == workspace_id,
                RdoPainelItem.obra_id == obra_id,
                func.upper(func.trim(RdoPainelItem.codigo_sap)) == sap,
            )
        )
    ).scalar_one_or_none()
    if existente is not None:
        raise AppException(
            message=f"Material '{sap}' já cadastrado no painel CGM desta obra.",
            status_code=409,
            code="CGM_ITEM_DUPLICATE",
        )

    mestre = await _garantir_material_mestre(session, workspace_id, sap, desc, body.unidade)

    if body.excel_row is not None and body.excel_row > 0:
        next_row = int(body.excel_row)
    else:
        max_row = (
            await session.execute(
                select(func.coalesce(func.max(RdoPainelItem.excel_row), 200)).where(
                    RdoPainelItem.obra_id == obra_id
                )
            )
        ).scalar_one()
        next_row = max(201, int(max_row or 200) + 1)

    fallback_rm_id = (
        await session.execute(
            select(RdoMensal.id)
            .where(RdoMensal.obra_id == obra_id)
            .order_by(RdoMensal.ano.asc(), RdoMensal.mes.asc())
            .limit(1)
        )
    ).scalar_one_or_none()

    item = RdoPainelItem(
        workspace_id=workspace_id,
        obra_id=obra_id,
        rdo_mensal_id=fallback_rm_id,
        excel_row=next_row,
        codigo_sap=sap,
        descricao=desc,
        orcado=float(body.orcado),
        e1=float(body.e1),
        e2=float(body.e2),
        e3=float(body.e3),
        e4=float(body.e4),
        t_sai1=float(body.t_sai1),
        t_sai2=float(body.t_sai2),
        t_ent1=float(body.t_ent1),
        t_ent2=float(body.t_ent2),
        dev=float(body.dev),
        observacao=body.observacao,
        material_mestre_id=mestre.id,
    )
    session.add(item)
    await session.flush()

    aplicados_map = await calcular_aplicados_painel_obra(session, obra_id)
    return _montar_painel_item_read(item, aplicados_map, {mestre.id: mestre.unidade})


async def update_cgm_painel_item(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    item_id: uuid.UUID,
    body: RdoPainelItemUpdate,
) -> RdoPainelItemRead:
    """Atualiza campos de um item do painel CGM da obra."""
    await _ensure_obra(session, workspace_id, obra_id)
    item = (
        await session.execute(
            select(RdoPainelItem).where(
                RdoPainelItem.id == item_id,
                RdoPainelItem.obra_id == obra_id,
                RdoPainelItem.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundException(message="Item do painel CGM não encontrado.")

    fields = body.model_fields_set
    if "codigo_sap" in fields and body.codigo_sap is not None:
        item.codigo_sap = body.codigo_sap.strip().upper()
    if "descricao" in fields and body.descricao is not None:
        item.descricao = body.descricao.strip()
    for num_field in (
        "orcado",
        "e1",
        "e2",
        "e3",
        "e4",
        "t_sai1",
        "t_sai2",
        "t_ent1",
        "t_ent2",
        "dev",
    ):
        if num_field in fields:
            val = getattr(body, num_field)
            if val is not None:
                setattr(item, num_field, float(val))
    if "observacao" in fields:
        item.observacao = body.observacao

    await session.flush()

    unidades_mestre: dict[uuid.UUID, str] = {}
    if item.material_mestre_id is not None:
        und = (
            await session.execute(
                select(RdoMaterialMestre.unidade).where(
                    RdoMaterialMestre.id == item.material_mestre_id
                )
            )
        ).scalar_one_or_none()
        if und:
            unidades_mestre[item.material_mestre_id] = und

    aplicados_map = await calcular_aplicados_painel_obra(session, obra_id)
    return _montar_painel_item_read(item, aplicados_map, unidades_mestre)


async def parse_documento_cgm(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    filename: str,
    content: bytes,
) -> RdoParseDocumentoResponse:
    """Processa arquivo NF-e XML ou DANFE PDF e concilia itens com o catálogo/painel da obra."""
    await _ensure_obra(session, workspace_id, obra_id)
    clean_name = (filename or "").strip()
    lower_name = clean_name.lower()
    if not (lower_name.endswith(".xml") or lower_name.endswith(".pdf")):
        raise AppException(
            message="Formato não suportado. Envie um arquivo XML (.xml) ou PDF (.pdf).",
            status_code=400,
            code="UNSUPPORTED_DOCUMENT_FORMAT",
        )
    if not content:
        raise AppException(
            message="O arquivo enviado está vazio.",
            status_code=400,
            code="EMPTY_DOCUMENT",
        )
    if len(content) > _MAX_DOC_UPLOAD_BYTES:
        raise AppException(
            message="O arquivo enviado excede o limite de 30 MB.",
            status_code=400,
            code="DOCUMENT_TOO_LARGE",
        )

    formato = "xml" if lower_name.endswith(".xml") else "pdf"
    try:
        parsed = parse_nfe_xml(content) if formato == "xml" else parse_danfe_pdf(content)
    except ValueError as exc:
        raise AppException(
            message=f"Erro ao processar documento fiscal: {exc}",
            status_code=400,
            code="DOCUMENT_PARSE_ERROR",
        ) from exc

    itens_reconciliados = await reconciliar_itens_com_catalogo(
        session,
        workspace_id,
        obra_id,
        parsed.get("itens", []),
    )
    return RdoParseDocumentoResponse(
        sucesso=True,
        filename=clean_name,
        formato=formato,
        numero_documento=str(parsed.get("numero_documento") or ""),
        data_documento=str(parsed.get("data_documento") or ""),
        emitente=str(parsed.get("emitente") or ""),
        total_itens=len(itens_reconciliados),
        itens=itens_reconciliados,
    )


async def list_documentos_fiscais(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
) -> list[RdoDocumentoFiscalRead]:
    """Lista documentos fiscais registrados no CGM da obra com seus itens."""
    await _ensure_obra(session, workspace_id, obra_id)
    docs = list(
        (
            await session.execute(
                select(RdoDocumentoFiscal)
                .where(
                    RdoDocumentoFiscal.workspace_id == workspace_id,
                    RdoDocumentoFiscal.obra_id == obra_id,
                )
                .order_by(RdoDocumentoFiscal.created_at.desc(), RdoDocumentoFiscal.id.desc())
            )
        )
        .scalars()
        .all()
    )
    if not docs:
        return []

    doc_ids = [d.id for d in docs]
    mov_rows = (
        await session.execute(
            select(
                RdoMovimentacaoMaterial.id,
                RdoMovimentacaoMaterial.documento_fiscal_id,
                RdoMovimentacaoMaterial.painel_item_id,
                RdoMovimentacaoMaterial.quantidade,
                RdoPainelItem.codigo_sap,
                RdoPainelItem.descricao,
            )
            .join(RdoPainelItem, RdoPainelItem.id == RdoMovimentacaoMaterial.painel_item_id)
            .where(RdoMovimentacaoMaterial.documento_fiscal_id.in_(doc_ids))
            .order_by(RdoMovimentacaoMaterial.created_at.asc(), RdoMovimentacaoMaterial.id.asc())
        )
    ).all()

    itens_por_doc: dict[uuid.UUID, list[RdoDocumentoFiscalItemRead]] = defaultdict(list)
    for mov_id, doc_id, p_id, qtd, sap, desc in mov_rows:
        if doc_id is None:
            continue
        itens_por_doc[doc_id].append(
            RdoDocumentoFiscalItemRead(
                movimentacao_id=mov_id,
                painel_item_id=p_id,
                codigo_sap=(sap or "").strip(),
                material_descricao=(desc or "").strip(),
                quantidade=float(qtd or 0.0),
            )
        )

    resultado: list[RdoDocumentoFiscalRead] = []
    for d in docs:
        itens_d = itens_por_doc.get(d.id, [])
        resultado.append(
            RdoDocumentoFiscalRead(
                id=d.id,
                obra_id=obra_id,
                numero_documento=d.numero_documento,
                tipo=d.tipo,
                data_documento=d.data_documento,
                fornecedor=d.fornecedor,
                observacao=d.observacao,
                stored_file_id=d.stored_file_id,
                total_itens=len(itens_d),
                total_quantidade=sum(it.quantidade for it in itens_d),
                itens=itens_d,
            )
        )
    return resultado


async def create_documento_fiscal(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    body: RdoDocumentoFiscalCreate,
) -> RdoDocumentoFiscalRead:
    """Registra documento fiscal no CGM, cria movimentações e recalcula colunas do painel."""
    await _ensure_obra(session, workspace_id, obra_id)
    data_doc_iso = normalizar_data_iso_estrita(
        body.data_documento, campo="data_documento", obrigatorio=True
    )
    assert data_doc_iso is not None
    tipo_canon, _ = normalizar_tipo_movimentacao(body.tipo)
    num_doc = body.numero_documento.strip()
    if not num_doc:
        raise AppException(
            message="Número do documento fiscal é obrigatório.",
            status_code=400,
            code="INVALID_DOCUMENT_NUMBER",
        )

    fallback_rm_id = (
        await session.execute(
            select(RdoMensal.id)
            .where(RdoMensal.obra_id == obra_id)
            .order_by(RdoMensal.ano.asc(), RdoMensal.mes.asc())
            .limit(1)
        )
    ).scalar_one_or_none()

    # Resolver/validar todos os itens do painel antes de persistir
    resolved_items: list[tuple[RdoPainelItem, float]] = []
    max_row_cache: int | None = None

    for item_in in body.itens:
        painel_item: RdoPainelItem | None = None
        if item_in.painel_item_id is not None:
            painel_item = (
                await session.execute(
                    select(RdoPainelItem).where(
                        RdoPainelItem.id == item_in.painel_item_id,
                        RdoPainelItem.obra_id == obra_id,
                        RdoPainelItem.workspace_id == workspace_id,
                    )
                )
            ).scalar_one_or_none()
            if painel_item is None:
                raise AppException(
                    message=f"Item do painel CGM inválido para esta obra: {item_in.painel_item_id}",
                    status_code=400,
                    code="INVALID_CGM_ITEM",
                )
        elif item_in.codigo_sap and item_in.codigo_sap.strip():
            sap = item_in.codigo_sap.strip().upper()
            painel_item = (
                await session.execute(
                    select(RdoPainelItem).where(
                        RdoPainelItem.obra_id == obra_id,
                        RdoPainelItem.workspace_id == workspace_id,
                        func.upper(func.trim(RdoPainelItem.codigo_sap)) == sap,
                    )
                )
            ).scalar_one_or_none()
            if painel_item is None:
                desc = (item_in.descricao or sap).strip()
                mestre = await _garantir_material_mestre(
                    session, workspace_id, sap, desc, item_in.unidade or "UND"
                )
                if max_row_cache is None:
                    mr = (
                        await session.execute(
                            select(func.coalesce(func.max(RdoPainelItem.excel_row), 200)).where(
                                RdoPainelItem.obra_id == obra_id
                            )
                        )
                    ).scalar_one()
                    max_row_cache = max(200, int(mr or 200))
                max_row_cache += 1
                painel_item = RdoPainelItem(
                    workspace_id=workspace_id,
                    obra_id=obra_id,
                    rdo_mensal_id=fallback_rm_id,
                    excel_row=max_row_cache,
                    codigo_sap=sap,
                    descricao=desc,
                    material_mestre_id=mestre.id,
                )
                session.add(painel_item)
                await session.flush()
        else:
            raise AppException(
                message="Cada item do documento fiscal deve informar 'painel_item_id' ou 'codigo_sap'.",
                status_code=400,
                code="INVALID_DOCUMENT_ITEM",
            )

        resolved_items.append((painel_item, float(item_in.quantidade)))

    doc = RdoDocumentoFiscal(
        workspace_id=workspace_id,
        obra_id=obra_id,
        rdo_mensal_id=fallback_rm_id,
        numero_documento=num_doc,
        tipo=tipo_canon,
        data_documento=data_doc_iso,
        fornecedor=(body.fornecedor or "").strip() or None,
        observacao=(body.observacao or "").strip() or None,
        stored_file_id=body.stored_file_id,
    )
    session.add(doc)
    await session.flush()

    itens_read: list[RdoDocumentoFiscalItemRead] = []
    painel_items_afetados: dict[uuid.UUID, RdoPainelItem] = {}

    for painel_item, qtd in resolved_items:
        mov = RdoMovimentacaoMaterial(
            workspace_id=workspace_id,
            obra_id=obra_id,
            painel_item_id=painel_item.id,
            rdo_mensal_id=fallback_rm_id,
            documento_fiscal_id=doc.id,
            tipo=tipo_canon,
            quantidade=qtd,
            documento=num_doc,
            data_movimentacao=data_doc_iso,
            observacao=(body.observacao or "").strip() or None,
        )
        session.add(mov)
        await session.flush()
        painel_items_afetados[painel_item.id] = painel_item
        itens_read.append(
            RdoDocumentoFiscalItemRead(
                movimentacao_id=mov.id,
                painel_item_id=painel_item.id,
                codigo_sap=(painel_item.codigo_sap or "").strip(),
                material_descricao=(painel_item.descricao or "").strip(),
                quantidade=qtd,
            )
        )

    for painel_item in painel_items_afetados.values():
        await _recalcular_painel_item_colunas(session, painel_item, {tipo_canon})

    await session.flush()
    return RdoDocumentoFiscalRead(
        id=doc.id,
        obra_id=obra_id,
        numero_documento=doc.numero_documento,
        tipo=doc.tipo,
        data_documento=doc.data_documento,
        fornecedor=doc.fornecedor,
        observacao=doc.observacao,
        stored_file_id=doc.stored_file_id,
        total_itens=len(itens_read),
        total_quantidade=sum(it.quantidade for it in itens_read),
        itens=itens_read,
    )


async def delete_documento_fiscal(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    doc_id: uuid.UUID,
) -> RdoDeleteResponse:
    """Estorna documento fiscal e suas movimentações, recalculando colunas do painel."""
    await _ensure_obra(session, workspace_id, obra_id)
    doc = (
        await session.execute(
            select(RdoDocumentoFiscal).where(
                RdoDocumentoFiscal.id == doc_id,
                RdoDocumentoFiscal.obra_id == obra_id,
                RdoDocumentoFiscal.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if doc is None:
        raise NotFoundException(message="Documento fiscal não encontrado.")

    movs = list(
        (
            await session.execute(
                select(RdoMovimentacaoMaterial).where(
                    RdoMovimentacaoMaterial.documento_fiscal_id == doc.id
                )
            )
        )
        .scalars()
        .all()
    )
    tipos_por_item: dict[uuid.UUID, set[str]] = defaultdict(set)
    for m in movs:
        tipos_por_item[m.painel_item_id].add(m.tipo)
        await session.delete(m)

    await session.delete(doc)
    await session.flush()

    if tipos_por_item:
        painel_items = list(
            (
                await session.execute(
                    select(RdoPainelItem).where(RdoPainelItem.id.in_(list(tipos_por_item.keys())))
                )
            )
            .scalars()
            .all()
        )
        for pi in painel_items:
            await _recalcular_painel_item_colunas(session, pi, tipos_por_item[pi.id])

    await session.flush()
    return RdoDeleteResponse(ok=True, id=doc_id)


async def list_movimentacoes(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    painel_item_id: uuid.UUID | None = None,
    documento_fiscal_id: uuid.UUID | None = None,
) -> list[RdoMovimentacaoRead]:
    """Lista movimentações de materiais do CGM da obra com filtros opcionais."""
    await _ensure_obra(session, workspace_id, obra_id)
    stmt = (
        select(RdoMovimentacaoMaterial, RdoPainelItem.codigo_sap, RdoPainelItem.descricao)
        .join(RdoPainelItem, RdoPainelItem.id == RdoMovimentacaoMaterial.painel_item_id)
        .where(
            RdoMovimentacaoMaterial.workspace_id == workspace_id,
            RdoMovimentacaoMaterial.obra_id == obra_id,
        )
        .order_by(RdoMovimentacaoMaterial.created_at.desc(), RdoMovimentacaoMaterial.id.desc())
    )
    if painel_item_id is not None:
        stmt = stmt.where(RdoMovimentacaoMaterial.painel_item_id == painel_item_id)
    if documento_fiscal_id is not None:
        stmt = stmt.where(RdoMovimentacaoMaterial.documento_fiscal_id == documento_fiscal_id)

    rows = (await session.execute(stmt)).all()
    return [
        RdoMovimentacaoRead(
            id=mov.id,
            obra_id=mov.obra_id,
            painel_item_id=mov.painel_item_id,
            documento_fiscal_id=mov.documento_fiscal_id,
            codigo_sap=(sap or "").strip(),
            material_descricao=(desc or "").strip(),
            tipo=mov.tipo,
            quantidade=float(mov.quantidade or 0.0),
            documento=mov.documento,
            data_movimentacao=mov.data_movimentacao,
            observacao=mov.observacao,
        )
        for mov, sap, desc in rows
    ]
