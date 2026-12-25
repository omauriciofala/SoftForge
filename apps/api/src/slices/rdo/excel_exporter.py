"""Exportador Excel do RDO Diário baseado no template oficial `mod_mestre_obras.xlsx`.

REGRA SAGRADA:
Nunca alterar estilos, fontes, larguras ou estrutura do template. Escrever apenas
valores operacionais nas células exatas, limpar `#VALUE!`/fórmulas residuais,
inserir fotos ativas redimensionadas (272x274 preservando aspect ratio) e executar
`trim_photo_rows` preservando células mescladas e rodapé.
"""

from __future__ import annotations

import datetime
import math
import re
import unicodedata
import uuid
from io import BytesIO
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.drawing.image import Image as OpenpyxlImage
from openpyxl.worksheet.cell_range import CellRange
from openpyxl.worksheet.worksheet import Worksheet
from PIL import Image as PILImage
from PIL import ImageOps
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import NotFoundException
from src.core.logging import logger
from src.slices.rdo.calc_service import eh_evidencia_fusao, normalizar_data_iso_estrita
from src.slices.rdo.midia_nuvem import hidratar_originais_evidencias
from src.slices.rdo.models import (
    RdoDiario,
    RdoEvidencia,
    RdoMaterialGrade,
    RdoMensal,
    RdoObra,
    RdoServicoGrade,
    RdoTrecho,
    RdoValor,
)
from src.slices.storage.core_io import resolve_local_storage_file_path
from src.slices.storage.models import StoredFile

TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "mod_mestre_obras.xlsx"

MESES_ABREV: dict[int, str] = {
    1: "JAN",
    2: "FEV",
    3: "MAR",
    4: "ABR",
    5: "MAI",
    6: "JUN",
    7: "JUL",
    8: "AGO",
    9: "SET",
    10: "OUT",
    11: "NOV",
    12: "DEZ",
}

LANC_PHOTO_COLS = ["C", "F", "I", "O", "R", "U"]
FUS_PHOTO_COLS = ["AA", "AD", "AG", "AM", "AP", "AS"]


def get_template_last_photo_row(ws: Worksheet) -> int:
    """Detecta dinamicamente a última linha da seção de fotos no template (fallback 115)."""
    for m in ws.merged_cells.ranges:
        if m.min_col == 1 and m.max_col == 1 and m.min_row == 2 and m.max_row > 55:
            return int(m.max_row) - 1
    return 115


def trim_photo_rows(ws: Worksheet, last_used_row: int, end_del: int | None = None) -> None:
    """Remove linhas de fotos excedentes em branco, ajustando mesclagens e rodapé."""
    if end_del is None:
        end_del = get_template_last_photo_row(ws)

    if last_used_row >= end_del:
        return

    start_del = last_used_row + 1
    amount = end_del - start_del + 1

    # 1. Ajustar células mescladas
    for m in list(ws.merged_cells.ranges):
        if m.min_row >= start_del and m.max_row <= end_del:
            ws.merged_cells.remove(m)
        elif m.min_row > end_del:
            ws.merged_cells.remove(m)
            shifted = CellRange(
                min_col=m.min_col,
                min_row=m.min_row - amount,
                max_col=m.max_col,
                max_row=m.max_row - amount,
            )
            ws.merged_cells.add(shifted)
        elif m.min_row < start_del and m.max_row >= start_del:
            ws.merged_cells.remove(m)
            shortened = CellRange(
                min_col=m.min_col,
                min_row=m.min_row,
                max_col=m.max_col,
                max_row=m.max_row - amount,
            )
            ws.merged_cells.add(shortened)

    # 2. Deletar linhas no openpyxl
    ws.delete_rows(start_del, amount)

    # 3. Reposicionar dimensões de linhas
    new_dims: dict[Any, Any] = {}
    for r, dim in ws.row_dimensions.items():
        if not isinstance(r, int) or r < start_del:
            new_dims[r] = dim
        elif r > end_del:
            dim.index = r - amount
            new_dims[r - amount] = dim
    ws.row_dimensions = new_dims


def _limpar_formulas_planilha(ws: Worksheet) -> None:
    """Remove qualquer fórmula ou erro `#VALUE!` residual mantendo valores puros."""
    for row in ws.iter_rows(values_only=False):
        for cell in row:
            if isinstance(cell.value, str) and (
                cell.value.startswith("=") or cell.value == "#VALUE!"
            ):
                cell.value = None


def _resolver_caminho_foto_stored_file(storage_path: str | None) -> Path | None:
    """Resolve `StoredFile.storage_path` para um arquivo local existente."""
    raw = (storage_path or "").strip()
    if not raw:
        return None
    try:
        resolved = resolve_local_storage_file_path(raw)
        if resolved.exists() and resolved.is_file():
            return resolved
    except Exception:
        pass
    direct = Path(raw)
    if direct.is_absolute() and direct.exists() and direct.is_file():
        return direct
    return None


def _inserir_foto_excel(
    ws: Worksheet,
    file_path: Path,
    anchor_cell: str,
    *,
    max_w: int = 272,
    max_h: int = 274,
    buffers_keepalive: list[BytesIO] | None = None,
) -> bool:
    """Redimensiona foto via Pillow preservando aspect ratio dentro de `272x274` e insere na célula."""
    if not file_path.exists():
        return False
    try:
        with PILImage.open(file_path) as opened_img:
            pimg: PILImage.Image = ImageOps.exif_transpose(opened_img)
            orig_w, orig_h = pimg.size
            if orig_w <= 0 or orig_h <= 0:
                return False

            ratio = min(max_w / float(orig_w), max_h / float(orig_h))
            new_w = max(1, int(orig_w * ratio))
            new_h = max(1, int(orig_h * ratio))

            # Redimensionar imagem para limite razoável mantendo nitidez na planilha
            target_scale = min(1.0, 800.0 / float(max(orig_w, orig_h)))
            if target_scale < 1.0:
                resized = pimg.resize(
                    (max(1, int(orig_w * target_scale)), max(1, int(orig_h * target_scale))),
                    PILImage.Resampling.LANCZOS,
                )
            else:
                resized = pimg.copy()

            if resized.mode in ("RGBA", "P"):
                rgb = PILImage.new("RGB", resized.size, (255, 255, 255))
                if resized.mode == "RGBA":
                    rgb.paste(resized, mask=resized.split()[3])
                else:
                    rgb.paste(resized)
                resized = rgb
            elif resized.mode != "RGB":
                resized = resized.convert("RGB")

            buf = BytesIO()
            resized.save(buf, format="JPEG", quality=82, optimize=True)
            buf.seek(0)

        img = OpenpyxlImage(buf)
        img.width = new_w
        img.height = new_h
        img.anchor = anchor_cell
        ws.add_image(img)
        if buffers_keepalive is not None:
            buffers_keepalive.append(buf)
        return True
    except Exception as exc:
        logger.warning("Aviso ao inserir foto RDO %s em %s: %s", file_path, anchor_cell, exc)
        return False


def _sanitizar_nome_arquivo_obra(nome: str) -> str:
    norm = unicodedata.normalize("NFKD", nome or "Obra").encode("ASCII", "ignore").decode("ASCII")
    clean = re.sub(r"[^a-zA-Z0-9_\-]+", "_", norm).strip("_")
    return clean or "Obra"


async def exportar_diario_excel(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    data_iso: str,
) -> tuple[bytes, str]:
    """Gera a planilha `.xlsx` de um RDO diário específico a partir do template oficial."""
    data_norm = normalizar_data_iso_estrita(data_iso, campo="data_iso", obrigatorio=True)
    assert data_norm is not None
    dt = datetime.date.fromisoformat(data_norm)

    if not TEMPLATE_PATH.exists():
        raise FileNotFoundError(f"Template oficial não encontrado em: {TEMPLATE_PATH}")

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

    mensal = (
        await session.execute(
            select(RdoMensal).where(
                RdoMensal.obra_id == obra_id,
                RdoMensal.ano == dt.year,
                RdoMensal.mes == dt.month,
            )
        )
    ).scalar_one_or_none()

    diario = (
        await session.execute(
            select(RdoDiario).where(
                RdoDiario.obra_id == obra_id,
                RdoDiario.data == data_norm,
            )
        )
    ).scalar_one_or_none()

    servicos_ativos = list(
        (
            await session.execute(
                select(RdoServicoGrade)
                .where(
                    RdoServicoGrade.workspace_id == workspace_id,
                    RdoServicoGrade.ativo.is_(True),
                )
                .order_by(RdoServicoGrade.ordem.asc(), RdoServicoGrade.id.asc())
            )
        )
        .scalars()
        .all()
    )
    materiais_ativos = list(
        (
            await session.execute(
                select(RdoMaterialGrade)
                .where(
                    RdoMaterialGrade.workspace_id == workspace_id,
                    RdoMaterialGrade.ativo.is_(True),
                )
                .order_by(RdoMaterialGrade.ordem.asc(), RdoMaterialGrade.id.asc())
            )
        )
        .scalars()
        .all()
    )

    valores_dia: list[RdoValor] = []
    trechos_dia: list[RdoTrecho] = []
    if diario is not None:
        valores_dia = list(
            (
                await session.execute(
                    select(RdoValor).where(RdoValor.rdo_diario_id == diario.id)
                )
            )
            .scalars()
            .all()
        )
        trechos_dia = list(
            (
                await session.execute(
                    select(RdoTrecho)
                    .where(RdoTrecho.rdo_diario_id == diario.id)
                    .order_by(RdoTrecho.ordem_item.asc(), RdoTrecho.excel_row.asc(), RdoTrecho.id.asc())
                )
            )
            .scalars()
            .all()
        )

    evidencias_dia = list(
        (
            await session.execute(
                select(RdoEvidencia)
                .where(
                    RdoEvidencia.obra_id == obra_id,
                    RdoEvidencia.data_msg == data_norm,
                    RdoEvidencia.excluida.is_(False),
                    RdoEvidencia.incluir_relatorio.is_(True),
                )
                .order_by(RdoEvidencia.hora_msg.asc(), RdoEvidencia.id.asc())
            )
        )
        .scalars()
        .all()
    )
    stored_file_ids = [ev.stored_file_id for ev in evidencias_dia if ev.stored_file_id is not None]
    stored_files_map: dict[uuid.UUID, StoredFile] = {}
    if stored_file_ids:
        sf_rows = (
            await session.execute(select(StoredFile).where(StoredFile.id.in_(stored_file_ids)))
        ).scalars().all()
        stored_files_map = {sf.id: sf for sf in sf_rows}
        await hidratar_originais_evidencias(session, stored_files_map.keys())

    # Abrir template oficial sem alterar estilos/fontes/larguras
    wb = openpyxl.load_workbook(str(TEMPLATE_PATH), data_only=False)
    sheet_map = {name.upper(): name for name in wb.sheetnames}
    if "1" not in sheet_map:
        raise ValueError(f"Template inválido: aba '1' não encontrada em {wb.sheetnames}")

    ws_dia = wb[sheet_map["1"]]
    for s_key in ("PAINEL", "TOTAL"):
        if s_key in sheet_map:
            wb.remove(wb[sheet_map[s_key]])

    ws_dia.title = f"{dt.day:02d}-{dt.month:02d}-{dt.year:04d}"
    wb.active = ws_dia

    # Limpar fórmulas residuais e #VALUE!
    _limpar_formulas_planilha(ws_dia)
    ws_dia["C3"].value = None
    ws_dia["AA3"].value = None

    # Cabeçalho da obra e data
    ticket_val = (mensal.ticket if mensal and mensal.ticket else obra.ticket_padrao) or ""
    ws_dia["E4"].value = obra.nome or ""
    ws_dia["AC4"].value = obra.nome or ""
    ws_dia["N4"].value = obra.codigo_projeto or ""
    ws_dia["AL4"].value = obra.codigo_projeto or ""
    ws_dia["E5"].value = ticket_val
    ws_dia["AC5"].value = ticket_val
    ws_dia["N5"].value = obra.eps or ""
    ws_dia["AL5"].value = obra.eps or ""
    ws_dia["U5"].value = obra.codigo_deposito or ""
    ws_dia["AS5"].value = obra.codigo_deposito or ""

    mes_str = MESES_ABREV.get(dt.month, f"{dt.month:02d}")
    ws_dia["U4"].value = float(dt.day)
    ws_dia["V4"].value = mes_str
    ws_dia["W4"].value = float(dt.year)
    ws_dia["AS4"].value = float(dt.day)
    ws_dia["AT4"].value = mes_str
    ws_dia["AU4"].value = float(dt.year)

    # Limpar slots de serviços (linhas 11..17)
    for r in range(11, 18):
        for col_c in ("C", "D", "J", "O", "P", "V", "AA", "AB", "AH", "AM", "AN", "AT"):
            ws_dia[f"{col_c}{r}"].value = None
        for col_q in ("K", "W", "AI", "AU"):
            ws_dia[f"{col_q}{r}"].value = 0

    catalogo_pos_map: dict[tuple[str, str], tuple[str, int]] = {}
    for sc in servicos_ativos:
        row_idx = int(sc.excel_row or 0)
        if not (11 <= row_idx <= 17):
            continue
        lpu_val = (sc.lpu or "").strip()
        desc_val = sc.descricao or ""
        und_val = sc.unidade or ""
        col_q = (sc.col_qtd or "").strip().upper()
        tipo_s = (sc.tipo or "").strip().lower()
        if lpu_val and col_q in ("K", "W", "AI", "AU"):
            sec_k = "lancamento_servico" if tipo_s == "lancamento" else "fusao_servico"
            catalogo_pos_map[(sec_k, lpu_val.upper())] = (col_q, row_idx)

        if tipo_s == "lancamento":
            if col_q == "K":
                ws_dia[f"C{row_idx}"].value = lpu_val
                ws_dia[f"D{row_idx}"].value = desc_val
                ws_dia[f"J{row_idx}"].value = und_val
            elif col_q == "W":
                ws_dia[f"O{row_idx}"].value = lpu_val
                ws_dia[f"P{row_idx}"].value = desc_val
                ws_dia[f"V{row_idx}"].value = und_val
        elif tipo_s == "fusao":
            if col_q == "AI":
                ws_dia[f"AA{row_idx}"].value = lpu_val
                ws_dia[f"AB{row_idx}"].value = desc_val
                ws_dia[f"AH{row_idx}"].value = und_val
            elif col_q == "AU":
                ws_dia[f"AM{row_idx}"].value = lpu_val
                ws_dia[f"AN{row_idx}"].value = desc_val
                ws_dia[f"AT{row_idx}"].value = und_val

    # Limpar slots de materiais (linhas 34..53)
    for r in range(34, 54):
        for col_c in ("C", "E", "J", "O", "Q", "V", "AA", "AC", "AH", "AM", "AO", "AT"):
            ws_dia[f"{col_c}{r}"].value = None
        for col_q in ("K", "W", "AI", "AU"):
            ws_dia[f"{col_q}{r}"].value = 0

    for mc in materiais_ativos:
        row_idx = int(mc.excel_row or 0)
        if not (34 <= row_idx <= 53):
            continue
        sap_val = (mc.codigo_sap or "").strip()
        desc_val = mc.descricao or ""
        und_val = mc.unidade or ""
        col_q = (mc.col_qtd or "").strip().upper()
        tipo_m = (mc.tipo or "").strip().lower()
        if sap_val and col_q in ("K", "W", "AI", "AU"):
            sec_k = "lancamento_material" if tipo_m == "lancamento" else "fusao_material"
            catalogo_pos_map[(sec_k, sap_val.upper())] = (col_q, row_idx)

        if tipo_m == "lancamento":
            if col_q == "K":
                ws_dia[f"C{row_idx}"].value = sap_val
                ws_dia[f"E{row_idx}"].value = desc_val
                ws_dia[f"J{row_idx}"].value = und_val
            elif col_q == "W":
                ws_dia[f"O{row_idx}"].value = sap_val
                ws_dia[f"Q{row_idx}"].value = desc_val
                ws_dia[f"V{row_idx}"].value = und_val
        elif tipo_m == "fusao":
            if col_q == "AI":
                ws_dia[f"AA{row_idx}"].value = sap_val
                ws_dia[f"AC{row_idx}"].value = desc_val
                ws_dia[f"AH{row_idx}"].value = und_val
            elif col_q == "AU":
                ws_dia[f"AM{row_idx}"].value = sap_val
                ws_dia[f"AO{row_idx}"].value = desc_val
                ws_dia[f"AT{row_idx}"].value = und_val

    # Escrever valores operacionais (serviços e materiais)
    for val in valores_dia:
        cod_k = (val.codigo or "").strip().upper()
        sec_k = val.secao
        if cod_k and (sec_k, cod_k) in catalogo_pos_map:
            col, row_idx = catalogo_pos_map[(sec_k, cod_k)]
        else:
            col = (val.col_qtd or "").strip().upper()
            row_idx = int(val.excel_row or 0)
            if col not in ("K", "W", "AI", "AU") or not (
                (11 <= row_idx <= 17) or (34 <= row_idx <= 53)
            ):
                continue

        qtd = float(val.quantidade or 0.0)
        if row_idx >= 34 or sec_k in ("lancamento_material", "fusao_material"):
            qtd_ceil = float(math.ceil(qtd)) if qtd > 0 else 0.0
            ws_dia[f"{col}{row_idx}"].value = int(qtd_ceil) if qtd_ceil == int(qtd_ceil) else qtd_ceil
        else:
            ws_dia[f"{col}{row_idx}"].value = qtd

    # Escrever trechos (Lançamento e Fusão, linhas 21..30)
    for tr in trechos_dia:
        r = int(tr.excel_row or 0)
        if not (21 <= r <= 30):
            continue
        lado = (tr.col_lado or "").strip().lower()
        if tr.secao == "lancamento":
            tem_trecho = bool(
                (tr.lote and tr.lote.strip())
                or (tr.bobina and tr.bobina.strip())
                or float(tr.metro_inicio or 0.0) > 0
                or float(tr.quantidade or 0.0) > 0
            )
            if not tem_trecho:
                continue
            m_ini = float(tr.metro_inicio or 0.0)
            m_fim = float(tr.metro_fim or 0.0)
            qtd_m = float(tr.quantidade) if float(tr.quantidade or 0.0) > 0 else abs(m_ini - m_fim)
            if lado == "col1":
                if tr.lote:
                    ws_dia[f"C{r}"].value = tr.lote
                if tr.bobina:
                    ws_dia[f"D{r}"].value = tr.bobina
                ws_dia[f"E{r}"].value = m_ini
                ws_dia[f"F{r}"].value = m_fim
                if tr.cx_de:
                    ws_dia[f"G{r}"].value = tr.cx_de
                if tr.cx_de_num:
                    ws_dia[f"H{r}"].value = tr.cx_de_num
                if tr.cx_ate:
                    ws_dia[f"I{r}"].value = tr.cx_ate
                if tr.cx_ate_num:
                    ws_dia[f"J{r}"].value = tr.cx_ate_num
                if qtd_m > 0:
                    ws_dia[f"K{r}"].value = float(qtd_m)
            elif lado == "col2":
                if tr.lote:
                    ws_dia[f"O{r}"].value = tr.lote
                if tr.bobina:
                    ws_dia[f"P{r}"].value = tr.bobina
                ws_dia[f"Q{r}"].value = m_ini
                ws_dia[f"R{r}"].value = m_fim
                if tr.cx_de:
                    ws_dia[f"S{r}"].value = tr.cx_de
                if tr.cx_de_num:
                    ws_dia[f"T{r}"].value = tr.cx_de_num
                if tr.cx_ate:
                    ws_dia[f"U{r}"].value = tr.cx_ate
                if tr.cx_ate_num:
                    ws_dia[f"V{r}"].value = tr.cx_ate_num
                if qtd_m > 0:
                    ws_dia[f"W{r}"].value = float(qtd_m)
        elif tr.secao == "fusao":
            col_map_fus = {
                "col1": ("AA", "AD"),
                "col2": ("AF", "AI"),
                "col3": ("AM", "AP"),
                "col4": ("AR", "AU"),
            }
            cols_f = col_map_fus.get(lado)
            if cols_f is not None:
                c_cx, c_q = cols_f
                if tr.caixa:
                    ws_dia[f"{c_cx}{r}"].value = tr.caixa
                if tr.quantidade is not None and float(tr.quantidade) != 0.0:
                    ws_dia[f"{c_q}{r}"].value = float(tr.quantidade)

    # Inserir fotos ativas do dia (lidas via StoredFile.storage_path)
    template_last_photo_row = get_template_last_photo_row(ws_dia)
    max_template_pares = max(12, (template_last_photo_row - 55) // 2)
    max_fotos_secao = max_template_pares * 6

    fotos_lanc: list[dict[str, Any]] = []
    fotos_fus: list[dict[str, Any]] = []
    for ev in evidencias_dia:
        secao_foto = "fusao" if eh_evidencia_fusao(ev.secao, ev.elemento) else "lancamento"
        pos_val = int(ev.posicao) if (ev.posicao is not None and ev.posicao > 0) else 999999
        nome_elem = (ev.nome_elemento or "").strip()
        if not nome_elem and secao_foto == "fusao" and ev.lote:
            nome_elem = ev.lote.strip()
        leg_val = nome_elem or (ev.mensagem or "").strip() or ev.arquivo_nome
        sf = stored_files_map.get(ev.stored_file_id) if ev.stored_file_id is not None else None
        photo_path = _resolver_caminho_foto_stored_file(sf.storage_path if sf is not None else None)
        item_foto = {
            "legenda": leg_val,
            "path": photo_path,
            "posicao": pos_val,
            "hora_msg": str(ev.hora_msg or ""),
            "id": str(ev.id),
        }
        if secao_foto == "fusao":
            fotos_fus.append(item_foto)
        else:
            fotos_lanc.append(item_foto)

    fotos_lanc.sort(key=lambda x: (x["posicao"], x["hora_msg"], x["id"]))
    fotos_fus.sort(key=lambda x: (x["posicao"], x["hora_msg"], x["id"]))
    fotos_lanc = fotos_lanc[:max_fotos_secao]
    fotos_fus = fotos_fus[:max_fotos_secao]

    used_lanc_pares = math.ceil(len(fotos_lanc) / 6) if fotos_lanc else 0
    used_fus_pares = math.ceil(len(fotos_fus) / 6) if fotos_fus else 0
    max_used_pares = max(used_lanc_pares, used_fus_pares)

    buffers_keepalive: list[BytesIO] = []
    for p_idx in range(max_used_pares):
        r_leg = 56 + (p_idx * 2)
        r_foto = 57 + (p_idx * 2)
        for c_idx, c_lanc in enumerate(LANC_PHOTO_COLS):
            slot_idx = p_idx * 6 + c_idx
            if slot_idx < len(fotos_lanc):
                foto = fotos_lanc[slot_idx]
                ws_dia[f"{c_lanc}{r_leg}"].value = foto["legenda"] or None
                if foto["path"] is not None:
                    _inserir_foto_excel(
                        ws_dia,
                        foto["path"],
                        f"{c_lanc}{r_foto}",
                        buffers_keepalive=buffers_keepalive,
                    )
            else:
                ws_dia[f"{c_lanc}{r_leg}"].value = None

        for c_idx, c_fus in enumerate(FUS_PHOTO_COLS):
            slot_idx = p_idx * 6 + c_idx
            if slot_idx < len(fotos_fus):
                foto = fotos_fus[slot_idx]
                ws_dia[f"{c_fus}{r_leg}"].value = foto["legenda"] or None
                if foto["path"] is not None:
                    _inserir_foto_excel(
                        ws_dia,
                        foto["path"],
                        f"{c_fus}{r_foto}",
                        buffers_keepalive=buffers_keepalive,
                    )
            else:
                ws_dia[f"{c_fus}{r_leg}"].value = None

    last_used_row = 55 + (max_used_pares * 2) if max_used_pares > 0 else 55
    trim_photo_rows(ws_dia, last_used_row, end_del=template_last_photo_row)

    # Varredura final garantindo ausência total de #VALUE! ou fórmulas residuais
    _limpar_formulas_planilha(ws_dia)

    output = BytesIO()
    wb.save(output)
    filename = f"RDO_{_sanitizar_nome_arquivo_obra(obra.nome)}_{data_norm}.xlsx"
    return output.getvalue(), filename
