from __future__ import annotations

import io
from datetime import datetime
from typing import Any

import segno
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Image as RLImage
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from src.slices.legendarios.deps import SAO_PAULO_TZ

STONE_900 = colors.HexColor("#1c1917")
STONE_800 = colors.HexColor("#292524")
STONE_600 = colors.HexColor("#57534e")
STONE_500 = colors.HexColor("#78716c")
STONE_300 = colors.HexColor("#d6d3d1")
STONE_200 = colors.HexColor("#e7e5e4")
STONE_50 = colors.HexColor("#fafaf9")
ORANGE_600 = colors.HexColor("#ea580c")
ORANGE_500 = colors.HexColor("#f97316")
ORANGE_100 = colors.HexColor("#ffedd5")
ORANGE_50 = colors.HexColor("#fff7ed")
ORANGE_800 = colors.HexColor("#9a3412")
EMERALD_700 = colors.HexColor("#047857")
AMBER_700 = colors.HexColor("#b45309")
AMBER_900 = colors.HexColor("#78350f")


def _make_qr_png_stream(url: str, scale: int = 8) -> io.BytesIO:
    qr = segno.make(url, error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="png", scale=scale, border=2)
    buf.seek(0)
    return buf


def generate_qrcode_poster_pdf(
    *,
    titulo_evento: str,
    badge_title: str,
    confirm_url: str,
    local_cidade: str,
    periodo_ou_agenda: str,
    presenca_ref: str,
    descricao: str | None = None,
    footer_label: str | None = None,
    is_recorrente: bool = False,
) -> bytes:
    """Gera Cartaz A4 Paisagem com QR Code (ReportLab + Segno)."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title=f"Cartaz QR Code — {titulo_evento}",
    )

    badge_style = ParagraphStyle(
        "Badge",
        fontName="Helvetica-Bold",
        fontSize=10,
        textColor=ORANGE_800,
        alignment=TA_CENTER,
    )
    title_style = ParagraphStyle(
        "EventTitle",
        fontName="Helvetica-Bold",
        fontSize=24 if len(titulo_evento) <= 36 else 18,
        leading=28 if len(titulo_evento) <= 36 else 22,
        textColor=STONE_900,
        alignment=TA_CENTER,
    )
    desc_style = ParagraphStyle(
        "Desc",
        fontName="Helvetica-Bold",
        fontSize=12,
        textColor=ORANGE_600,
        alignment=TA_CENTER,
    )
    meta_style = ParagraphStyle(
        "Meta",
        fontName="Helvetica",
        fontSize=10.5,
        textColor=STONE_800,
        alignment=TA_CENTER,
    )
    callout_style = ParagraphStyle(
        "Callout",
        fontName="Helvetica-Bold",
        fontSize=11,
        textColor=ORANGE_600,
        alignment=TA_CENTER,
    )
    url_style = ParagraphStyle(
        "Url",
        fontName="Courier-Bold",
        fontSize=9.5,
        textColor=STONE_900,
        alignment=TA_CENTER,
    )
    brand_title_style = ParagraphStyle(
        "BrandTitle",
        fontName="Helvetica-Bold",
        fontSize=22,
        leading=26,
        textColor=STONE_900,
        alignment=TA_CENTER,
    )
    brand_sub_style = ParagraphStyle(
        "BrandSub",
        fontName="Helvetica-Bold",
        fontSize=11,
        textColor=ORANGE_600,
        alignment=TA_CENTER,
    )
    footer_style = ParagraphStyle(
        "Footer",
        fontName="Helvetica",
        fontSize=9.5,
        textColor=STONE_600,
        alignment=TA_CENTER,
    )

    story: list[Any] = [
        Paragraph(badge_title.upper(), badge_style),
        Spacer(1, 3 * mm),
        Paragraph(titulo_evento, title_style),
        Spacer(1, 2 * mm),
    ]
    if descricao:
        story.append(Paragraph(descricao, desc_style))
        story.append(Spacer(1, 2 * mm))

    agenda_lbl = "Programação" if is_recorrente else "Data"
    story.append(
        Paragraph(
            f"<b>Local:</b> {local_cidade} &nbsp;&nbsp;•&nbsp;&nbsp; <b>{agenda_lbl}:</b> {periodo_ou_agenda}",
            meta_style,
        )
    )
    story.append(Spacer(1, 6 * mm))

    qr_img = RLImage(_make_qr_png_stream(confirm_url, scale=8), width=62 * mm, height=62 * mm)
    clean_url = confirm_url.replace("https://", "").replace("http://", "")

    qr_card = Table(
        [
            [Paragraph("APONTE A CÂMERA AQUI", callout_style)],
            [qr_img],
            [Paragraph(f"Ou acesse:<br/>{clean_url}", url_style)],
        ],
        colWidths=[84 * mm],
    )
    qr_card.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 3, ORANGE_500),
                ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LINEABOVE", (0, 2), (-1, 2), 0.75, STONE_200),
            ]
        )
    )

    left_card = Table(
        [
            [Paragraph("VALE DAS MESAS", brand_sub_style)],
            [Paragraph("BORA<br/>LEGENDÁRIO", brand_title_style)],
            [Paragraph("Plataforma Oficial da Comunidade", meta_style)],
        ],
        colWidths=[110 * mm],
    )
    left_card.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), ORANGE_50),
                ("BOX", (0, 0), (-1, -1), 1.5, ORANGE_100),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), 14),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 14),
            ]
        )
    )

    grid = Table([[left_card, qr_card]], colWidths=[132 * mm, 132 * mm])
    grid.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    story.append(grid)
    story.append(Spacer(1, 7 * mm))

    default_footer = (
        f"Bora Legendário • Referência #{presenca_ref}"
        + (" • Link e QR Code Fixo Permanente" if is_recorrente else "")
    )
    story.append(Paragraph(footer_label or default_footer, footer_style))

    doc.build(story)
    return buf.getvalue()


def generate_presence_report_pdf(
    *,
    presenca_ref: str,
    status_label: str,
    descricao: str,
    evento_nome: str,
    evento_tipo_label: str,
    periodo_evento: str,
    local_cidade: str,
    emitido_por: str,
    participantes: list[dict[str, Any]],
) -> bytes:
    """Gera Relatório de Lista de Presença (ReportLab)."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=10 * mm,
        bottomMargin=12 * mm,
        title=f"Relatório de Presença — Lista #{presenca_ref}",
    )

    banner_sub = ParagraphStyle("BSub", fontName="Helvetica-Bold", fontSize=8, textColor=ORANGE_100)
    banner_title = ParagraphStyle("BTit", fontName="Helvetica-Bold", fontSize=14, textColor=colors.white)
    banner_right = ParagraphStyle("BRight", fontName="Helvetica", fontSize=8.5, textColor=STONE_200, alignment=TA_RIGHT)
    cell_style = ParagraphStyle("Cell", fontName="Helvetica", fontSize=8.5, leading=10.5, textColor=STONE_900)
    hdr_style = ParagraphStyle("Hdr", fontName="Helvetica-Bold", fontSize=8, textColor=colors.white)

    emitido_em = datetime.now(SAO_PAULO_TZ).strftime("%d/%m/%Y às %H:%M")
    banner = Table(
        [
            [
                Paragraph("PLATAFORMA BORALEGENDÁRIO", banner_sub),
                Paragraph(f"{evento_tipo_label.upper()} • Lista #{presenca_ref}", banner_right),
            ],
            [
                Paragraph("RELATÓRIO DE LISTA DE PRESENÇA", banner_title),
                Paragraph(f"Emitido em <b>{emitido_em}</b> • Por: {emitido_por}", banner_right),
            ],
        ],
        colWidths=[160 * mm, 110 * mm],
    )
    banner.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), STONE_900),
                ("LINEBELOW", (0, 1), (-1, 1), 3, ORANGE_500),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )

    total_conf = len(participantes)
    com_num = sum(1 for p in participantes if p.get("possui_numero"))
    sem_num = total_conf - com_num

    meta = Table(
        [
            [
                Paragraph(f"<b>EVENTO:</b><br/>{evento_nome}", cell_style),
                Paragraph(f"<b>DATA / HORÁRIO:</b><br/>{periodo_evento}", cell_style),
                Paragraph(f"<b>LOCAL / CIDADE:</b><br/>{local_cidade}", cell_style),
                Paragraph(
                    f"<b>TOTAL CONFIRMADOS:</b><br/><font color='#ea580c'><b>{total_conf}</b></font> (Com Nº: {com_num} • Sem Nº: {sem_num})",
                    cell_style,
                ),
            ],
            [
                Paragraph(f"<b>STATUS:</b> {status_label}", cell_style),
                Paragraph(f"<b>OBSERVAÇÃO:</b> {descricao}", cell_style),
                "",
                "",
            ],
        ],
        colWidths=[85 * mm, 65 * mm, 60 * mm, 60 * mm],
    )
    meta.setStyle(
        TableStyle(
            [
                ("SPAN", (1, 1), (3, 1)),
                ("BOX", (0, 0), (-1, -1), 0.75, STONE_300),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, STONE_200),
                ("BACKGROUND", (0, 0), (-1, -1), STONE_50),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )

    story: list[Any] = [banner, Spacer(1, 4 * mm), meta, Spacer(1, 5 * mm)]

    if not participantes:
        empty = Table(
            [[Paragraph("Nenhuma presença confirmada nesta lista até o momento da emissão.", cell_style)]],
            colWidths=[270 * mm],
        )
        empty.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.75, STONE_300),
                    ("BACKGROUND", (0, 0), (-1, -1), STONE_50),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("PADDING", (0, 0), (-1, -1), 14),
                ]
            )
        )
        story.append(empty)
    else:
        rows_data: list[list[Any]] = [
            [
                Paragraph("#", hdr_style),
                Paragraph("Nº LGND", hdr_style),
                Paragraph("TOP", hdr_style),
                Paragraph("Nome Completo", hdr_style),
                Paragraph("Telefone", hdr_style),
                Paragraph("Cidade / UF", hdr_style),
                Paragraph("Igreja", hdr_style),
                Paragraph("Confirmação", hdr_style),
            ]
        ]
        for idx, p in enumerate(participantes, start=1):
            rows_data.append(
                [
                    Paragraph(str(idx), cell_style),
                    Paragraph(str(p.get("numero_lgnd") or "Sem Nº"), cell_style),
                    Paragraph(str(p.get("top") or "—"), cell_style),
                    Paragraph(f"<b>{p.get('nome') or '—'}</b>", cell_style),
                    Paragraph(str(p.get("telefone") or "—"), cell_style),
                    Paragraph(str(p.get("cidade_uf") or "—"), cell_style),
                    Paragraph(str(p.get("igreja") or "—"), cell_style),
                    Paragraph(str(p.get("confirmado_em") or "—"), cell_style),
                ]
            )
        table = Table(
            rows_data,
            colWidths=[10 * mm, 22 * mm, 24 * mm, 66 * mm, 34 * mm, 38 * mm, 44 * mm, 32 * mm],
            repeatRows=1,
        )
        style_cmds: list[Any] = [
            ("BACKGROUND", (0, 0), (-1, 0), STONE_800),
            ("GRID", (0, 0), (-1, -1), 0.5, STONE_200),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("PADDING", (0, 0), (-1, -1), 4),
        ]
        for r_idx in range(2, len(rows_data), 2):
            style_cmds.append(("BACKGROUND", (0, r_idx), (-1, r_idx), STONE_50))
        table.setStyle(TableStyle(style_cmds))
        story.append(table)

    doc.build(story)
    return buf.getvalue()


def generate_churches_report_pdf(
    *,
    relatorio: dict[str, Any],
    emitido_por: str,
) -> bytes:
    """Gera Relatório de Legendários por Igreja agrupado por Município/UF -> Igreja -> Desigrejados."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=10 * mm,
        bottomMargin=12 * mm,
        title="Relatório por Igreja — Bora Legendário",
    )

    banner_sub = ParagraphStyle("CBSub", fontName="Helvetica-Bold", fontSize=8, textColor=ORANGE_100)
    banner_title = ParagraphStyle("CBTit", fontName="Helvetica-Bold", fontSize=13.5, textColor=colors.white)
    banner_right = ParagraphStyle("CBRight", fontName="Helvetica", fontSize=8, textColor=STONE_200, alignment=TA_RIGHT)
    cell_style = ParagraphStyle("CCell", fontName="Helvetica", fontSize=8.5, leading=10.5, textColor=STONE_900)
    hdr_style = ParagraphStyle("CHdr", fontName="Helvetica-Bold", fontSize=8, textColor=STONE_800)
    mun_style = ParagraphStyle("CMun", fontName="Helvetica-Bold", fontSize=10, textColor=colors.white)
    igr_style = ParagraphStyle("CIgr", fontName="Helvetica-Bold", fontSize=9, textColor=ORANGE_800)

    emitido_em = datetime.now(SAO_PAULO_TZ).strftime("%d/%m/%Y às %H:%M")
    banner = Table(
        [
            [
                Paragraph("PLATAFORMA BORALEGENDÁRIO • RELATÓRIO GERAL", banner_sub),
                Paragraph(f"Emitido em <b>{emitido_em}</b>", banner_right),
            ],
            [
                Paragraph("LEGENDÁRIOS POR IGREJA", banner_title),
                Paragraph(f"Por: {emitido_por}", banner_right),
            ],
        ],
        colWidths=[116 * mm, 70 * mm],
    )
    banner.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), STONE_900),
                ("LINEBELOW", (0, 1), (-1, 1), 3, ORANGE_500),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )

    resumo = relatorio.get("resumo") or {}
    kpis = Table(
        [
            [
                Paragraph(f"<b>TOTAL LEGENDÁRIOS:</b><br/><b>{resumo.get('total_legendarios', 0)}</b>", cell_style),
                Paragraph(f"<b>COM IGREJA:</b><br/><font color='#047857'><b>{resumo.get('total_com_igreja', 0)}</b></font>", cell_style),
                Paragraph(f"<b>DESIGREJADOS:</b><br/><font color='#b45309'><b>{resumo.get('total_desigrejados', 0)}</b></font>", cell_style),
                Paragraph(f"<b>IGREJAS / MUNICÍPIOS:</b><br/><font color='#ea580c'><b>{resumo.get('total_igrejas_filtradas', 0)} / {resumo.get('total_municipios', 0)}</b></font>", cell_style),
            ]
        ],
        colWidths=[46.5 * mm, 46.5 * mm, 46.5 * mm, 46.5 * mm],
    )
    kpis.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.75, STONE_300),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, STONE_200),
                ("BACKGROUND", (0, 0), (-1, -1), STONE_50),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )

    story: list[Any] = [banner, Spacer(1, 4 * mm), kpis, Spacer(1, 4 * mm)]

    municipios = relatorio.get("municipios") or []
    desigrejados = relatorio.get("desigrejados") or []

    if not municipios and not desigrejados:
        story.append(Paragraph("Nenhum legendário encontrado para os filtros selecionados.", cell_style))
    else:
        for mun in municipios:
            mun_bar = Table(
                [
                    [
                        Paragraph(
                            f"{mun['label']} — {mun['total_igrejas']} igreja(s) • {mun['total_legendarios']} legendário(s)",
                            mun_style,
                        )
                    ]
                ],
                colWidths=[186 * mm],
            )
            mun_bar.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), STONE_500 if mun.get("is_sem_municipio") else STONE_800),
                        ("LINEBEFORE", (0, 0), (0, -1), 4, ORANGE_500),
                        ("PADDING", (0, 0), (-1, -1), 6),
                    ]
                )
            )
            story.append(mun_bar)
            story.append(Spacer(1, 2 * mm))

            for igr in mun.get("igrejas") or []:
                igr_bar = Table(
                    [[Paragraph(f"{igr['nome']} ({igr['total']} legendário(s))", igr_style)]],
                    colWidths=[186 * mm],
                )
                igr_bar.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, -1), ORANGE_100),
                            ("BOX", (0, 0), (-1, -1), 0.5, ORANGE_500),
                            ("PADDING", (0, 0), (-1, -1), 5),
                        ]
                    )
                )
                story.append(igr_bar)

                rows: list[list[Any]] = [
                    [
                        Paragraph("#", hdr_style),
                        Paragraph("Legendário", hdr_style),
                        Paragraph("Nº LGND", hdr_style),
                        Paragraph("TOP", hdr_style),
                        Paragraph("Telefone", hdr_style),
                    ]
                ]
                for idx, leg in enumerate(igr.get("legendarios") or [], start=1):
                    rows.append(
                        [
                            Paragraph(str(idx), cell_style),
                            Paragraph(f"<b>{str(leg.get('name') or '').upper()}</b>", cell_style),
                            Paragraph(f"#{leg['numero_id']}" if leg.get("numero_id") else "Sem Nº", cell_style),
                            Paragraph(str(leg.get("top_label") or "—"), cell_style),
                            Paragraph(str(leg.get("telefone_formatado") or "—"), cell_style),
                        ]
                    )
                t = Table(rows, colWidths=[11 * mm, 82 * mm, 26 * mm, 30 * mm, 37 * mm], repeatRows=1)
                t.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, 0), STONE_50),
                            ("GRID", (0, 0), (-1, -1), 0.5, STONE_200),
                            ("PADDING", (0, 0), (-1, -1), 4),
                        ]
                    )
                )
                story.append(t)
                story.append(Spacer(1, 3 * mm))

        if desigrejados:
            des_bar = Table(
                [[Paragraph(f"Desigrejados — Sem Vínculo com Igreja ({len(desigrejados)})", mun_style)]],
                colWidths=[186 * mm],
            )
            des_bar.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), AMBER_900),
                        ("LINEBEFORE", (0, 0), (0, -1), 4, ORANGE_500),
                        ("PADDING", (0, 0), (-1, -1), 6),
                    ]
                )
            )
            story.append(des_bar)
            rows_d: list[list[Any]] = [
                [
                    Paragraph("#", hdr_style),
                    Paragraph("Legendário", hdr_style),
                    Paragraph("Nº LGND", hdr_style),
                    Paragraph("TOP", hdr_style),
                    Paragraph("Município", hdr_style),
                    Paragraph("Telefone", hdr_style),
                ]
            ]
            for idx, leg in enumerate(desigrejados, start=1):
                rows_d.append(
                    [
                        Paragraph(str(idx), cell_style),
                        Paragraph(f"<b>{str(leg.get('name') or '').upper()}</b>", cell_style),
                        Paragraph(f"#{leg['numero_id']}" if leg.get("numero_id") else "Sem Nº", cell_style),
                        Paragraph(str(leg.get("top_label") or "—"), cell_style),
                        Paragraph(str(leg.get("municipio_residencial") or "—"), cell_style),
                        Paragraph(str(leg.get("telefone_formatado") or "—"), cell_style),
                    ]
                )
            td = Table(rows_d, colWidths=[11 * mm, 63 * mm, 24 * mm, 26 * mm, 30 * mm, 32 * mm], repeatRows=1)
            td.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), STONE_50),
                        ("GRID", (0, 0), (-1, -1), 0.5, STONE_200),
                        ("PADDING", (0, 0), (-1, -1), 4),
                    ]
                )
            )
            story.append(td)

    doc.build(story)
    return buf.getvalue()
