from __future__ import annotations

import io
import zipfile
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from src.slices.suprimentos.schemas import SuprimentosInventoryRead


def build_inventory_justifications_xlsx(
    inv_read: SuprimentosInventoryRead,
    exportable_materials: list[tuple[dict[str, Any], list[dict[str, Any]]]],
) -> tuple[bytes, str]:
    headers = [
        "DESCRIÇÃO DE MATERIAL",
        "CÓDIGO",
        "SERIAL",
        "QTD",
        "PROTOCOLO",
        "OS",
        "TIPO DE JUSTIFICATIVA",
        "OBSERVAÇÃO",
    ]
    col_letters = ["A", "B", "C", "D", "E", "F", "G", "H"]

    def _cell_inline_str(col_let: str, r_idx: int, val: str, style_idx: int) -> str:
        escaped = xml_escape(val or "")
        return (
            f'<c r="{col_let}{r_idx}" s="{style_idx}" t="inlineStr">'
            f"<is><t>{escaped}</t></is></c>"
        )

    def _cell_num(col_let: str, r_idx: int, val: float, style_idx: int) -> str:
        val_fmt = int(val) if float(val).is_integer() else round(float(val), 4)
        return f'<c r="{col_let}{r_idx}" s="{style_idx}"><v>{val_fmt}</v></c>'

    xml_rows: list[str] = []
    row_num = 1
    header_cells = "".join(
        _cell_inline_str(col_letters[c_i], row_num, h_text, 1)
        for c_i, h_text in enumerate(headers)
    )
    xml_rows.append(f'<row r="{row_num}" ht="22" customHeight="1">{header_cells}</row>')

    for mat_row, valid_lines in exportable_materials:
        row_num += 1
        mat_code = str(mat_row.get("requester_code") or mat_row.get("code") or "").strip()
        mat_name = str(mat_row.get("name") or "").strip()
        parent_cells = "".join(
            [
                _cell_inline_str("A", row_num, mat_name, 2),
                _cell_inline_str("B", row_num, mat_code, 3),
                _cell_inline_str("C", row_num, "", 3),
                _cell_inline_str("D", row_num, "", 3),
                _cell_inline_str("E", row_num, "", 3),
                _cell_inline_str("F", row_num, "", 3),
                _cell_inline_str("G", row_num, "", 3),
                _cell_inline_str("H", row_num, "", 3),
            ]
        )
        xml_rows.append(f'<row r="{row_num}" ht="20" customHeight="1">{parent_cells}</row>')

        for j_line in valid_lines:
            row_num += 1
            j_qty = float(j_line.get("quantity", 0.0))
            child_cells = "".join(
                [
                    _cell_inline_str("A", row_num, "", 4),
                    _cell_inline_str("B", row_num, "", 5),
                    _cell_inline_str("C", row_num, str(j_line.get("serial_number") or ""), 5),
                    _cell_num("D", row_num, j_qty, 5)
                    if j_qty > 0
                    else _cell_inline_str("D", row_num, "", 5),
                    _cell_inline_str("E", row_num, str(j_line.get("protocol") or ""), 5),
                    _cell_inline_str("F", row_num, str(j_line.get("work_order_ref") or ""), 5),
                    _cell_inline_str("G", row_num, str(j_line.get("occurrence_type") or ""), 5),
                    _cell_inline_str("H", row_num, str(j_line.get("notes") or ""), 4),
                ]
            )
            xml_rows.append(f'<row r="{row_num}" ht="19" customHeight="1">{child_cells}</row>')

        # Linha em branco separadora entre blocos de materiais (padrão OkSy)
        row_num += 1
        blank_cells = "".join(
            _cell_inline_str(c_let, row_num, "", 6 if c_let == "A" else 0)
            for c_let in col_letters
        )
        xml_rows.append(f'<row r="{row_num}">{blank_cells}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<cols>"
        '<col min="1" max="1" width="46" customWidth="1" style="6"/>'
        '<col min="2" max="2" width="18" customWidth="1"/>'
        '<col min="3" max="3" width="22" customWidth="1"/>'
        '<col min="4" max="4" width="12" customWidth="1"/>'
        '<col min="5" max="5" width="22" customWidth="1"/>'
        '<col min="6" max="6" width="20" customWidth="1"/>'
        '<col min="7" max="7" width="32" customWidth="1"/>'
        '<col min="8" max="8" width="52" customWidth="1"/>'
        "</cols>"
        f"<sheetData>{''.join(xml_rows)}</sheetData>"
        "</worksheet>"
    )

    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="3">'
        '<font><sz val="10"/><name val="Calibri"/></font>'
        '<font><b/><sz val="10"/><name val="Calibri"/></font>'
        '<font><b/><sz val="10"/><name val="Calibri"/></font>'
        "</fonts>"
        '<fills count="4">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FF8CC63F"/><bgColor indexed="64"/></patternFill></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFD9D9D9"/><bgColor indexed="64"/></patternFill></fill>'
        "</fills>"
        '<borders count="2">'
        "<border><left/><right/><top/><bottom/><diagonal/></border>"
        '<border>'
        '<left style="thin"><color rgb="FFD9D9D9"/></left>'
        '<right style="thin"><color rgb="FFD9D9D9"/></right>'
        '<top style="thin"><color rgb="FFD9D9D9"/></top>'
        '<bottom style="thin"><color rgb="FFD9D9D9"/></bottom>'
        "<diagonal/>"
        "</border>"
        "</borders>"
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="7">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>'
        '<xf numFmtId="0" fontId="2" fillId="3" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="left" vertical="center"/></xf>'
        '<xf numFmtId="0" fontId="2" fillId="3" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment horizontal="left" vertical="center"/></xf>'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment horizontal="left" vertical="center"/></xf>'
        "</cellXfs>"
        "</styleSheet>"
    )

    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="JUSTIFICATIVAS" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )

    wb_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        "</Relationships>"
    )

    root_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )

    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        "</Types>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", root_rels_xml)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels_xml)
        zf.writestr("xl/styles.xml", styles_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)

    filename = f"JUSTIFICATIVA_FALTAS_{inv_read.protocol}_{inv_read.depot_code or 'DEP'}.xlsx"
    return buf.getvalue(), filename
