"""Exportador de 4 relatórios PDF oficiais do RDO em ReportLab puro + Pillow (cantos retos, identidade suíça).

PROIBIDO importar `pymupdf`/`fitz` ou `cv2`.
"""

from __future__ import annotations

import datetime
import io
import math
import re
import unicodedata
import uuid
from collections.abc import Sequence
from typing import Any

from PIL import Image as PILImage
from PIL import ImageOps
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as rl_canvas
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, NotFoundException
from src.slices.rdo.calc_service import (
    eh_evidencia_fusao,
    normalizar_codigo_elemento_mesa_canonico,
    normalizar_data_iso_estrita,
)
from src.slices.rdo.fotos_service import evidencia_corresponde_filtros_tipo
from src.slices.rdo.mesa_service import (
    MESES_ABREV,
    _carregar_mapa_prestadores_workspace,
    _ensure_obra,
    calcular_relatorio_financeiro_mesa,
    formatar_data_hora_br,
    formatar_data_iso_para_br,
    interpretar_filtro_prestador,
    listar_servicos_executados_mesa,
    montar_periodo_label,
    normalizar_data_iso_curta,
)
from src.slices.rdo.midia_nuvem import hidratar_originais_evidencias
from src.slices.rdo.models import (
    RdoEvidencia,
    RdoMensal,
    RdoProjetoElemento,
    RdoProjetoElementoHistorico,
)
from src.slices.storage.core_io import get_local_storage_root
from src.slices.storage.models import StoredFile

MAX_FOTOS_RELATORIO_PDF = 600
PAGE_W, PAGE_H = A4  # 595.27 x 841.89 pt

# Paleta Técnica Suíça (cantos estritamente retos)
C_NAVY = colors.Color(0.10, 0.14, 0.21)
C_SLATE = colors.Color(0.20, 0.25, 0.33)
C_TEXT = colors.Color(0.12, 0.16, 0.22)
C_MUTED = colors.Color(0.42, 0.48, 0.56)
C_SUB_LIGHT = colors.Color(0.84, 0.88, 0.96)
C_BORDER = colors.Color(0.75, 0.79, 0.85)
C_GRID = colors.Color(0.84, 0.87, 0.91)
C_BG_LIGHT = colors.Color(0.96, 0.97, 0.99)
C_BG_ZEBRA = colors.Color(0.975, 0.98, 0.99)
C_HEADER_TBL = colors.Color(0.91, 0.93, 0.96)
C_GREEN = colors.Color(0.04, 0.36, 0.24)
C_GREEN_BG = colors.Color(0.93, 0.99, 0.96)
C_GREEN_BORDER = colors.Color(0.06, 0.47, 0.34)
C_BLUE = colors.Color(0.12, 0.36, 0.76)
C_BLUE_BG = colors.Color(0.92, 0.95, 1.0)
C_PURPLE = colors.Color(0.42, 0.16, 0.65)
C_PURPLE_BG = colors.Color(0.95, 0.92, 0.99)
C_RED = colors.Color(0.58, 0.08, 0.08)
C_RED_BORDER = colors.Color(0.78, 0.25, 0.25)
C_RED_BG = colors.Color(0.99, 0.94, 0.94)
C_AMBER = colors.Color(0.60, 0.32, 0.04)
C_AMBER_BG = colors.Color(1.0, 0.98, 0.92)
C_AMBER_BORDER = colors.Color(0.85, 0.55, 0.10)
C_WHITE = colors.white


def _sanitizar_texto(texto: Any, max_len: int | None = None) -> str:
    if texto is None:
        return ""
    s = str(texto)
    for src, dst in (
        ("\r", " "),
        ("\n", " "),
        ("\t", " "),
        ("\u2014", "-"),
        ("\u2013", "-"),
        ("\u2018", "'"),
        ("\u2019", "'"),
        ("\u201c", '"'),
        ("\u201d", '"'),
        ("\u2022", "-"),
        ("\u00a0", " "),
    ):
        s = s.replace(src, dst)
    s = re.sub(r"\s+", " ", s).strip()
    s = s.encode("latin-1", "ignore").decode("latin-1")
    s = re.sub(r"\s+", " ", s).strip()
    if max_len is not None and len(s) > max_len:
        return s[: max(1, max_len - 3)].rstrip() + "..."
    return s


def _slug_arquivo(texto: str) -> str:
    norm = unicodedata.normalize("NFKD", str(texto or "")).encode("ASCII", "ignore").decode("ASCII")
    return re.sub(r"[^a-zA-Z0-9_\-]", "_", norm).strip("_").lower()


def _formatar_num_ptbr(valor: Any) -> str:
    try:
        v = float(valor or 0.0)
    except (ValueError, TypeError):
        v = 0.0
    if abs(v - round(v)) < 1e-6:
        return f"{int(round(v)):,}".replace(",", ".")
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if s.endswith(",00"):
        return s[:-3]
    if s.endswith("0") and "," in s:
        return s[:-1]
    return s


def _formatar_moeda_ptbr(valor: Any) -> str:
    try:
        v = float(valor or 0.0)
    except (ValueError, TypeError):
        v = 0.0
    neg = v < 0
    v_abs = abs(round(v, 2))
    s = f"{v_abs:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{'-' if neg else ''}R$ {s}"


def _wrap_text(texto: str, max_chars: int, max_lines: int = 3) -> list[str]:
    clean = _sanitizar_texto(texto)
    if not clean:
        return []
    words = clean.split(" ")
    lines: list[str] = []
    curr = ""
    for w in words:
        cand = f"{curr} {w}".strip()
        if len(cand) <= max_chars:
            curr = cand
        else:
            if curr:
                lines.append(curr)
                if len(lines) >= max_lines:
                    break
            curr = w[:max_chars]
    if curr and len(lines) < max_lines:
        lines.append(curr)
    if len(lines) == max_lines and len(clean) > sum(len(ln) for ln in lines) + max_lines:
        lines[-1] = _sanitizar_texto(lines[-1], max_chars - 3)
    return lines


def _carregar_imagem_pillow_para_reportlab(
    storage_path: str | None,
    *,
    max_side: int = 840,
) -> tuple[ImageReader, int, int] | None:
    """Carrega imagem do disco via Pillow, aplica EXIF transpose e converte para JPEG em memória."""
    if not storage_path:
        return None
    root = get_local_storage_root()
    clean_rel = str(storage_path).strip().lstrip("/")
    candidate = (root / clean_rel).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        return None
    try:
        with PILImage.open(candidate) as raw_img:
            img = ImageOps.exif_transpose(raw_img)
            if img.mode in ("RGBA", "P", "LA"):
                bg = PILImage.new("RGB", img.size, (255, 255, 255))
                if img.mode in ("RGBA", "LA"):
                    bg.paste(img, mask=img.split()[-1])
                else:
                    bg.paste(img)
                img = bg
            elif img.mode != "RGB":
                img = img.convert("RGB")
            w, h = img.size
            if max(w, h) > max_side:
                scale = max_side / float(max(w, h))
                w = max(1, int(w * scale))
                h = max(1, int(h * scale))
                img = img.resize((w, h), PILImage.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=82, optimize=True)
            buf.seek(0)
            return (ImageReader(buf), w, h)
    except Exception:
        return None


def _draw_top_rect(
    c: rl_canvas.Canvas,
    x: float,
    y_top: float,
    w: float,
    h: float,
    *,
    fill_color: colors.Color | None = None,
    stroke_color: colors.Color | None = None,
    line_width: float = 0.6,
) -> None:
    """Desenha retângulo de cantos 100% retos usando coordenada y_top a partir do topo da página."""
    y_bottom = PAGE_H - y_top - h
    c.saveState()
    if fill_color is not None:
        c.setFillColor(fill_color)
    if stroke_color is not None:
        c.setStrokeColor(stroke_color)
        c.setLineWidth(line_width)
    c.rect(x, y_bottom, w, h, stroke=1 if stroke_color else 0, fill=1 if fill_color else 0)
    c.restoreState()


def _draw_top_line(
    c: rl_canvas.Canvas,
    x1: float,
    y1_top: float,
    x2: float,
    y2_top: float,
    *,
    stroke_color: colors.Color = C_GRID,
    line_width: float = 0.5,
) -> None:
    c.saveState()
    c.setStrokeColor(stroke_color)
    c.setLineWidth(line_width)
    c.line(x1, PAGE_H - y1_top, x2, PAGE_H - y2_top)
    c.restoreState()


def _draw_top_text(
    c: rl_canvas.Canvas,
    x: float,
    y_top: float,
    text: str,
    *,
    font: str = "Helvetica",
    size: float = 8.0,
    color: colors.Color = C_TEXT,
    align: str = "left",
) -> None:
    c.saveState()
    c.setFont(font, size)
    c.setFillColor(color)
    y_rl = PAGE_H - y_top
    if align == "right":
        c.drawRightString(x, y_rl, text)
    elif align == "center":
        c.drawCentredString(x, y_rl, text)
    else:
        c.drawString(x, y_rl, text)
    c.restoreState()


def _draw_header_and_footer(
    c: rl_canvas.Canvas,
    *,
    margin_x: float,
    titulo: str,
    subtitulo: str,
    rodape_esq: str,
    pagina_num: int,
    total_paginas: int | None = None,
) -> None:
    content_w = PAGE_W - 2 * margin_x
    _draw_top_rect(c, margin_x, 22, content_w, 44, fill_color=C_NAVY, stroke_color=C_NAVY)
    _draw_top_text(
        c,
        margin_x + 10,
        39,
        _sanitizar_texto(titulo, 86),
        font="Helvetica-Bold",
        size=10.5,
        color=C_WHITE,
    )
    _draw_top_text(
        c,
        margin_x + 10,
        55,
        _sanitizar_texto(subtitulo, 118),
        font="Helvetica",
        size=7.5,
        color=C_SUB_LIGHT,
    )

    footer_y_top = PAGE_H - 32
    _draw_top_line(c, margin_x, footer_y_top, PAGE_W - margin_x, footer_y_top, stroke_color=C_BORDER, line_width=0.6)
    _draw_top_text(
        c,
        margin_x,
        PAGE_H - 19,
        _sanitizar_texto(rodape_esq, 90),
        font="Helvetica",
        size=7.3,
        color=C_MUTED,
    )
    pg_lbl = f"Página {pagina_num} / {total_paginas}" if total_paginas else f"Página {pagina_num}"
    _draw_top_text(
        c,
        PAGE_W - margin_x,
        PAGE_H - 19,
        pg_lbl,
        font="Helvetica-Bold",
        size=7.3,
        color=C_SLATE,
        align="right",
    )


def _draw_image_contained(
    c: rl_canvas.Canvas,
    img_info: tuple[ImageReader, int, int] | None,
    x: float,
    y_top: float,
    w: float,
    h: float,
    fallback_label: str = "Imagem não disponível",
) -> None:
    _draw_top_rect(c, x, y_top, w, h, fill_color=C_BG_ZEBRA, stroke_color=C_GRID, line_width=0.4)
    if img_info is None:
        _draw_top_text(
            c,
            x + w / 2.0,
            y_top + h / 2.0 + 3,
            fallback_label,
            font="Helvetica",
            size=7.2,
            color=C_MUTED,
            align="center",
        )
        return
    reader, iw, ih = img_info
    pad = 2.0
    box_w = max(1.0, w - 2 * pad)
    box_h = max(1.0, h - 2 * pad)
    scale = min(box_w / float(iw), box_h / float(ih))
    draw_w = iw * scale
    draw_h = ih * scale
    dx = x + (w - draw_w) / 2.0
    dy_top = y_top + (h - draw_h) / 2.0
    dy_bottom = PAGE_H - dy_top - draw_h
    c.drawImage(reader, dx, dy_bottom, width=draw_w, height=draw_h, preserveAspectRatio=True)


def _formatar_medicao_evidencia(ev: RdoEvidencia) -> str:
    partes: list[str] = []
    eh_fus = eh_evidencia_fusao(ev.secao, ev.elemento)
    if ev.metro is not None:
        if eh_fus:
            partes.append(f"{float(ev.metro):.2f} dBm")
        else:
            partes.append(f"{_formatar_num_ptbr(ev.metro)} m")
    if ev.qtd_fusoes is not None and int(ev.qtd_fusoes) > 0:
        q = int(ev.qtd_fusoes)
        partes.append(f"{q} fusão" if q == 1 else f"{q} fusões")
    return " · ".join(partes)


# =============================================================================
# 1. RELATÓRIO FOTOGRÁFICO PDF
# =============================================================================


async def gerar_pdf_relatorio_fotografico(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    secao: str | None = None,
    elementos: Sequence[str] | None = None,
    grupos_tipo: Sequence[str] | None = None,
    subtipos: Sequence[str] | None = None,
    prestador_id: str | None = None,
    modo_periodo: str = "mes",
    ano: int | None = None,
    mes: int | None = None,
    rdo_mensal_id: uuid.UUID | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    incluir_ocultas: bool = False,
    fotos_por_pagina: int = 4,
    ordenacao: str = "data_asc",
    mostrar_prestador: bool = True,
    mostrar_legenda: bool = True,
) -> tuple[bytes, str]:
    """Gera Relatório Fotográfico de Evidências em PDF A4 Retrato (1x2, 2x2 ou 2x3) com ReportLab puro."""
    obra = await _ensure_obra(session, workspace_id, obra_id)
    pessoas_map = await _carregar_mapa_prestadores_workspace(session, workspace_id)
    modo_prest, pid_sel = interpretar_filtro_prestador(prestador_id)
    d_ini = normalizar_data_iso_estrita(data_inicio, campo="data_inicio", obrigatorio=False)
    d_fim = normalizar_data_iso_estrita(data_fim, campo="data_fim", obrigatorio=False)
    if d_ini and d_fim and d_ini > d_fim:
        raise AppException(message="A data final não pode ser anterior à data inicial.", status_code=400)

    modo_norm = (modo_periodo or "mes").strip().lower()
    mes_prefix: str | None = None
    mes_label: str | None = None
    if rdo_mensal_id is not None:
        rm = (
            await session.execute(
                select(RdoMensal).where(RdoMensal.id == rdo_mensal_id, RdoMensal.obra_id == obra_id)
            )
        ).scalar_one_or_none()
        if rm is None:
            raise NotFoundException(message="Competência mensal não encontrada nesta obra.")
        mes_label = f"{MESES_ABREV.get(int(rm.mes), str(rm.mes))}/{int(rm.ano)}"
    elif modo_norm == "mes" and not (d_ini or d_fim) and ano and mes:
        mes_prefix = f"{int(ano):04d}-{int(mes):02d}"
        mes_label = f"{MESES_ABREV.get(int(mes), str(mes))}/{int(ano)}"

    stmt = (
        select(RdoEvidencia, StoredFile.storage_path)
        .outerjoin(StoredFile, StoredFile.id == RdoEvidencia.stored_file_id)
        .where(
            RdoEvidencia.obra_id == obra_id,
            RdoEvidencia.excluida.is_(False),
        )
    )
    if not incluir_ocultas:
        stmt = stmt.where(RdoEvidencia.incluir_relatorio.is_(True))
    if modo_norm == "mes" and rdo_mensal_id is not None and not (d_ini or d_fim):
        stmt = stmt.where(RdoEvidencia.rdo_mensal_id == rdo_mensal_id)
    if modo_prest == "sem_prestador":
        stmt = stmt.where(RdoEvidencia.prestador_profile_id.is_(None))
    elif modo_prest == "id" and pid_sel is not None:
        stmt = stmt.where(RdoEvidencia.prestador_profile_id == pid_sel)

    sec_norm = (secao or "").strip().lower()
    if sec_norm in ("fusao", "lancamento", "outros"):
        stmt = stmt.where(RdoEvidencia.secao == sec_norm)

    rows = (await session.execute(stmt)).all()

    filtradas: list[tuple[RdoEvidencia, str | None]] = []
    for ev, st_path in rows:
        if not st_path:
            continue  # Evidência sem arquivo no Hub ("arquivo indisponível") fica fora do relatório
        dt_ev = normalizar_data_iso_curta(ev.data_msg)
        if mes_prefix and (not dt_ev or not dt_ev.startswith(mes_prefix)):
            continue
        if modo_norm in ("intervalo", "personalizado") or d_ini or d_fim:
            if d_ini and (not dt_ev or dt_ev < d_ini):
                continue
            if d_fim and (not dt_ev or dt_ev > d_fim):
                continue
        if not evidencia_corresponde_filtros_tipo(
            ev.elemento,
            grupos_tipo=list(grupos_tipo) if grupos_tipo else None,
            subtipos=list(subtipos) if subtipos else None,
            elementos_legado=list(elementos) if elementos else None,
        ):
            continue
        filtradas.append((ev, st_path))

    if not filtradas:
        raise NotFoundException(message="Nenhuma foto encontrada para os filtros selecionados.")
    if len(filtradas) > MAX_FOTOS_RELATORIO_PDF:
        raise AppException(
            message=f"O filtro retornou {len(filtradas)} fotos (máximo permitido: {MAX_FOTOS_RELATORIO_PDF}).",
            status_code=400,
        )
    await hidratar_originais_evidencias(session, (ev.stored_file_id for ev, _ in filtradas))

    ord_norm = (ordenacao or "data_asc").strip().lower()
    if ord_norm == "data_desc":
        filtradas.sort(
            key=lambda pair: (pair[0].data_msg or "", pair[0].hora_msg or "", str(pair[0].id)),
            reverse=True,
        )
    elif ord_norm == "posicao":
        filtradas.sort(
            key=lambda pair: (
                pair[0].posicao if pair[0].posicao is not None else 999999,
                pair[0].data_msg or "",
                pair[0].hora_msg or "",
                str(pair[0].id),
            )
        )
    elif ord_norm == "elemento":
        filtradas.sort(
            key=lambda pair: (
                1 if not (pair[0].elemento or "").strip() else 0,
                (pair[0].elemento or "").lower(),
                (pair[0].nome_elemento or pair[0].lote or "").lower(),
                pair[0].data_msg or "",
            )
        )
    else:
        filtradas.sort(
            key=lambda pair: (pair[0].data_msg or "", pair[0].hora_msg or "", str(pair[0].id))
        )

    fpp_int = int(fotos_por_pagina or 4)
    if fpp_int == 2:
        per_page, cols, rows_per_page = 2, 1, 2
    elif fpp_int == 6:
        per_page, cols, rows_per_page = 6, 2, 3
    else:
        per_page, cols, rows_per_page = 4, 2, 2
    margin_x = 28.0
    content_w = PAGE_W - 2 * margin_x
    footer_y_top = PAGE_H - 32.0
    gap_x = 10.0
    gap_y = 10.0

    periodo_label = montar_periodo_label(d_ini, d_fim, mes_label)
    prestador_nome = (
        "Sem Prestador"
        if modo_prest == "sem_prestador"
        else (
            pessoas_map.get(pid_sel, {}).get("nome", "Prestador")
            if modo_prest == "id" and pid_sel
            else "Todos"
        )
    )
    emissao_str = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")

    contagem_tipos: dict[str, int] = {}
    for ev, _ in filtradas:
        k_t = (ev.elemento or "").strip() or "Pendente"
        contagem_tipos[k_t] = contagem_tipos.get(k_t, 0) + 1
    top_tipos = sorted(contagem_tipos.items(), key=lambda kv: (-kv[1], kv[0]))[:4]
    resumo_tipos_str = ", ".join(f"{k}: {v}" for k, v in top_tipos)

    total_pags = math.ceil(len(filtradas) / per_page)
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"Relatório Fotográfico - {obra.nome}")

    sub_txt = (
        f"Obra: {obra.nome}  |  Período: {periodo_label}  |  Prestador: {prestador_nome}  |  Emissão: {emissao_str}"
        if mostrar_prestador
        else f"Obra: {obra.nome}  |  Período: {periodo_label}  |  Emissão: {emissao_str}"
    )

    for page_idx, start_idx in enumerate(range(0, len(filtradas), per_page), start=1):
        if page_idx > 1:
            c.showPage()
        _draw_header_and_footer(
            c,
            margin_x=margin_x,
            titulo="RELATÓRIO FOTOGRÁFICO DE EVIDÊNCIAS",
            subtitulo=sub_txt,
            rodape_esq="Sistema de Gestão e Emissão de RDO — Rede Pronta",
            pagina_num=page_idx,
            total_paginas=total_pags,
        )

        y_grid_top = 74.0
        if page_idx == 1:
            box_h = 32.0
            _draw_top_rect(
                c,
                margin_x,
                y_grid_top,
                content_w,
                box_h,
                fill_color=C_BG_LIGHT,
                stroke_color=C_BORDER,
                line_width=0.7,
            )
            _draw_top_text(
                c,
                margin_x + 8,
                y_grid_top + 12,
                _sanitizar_texto(
                    f"Total: {len(filtradas)} foto(s)   |   Prestador: {prestador_nome}",
                    110,
                ),
                font="Helvetica-Bold",
                size=7.8,
                color=C_TEXT,
            )
            _draw_top_text(
                c,
                margin_x + 8,
                y_grid_top + 24,
                _sanitizar_texto(f"Resumo por Tipo: {resumo_tipos_str}", 110),
                font="Helvetica",
                size=7.2,
                color=C_SLATE,
            )
            y_grid_top += box_h + 8.0

        avail_h = footer_y_top - 8.0 - y_grid_top
        card_w = (content_w - (cols - 1) * gap_x) / cols
        card_h = (avail_h - (rows_per_page - 1) * gap_y) / rows_per_page

        lote = filtradas[start_idx : start_idx + per_page]
        for pos, (ev_card, card_st_path) in enumerate(lote):
            col_i = pos % cols
            row_i = pos // cols
            x0 = margin_x + col_i * (card_w + gap_x)
            y0 = y_grid_top + row_i * (card_h + gap_y)

            eh_fus = eh_evidencia_fusao(ev_card.secao, ev_card.elemento)
            if eh_fus:
                hdr_fill, accent = C_PURPLE_BG, C_PURPLE
            elif (ev_card.secao or "").lower() == "lancamento":
                hdr_fill, accent = C_BLUE_BG, C_BLUE
            else:
                hdr_fill, accent = C_BG_LIGHT, C_SLATE

            _draw_top_rect(c, x0, y0, card_w, card_h, fill_color=C_WHITE, stroke_color=C_BORDER, line_width=0.7)
            hdr_h = 18.0
            _draw_top_rect(c, x0, y0, card_w, hdr_h, fill_color=hdr_fill, stroke_color=C_BORDER, line_width=0.5)

            id_ref = f"#{ev_card.legacy_id}" if ev_card.legacy_id else f"#{str(ev_card.id)[:6]}"
            dt_br = formatar_data_iso_para_br(ev_card.data_msg)
            hora = (ev_card.hora_msg or "").strip()[:5]
            _draw_top_text(
                c,
                x0 + 5,
                y0 + 12,
                _sanitizar_texto(f"{id_ref} · {dt_br} {hora}".strip(), 28),
                font="Courier",
                size=7.2,
                color=C_TEXT,
            )

            elem_lbl = (ev_card.elemento or "").strip() or (ev_card.secao or "Pendente").capitalize()
            if not ev_card.incluir_relatorio:
                elem_lbl = f"[OCULTA] {elem_lbl}"
            _draw_top_text(
                c,
                x0 + card_w - 5,
                y0 + 12,
                _sanitizar_texto(elem_lbl, 28),
                font="Helvetica-Bold",
                size=7.1,
                color=C_AMBER if not ev_card.incluir_relatorio else accent,
                align="right",
            )

            foot_h = 19.0 + (11.0 if mostrar_prestador else 0.0) + (20.0 if mostrar_legenda else 0.0)
            img_y_top = y0 + hdr_h + 4.0
            img_h = max(30.0, card_h - hdr_h - foot_h - 8.0)
            img_info = _carregar_imagem_pillow_para_reportlab(card_st_path, max_side=800)
            _draw_image_contained(c, img_info, x0 + 4.0, img_y_top, card_w - 8.0, img_h)

            y_foot = y0 + card_h - foot_h
            _draw_top_line(c, x0, y_foot, x0 + card_w, y_foot, stroke_color=C_GRID, line_width=0.5)

            ident = (ev_card.nome_elemento or "").strip() or (ev_card.lote or "").strip() or "Sem identificação"
            med_txt = _formatar_medicao_evidencia(ev_card)
            _draw_top_text(
                c,
                x0 + 5,
                y_foot + 12,
                _sanitizar_texto(ident, 28 if med_txt else 42),
                font="Helvetica-Bold",
                size=7.6,
                color=C_TEXT,
            )
            if med_txt:
                _draw_top_text(
                    c,
                    x0 + card_w - 5,
                    y_foot + 12,
                    _sanitizar_texto(med_txt, 22),
                    font="Helvetica-Bold",
                    size=7.4,
                    color=C_GREEN,
                    align="right",
                )

            y_cur = y_foot + 16.0
            if mostrar_prestador:
                p_nm = (
                    pessoas_map.get(ev_card.prestador_profile_id, {}).get("nome", "Não informado")
                    if ev_card.prestador_profile_id
                    else "Não informado"
                )
                _draw_top_text(
                    c,
                    x0 + 5,
                    y_cur + 8,
                    _sanitizar_texto(f"Prestador: {p_nm}", 42),
                    font="Helvetica",
                    size=7.0,
                    color=C_SLATE,
                )
                y_cur += 11.0

            if mostrar_legenda:
                leg_lines = _wrap_text(ev_card.mensagem or "Sem legenda", max_chars=48, max_lines=2)
                for i_l, ln in enumerate(leg_lines):
                    _draw_top_text(
                        c,
                        x0 + 5,
                        y_cur + 7 + i_l * 8.5,
                        ln,
                        font="Helvetica",
                        size=6.7,
                        color=C_MUTED,
                    )

    c.save()
    slug_obra = _slug_arquivo(obra.nome) or "obra"
    filename = f"relatorio_fotografico_{slug_obra}_{datetime.datetime.now().strftime('%Y%m%d')}.pdf"
    return (buf.getvalue(), filename)


# =============================================================================
# 2. MESA SERVIÇOS EXECUTADOS PDF
# =============================================================================


async def gerar_pdf_mesa_servicos(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    rdo_mensal_id: uuid.UUID | None = None,
    prestador_id: str | None = None,
    tipo: str | None = None,
    codigo_lpu: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
) -> tuple[bytes, str]:
    """Gera PDF A4 Retrato de Serviços Executados da MESA em ReportLab puro."""
    dados = await listar_servicos_executados_mesa(
        session,
        workspace_id,
        obra_id,
        rdo_mensal_id=rdo_mensal_id,
        prestador_id=prestador_id,
        data_inicio=data_inicio,
        data_fim=data_fim,
    )
    resumo = dados["resumo"]
    obra_nome = str(resumo["obra_nome"])
    prestador_label = str(resumo.get("prestador_nome") or "Todos")
    periodo_label = str(resumo.get("periodo_label") or "Toda a Obra")

    lpu_filtro = (codigo_lpu or "").strip()
    tipo_filtro = (tipo or "").strip().lower()

    if lpu_filtro:
        fontes = (
            dados["lancamento"]
            if tipo_filtro == "lancamento"
            else (
                dados["fusao"]
                if tipo_filtro == "fusao"
                else dados["lancamento"] + dados["fusao"]
            )
        )
        servicos_alvo = [s for s in fontes if str(s["lpu"]).strip().upper() == lpu_filtro.upper()]
        if not servicos_alvo:
            raise NotFoundException(message=f"Serviço LPU {lpu_filtro} não encontrado.")
    else:
        servicos_alvo = [
            s
            for s in (dados["lancamento"] + dados["fusao"])
            if float(s.get("total_executado") or 0) > 0
        ]
        if not servicos_alvo:
            servicos_alvo = dados["lancamento"] + dados["fusao"]

    margin_x = 32.0
    content_w = PAGE_W - 2 * margin_x
    bottom_limit = PAGE_H - 46.0
    emissao_str = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")

    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"Serviços Executados - {obra_nome}")

    state: dict[str, Any] = {"y": 0.0, "page_num": 0}
    titulo_doc = (
        f"EXTRATO DIÁRIO DE SERVIÇO EXECUTADO — LPU {lpu_filtro}"
        if lpu_filtro
        else "RELATÓRIO DE SERVIÇOS EXECUTADOS — MESA DE CONFERÊNCIA"
    )
    sub_doc = (
        f"Obra: {obra_nome}  |  Prestador: {prestador_label}  |  "
        f"Período: {periodo_label}  |  Emissão: {emissao_str}"
    )

    def nova_pagina() -> None:
        if state["page_num"] > 0:
            c.showPage()
        state["page_num"] += 1
        _draw_header_and_footer(
            c,
            margin_x=margin_x,
            titulo=titulo_doc,
            subtitulo=sub_doc,
            rodape_esq="Sistema de Gestão e Emissão de RDO — Rede Pronta",
            pagina_num=state["page_num"],
        )
        state["y"] = 78.0

    def garantir_espaco(h: float) -> None:
        if state["page_num"] == 0 or (state["y"] + h) > bottom_limit:
            nova_pagina()

    nova_pagina()

    if not lpu_filtro:
        y0 = state["y"]
        _draw_top_rect(c, margin_x, y0, content_w, 30, fill_color=C_BG_LIGHT, stroke_color=C_BORDER, line_width=0.7)
        txt_kpi = (
            f"Prestador: {prestador_label}   |   "
            f"Executados: {resumo['total_servicos_executados']}/{resumo['total_servicos_catalogo']}   |   "
            f"Lançamento: {resumo['lancamento_executados']}   |   "
            f"Fusão: {resumo['fusao_executados']}   |   "
            f"Dias: {resumo['dias_com_producao']}"
        )
        _draw_top_text(c, margin_x + 8, y0 + 18, _sanitizar_texto(txt_kpi, 115), font="Helvetica-Bold", size=8.0, color=C_TEXT)
        state["y"] = y0 + 40.0

    col_x = [
        margin_x,
        margin_x + 68,
        margin_x + 118,
        margin_x + 180,
        margin_x + 318,
        margin_x + 422,
        PAGE_W - margin_x,
    ]

    for srv in servicos_alvo:
        apontamentos = srv.get("apontamentos") or []
        garantir_espaco(74.0)
        y = state["y"]
        eh_lanc = srv.get("tipo") == "lancamento"
        cor_borda = C_BLUE if eh_lanc else C_PURPLE
        cor_fundo = C_BLUE_BG if eh_lanc else C_PURPLE_BG

        _draw_top_rect(c, margin_x, y, content_w, 34, fill_color=cor_fundo, stroke_color=cor_borda, line_width=0.8)
        _draw_top_text(
            c,
            margin_x + 8,
            y + 13,
            _sanitizar_texto(f"[{str(srv.get('secao_nome', 'SERVIÇO')).upper()}]  LPU {srv['lpu']}", 45),
            font="Helvetica-Bold",
            size=9.0,
            color=cor_borda,
        )
        tot_fmt = _formatar_num_ptbr(srv.get("total_executado", 0))
        _draw_top_text(
            c,
            PAGE_W - margin_x - 8,
            y + 13,
            _sanitizar_texto(
                f"Total: {tot_fmt} {srv.get('unidade', '')}  ({srv.get('dias_executados', 0)} dia(s))",
                45,
            ),
            font="Helvetica-Bold",
            size=8.6,
            color=C_TEXT,
            align="right",
        )
        _draw_top_text(
            c,
            margin_x + 8,
            y + 26,
            _sanitizar_texto(srv.get("descricao") or "", 92),
            font="Helvetica",
            size=7.9,
            color=C_SLATE,
        )
        state["y"] = y + 36.0

        def cab_tabela() -> None:
            garantir_espaco(20.0)
            yt = state["y"]
            _draw_top_rect(c, col_x[0], yt, content_w, 18, fill_color=C_HEADER_TBL, stroke_color=C_BORDER, line_width=0.5)
            for cx in col_x[1:-1]:
                _draw_top_line(c, cx, yt, cx, yt + 18, stroke_color=C_BORDER, line_width=0.5)
            headers = ["DATA", "DIA", "MÊS / RDO", "PRESTADOR", "QUANTIDADE", "SALDO ACUM."]
            for i_h, h_txt in enumerate(headers):
                _draw_top_text(c, col_x[i_h] + 5, yt + 12, h_txt, font="Helvetica-Bold", size=7.3, color=C_SLATE)
            state["y"] = yt + 18.0

        cab_tabela()

        if apontamentos:
            for idx_ap, ap in enumerate(apontamentos):
                if (state["y"] + 17.0) > bottom_limit:
                    nova_pagina()
                    cab_tabela()
                yr = state["y"]
                bg_row = C_WHITE if idx_ap % 2 == 0 else C_BG_ZEBRA
                _draw_top_rect(c, col_x[0], yr, content_w, 17, fill_color=bg_row, stroke_color=C_GRID, line_width=0.4)
                for cx in col_x[1:-1]:
                    _draw_top_line(c, cx, yr, cx, yr + 17, stroke_color=C_GRID, line_width=0.4)
                un_txt = ap.get("unidade") or srv.get("unidade", "")
                _draw_top_text(c, col_x[0] + 5, yr + 11.5, _sanitizar_texto(ap.get("data_formatada") or "-", 14), font="Courier", size=7.5, color=C_TEXT)
                _draw_top_text(c, col_x[1] + 5, yr + 11.5, f"Dia {int(ap.get('dia') or 1):02d}", font="Helvetica", size=7.5, color=C_SLATE)
                _draw_top_text(c, col_x[2] + 5, yr + 11.5, _sanitizar_texto(ap.get("mes_abrev") or "-", 12), font="Helvetica", size=7.5, color=C_SLATE)
                _draw_top_text(c, col_x[3] + 5, yr + 11.5, _sanitizar_texto(ap.get("prestador_nome") or "-", 24), font="Helvetica", size=7.4, color=C_TEXT)
                _draw_top_text(c, col_x[4] + 5, yr + 11.5, f"{_formatar_num_ptbr(ap.get('quantidade', 0))} {un_txt}", font="Helvetica-Bold", size=7.7, color=C_BLUE)
                _draw_top_text(c, col_x[5] + 5, yr + 11.5, f"{_formatar_num_ptbr(ap.get('saldo_cumulativo', 0))} {un_txt}", font="Helvetica-Bold", size=7.7, color=C_GREEN)
                state["y"] = yr + 17.0

            garantir_espaco(22.0)
            ytot = state["y"]
            _draw_top_rect(c, col_x[0], ytot, content_w, 19, fill_color=C_BLUE_BG, stroke_color=C_BORDER, line_width=0.6)
            _draw_top_line(c, col_x[5], ytot, col_x[5], ytot + 19, stroke_color=C_BORDER, line_width=0.5)
            _draw_top_text(
                c,
                col_x[0] + 5,
                ytot + 12.5,
                _sanitizar_texto(f"TOTAL EXECUTADO — LPU {srv['lpu']} ({srv.get('dias_executados', 0)} dia(s))", 64),
                font="Helvetica-Bold",
                size=7.8,
                color=C_TEXT,
            )
            _draw_top_text(
                c,
                col_x[5] + 5,
                ytot + 12.5,
                f"{tot_fmt} {srv.get('unidade', '')}",
                font="Helvetica-Bold",
                size=8.4,
                color=C_GREEN,
            )
            state["y"] = ytot + 29.0
        else:
            garantir_espaco(20.0)
            yv = state["y"]
            _draw_top_rect(c, col_x[0], yv, content_w, 18, fill_color=C_WHITE, stroke_color=C_GRID, line_width=0.4)
            _draw_top_text(
                c,
                col_x[0] + 6,
                yv + 12,
                "Nenhum apontamento registrado nos RDOs para este serviço no período.",
                font="Helvetica",
                size=7.6,
                color=C_MUTED,
            )
            state["y"] = yv + 26.0

    c.save()
    slug_obra = _slug_arquivo(obra_nome) or "obra"
    hoje = datetime.datetime.now().strftime("%Y%m%d")
    filename = (
        f"extrato_servico_LPU_{_slug_arquivo(lpu_filtro)}_{slug_obra}_{hoje}.pdf"
        if lpu_filtro
        else f"servicos_executados_{slug_obra}_{hoje}.pdf"
    )
    return (buf.getvalue(), filename)


# =============================================================================
# 3. MESA RECUSADOS PDF
# =============================================================================


async def gerar_pdf_mesa_recusados(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    prestador_id: str | None = None,
    tipo_pendencia: str | None = None,
    somente_abertas: bool = True,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    incluir_fotos: bool = True,
) -> tuple[bytes, str]:
    """Gera PDF A4 Retrato de Elementos Recusados / Reprovados parametrizável para envio ao prestador."""
    obra = await _ensure_obra(session, workspace_id, obra_id)
    pessoas_map = await _carregar_mapa_prestadores_workspace(session, workspace_id)
    modo_prest, pid_sel = interpretar_filtro_prestador(prestador_id)
    d_ini = normalizar_data_iso_estrita(data_inicio, campo="data_inicio", obrigatorio=False)
    d_fim = normalizar_data_iso_estrita(data_fim, campo="data_fim", obrigatorio=False)
    if d_ini and d_fim and d_ini > d_fim:
        raise AppException(message="A data final não pode ser anterior à data inicial.", status_code=400)

    tipo_pend_flt = (tipo_pendencia or "").strip().upper()
    if tipo_pend_flt in ("", "TODOS", "TODAS"):
        tipo_pend_flt = ""

    # Carrega histórico de reprovações para obter tipo_pendencia e suportar somente_abertas=False
    hist_rep_rows = list(
        (
            await session.execute(
                select(RdoProjetoElementoHistorico)
                .where(
                    RdoProjetoElementoHistorico.obra_id == obra_id,
                    RdoProjetoElementoHistorico.workspace_id == workspace_id,
                    RdoProjetoElementoHistorico.acao == "reprovado",
                )
                .order_by(RdoProjetoElementoHistorico.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    ultima_rep_por_el: dict[uuid.UUID, RdoProjetoElementoHistorico] = {}
    for hr in hist_rep_rows:
        if hr.projeto_elemento_id not in ultima_rep_por_el:
            ultima_rep_por_el[hr.projeto_elemento_id] = hr

    stmt_elems = select(RdoProjetoElemento).where(
        RdoProjetoElemento.obra_id == obra_id,
        RdoProjetoElemento.workspace_id == workspace_id,
    )
    if somente_abertas:
        stmt_elems = stmt_elems.where(RdoProjetoElemento.status_conferencia == "reprovado")
    else:
        rep_ids = list(ultima_rep_por_el.keys())
        if rep_ids:
            stmt_elems = stmt_elems.where(
                (RdoProjetoElemento.status_conferencia == "reprovado")
                | (RdoProjetoElemento.id.in_(rep_ids))
            )
        else:
            stmt_elems = stmt_elems.where(RdoProjetoElemento.status_conferencia == "reprovado")

    elems_rep = list(
        (
            await session.execute(
                stmt_elems.order_by(RdoProjetoElemento.tipo.asc(), RdoProjetoElemento.codigo.asc())
            )
        )
        .scalars()
        .all()
    )

    ev_rows = (
        await session.execute(
            select(RdoEvidencia, StoredFile.storage_path)
            .outerjoin(StoredFile, StoredFile.id == RdoEvidencia.stored_file_id)
            .where(
                RdoEvidencia.obra_id == obra_id,
                RdoEvidencia.excluida.is_(False),
            )
            .order_by(RdoEvidencia.data_msg.desc(), RdoEvidencia.hora_msg.desc())
        )
    ).all()

    evid_por_cod: dict[str, list[tuple[RdoEvidencia, str | None]]] = {}
    for ev, st_path in ev_rows:
        if not st_path:
            continue  # Sem arquivo no Hub: não entra como foto do elemento
        raw_c = (ev.nome_elemento or "").strip() or (ev.lote or "").strip()
        ck = normalizar_codigo_elemento_mesa_canonico(raw_c)
        if ck:
            evid_por_cod.setdefault(ck, []).append((ev, st_path))

    itens_rel: list[dict[str, Any]] = []
    for el in elems_rep:
        ult_hr = ultima_rep_por_el.get(el.id)
        tipo_p_el = ((ult_hr.tipo_pendencia if ult_hr else None) or "RECUSADO").strip().upper()
        if tipo_pend_flt and tipo_p_el != tipo_pend_flt:
            continue

        dt_ref_iso: str | None = None
        if ult_hr and ult_hr.created_at:
            dt_ref_iso = ult_hr.created_at.strftime("%Y-%m-%d")
        elif el.status_atualizado_em:
            dt_ref_iso = normalizar_data_iso_curta(str(el.status_atualizado_em))

        if d_ini and (not dt_ref_iso or dt_ref_iso < d_ini):
            continue
        if d_fim and (not dt_ref_iso or dt_ref_iso > d_fim):
            continue

        ck = normalizar_codigo_elemento_mesa_canonico(el.codigo)
        evs = evid_por_cod.get(ck, [])

        if modo_prest == "id" and pid_sel is not None:
            evs_match = [pair for pair in evs if pair[0].prestador_profile_id == pid_sel]
            if not evs_match:
                continue
            evs_final = evs_match
        elif modo_prest == "sem_prestador":
            if any(pair[0].prestador_profile_id is not None for pair in evs):
                continue
            evs_final = evs
        else:
            evs_final = evs

        p_nomes: list[str] = []
        for ev_f, _ in evs_final:
            if ev_f.prestador_profile_id:
                pn = pessoas_map.get(ev_f.prestador_profile_id, {}).get("nome", "")
                if pn and pn not in p_nomes:
                    p_nomes.append(pn)

        rec_fmt, _ = formatar_data_hora_br(
            (ult_hr.created_at if ult_hr else None) or el.status_atualizado_em
        )
        motivo_txt = (
            (el.motivo_reprovacao or "").strip()
            or ((ult_hr.motivo or "").strip() if ult_hr else "")
            or "Sem motivo informado"
        )
        status_tag = "ABERTA" if el.status_conferencia == "reprovado" else "RESOLVIDA"
        itens_rel.append(
            {
                "id": el.id,
                "codigo": el.codigo,
                "tipo": el.tipo,
                "motivo": f"[{tipo_p_el} · {status_tag}] {motivo_txt}",
                "recusado_em": rec_fmt,
                "prestadores": ", ".join(p_nomes) if p_nomes else "Não informado",
                "fotos": evs_final[:4] if incluir_fotos else [],
            }
        )

    if not itens_rel:
        raise NotFoundException(
            message="Nenhum elemento recusado encontrado para os filtros selecionados."
        )
    await hidratar_originais_evidencias(
        session, (ev_f.stored_file_id for item in itens_rel for ev_f, _ in item["fotos"][:4])
    )

    prestador_label = (
        "Sem Prestador"
        if modo_prest == "sem_prestador"
        else (
            pessoas_map.get(pid_sel, {}).get("nome", "Prestador")
            if modo_prest == "id" and pid_sel
            else "Todos"
        )
    )

    margin_x = 28.0
    content_w = PAGE_W - 2 * margin_x
    bottom_limit = PAGE_H - 42.0
    emissao_str = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")

    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"Elementos Recusados - {obra.nome}")

    state: dict[str, Any] = {"y": 0.0, "page_num": 0}
    sub_txt = (
        f"Obra: {obra.nome}  |  Prestador: {prestador_label}  |  "
        f"Total: {len(itens_rel)} elemento(s)  |  Emissão: {emissao_str}"
    )

    def nova_pagina() -> None:
        if state["page_num"] > 0:
            c.showPage()
        state["page_num"] += 1
        _draw_header_and_footer(
            c,
            margin_x=margin_x,
            titulo="RELATÓRIO DE ELEMENTOS RECUSADOS — CORREÇÃO EM CAMPO",
            subtitulo=sub_txt,
            rodape_esq="Sistema de Gestão e Emissão de RDO — Rede Pronta",
            pagina_num=state["page_num"],
        )
        state["y"] = 76.0

    def garantir_espaco(h: float) -> None:
        if state["page_num"] == 0 or (state["y"] + h) > bottom_limit:
            nova_pagina()

    nova_pagina()

    for idx_el, item in enumerate(itens_rel, start=1):
        mot_lines = _wrap_text(f"Motivo da Recusa: {item['motivo']}", max_chars=96, max_lines=4)
        motivo_h = max(24.0, 10.0 + len(mot_lines) * 10.5)
        tem_fotos = incluir_fotos and len(item["fotos"]) > 0
        fotos_h = 112.0 if tem_fotos else 0.0
        bloco_h = 26.0 + motivo_h + (fotos_h + 6.0 if tem_fotos else 4.0) + 6.0

        garantir_espaco(bloco_h)
        y0 = state["y"]

        _draw_top_rect(c, margin_x, y0, content_w, bloco_h - 6.0, fill_color=C_WHITE, stroke_color=C_BORDER, line_width=0.75)
        _draw_top_rect(c, margin_x, y0, content_w, 22.0, fill_color=C_RED_BG, stroke_color=C_RED_BORDER, line_width=0.65)
        _draw_top_text(
            c,
            margin_x + 8,
            y0 + 14.5,
            _sanitizar_texto(f"#{idx_el}  [{item['tipo']}]  {item['codigo']}", 52),
            font="Helvetica-Bold",
            size=8.6,
            color=C_RED,
        )
        _draw_top_text(
            c,
            PAGE_W - margin_x - 8,
            y0 + 14.5,
            _sanitizar_texto(f"Prestador: {item['prestadores']}  |  Recusa: {item['recusado_em']}", 60),
            font="Helvetica",
            size=7.3,
            color=C_SLATE,
            align="right",
        )

        y_mot = y0 + 26.0
        _draw_top_rect(c, margin_x + 8, y_mot, content_w - 16, motivo_h, fill_color=C_RED_BG, stroke_color=C_RED_BORDER, line_width=0.45)
        for i_m, ln in enumerate(mot_lines):
            _draw_top_text(c, margin_x + 14, y_mot + 12 + i_m * 10.2, ln, font="Helvetica", size=7.8, color=C_RED)

        if tem_fotos:
            y_fot = y_mot + motivo_h + 6.0
            gap_f = 6.0
            n_cols = 4
            fw = (content_w - 16.0 - (n_cols - 1) * gap_f) / n_cols
            for i_f, (ev_f, st_path) in enumerate(item["fotos"][:4]):
                fx0 = margin_x + 8.0 + i_f * (fw + gap_f)
                fh = fotos_h - 4.0
                _draw_top_rect(c, fx0, y_fot, fw, fh, fill_color=C_BG_ZEBRA, stroke_color=C_BORDER, line_width=0.5)
                img_info = _carregar_imagem_pillow_para_reportlab(st_path, max_side=480)
                _draw_image_contained(c, img_info, fx0 + 3, y_fot + 3, fw - 6, fh - 24, fallback_label="Sem imagem")
                dt_f = formatar_data_iso_para_br(ev_f.data_msg)
                id_ref = f"#{ev_f.legacy_id}" if ev_f.legacy_id else f"#{str(ev_f.id)[:5]}"
                _draw_top_text(c, fx0 + 4, y_fot + fh - 11.5, _sanitizar_texto(f"{id_ref} · {dt_f}", 20), font="Courier", size=6.6, color=C_TEXT)
                med_f = _formatar_medicao_evidencia(ev_f)
                if med_f:
                    _draw_top_text(c, fx0 + 4, y_fot + fh - 3.5, _sanitizar_texto(med_f, 20), font="Helvetica-Bold", size=6.5, color=C_GREEN)

        state["y"] = y0 + bloco_h

    c.save()
    slug_obra = _slug_arquivo(obra.nome) or "obra"
    filename = f"elementos_recusados_{slug_obra}_{datetime.datetime.now().strftime('%Y%m%d')}.pdf"
    return (buf.getvalue(), filename)


# =============================================================================
# 4. RELATÓRIO FINANCEIRO MESA PDF (EXCLUSIVO ADMIN)
# =============================================================================


async def gerar_pdf_relatorio_financeiro(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    rdo_mensal_id: uuid.UUID | None = None,
    prestador_id: str | None = None,
    tipo: str | None = None,
    codigo_lpu: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
) -> tuple[bytes, str]:
    """Gera PDF A4 Retrato do Relatório Financeiro da MESA em ReportLab puro (uso exclusivo Admin)."""
    modo_prest, _ = interpretar_filtro_prestador(prestador_id)
    dados = await calcular_relatorio_financeiro_mesa(
        session,
        obra_id,
        prestador_id=prestador_id,
        data_inicio=data_inicio,
        data_fim=data_fim,
        codigo_lpu=codigo_lpu,
        workspace_id=workspace_id,
        rdo_mensal_id=rdo_mensal_id,
        tipo=tipo,
    )
    resumo = dados["resumo"]
    obra_nome = str(resumo["obra_nome"])
    prestador_label = str(resumo["prestador_nome"])
    periodo_label = str(resumo["periodo_label"])
    lpu_filtro = resumo.get("lpu_filtro")
    servicos_alvo = dados["servicos"]
    resumo_por_prestador = dados["resumo_por_prestador"]
    resumo_por_servico = dados["resumo_por_servico"]
    avisos = dados["avisos"]

    margin_x = 32.0
    content_w = PAGE_W - 2 * margin_x
    bottom_limit = PAGE_H - 46.0
    emissao_str = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")

    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"Relatório Financeiro - {obra_nome}")

    state: dict[str, Any] = {"y": 0.0, "page_num": 0}
    titulo_doc = (
        f"RELATÓRIO FINANCEIRO DE SERVIÇO — LPU {lpu_filtro}"
        if lpu_filtro
        else "RELATÓRIO FINANCEIRO DE SERVIÇOS EXECUTADOS"
    )
    sub_doc = (
        f"Obra: {_sanitizar_texto(obra_nome, 36)}   |   "
        f"Prestador: {_sanitizar_texto(prestador_label, 24)}   |   "
        f"Período: {periodo_label}   |   Emissão: {emissao_str}"
    )

    def nova_pagina() -> None:
        if state["page_num"] > 0:
            c.showPage()
        state["page_num"] += 1
        _draw_header_and_footer(
            c,
            margin_x=margin_x,
            titulo=titulo_doc,
            subtitulo=sub_doc,
            rodape_esq="Sistema de Gestão e Emissão de RDO — Rede Pronta (Uso Administrativo)",
            pagina_num=state["page_num"],
        )
        state["y"] = 78.0

    def garantir_espaco(h: float) -> None:
        if state["page_num"] == 0 or (state["y"] + h) > bottom_limit:
            nova_pagina()

    nova_pagina()

    # 1. Quadro Total Geral
    y0 = state["y"]
    _draw_top_rect(c, margin_x, y0, content_w, 38, fill_color=C_GREEN_BG, stroke_color=C_GREEN_BORDER, line_width=0.9)
    _draw_top_text(
        c,
        margin_x + 10,
        y0 + 13,
        _sanitizar_texto(
            f"PRESTADOR: {prestador_label.upper()}   |   SERVIÇOS: {resumo['total_servicos']}   |   "
            f"DIAS: {resumo['dias_com_producao']}   |   LANÇAMENTOS: {resumo['total_lancamentos']}",
            108,
        ),
        font="Helvetica-Bold",
        size=7.8,
        color=C_SLATE,
    )
    _draw_top_text(
        c,
        margin_x + 10,
        y0 + 30,
        f"TOTAL GERAL: {_formatar_moeda_ptbr(resumo['total_geral_valor'])}",
        font="Helvetica-Bold",
        size=11.5,
        color=C_GREEN,
    )
    state["y"] = y0 + 48.0

    # 2. Resumo por Prestador
    if modo_prest == "todos" and resumo_por_prestador:
        garantir_espaco(44.0)
        yp = state["y"]
        _draw_top_rect(c, margin_x, yp, content_w, 18, fill_color=C_SLATE, stroke_color=C_SLATE)
        _draw_top_text(c, margin_x + 8, yp + 12, "RESUMO POR PRESTADOR", font="Helvetica-Bold", size=8.0, color=C_WHITE)
        state["y"] = yp + 18.0

        pc0, pc1, pc2, pc3 = margin_x, margin_x + 310, margin_x + 412, PAGE_W - margin_x

        def cab_prest() -> None:
            garantir_espaco(18.0)
            yt = state["y"]
            _draw_top_rect(c, pc0, yt, content_w, 17, fill_color=C_HEADER_TBL, stroke_color=C_BORDER, line_width=0.5)
            _draw_top_line(c, pc1, yt, pc1, yt + 17, stroke_color=C_BORDER, line_width=0.5)
            _draw_top_line(c, pc2, yt, pc2, yt + 17, stroke_color=C_BORDER, line_width=0.5)
            _draw_top_text(c, pc0 + 6, yt + 11.5, "PRESTADOR", font="Helvetica-Bold", size=7.4, color=C_SLATE)
            _draw_top_text(c, pc2 - 6, yt + 11.5, "LANÇAMENTOS", font="Helvetica-Bold", size=7.4, color=C_SLATE, align="right")
            _draw_top_text(c, pc3 - 6, yt + 11.5, "TOTAL (R$)", font="Helvetica-Bold", size=7.4, color=C_SLATE, align="right")
            state["y"] = yt + 17.0

        cab_prest()
        for idx_p, rp in enumerate(resumo_por_prestador):
            if (state["y"] + 16.0) > bottom_limit:
                nova_pagina()
                cab_prest()
            yr = state["y"]
            bg = C_WHITE if idx_p % 2 == 0 else C_BG_ZEBRA
            _draw_top_rect(c, pc0, yr, content_w, 16, fill_color=bg, stroke_color=C_GRID, line_width=0.4)
            _draw_top_line(c, pc1, yr, pc1, yr + 16, stroke_color=C_GRID, line_width=0.4)
            _draw_top_line(c, pc2, yr, pc2, yr + 16, stroke_color=C_GRID, line_width=0.4)
            nome_lbl = _sanitizar_texto(str(rp["prestador_nome"]).upper(), 44)
            if rp.get("tem_pendencia_preco"):
                nome_lbl += " *"
            _draw_top_text(c, pc0 + 6, yr + 11, nome_lbl, font="Helvetica-Bold", size=7.6, color=C_TEXT)
            _draw_top_text(c, pc2 - 6, yr + 11, str(rp["qtd_lancamentos"]), font="Courier", size=7.6, color=C_SLATE, align="right")
            _draw_top_text(c, pc3 - 6, yr + 11, _formatar_moeda_ptbr(rp["valor_total"]), font="Helvetica-Bold", size=7.8, color=C_GREEN, align="right")
            state["y"] = yr + 16.0

        garantir_espaco(22.0)
        ytot = state["y"]
        _draw_top_rect(c, pc0, ytot, content_w, 18, fill_color=C_BLUE_BG, stroke_color=C_BORDER, line_width=0.6)
        _draw_top_line(c, pc2, ytot, pc2, ytot + 18, stroke_color=C_BORDER, line_width=0.5)
        _draw_top_text(c, pc0 + 6, ytot + 12, "TOTAL GERAL", font="Helvetica-Bold", size=7.8, color=C_TEXT)
        _draw_top_text(c, pc3 - 6, ytot + 12, _formatar_moeda_ptbr(resumo["total_geral_valor"]), font="Helvetica-Bold", size=8.2, color=C_GREEN, align="right")
        state["y"] = ytot + 26.0

    # 3. Resumo por Serviço
    if not lpu_filtro and resumo_por_servico:
        garantir_espaco(44.0)
        ys = state["y"]
        _draw_top_rect(c, margin_x, ys, content_w, 18, fill_color=C_BLUE, stroke_color=C_BLUE)
        _draw_top_text(c, margin_x + 8, ys + 12, "RESUMO POR SERVIÇO", font="Helvetica-Bold", size=8.0, color=C_WHITE)
        state["y"] = ys + 18.0

        sc0, sc1, sc2, sc3, sc4, sc5 = (
            margin_x,
            margin_x + 68,
            margin_x + 112,
            margin_x + 344,
            margin_x + 436,
            PAGE_W - margin_x,
        )

        def cab_srv() -> None:
            garantir_espaco(18.0)
            yt = state["y"]
            _draw_top_rect(c, sc0, yt, content_w, 17, fill_color=C_HEADER_TBL, stroke_color=C_BORDER, line_width=0.5)
            for cx in (sc1, sc2, sc3, sc4):
                _draw_top_line(c, cx, yt, cx, yt + 17, stroke_color=C_BORDER, line_width=0.5)
            _draw_top_text(c, sc0 + 6, yt + 11.5, "SEÇÃO", font="Helvetica-Bold", size=7.2, color=C_SLATE)
            _draw_top_text(c, sc2 - 5, yt + 11.5, "LPU", font="Helvetica-Bold", size=7.2, color=C_SLATE, align="right")
            _draw_top_text(c, sc2 + 6, yt + 11.5, "DESCRIÇÃO", font="Helvetica-Bold", size=7.2, color=C_SLATE)
            _draw_top_text(c, sc4 - 5, yt + 11.5, "QTD EXEC.", font="Helvetica-Bold", size=7.2, color=C_SLATE, align="right")
            _draw_top_text(c, sc5 - 6, yt + 11.5, "TOTAL (R$)", font="Helvetica-Bold", size=7.2, color=C_SLATE, align="right")
            state["y"] = yt + 17.0

        cab_srv()
        for idx_s, rs in enumerate(resumo_por_servico):
            if (state["y"] + 16.0) > bottom_limit:
                nova_pagina()
                cab_srv()
            yr = state["y"]
            bg = C_WHITE if idx_s % 2 == 0 else C_BG_ZEBRA
            _draw_top_rect(c, sc0, yr, content_w, 16, fill_color=bg, stroke_color=C_GRID, line_width=0.4)
            for cx in (sc1, sc2, sc3, sc4):
                _draw_top_line(c, cx, yr, cx, yr + 16, stroke_color=C_GRID, line_width=0.4)
            _draw_top_text(c, sc0 + 6, yr + 11, _sanitizar_texto(str(rs["secao_nome"]).upper(), 12), font="Helvetica-Bold", size=7.1, color=C_SLATE)
            _draw_top_text(c, sc2 - 5, yr + 11, str(rs["lpu"]), font="Courier", size=7.6, color=C_TEXT, align="right")
            _draw_top_text(c, sc2 + 6, yr + 11, _sanitizar_texto(rs["descricao"], 44), font="Helvetica", size=7.3, color=C_TEXT)
            qtd_txt = f"{_formatar_num_ptbr(rs['total_executado'])} {rs['unidade']}"
            _draw_top_text(c, sc4 - 5, yr + 11, qtd_txt, font="Helvetica-Bold", size=7.4, color=C_BLUE, align="right")
            val_txt = _formatar_moeda_ptbr(rs["valor_total"]) if rs["tem_tarifa"] else "R$ 0,00 *"
            _draw_top_text(c, sc5 - 6, yr + 11, val_txt, font="Helvetica-Bold", size=7.6, color=C_GREEN, align="right")
            state["y"] = yr + 16.0

        state["y"] += 12.0

    # 4. Blocos Diários por Serviço
    cx_list = [
        margin_x,
        margin_x + 62,
        margin_x + 196,
        margin_x + 308,
        margin_x + 378,
        margin_x + 450,
        PAGE_W - margin_x,
    ]

    for srv in servicos_alvo:
        apontamentos = srv.get("apontamentos") or []
        garantir_espaco(74.0)
        y = state["y"]
        eh_lanc = srv.get("tipo") == "lancamento"
        cor_borda = C_BLUE if eh_lanc else C_PURPLE
        cor_fundo = C_BLUE_BG if eh_lanc else C_PURPLE_BG

        _draw_top_rect(c, margin_x, y, content_w, 34, fill_color=cor_fundo, stroke_color=cor_borda, line_width=0.8)
        _draw_top_text(
            c,
            margin_x + 8,
            y + 13,
            _sanitizar_texto(f"[{str(srv.get('secao_nome', 'SERVIÇO')).upper()}]  LPU {srv['lpu']}", 42),
            font="Helvetica-Bold",
            size=9.0,
            color=cor_borda,
        )
        tot_fmt = _formatar_num_ptbr(srv.get("total_executado", 0))
        val_srv_fmt = _formatar_moeda_ptbr(srv.get("valor_total", 0))
        _draw_top_text(
            c,
            PAGE_W - margin_x - 8,
            y + 13,
            f"Total: {tot_fmt} {srv.get('unidade', '')}   |   {val_srv_fmt}",
            font="Helvetica-Bold",
            size=8.6,
            color=C_GREEN,
            align="right",
        )
        _draw_top_text(c, margin_x + 8, y + 26, _sanitizar_texto(srv.get("descricao") or "", 88), font="Helvetica", size=7.8, color=C_SLATE)
        state["y"] = y + 36.0

        def cab_fin() -> None:
            garantir_espaco(19.0)
            yt = state["y"]
            _draw_top_rect(c, cx_list[0], yt, content_w, 18, fill_color=C_HEADER_TBL, stroke_color=C_BORDER, line_width=0.5)
            for cx in cx_list[1:-1]:
                _draw_top_line(c, cx, yt, cx, yt + 18, stroke_color=C_BORDER, line_width=0.5)
            _draw_top_text(c, cx_list[0] + 5, yt + 12, "DATA", font="Helvetica-Bold", size=7.2, color=C_SLATE)
            _draw_top_text(c, cx_list[1] + 5, yt + 12, "PRESTADOR", font="Helvetica-Bold", size=7.2, color=C_SLATE)
            _draw_top_text(c, cx_list[2] + 5, yt + 12, "TIPO / ITEM", font="Helvetica-Bold", size=7.2, color=C_SLATE)
            _draw_top_text(c, cx_list[4] - 5, yt + 12, "QTD", font="Helvetica-Bold", size=7.2, color=C_SLATE, align="right")
            _draw_top_text(c, cx_list[5] - 5, yt + 12, "VL. UNIT.", font="Helvetica-Bold", size=7.2, color=C_SLATE, align="right")
            _draw_top_text(c, cx_list[6] - 5, yt + 12, "TOTAL (R$)", font="Helvetica-Bold", size=7.2, color=C_SLATE, align="right")
            state["y"] = yt + 18.0

        cab_fin()

        if apontamentos:
            for idx_ap, ap in enumerate(apontamentos):
                if (state["y"] + 17.0) > bottom_limit:
                    nova_pagina()
                    cab_fin()
                yr = state["y"]
                bg_row = C_WHITE if idx_ap % 2 == 0 else C_BG_ZEBRA
                _draw_top_rect(c, cx_list[0], yr, content_w, 16, fill_color=bg_row, stroke_color=C_GRID, line_width=0.4)
                for cx in cx_list[1:-1]:
                    _draw_top_line(c, cx, yr, cx, yr + 16, stroke_color=C_GRID, line_width=0.4)

                un_txt = ap.get("unidade") or srv.get("unidade", "")
                qtd_txt = f"{_formatar_num_ptbr(ap.get('quantidade', 0))} {un_txt}"
                st_p = ap.get("status_preco")
                if st_p == "ok" and ap.get("preco_unitario") is not None:
                    vl_txt, cor_vl = _formatar_moeda_ptbr(ap["preco_unitario"]), C_TEXT
                elif st_p == "sem_preco":
                    vl_txt, cor_vl = "Sem preço", C_AMBER
                elif st_p == "sem_tarifa":
                    vl_txt, cor_vl = "Sem tarifa", C_MUTED
                elif st_p == "sem_classificacao":
                    vl_txt, cor_vl = "S/ classif.", C_AMBER
                else:
                    vl_txt, cor_vl = "-", C_MUTED

                _draw_top_text(c, cx_list[0] + 5, yr + 11, _sanitizar_texto(ap.get("data_formatada") or "-", 12), font="Courier", size=7.4, color=C_TEXT)
                _draw_top_text(c, cx_list[1] + 5, yr + 11, _sanitizar_texto(str(ap.get("prestador_nome") or "-").upper(), 24), font="Helvetica", size=7.2, color=C_TEXT)
                _draw_top_text(c, cx_list[2] + 5, yr + 11, _sanitizar_texto(str(ap.get("item_label") or "-"), 22), font="Helvetica", size=7.2, color=C_SLATE)
                _draw_top_text(c, cx_list[4] - 5, yr + 11, qtd_txt, font="Helvetica-Bold", size=7.4, color=C_BLUE, align="right")
                _draw_top_text(c, cx_list[5] - 5, yr + 11, vl_txt, font="Helvetica", size=7.3, color=cor_vl, align="right")
                _draw_top_text(
                    c,
                    cx_list[6] - 5,
                    yr + 11,
                    _formatar_moeda_ptbr(ap.get("valor_total", 0)),
                    font="Helvetica-Bold",
                    size=7.6,
                    color=C_GREEN if st_p == "ok" else C_MUTED,
                    align="right",
                )
                state["y"] = yr + 16.0

            garantir_espaco(22.0)
            ytot = state["y"]
            _draw_top_rect(c, cx_list[0], ytot, content_w, 18, fill_color=C_BLUE_BG, stroke_color=C_BORDER, line_width=0.6)
            _draw_top_line(c, cx_list[3], ytot, cx_list[3], ytot + 18, stroke_color=C_BORDER, line_width=0.5)
            _draw_top_line(c, cx_list[4], ytot, cx_list[4], ytot + 18, stroke_color=C_BORDER, line_width=0.5)
            _draw_top_text(
                c,
                cx_list[0] + 5,
                ytot + 12,
                f"SUBTOTAL — LPU {srv['lpu']} ({srv.get('dias_executados', 0)} dia(s))",
                font="Helvetica-Bold",
                size=7.6,
                color=C_TEXT,
            )
            _draw_top_text(c, cx_list[4] - 5, ytot + 12, f"{tot_fmt} {srv.get('unidade', '')}", font="Helvetica-Bold", size=7.8, color=C_BLUE, align="right")
            _draw_top_text(c, cx_list[6] - 5, ytot + 12, val_srv_fmt, font="Helvetica-Bold", size=8.2, color=C_GREEN, align="right")
            state["y"] = ytot + 26.0
        else:
            garantir_espaco(20.0)
            yv = state["y"]
            _draw_top_rect(c, cx_list[0], yv, content_w, 18, fill_color=C_WHITE, stroke_color=C_GRID, line_width=0.4)
            _draw_top_text(c, cx_list[0] + 6, yv + 12, "Nenhum apontamento registrado para este serviço no período.", font="Helvetica", size=7.5, color=C_MUTED)
            state["y"] = yv + 24.0

    # 5. Avisos
    if avisos:
        linhas_aviso: list[str] = []
        for av in avisos:
            wrapped = _wrap_text(f"- {av}", max_chars=98, max_lines=3)
            linhas_aviso.extend(wrapped)
        box_h = 20.0 + len(linhas_aviso) * 11.0
        garantir_espaco(box_h + 6.0)
        ya = state["y"]
        _draw_top_rect(c, margin_x, ya, content_w, box_h, fill_color=C_AMBER_BG, stroke_color=C_AMBER_BORDER, line_width=0.7)
        _draw_top_text(c, margin_x + 8, ya + 12, "OBSERVAÇÕES DO FECHAMENTO FINANCEIRO", font="Helvetica-Bold", size=7.6, color=C_AMBER)
        yl = ya + 23.0
        for ln in linhas_aviso:
            _draw_top_text(c, margin_x + 8, yl, ln, font="Helvetica", size=7.2, color=C_AMBER)
            yl += 11.0
        state["y"] = ya + box_h + 8.0

    c.save()
    slug_obra = _slug_arquivo(obra_nome) or "obra"
    hoje = datetime.datetime.now().strftime("%Y%m%d")
    filename = (
        f"relatorio_financeiro_LPU_{_slug_arquivo(lpu_filtro)}_{slug_obra}_{hoje}.pdf"
        if lpu_filtro
        else f"relatorio_financeiro_servicos_{slug_obra}_{hoje}.pdf"
    )
    return (buf.getvalue(), filename)
