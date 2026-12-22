from __future__ import annotations

import base64
import html
import io
import re
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    Image as RLImage,
)
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from src.slices.themes.schemas import TenantProfileConfig

SAO_PAULO_TZ = ZoneInfo("America/Sao_Paulo")

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_DATA_URI_IMAGE_RE = re.compile(
    r"^data:image/(?:png|jpeg|jpg|webp);base64,([A-Za-z0-9+/=\s]+)$",
    re.IGNORECASE,
)
_FILENAME_SAFE_RE = re.compile(r"[^0-9A-Za-z._-]+")

SLATE_900 = colors.HexColor("#0f172a")
SLATE_800 = colors.HexColor("#1e293b")
SLATE_700 = colors.HexColor("#334155")
SLATE_600 = colors.HexColor("#475569")
SLATE_500 = colors.HexColor("#64748b")
SLATE_400 = colors.HexColor("#94a3b8")
SLATE_300 = colors.HexColor("#cbd5e1")
SLATE_200 = colors.HexColor("#e2e8f0")
SLATE_100 = colors.HexColor("#f1f5f9")
SLATE_50 = colors.HexColor("#f8fafc")

EMERALD_HEX = "#047857"
ROSE_HEX = "#be123c"
NEUTRAL_HEX = "#334155"
MUTED_HEX = "#64748b"

TAB_LABELS: dict[str, str] = {
    "all": "Todos",
    "receivable": "Receitas",
    "payable": "Despesas",
    "transfers": "Transferências",
}

SETTLEMENT_KIND_LABELS: dict[str, str] = {
    "full": "Baixa total",
    "partial": "Baixa parcial",
    "direct": "Avulso / Direto",
}

CONTENT_WIDTH_MM = 190.0


def sanitize_filename_token(raw: str | None, fallback: str = "geral") -> str:
    """Normaliza um token de texto para uso seguro em nomes de arquivo Content-Disposition."""
    cleaned = _FILENAME_SAFE_RE.sub("-", str(raw or "").strip()).strip("-._")
    return cleaned or fallback


def _resolve_accent_color(primary_color: str | None) -> colors.Color:
    candidate = str(primary_color or "").strip()
    if _HEX_COLOR_RE.match(candidate):
        return colors.HexColor(candidate)
    return SLATE_800


def _esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=False)


def _format_brl(value: float | int | None) -> str:
    num = float(value or 0.0)
    formatted = f"{abs(num):,.2f}"
    return formatted.replace(",", "_").replace(".", ",").replace("_", ".")


def _format_signed_brl(value: float | int | None, *, kind: str) -> tuple[str, str]:
    """Retorna (texto formatado com sinal, cor hex) para valores financeiros."""
    num = round(float(value or 0.0), 2)
    if kind == "transfer":
        return f"R$ {_format_brl(num)}", NEUTRAL_HEX
    if kind == "in":
        return f"+ R$ {_format_brl(num)}", EMERALD_HEX
    if kind == "out":
        return f"- R$ {_format_brl(num)}", ROSE_HEX
    # net
    if num > 0:
        return f"+ R$ {_format_brl(num)}", EMERALD_HEX
    if num < 0:
        return f"- R$ {_format_brl(num)}", ROSE_HEX
    return f"R$ {_format_brl(0.0)}", NEUTRAL_HEX


def _format_date_br(iso: str | None) -> str:
    if not iso:
        return "—"
    parts = str(iso)[:10].split("-")
    if len(parts) != 3:
        return str(iso)
    return f"{parts[2]}/{parts[1]}/{parts[0]}"


def _format_period_label(filters: dict[str, Any]) -> str:
    date_from = filters.get("date_from")
    date_to = filters.get("date_to")
    if date_from and date_to:
        return f"{_format_date_br(str(date_from))} a {_format_date_br(str(date_to))}"
    period = str(filters.get("period") or "").strip()
    return period or "Todo o período"


def _load_logo_flowable(logo_url: str | None) -> RLImage | None:
    """Carrega logo apenas de data-URI em base64 (sem requisições HTTP externas)."""
    raw = str(logo_url or "").strip()
    if not raw:
        return None
    match = _DATA_URI_IMAGE_RE.match(raw)
    if not match:
        return None
    try:
        decoded = base64.b64decode(match.group(1), validate=False)
        with PILImage.open(io.BytesIO(decoded)) as img:
            converted = img.convert("RGBA") if img.mode in ("RGBA", "LA", "P") else img.convert("RGB")
            orig_w, orig_h = converted.size
            if orig_w <= 0 or orig_h <= 0:
                return None
            out_buf = io.BytesIO()
            converted.save(out_buf, format="PNG")
            out_buf.seek(0)
        max_w = 32.0 * mm
        max_h = 11.0 * mm
        scale = min(max_w / float(orig_w), max_h / float(orig_h))
        width = max(1.0, float(orig_w) * scale)
        height = max(1.0, float(orig_h) * scale)
        return RLImage(out_buf, width=width, height=height)
    except Exception:
        return None


def _lookup_name(items: Any, item_id: Any, *, include_code: bool = False) -> str | None:
    target = str(item_id or "").strip()
    if not target or not isinstance(items, list):
        return None
    for item in items:
        if not isinstance(item, dict):
            continue
        if str(item.get("id") or "") == target:
            name = str(item.get("display_name") or item.get("trade_name") or item.get("name") or "").strip()
            code = str(item.get("code") or "").strip()
            if include_code and code and name:
                return f"{code} · {name}"
            return name or None
    return None


def _build_filter_summary(
    filters: dict[str, Any],
    deps: dict[str, Any],
    rows: list[dict[str, Any]],
) -> str:
    parts: list[str] = []

    tab_key = str(filters.get("tab") or "all").strip().lower()
    parts.append(f"Aba: {TAB_LABELS.get(tab_key, tab_key)}")

    account_id = filters.get("account_id")
    if account_id:
        acc_name = _lookup_name(deps.get("accounts"), account_id) or str(account_id)
        parts.append(f"Conta: {acc_name}")

    kind_key = str(filters.get("settlement_kind") or "all").strip().lower()
    if kind_key != "all":
        parts.append(f"Baixa: {SETTLEMENT_KIND_LABELS.get(kind_key, kind_key)}")

    category_id = filters.get("category_id")
    if category_id:
        cat_name = _lookup_name(deps.get("categories"), category_id, include_code=True) or str(category_id)
        parts.append(f"Categoria: {cat_name}")

    cost_center_id = filters.get("cost_center_id")
    if cost_center_id:
        cc_name = _lookup_name(deps.get("cost_centers"), cost_center_id, include_code=True) or str(cost_center_id)
        parts.append(f"Centro de Custo: {cc_name}")

    party_id = filters.get("party_id")
    if party_id:
        party_name = _lookup_name(deps.get("parties"), party_id)
        if not party_name:
            for row in rows:
                candidate = str(row.get("party_name") or "").strip()
                if candidate:
                    party_name = candidate
                    break
        parts.append(f"Cliente/Fornecedor: {party_name or str(party_id)}")

    payment_method_id = filters.get("payment_method_id")
    if payment_method_id:
        pm_name = _lookup_name(deps.get("payment_methods"), payment_method_id) or str(payment_method_id)
        parts.append(f"Forma: {pm_name}")

    search_q = str(filters.get("q") or "").strip()
    if search_q:
        parts.append(f'Busca: "{search_q}"')

    return " • ".join(parts)


class _NumberedFooterCanvas(canvas.Canvas):  # type: ignore[misc]
    """Canvas ReportLab com rodapé institucional e numeração 'Página X de Y'."""

    def __init__(
        self,
        *args: Any,
        emitted_by: str = "Operador",
        emitted_at: str = "",
        accent_color: colors.Color = SLATE_800,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict[str, Any]] = []
        self._emitted_by = emitted_by
        self._emitted_at = emitted_at
        self._accent_color = accent_color

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        page_count = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(page_count)
            super().showPage()
        super().save()

    def _draw_footer(self, page_count: int) -> None:
        self.saveState()
        self.setStrokeColor(SLATE_300)
        self.setLineWidth(0.5)
        self.line(10 * mm, 12 * mm, 200 * mm, 12 * mm)

        self.setFillColor(SLATE_500)
        self.setFont("Helvetica", 7.5)
        left_text = f"Emitido em {self._emitted_at} • Por: {self._emitted_by}"
        self.drawString(10 * mm, 8 * mm, left_text)

        self.setFillColor(SLATE_600)
        self.setFont("Helvetica-Bold", 7.5)
        self.drawRightString(200 * mm, 8 * mm, f"Página {self._pageNumber} de {page_count}")
        self.restoreState()


def _build_institutional_header(
    *,
    tenant_profile: TenantProfileConfig,
    title: str,
    period_label: str,
    accent_color: colors.Color,
) -> Table:
    company_name = (
        (tenant_profile.legal_name or "").strip()
        or (tenant_profile.trade_name or "").strip()
        or "SoftForge"
    )
    meta_parts: list[str] = []
    trade_name = (tenant_profile.trade_name or "").strip()
    if trade_name and trade_name.lower() != company_name.lower():
        meta_parts.append(trade_name)
    cnpj = (tenant_profile.cnpj or "").strip()
    if cnpj:
        meta_parts.append(f"CNPJ: {cnpj}")
    company_meta = " • ".join(meta_parts)

    company_style = ParagraphStyle(
        "FinCompany",
        fontName="Helvetica-Bold",
        fontSize=10.5,
        leading=13,
        textColor=SLATE_900,
        alignment=TA_LEFT,
    )
    company_meta_style = ParagraphStyle(
        "FinCompanyMeta",
        fontName="Helvetica",
        fontSize=7.5,
        leading=10,
        textColor=SLATE_500,
        alignment=TA_LEFT,
    )
    title_style = ParagraphStyle(
        "FinReportTitle",
        fontName="Helvetica-Bold",
        fontSize=11.5,
        leading=14,
        textColor=accent_color,
        alignment=TA_RIGHT,
    )
    period_style = ParagraphStyle(
        "FinReportPeriod",
        fontName="Helvetica",
        fontSize=8,
        leading=10.5,
        textColor=SLATE_600,
        alignment=TA_RIGHT,
    )

    text_lines = [Paragraph(_esc(company_name), company_style)]
    if company_meta:
        text_lines.append(Paragraph(_esc(company_meta), company_meta_style))

    logo_flowable = _load_logo_flowable(tenant_profile.logo_url)
    left_cell: Any
    if logo_flowable is not None:
        logo_w = float(logo_flowable.drawWidth) + 3 * mm
        text_w = max(40 * mm, 108 * mm - logo_w)
        left_inner = Table([[logo_flowable, text_lines]], colWidths=[logo_w, text_w])
        left_inner.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                    ("TOPPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ]
            )
        )
        left_cell = left_inner
    else:
        left_cell = text_lines

    right_cell = [
        Paragraph(_esc(title), title_style),
        Paragraph(f"Período: <b>{_esc(period_label)}</b>", period_style),
    ]

    header_table = Table(
        [[left_cell, right_cell]],
        colWidths=[108 * mm, 82 * mm],
    )
    header_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LINEBELOW", (0, 0), (-1, 0), 1.8, accent_color),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return header_table


def generate_settlements_report_pdf(
    *,
    rows: list[dict[str, Any]],
    metrics: dict[str, Any],
    filters: dict[str, Any],
    deps: dict[str, Any],
    tenant_profile: TenantProfileConfig,
    emitted_by: str,
    primary_color: str | None = None,
) -> bytes:
    """Gera relatório PDF (A4 Retrato, formato resumido) dos lançamentos filtrados."""
    accent_color = _resolve_accent_color(primary_color)
    emitted_at = datetime.now(SAO_PAULO_TZ).strftime("%d/%m/%Y às %H:%M")
    period_label = _format_period_label(filters)
    safe_period = sanitize_filename_token(str(filters.get("period") or "geral"))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=10 * mm,
        rightMargin=10 * mm,
        topMargin=10 * mm,
        bottomMargin=16 * mm,
        title=f"Relatório de Lançamentos — {safe_period}",
        author=emitted_by,
    )

    filter_style = ParagraphStyle(
        "FinFilters",
        fontName="Helvetica",
        fontSize=7.3,
        leading=9.8,
        textColor=SLATE_700,
    )
    card_label_style = ParagraphStyle(
        "FinCardLabel",
        fontName="Helvetica-Bold",
        fontSize=6.2,
        leading=8,
        textColor=SLATE_500,
    )
    card_value_style = ParagraphStyle(
        "FinCardVal",
        fontName="Helvetica-Bold",
        fontSize=8.6,
        leading=11,
        textColor=SLATE_900,
    )
    hdr_style = ParagraphStyle(
        "FinTblHdr",
        fontName="Helvetica-Bold",
        fontSize=7.1,
        leading=9,
        textColor=colors.white,
    )
    hdr_right_style = ParagraphStyle(
        "FinTblHdrRight",
        parent=hdr_style,
        alignment=TA_RIGHT,
    )
    cell_style = ParagraphStyle(
        "FinTblCell",
        fontName="Helvetica",
        fontSize=7.1,
        leading=9.2,
        textColor=SLATE_800,
    )
    cell_muted_style = ParagraphStyle(
        "FinTblCellMuted",
        parent=cell_style,
        textColor=SLATE_600,
    )
    cell_right_style = ParagraphStyle(
        "FinTblCellRight",
        parent=cell_style,
        alignment=TA_RIGHT,
    )
    total_label_style = ParagraphStyle(
        "FinTotalLbl",
        fontName="Helvetica-Bold",
        fontSize=7.6,
        leading=10,
        textColor=SLATE_800,
        alignment=TA_RIGHT,
    )
    total_value_style = ParagraphStyle(
        "FinTotalVal",
        fontName="Helvetica-Bold",
        fontSize=7.8,
        leading=10,
        textColor=SLATE_900,
        alignment=TA_RIGHT,
    )
    empty_style = ParagraphStyle(
        "FinEmpty",
        fontName="Helvetica",
        fontSize=8.5,
        leading=12,
        textColor=SLATE_500,
        alignment=TA_LEFT,
    )

    story: list[Any] = [
        _build_institutional_header(
            tenant_profile=tenant_profile,
            title="RELATÓRIO DE LANÇAMENTOS",
            period_label=period_label,
            accent_color=accent_color,
        ),
        Spacer(1, 3 * mm),
    ]

    # Faixa de filtros aplicados
    filters_summary = _build_filter_summary(filters, deps, rows)
    filters_box = Table(
        [[Paragraph(f"<b>Filtros aplicados:</b> {_esc(filters_summary)}", filter_style)]],
        colWidths=[CONTENT_WIDTH_MM * mm],
    )
    filters_box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SLATE_50),
                ("BOX", (0, 0), (-1, -1), 0.5, SLATE_200),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(filters_box)
    story.append(Spacer(1, 3 * mm))

    # Totais e resumo compacto
    total_count = int(metrics.get("total_count", len(rows)))
    total_in = round(float(metrics.get("total_inflows", 0.0)), 2)
    total_out = round(float(metrics.get("total_outflows", 0.0)), 2)
    net_result = round(float(metrics.get("net_result", total_in - total_out)), 2)
    transfer_count = int(
        metrics.get(
            "transfer_count",
            sum(
                1
                for r in rows
                if r.get("settlement_kind") == "transfer"
                or r.get("entry_type") in ("transfer_out", "transfer_in")
            ),
        )
    )
    total_transfers = round(
        sum(
            float(r.get("amount") or 0.0)
            for r in rows
            if r.get("settlement_kind") == "transfer"
            or r.get("entry_type") in ("transfer_out", "transfer_in")
        ),
        2,
    )

    net_text, net_color = _format_signed_brl(net_result, kind="net")
    card_w = (CONTENT_WIDTH_MM / 5.0) * mm
    summary_table = Table(
        [
            [
                [
                    Paragraph("LANÇAMENTOS", card_label_style),
                    Paragraph(f"<b>{total_count}</b>", card_value_style),
                ],
                [
                    Paragraph("TOTAL RECEITAS", card_label_style),
                    Paragraph(
                        f"<font color='{EMERALD_HEX}'><b>+ R$ {_format_brl(total_in)}</b></font>",
                        card_value_style,
                    ),
                ],
                [
                    Paragraph("TOTAL DESPESAS", card_label_style),
                    Paragraph(
                        f"<font color='{ROSE_HEX}'><b>- R$ {_format_brl(total_out)}</b></font>",
                        card_value_style,
                    ),
                ],
                [
                    Paragraph("RESULTADO LÍQUIDO", card_label_style),
                    Paragraph(
                        f"<font color='{net_color}'><b>{_esc(net_text)}</b></font>",
                        card_value_style,
                    ),
                ],
                [
                    Paragraph("TRANSFERÊNCIAS", card_label_style),
                    Paragraph(
                        f"<font color='{NEUTRAL_HEX}'><b>R$ {_format_brl(total_transfers)}</b></font> "
                        f"<font size='6.5' color='{MUTED_HEX}'>({transfer_count})</font>",
                        card_value_style,
                    ),
                ],
            ]
        ],
        colWidths=[card_w, card_w, card_w, card_w, card_w],
    )
    summary_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                ("BOX", (0, 0), (-1, -1), 0.6, SLATE_300),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, SLATE_200),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(summary_table)
    story.append(Spacer(1, 3.5 * mm))

    if not rows:
        empty_box = Table(
            [[Paragraph("Nenhum lançamento encontrado para os filtros aplicados.", empty_style)]],
            colWidths=[CONTENT_WIDTH_MM * mm],
        )
        empty_box.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), SLATE_50),
                    ("BOX", (0, 0), (-1, -1), 0.6, SLATE_300),
                    ("PADDING", (0, 0), (-1, -1), 12),
                ]
            )
        )
        story.append(empty_box)
    else:
        col_widths = [17 * mm, 20 * mm, 48 * mm, 38 * mm, 24 * mm, 19 * mm, 24 * mm]
        table_rows: list[list[Any]] = [
            [
                Paragraph("Data", hdr_style),
                Paragraph("Tipo", hdr_style),
                Paragraph("Descrição", hdr_style),
                Paragraph("Cliente / Fornecedor", hdr_style),
                Paragraph("Conta", hdr_style),
                Paragraph("Baixa", hdr_style),
                Paragraph("Valor", hdr_right_style),
            ]
        ]

        for row in rows:
            entry_type = str(row.get("entry_type") or "")
            is_transfer = entry_type in ("transfer_out", "transfer_in")
            is_in = row.get("direction") == "in" or entry_type in ("receivable", "transfer_in")

            if is_transfer:
                type_label = "Transferência"
                type_color = NEUTRAL_HEX
                val_kind = "transfer"
            elif is_in:
                type_label = "Receita"
                type_color = EMERALD_HEX
                val_kind = "in"
            else:
                type_label = "Despesa"
                type_color = ROSE_HEX
                val_kind = "out"

            if entry_type == "transfer_out":
                party_or_route = (
                    f"{row.get('account_name') or 'Origem'} → "
                    f"{row.get('counterpart_account_name') or 'Destino'}"
                )
            elif entry_type == "transfer_in":
                party_or_route = (
                    f"{row.get('counterpart_account_name') or 'Origem'} → "
                    f"{row.get('account_name') or 'Destino'}"
                )
            else:
                party_or_route = str(row.get("party_name") or "Não vinculado")

            baixa_base = str(row.get("settlement_kind_label") or "—")
            seq = str(row.get("settlement_sequence") or "").strip()
            baixa_text = f"{baixa_base} ({seq})" if seq else baixa_base

            val_text, val_color = _format_signed_brl(row.get("amount"), kind=val_kind)

            table_rows.append(
                [
                    Paragraph(_esc(_format_date_br(row.get("movement_date"))), cell_style),
                    Paragraph(
                        f"<font color='{type_color}'><b>{_esc(type_label)}</b></font>",
                        cell_style,
                    ),
                    Paragraph(_esc(row.get("description") or "—"), cell_style),
                    Paragraph(_esc(party_or_route), cell_muted_style),
                    Paragraph(_esc(row.get("account_name") or "—"), cell_muted_style),
                    Paragraph(_esc(baixa_text), cell_muted_style),
                    Paragraph(
                        f"<font color='{val_color}'><b>{_esc(val_text)}</b></font>",
                        cell_right_style,
                    ),
                ]
            )

        # Linha de totalização coerente com a aba ativa
        active_tab = str(filters.get("tab") or "all").strip().lower()
        if active_tab == "receivable":
            footer_label = f"Total de Receitas ({total_count} lançamento(s))"
            footer_val_text, footer_val_color = _format_signed_brl(total_in, kind="in")
        elif active_tab == "payable":
            footer_label = f"Total de Despesas ({total_count} lançamento(s))"
            footer_val_text, footer_val_color = _format_signed_brl(total_out, kind="out")
        elif active_tab == "transfers":
            footer_label = f"Total de Transferências ({total_count} lançamento(s))"
            footer_val_text, footer_val_color = _format_signed_brl(total_transfers, kind="transfer")
        else:
            footer_label = f"Resultado Líquido ({total_count} lançamento(s) • excl. transferências)"
            footer_val_text, footer_val_color = net_text, net_color

        total_row_idx = len(table_rows)
        table_rows.append(
            [
                Paragraph(_esc(footer_label), total_label_style),
                "",
                "",
                "",
                "",
                "",
                Paragraph(
                    f"<font color='{footer_val_color}'><b>{_esc(footer_val_text)}</b></font>",
                    total_value_style,
                ),
            ]
        )

        tbl = Table(table_rows, colWidths=col_widths, repeatRows=1)
        style_cmds: list[Any] = [
            ("BACKGROUND", (0, 0), (-1, 0), SLATE_800),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LINEBELOW", (0, 0), (-1, 0), 1.0, accent_color),
            ("GRID", (0, 0), (-1, -1), 0.35, SLATE_200),
            ("BOX", (0, 0), (-1, -1), 0.6, SLATE_300),
            ("LEFTPADDING", (0, 0), (-1, -1), 3.5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("SPAN", (0, total_row_idx), (5, total_row_idx)),
            ("BACKGROUND", (0, total_row_idx), (-1, total_row_idx), SLATE_100),
            ("LINEABOVE", (0, total_row_idx), (-1, total_row_idx), 1.0, SLATE_400),
            ("TOPPADDING", (0, total_row_idx), (-1, total_row_idx), 5),
            ("BOTTOMPADDING", (0, total_row_idx), (-1, total_row_idx), 5),
        ]
        for r_idx in range(2, total_row_idx, 2):
            style_cmds.append(("BACKGROUND", (0, r_idx), (-1, r_idx), SLATE_50))
        tbl.setStyle(TableStyle(style_cmds))
        story.append(tbl)

    def _canvas_maker(*args: Any, **kwargs: Any) -> _NumberedFooterCanvas:
        return _NumberedFooterCanvas(
            *args,
            emitted_by=emitted_by,
            emitted_at=emitted_at,
            accent_color=accent_color,
            **kwargs,
        )

    doc.build(story, canvasmaker=_canvas_maker)
    return buf.getvalue()
