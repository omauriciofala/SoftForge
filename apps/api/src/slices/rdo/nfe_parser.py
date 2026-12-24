"""Parser de documentos fiscais (XML NF-e via stdlib e DANFE PDF via pypdfium2) e conciliação com CGM."""

from __future__ import annotations

import re
import unicodedata
import uuid
import xml.etree.ElementTree as ET
from typing import Any

import pypdfium2 as pdfium
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.slices.rdo.models import RdoMaterialMestre, RdoPainelItem
from src.slices.rdo.schemas import RdoParsedDocumentoItem

_MAX_NFE_XML_BYTES = 15 * 1024 * 1024
_MAX_DANFE_PDF_BYTES = 30 * 1024 * 1024

_PADRAO_UNIDADES = (
    r"(?:UND|UNID|UN|PC|PÇ|PCA|M|MT|METRO|METROS|CX|CXA|RL|ROLO|KG|KGS|PAR|CJ|JG|HR|FD|PCT|L|LT|LITRO)"
)


def converter_para_float(val: Any) -> float:
    """Converte valores numéricos em float, tratando formatos BR (`1.500,00`) e EN (`1,500.00`)."""
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if not s:
        return 0.0
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(re.sub(r"[^\d.\-]", "", s))
    except (ValueError, TypeError):
        return 0.0


def limpar_numero_nf(num_str: str | None) -> str:
    """Remove pontuação e zeros à esquerda excessivos de números de NF."""
    if not num_str:
        return ""
    limpo = re.sub(r"[^\d]", "", num_str)
    if limpo and limpo.isdigit():
        return str(int(limpo))
    return num_str.strip()


def formatar_data_iso(data_str: Any) -> str:
    """Converte strings de data (`DD/MM/YYYY` ou ISO `YYYY-MM-DD...`) para `YYYY-MM-DD`."""
    if not data_str:
        return ""
    s = str(data_str).strip()
    m_iso = re.match(r"^([0-9]{4})-([0-9]{2})-([0-9]{2})", s)
    if m_iso:
        return f"{m_iso.group(1)}-{m_iso.group(2)}-{m_iso.group(3)}"
    m_br = re.search(r"([0-9]{2})/([0-9]{2})/([0-9]{4})", s)
    if m_br:
        dia, mes, ano = m_br.group(1), m_br.group(2), m_br.group(3)
        return f"{ano}-{mes}-{dia}"
    return ""


def _normalizar_texto_ascii(texto: str) -> str:
    if not texto:
        return ""
    return unicodedata.normalize("NFKD", texto).encode("ASCII", "ignore").decode("ASCII").upper()


def parse_nfe_xml(xml_bytes: bytes) -> dict[str, Any]:
    """Extrai `nNF`, `dhEmi`/`dEmi`, `emit/xNome` e lista `det/prod` de um XML NF-e."""
    if not xml_bytes or len(xml_bytes) > _MAX_NFE_XML_BYTES:
        raise ValueError("Arquivo XML NF-e inválido ou excede o limite de 15 MB.")
    if b"<!ENTITY" in xml_bytes[:65536].upper():
        raise ValueError("Declarações XML <!ENTITY não são permitidas por segurança.")

    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ValueError(f"XML NF-e malformado: {exc}") from exc

    # Remove namespaces (ex.: http://www.portalfiscal.inf.br/nfe) para busca uniforme
    for elem in root.iter():
        if "}" in elem.tag:
            elem.tag = elem.tag.split("}", 1)[1]

    nnf_elem = root.find(".//nNF")
    numero_nf = limpar_numero_nf(nnf_elem.text) if nnf_elem is not None and nnf_elem.text else ""

    data_documento = ""
    for tag in (".//dhEmi", ".//dEmi", ".//dhSaiEnt", ".//dSaiEnt"):
        dt_elem = root.find(tag)
        if dt_elem is not None and dt_elem.text:
            dt_iso = formatar_data_iso(dt_elem.text)
            if dt_iso:
                data_documento = dt_iso
                break

    emitente = ""
    for tag in (".//emit/xNome", ".//emit/xFant"):
        emit_elem = root.find(tag)
        if emit_elem is not None and emit_elem.text and emit_elem.text.strip():
            emitente = emit_elem.text.strip()
            break

    itens: list[dict[str, Any]] = []
    for det in root.findall(".//det"):
        prod = det.find("prod")
        if prod is None:
            continue
        c_prod = (prod.findtext("cProd") or "").strip()
        x_prod = (prod.findtext("xProd") or "").strip()
        u_com = (prod.findtext("uCom") or prod.findtext("uTrib") or "").strip()
        q_com = converter_para_float(prod.findtext("qCom") or prod.findtext("qTrib") or 0)
        if x_prod or c_prod:
            itens.append(
                {
                    "codigo": c_prod,
                    "descricao": x_prod,
                    "unidade": u_com,
                    "quantidade": q_com,
                }
            )

    return {
        "numero_documento": numero_nf,
        "data_documento": data_documento,
        "emitente": emitente,
        "itens": itens,
    }


def _extrair_numero_nf_pdf(texto_completo: str) -> str:
    padroes = (
        r"(?:NF-e\s*N[oº°.\s]*|DANFE[^\n]*N[oº°.\s]*|N[º°]\s*|N[uú]mero)\s*[:.\s]*([0-9]{1,3}(?:\.[0-9]{3})+|[0-9]{3,9})",
        r"N[º°.\s]+([0-9]{1,3}(?:\.[0-9]{3})*|[0-9]{1,9})\s*\n?\s*S[EÉ]RIE",
        r"S[EÉ]RIE[^\n]*\n?\s*N[º°.\s]+([0-9.]+)",
        r"Documento Auxiliar[^\n]*\n?[^\n]*N[º°.\s]+([0-9.]+)",
    )
    for padrao in padroes:
        m = re.search(padrao, texto_completo, re.IGNORECASE)
        if m:
            num = limpar_numero_nf(m.group(1))
            if num and int(num) > 0:
                return num
    return ""


def _extrair_data_documento_pdf(texto_completo: str) -> str:
    texto_norm = _normalizar_texto_ascii(texto_completo)
    padroes = (
        r"DATA\s+(?:DE\s+|DA\s+)?EMISSAO[^\n]*?([0-9]{2}/[0-9]{2}/[0-9]{4}|[0-9]{4}-[0-9]{2}-[0-9]{2})",
        r"DATA\s+ENTRADA\s*/\s*SAIDA[^\n]*?([0-9]{2}/[0-9]{2}/[0-9]{4}|[0-9]{4}-[0-9]{2}-[0-9]{2})",
        r"EMISSAO[^\n]*?([0-9]{2}/[0-9]{2}/[0-9]{4}|[0-9]{4}-[0-9]{2}-[0-9]{2})",
        r"PROTOCOLO DE AUTORIZACAO[^\n]*?([0-9]{2}/[0-9]{2}/[0-9]{4})",
    )
    for padrao in padroes:
        m = re.search(padrao, texto_norm)
        if m:
            dt = formatar_data_iso(m.group(1))
            if dt:
                return dt

    m_geral = re.search(
        r"(?:EMISS[ÃA]O|SA[ÍI]DA|PROTOCOLO)[^\n]*?([0-9]{2}/[0-9]{2}/[0-9]{4}|[0-9]{4}-[0-9]{2}-[0-9]{2})",
        texto_completo,
        re.IGNORECASE,
    )
    if m_geral:
        return formatar_data_iso(m_geral.group(1))
    return ""


def _extrair_emitente_pdf(texto_completo: str) -> str:
    linhas = [ln.strip() for ln in texto_completo.splitlines() if ln.strip()]
    for idx, ln in enumerate(linhas):
        norm = _normalizar_texto_ascii(ln)
        m_inline = re.match(
            r"^(?:EMITENTE|RAZAO SOCIAL(?:\s*/\s*NOME)?|FORNECEDOR)\s*[:\-]\s*(.+)$",
            ln,
            re.IGNORECASE,
        )
        if m_inline and m_inline.group(1).strip():
            return m_inline.group(1).strip()
        if any(
            k in norm
            for k in (
                "IDENTIFICACAO DO EMITENTE",
                "RAZAO SOCIAL",
                "NOME / RAZAO SOCIAL",
            )
        ):
            if idx + 1 < len(linhas):
                cand = linhas[idx + 1].strip()
                cand_norm = _normalizar_texto_ascii(cand)
                if cand and not any(
                    bad in cand_norm for bad in ("DANFE", "CNPJ", "CHAVE DE ACESSO", "DADOS DO PRODUTO")
                ):
                    return cand
    return ""


def _extrair_itens_danfe_texto(texto_completo: str) -> list[dict[str, Any]]:
    linhas = [ln.strip() for ln in texto_completo.splitlines() if ln.strip()]
    itens: list[dict[str, Any]] = []

    pat_completo = re.compile(
        r"^([A-Z0-9\-./]{2,30})\s+"
        r"(.+?)\s+"
        r"(?:[0-9]{4}\.[0-9]{2}\.[0-9]{2}|[0-9]{8})\s+"
        r"(?:[0-9]{2,4}\s+)?"
        r"(?:[0-9]{4}\s+)?"
        r"(" + _PADRAO_UNIDADES + r")\s+"
        r"([0-9]{1,3}(?:\.[0-9]{3})*(?:,[0-9]+)?|[0-9]+(?:[.,][0-9]+)?)(?:\s|$)",
        re.IGNORECASE,
    )
    pat_flexivel = re.compile(
        r"^([A-Z0-9\-./]{2,30})\s+"
        r"(.+?)\s+"
        r"(?:(?:[0-9.\-]{4,12})\s+){0,3}"
        r"(" + _PADRAO_UNIDADES + r")\s+"
        r"([0-9]{1,3}(?:\.[0-9]{3})*(?:,[0-9]+)?|[0-9]+(?:[.,][0-9]+)?)(?:\s|$)",
        re.IGNORECASE,
    )

    em_produtos = False
    for ln in linhas:
        norm = _normalizar_texto_ascii(ln)
        if "DADOS DO PRODUTO" in norm or "DADOS DOS PRODUTOS" in norm:
            em_produtos = True
            continue
        if em_produtos and any(
            termo in norm
            for termo in (
                "CALCULO DO ISSQN",
                "DADOS ADICIONAIS",
                "INFORMACOES COMPLEMENTARES",
                "RESERVADO AO FISCO",
            )
        ):
            break
        if not em_produtos:
            continue
        if any(
            hdr in norm
            for hdr in ("CODIGO PRODUTO", "COD. PROD", "DESCRICAO DO PRODUTO", "NCM/SH")
        ):
            continue

        m = pat_completo.match(ln) or pat_flexivel.match(ln)
        if m:
            cod = m.group(1).strip()
            desc = m.group(2).strip()
            un = m.group(3).strip().upper()
            qtd = converter_para_float(m.group(4))
            if desc and qtd > 0:
                itens.append(
                    {
                        "codigo": cod,
                        "descricao": desc,
                        "unidade": un,
                        "quantidade": qtd,
                    }
                )
    return itens


def parse_danfe_pdf(pdf_bytes: bytes) -> dict[str, Any]:
    """Extrai nº NF, data de emissão, emitente e linhas de produtos de PDF DANFE via `pypdfium2`."""
    if not pdf_bytes or len(pdf_bytes) > _MAX_DANFE_PDF_BYTES:
        raise ValueError("Arquivo PDF DANFE inválido ou excede o limite de 30 MB.")

    paginas_texto: list[str] = []
    try:
        pdf = pdfium.PdfDocument(pdf_bytes)
    except Exception as exc:
        raise ValueError(f"Arquivo PDF DANFE inválido ou corrompido: {exc}") from exc

    try:
        for idx in range(len(pdf)):
            page = pdf[idx]
            try:
                textpage = page.get_textpage()
                try:
                    paginas_texto.append(textpage.get_text_range() or "")
                finally:
                    textpage.close()
            finally:
                page.close()
    finally:
        pdf.close()

    texto_completo = "\n".join(paginas_texto)
    return {
        "numero_documento": _extrair_numero_nf_pdf(texto_completo),
        "data_documento": _extrair_data_documento_pdf(texto_completo),
        "emitente": _extrair_emitente_pdf(texto_completo),
        "itens": _extrair_itens_danfe_texto(texto_completo),
    }


def _match_por_descricao(desc_nf: str, candidatos: list[tuple[Any, str]]) -> Any | None:
    palavras_nf = set(re.findall(r"\w{3,}", _normalizar_texto_ascii(desc_nf)))
    if not palavras_nf:
        return None
    melhor: Any | None = None
    maior_score = 0.0
    for obj, desc_cand in candidatos:
        palavras_cand = set(re.findall(r"\w{3,}", _normalizar_texto_ascii(desc_cand)))
        if not palavras_cand:
            continue
        inter = palavras_nf.intersection(palavras_cand)
        score = len(inter) / max(len(palavras_nf), len(palavras_cand))
        if score > maior_score and score >= 0.45:
            maior_score = score
            melhor = obj
    return melhor


async def reconciliar_itens_com_catalogo(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    itens_extraidos: list[dict[str, Any]],
) -> list[RdoParsedDocumentoItem]:
    """Reconcilia itens extraídos de NF-e/DANFE com `rdo_painel_itens` da obra e `rdo_materiais_mestre`."""
    painel_rows = list(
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
    mestre_rows = list(
        (
            await session.execute(
                select(RdoMaterialMestre)
                .where(
                    RdoMaterialMestre.workspace_id == workspace_id,
                    RdoMaterialMestre.ativo.is_(True),
                )
                .order_by(RdoMaterialMestre.codigo_sap.asc())
            )
        )
        .scalars()
        .all()
    )

    painel_by_cod: dict[str, RdoPainelItem] = {}
    for p in painel_rows:
        cod = (p.codigo_sap or "").strip().upper()
        if cod:
            painel_by_cod[cod] = p
            clean = re.sub(r"[^A-Z0-9]", "", cod)
            if clean:
                painel_by_cod.setdefault(clean, p)

    mestre_by_cod: dict[str, RdoMaterialMestre] = {}
    for m in mestre_rows:
        cod = (m.codigo_sap or "").strip().upper()
        if cod:
            mestre_by_cod[cod] = m
            clean = re.sub(r"[^A-Z0-9]", "", cod)
            if clean:
                mestre_by_cod.setdefault(clean, m)

    painel_descs = [(p, p.descricao or "") for p in painel_rows]
    mestre_descs = [(m, m.descricao or "") for m in mestre_rows]

    resultado: list[RdoParsedDocumentoItem] = []
    for item in itens_extraidos:
        cod_nf = str(item.get("codigo") or "").strip().upper()
        desc_nf = str(item.get("descricao") or "").strip()
        und_nf = str(item.get("unidade") or "").strip().upper()
        qtd_nf = float(item.get("quantidade") or 0.0)
        clean_cod = re.sub(r"[^A-Z0-9]", "", cod_nf)

        # 1. Busca no painel da obra por código SAP
        painel_match: RdoPainelItem | None = None
        match_source = "novo"
        if cod_nf and cod_nf in painel_by_cod:
            painel_match = painel_by_cod[cod_nf]
            match_source = "painel_codigo"
        elif clean_cod and clean_cod in painel_by_cod:
            painel_match = painel_by_cod[clean_cod]
            match_source = "painel_codigo"

        # 2. Busca no painel da obra por descrição aproximada
        if painel_match is None and desc_nf:
            found_p = _match_por_descricao(desc_nf, painel_descs)
            if found_p is not None:
                painel_match = found_p
                match_source = "painel_descricao"

        if painel_match is not None:
            resultado.append(
                RdoParsedDocumentoItem(
                    item_nf_codigo=cod_nf,
                    item_nf_descricao=desc_nf,
                    item_nf_unidade=und_nf,
                    item_nf_quantidade=qtd_nf,
                    quantidade_lancamento=qtd_nf,
                    painel_item_id=painel_match.id,
                    material_mestre_id=painel_match.material_mestre_id,
                    material_sugerido_codigo=(painel_match.codigo_sap or cod_nf).strip(),
                    material_sugerido_descricao=(painel_match.descricao or desc_nf).strip(),
                    match_source=match_source,
                    cadastrar_novo=False,
                    incluir=True,
                )
            )
            continue

        # 3. Busca no catálogo mestre universal (rdo_materiais_mestre)
        mestre_match: RdoMaterialMestre | None = None
        if cod_nf and cod_nf in mestre_by_cod:
            mestre_match = mestre_by_cod[cod_nf]
            match_source = "mestre_codigo"
        elif clean_cod and clean_cod in mestre_by_cod:
            mestre_match = mestre_by_cod[clean_cod]
            match_source = "mestre_codigo"
        elif desc_nf:
            found_m = _match_por_descricao(desc_nf, mestre_descs)
            if found_m is not None:
                mestre_match = found_m
                match_source = "mestre_descricao"

        if mestre_match is not None:
            resultado.append(
                RdoParsedDocumentoItem(
                    item_nf_codigo=cod_nf,
                    item_nf_descricao=desc_nf,
                    item_nf_unidade=und_nf or mestre_match.unidade,
                    item_nf_quantidade=qtd_nf,
                    quantidade_lancamento=qtd_nf,
                    painel_item_id=None,
                    material_mestre_id=mestre_match.id,
                    material_sugerido_codigo=mestre_match.codigo_sap,
                    material_sugerido_descricao=mestre_match.descricao,
                    match_source=match_source,
                    cadastrar_novo=True,
                    incluir=True,
                )
            )
        else:
            resultado.append(
                RdoParsedDocumentoItem(
                    item_nf_codigo=cod_nf,
                    item_nf_descricao=desc_nf,
                    item_nf_unidade=und_nf or "UND",
                    item_nf_quantidade=qtd_nf,
                    quantidade_lancamento=qtd_nf,
                    painel_item_id=None,
                    material_mestre_id=None,
                    material_sugerido_codigo=cod_nf,
                    material_sugerido_descricao=desc_nf,
                    match_source="novo",
                    cadastrar_novo=True,
                    incluir=True,
                )
            )

    return resultado
