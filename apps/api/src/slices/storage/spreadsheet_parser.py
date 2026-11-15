import csv
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path

from src.core.errors import AppException
from src.slices.storage.core_io import read_bytes
from src.slices.storage.schemas import (
    StorageSpreadsheetSheetPreview,
)

# =============================================================================
# MOTOR DE PREVIEW DE PLANILHAS (.XLSX, .XLSM, .ODS, .XLS) PARA UI & MCP
# =============================================================================

_EXCEL_BUILTIN_DATE_FORMATS = {
    14,
    15,
    16,
    17,
    18,
    19,
    20,
    21,
    22,
    27,
    28,
    29,
    30,
    31,
    32,
    33,
    34,
    35,
    36,
    45,
    46,
    47,
    50,
    51,
    52,
    53,
    54,
    55,
    56,
    57,
    58,
}

_CELL_REF_RE = re.compile(r"^([A-Za-z]+)(\d+)$")


def _xml_local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    if ":" in tag:
        return tag.split(":", 1)[1]
    return tag


def _col_letters_to_index(letters: str) -> int:
    idx = 0
    for ch in letters.upper():
        if "A" <= ch <= "Z":
            idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(0, idx - 1)


def _is_custom_date_format_code(fmt_code: str) -> bool:
    if not fmt_code:
        return False
    # Remove trechos entre aspas e colchetes de cor/locale (ex: [$-416], [Red])
    cleaned = re.sub(r'"[^"]*"', "", fmt_code)
    cleaned = re.sub(r"\[[^\]]*\]", "", cleaned)
    cleaned = cleaned.lower()
    # Se possui marcadores numéricos puros (#, 0.00) sem tokens de data, não é data
    has_date_token = any(tok in cleaned for tok in ("yy", "dd", "mm", "d/", "/m", "m/", "/y", "h:", ":m", ":s"))
    return has_date_token


def _format_excel_number(raw_val: str, is_date: bool = False, date1904: bool = False) -> str:
    text = (raw_val or "").strip()
    if not text:
        return ""
    try:
        num = float(text)
    except ValueError:
        return text

    if is_date and -600000 < num < 3000000:
        try:
            if date1904:
                base = datetime(1904, 1, 1)
                dt = base + timedelta(days=num)
            else:
                # Ajuste do bug histórico do ano bissexto 1900 do Lotus 1-2-3 / Excel
                base = datetime(1899, 12, 30) if num >= 60 else datetime(1899, 12, 31)
                dt = base + timedelta(days=num)
            frac = abs(num - int(num))
            if int(num) == 0 and frac > 0:
                return dt.strftime("%H:%M:%S")
            if frac >= (1.0 / 86400.0):
                return dt.strftime("%d/%m/%Y %H:%M")
            return dt.strftime("%d/%m/%Y")
        except Exception:
            pass

    if num.is_integer():
        return str(int(num))
    # Evita ruído de ponto flutuante IEEE 754 (ex: 19.990000000000002 -> 19.99)
    rounded = round(num, 10)
    if rounded.is_integer():
        return str(int(rounded))
    return f"{rounded:g}" if abs(rounded) >= 1e12 else str(rounded)


def _extract_xlsx_si_text(si_elem: ET.Element) -> str:
    """Extrai o texto de um nó <si> ou <is> do OpenXML ignorando furigana/phonetic (<rPh>)."""
    parts: list[str] = []
    for child in si_elem:
        cname = _xml_local_name(child.tag)
        if cname == "t":
            parts.append(child.text or "")
        elif cname == "r":
            for r_child in child:
                if _xml_local_name(r_child.tag) == "t":
                    parts.append(r_child.text or "")
    return "".join(parts)


def _normalize_sheet_matrix(
    raw_rows: list[list[str]],
    max_rows: int,
    sheet_name: str,
) -> StorageSpreadsheetSheetPreview:
    """Remove linhas/colunas finais vazias, uniformiza colunas e aplica limite max_rows."""
    trimmed_rows: list[list[str]] = []
    max_col_used = 0
    for row in raw_rows:
        last_non_empty = -1
        for c_idx, cell_val in enumerate(row):
            if cell_val and cell_val.strip():
                last_non_empty = c_idx
        if last_non_empty >= 0:
            clean_row = [str(c).strip() if c is not None else "" for c in row[: last_non_empty + 1]]
            trimmed_rows.append(clean_row)
            if len(clean_row) > max_col_used:
                max_col_used = len(clean_row)
        else:
            trimmed_rows.append([])

    # Remove linhas completamente vazias no final da aba
    while trimmed_rows and not any(c.strip() for c in trimmed_rows[-1]):
        trimmed_rows.pop()

    total_rows = len(trimmed_rows)
    total_cols = max_col_used
    truncated = total_rows > max_rows
    sliced = trimmed_rows[:max_rows]

    padded_rows = [
        r + [""] * max(0, total_cols - len(r))
        for r in sliced
    ]
    return StorageSpreadsheetSheetPreview(
        name=sheet_name or "Planilha1",
        total_rows=total_rows,
        total_cols=total_cols,
        truncated=truncated,
        rows=padded_rows,
    )


def _parse_xlsx_zip(zf: zipfile.ZipFile, max_rows: int) -> list[StorageSpreadsheetSheetPreview]:
    """Lê arquivos .xlsx / .xlsm (Office Open XML) diretamente do pacote ZIP."""
    namelist = set(zf.namelist())
    if "xl/workbook.xml" not in namelist:
        return []

    # 1. Shared Strings (xl/sharedStrings.xml)
    shared_strings: list[str] = []
    for ss_candidate in ("xl/sharedStrings.xml", "xl/SharedStrings.xml"):
        if ss_candidate in namelist:
            try:
                ss_root = ET.fromstring(zf.read(ss_candidate))
                for elem in ss_root:
                    if _xml_local_name(elem.tag) == "si":
                        shared_strings.append(_extract_xlsx_si_text(elem))
            except Exception:
                pass
            break

    # 2. Estilos para detecção de datas (xl/styles.xml)
    xf_is_date: list[bool] = []
    if "xl/styles.xml" in namelist:
        try:
            st_root = ET.fromstring(zf.read("xl/styles.xml"))
            custom_num_fmts: dict[int, str] = {}
            for elem in st_root.iter():
                lname = _xml_local_name(elem.tag)
                if lname == "numFmt":
                    fmt_id_str = elem.attrib.get("numFmtId")
                    fmt_code = elem.attrib.get("formatCode", "")
                    if fmt_id_str and fmt_id_str.isdigit():
                        custom_num_fmts[int(fmt_id_str)] = fmt_code
            for elem in st_root:
                if _xml_local_name(elem.tag) == "cellXfs":
                    for xf in elem:
                        if _xml_local_name(xf.tag) == "xf":
                            fmt_id_str = xf.attrib.get("numFmtId", "0")
                            fmt_id = int(fmt_id_str) if fmt_id_str.isdigit() else 0
                            is_dt = (
                                fmt_id in _EXCEL_BUILTIN_DATE_FORMATS
                                or _is_custom_date_format_code(custom_num_fmts.get(fmt_id, ""))
                            )
                            xf_is_date.append(is_dt)
        except Exception:
            pass

    # 3. Relacionamentos do Workbook (xl/_rels/workbook.xml.rels)
    rel_target_by_id: dict[str, str] = {}
    if "xl/_rels/workbook.xml.rels" in namelist:
        try:
            rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            for rel in rels_root:
                if _xml_local_name(rel.tag) == "Relationship":
                    rid = rel.attrib.get("Id", "")
                    target = rel.attrib.get("Target", "")
                    if rid and target:
                        clean_target = target.lstrip("/")
                        if not clean_target.startswith("xl/"):
                            clean_target = f"xl/{clean_target}"
                        rel_target_by_id[rid] = clean_target
        except Exception:
            pass

    # 4. Lista de abas no xl/workbook.xml
    wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
    date1904 = False
    sheet_defs: list[tuple[str, str]] = []
    for elem in wb_root.iter():
        lname = _xml_local_name(elem.tag)
        if lname == "workbookPr":
            if elem.attrib.get("date1904") in ("1", "true", "True"):
                date1904 = True
        elif lname == "sheet":
            s_name = elem.attrib.get("name") or f"Planilha{len(sheet_defs) + 1}"
            rid = ""
            for k, v in elem.attrib.items():
                if k.endswith("}id") or k == "r:id" or k == "id":
                    rid = v
                    break
            target_path = rel_target_by_id.get(rid, "")
            if not target_path or target_path not in namelist:
                idx_fallback = len(sheet_defs) + 1
                candidate = f"xl/worksheets/sheet{idx_fallback}.xml"
                if candidate in namelist:
                    target_path = candidate
            if target_path and target_path in namelist:
                sheet_defs.append((s_name, target_path))

    if not sheet_defs:
        for entry in sorted(namelist):
            if entry.startswith("xl/worksheets/sheet") and entry.endswith(".xml"):
                sheet_defs.append((Path(entry).stem, entry))

    # 5. Parse de cada worksheet
    sheets_out: list[StorageSpreadsheetSheetPreview] = []
    max_col_cap = 256
    for s_name, ws_path in sheet_defs:
        try:
            ws_root = ET.fromstring(zf.read(ws_path))
        except Exception:
            continue

        rows_list: list[list[str]] = []
        curr_row_idx = -1
        for elem in ws_root.iter():
            if _xml_local_name(elem.tag) != "row":
                continue
            r_attr = elem.attrib.get("r")
            if r_attr and r_attr.isdigit():
                row_idx = max(0, int(r_attr) - 1)
            else:
                row_idx = curr_row_idx + 1
            # Evita expansão excessiva por linhas vazias com índice gigante
            if row_idx > len(rows_list) + 50:
                row_idx = len(rows_list)
            while len(rows_list) <= row_idx:
                rows_list.append([])
            curr_row_idx = row_idx
            row_cells = rows_list[row_idx]

            curr_col_idx = -1
            for c_elem in elem:
                if _xml_local_name(c_elem.tag) != "c":
                    continue
                c_ref = c_elem.attrib.get("r", "")
                m = _CELL_REF_RE.match(c_ref)
                if m:
                    col_idx = min(max_col_cap - 1, _col_letters_to_index(m.group(1)))
                else:
                    col_idx = min(max_col_cap - 1, curr_col_idx + 1)
                curr_col_idx = col_idx
                while len(row_cells) <= col_idx:
                    row_cells.append("")

                c_type = c_elem.attrib.get("t", "n")
                style_attr = c_elem.attrib.get("s", "")
                style_idx = int(style_attr) if style_attr.isdigit() else -1
                is_date_style = (
                    0 <= style_idx < len(xf_is_date) and xf_is_date[style_idx]
                )

                raw_v = ""
                inline_str = ""
                for sub in c_elem:
                    sub_name = _xml_local_name(sub.tag)
                    if sub_name == "v":
                        raw_v = sub.text or ""
                    elif sub_name == "is":
                        inline_str = _extract_xlsx_si_text(sub)

                val_str = ""
                if c_type == "s":
                    if raw_v.strip().isdigit():
                        s_idx = int(raw_v.strip())
                        if 0 <= s_idx < len(shared_strings):
                            val_str = shared_strings[s_idx]
                        else:
                            val_str = raw_v
                    else:
                        val_str = raw_v
                elif c_type == "inlineStr":
                    val_str = inline_str
                elif c_type in ("str", "e"):
                    val_str = raw_v
                elif c_type == "b":
                    val_str = "VERDADEIRO" if raw_v.strip() in ("1", "true", "True") else "FALSO"
                else:
                    val_str = _format_excel_number(raw_v, is_date=is_date_style, date1904=date1904)

                row_cells[col_idx] = val_str

        sheets_out.append(_normalize_sheet_matrix(rows_list, max_rows=max_rows, sheet_name=s_name))

    return sheets_out


def _parse_ods_zip(zf: zipfile.ZipFile, max_rows: int) -> list[StorageSpreadsheetSheetPreview]:
    """Lê arquivos .ods (OpenDocument Spreadsheet) a partir de content.xml no ZIP."""
    if "content.xml" not in zf.namelist():
        return []
    root = ET.fromstring(zf.read("content.xml"))
    sheets_out: list[StorageSpreadsheetSheetPreview] = []
    max_col_cap = 256

    for elem in root.iter():
        if _xml_local_name(elem.tag) != "table":
            continue
        sheet_name = f"Planilha{len(sheets_out) + 1}"
        for k, v in elem.attrib.items():
            if _xml_local_name(k) == "name" and v:
                sheet_name = v
                break

        rows_list: list[list[str]] = []
        for row_elem in elem:
            if _xml_local_name(row_elem.tag) != "table-row":
                continue
            row_repeat = 1
            for k, v in row_elem.attrib.items():
                if _xml_local_name(k) == "number-rows-repeated" and v.isdigit():
                    row_repeat = min(10, max(1, int(v)))

            row_cells: list[str] = []
            for cell_elem in row_elem:
                cname = _xml_local_name(cell_elem.tag)
                if cname not in ("table-cell", "covered-table-cell"):
                    continue
                col_repeat = 1
                for k, v in cell_elem.attrib.items():
                    if _xml_local_name(k) == "number-columns-repeated" and v.isdigit():
                        col_repeat = int(v)

                text_parts: list[str] = []
                for p in cell_elem.iter():
                    if _xml_local_name(p.tag) == "p":
                        p_txt = "".join(p.itertext()).strip()
                        if p_txt:
                            text_parts.append(p_txt)
                cell_text = "\n".join(text_parts)

                # Evita repetir 1024 células vazias no final da linha no ODS
                effective_repeat = min(col_repeat, 32) if cell_text else min(col_repeat, 16)
                for _ in range(effective_repeat):
                    if len(row_cells) < max_col_cap:
                        row_cells.append(cell_text)

            if any(c.strip() for c in row_cells):
                for _ in range(row_repeat):
                    rows_list.append(list(row_cells))
            elif rows_list:
                rows_list.append([])

        sheets_out.append(_normalize_sheet_matrix(rows_list, max_rows=max_rows, sheet_name=sheet_name))

    return sheets_out


class _HtmlTableExtractor(HTMLParser):
    """Extrator leve para arquivos .xls que na realidade são tabelas HTML exportadas por ERPs/bancos."""

    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._in_table = False
        self._in_row = False
        self._in_cell = False
        self._curr_table: list[list[str]] = []
        self._curr_row: list[str] = []
        self._curr_cell: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        _ = attrs
        t = tag.lower()
        if t == "table":
            self._in_table = True
            self._curr_table = []
        elif t == "tr" and self._in_table:
            self._in_row = True
            self._curr_row = []
        elif t in ("td", "th") and self._in_row:
            self._in_cell = True
            self._curr_cell = []

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._curr_cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("td", "th") and self._in_cell:
            self._in_cell = False
            self._curr_row.append("".join(self._curr_cell).strip())
        elif t == "tr" and self._in_row:
            self._in_row = False
            if self._curr_row:
                self._curr_table.append(self._curr_row)
        elif t == "table" and self._in_table:
            self._in_table = False
            if self._curr_table:
                self.tables.append(self._curr_table)


def _parse_text_or_xml_xls_fallback(data: bytes, max_rows: int) -> list[StorageSpreadsheetSheetPreview]:
    """Suporta arquivos .xls baseados em SpreadsheetML 2003 (XML), tabelas HTML ou TSV/CSV."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1", errors="replace")

    stripped = text.lstrip()
    # 1. XML SpreadsheetML 2003 (<Workbook ...><Worksheet ss:Name="..."><Table><Row><Cell><Data>)
    if stripped.startswith("<?xml") or "<Workbook" in stripped[:500] or "<Worksheet" in stripped[:500]:
        try:
            root = ET.fromstring(text)
            sheets: list[StorageSpreadsheetSheetPreview] = []
            for ws in root.iter():
                if _xml_local_name(ws.tag) != "Worksheet":
                    continue
                ws_name = f"Planilha{len(sheets) + 1}"
                for k, v in ws.attrib.items():
                    if _xml_local_name(k) == "Name" and v:
                        ws_name = v
                        break
                rows_list: list[list[str]] = []
                for r_elem in ws.iter():
                    if _xml_local_name(r_elem.tag) != "Row":
                        continue
                    row_cells: list[str] = []
                    for c_elem in r_elem:
                        if _xml_local_name(c_elem.tag) != "Cell":
                            continue
                        cell_txt = "".join(c_elem.itertext()).strip()
                        row_cells.append(cell_txt)
                    rows_list.append(row_cells)
                sheets.append(_normalize_sheet_matrix(rows_list, max_rows=max_rows, sheet_name=ws_name))
            if sheets:
                return sheets
        except Exception:
            pass

    # 2. Tabela HTML exportada como .xls
    if "<table" in stripped[:2000].lower():
        parser = _HtmlTableExtractor()
        try:
            parser.feed(text)
            if parser.tables:
                return [
                    _normalize_sheet_matrix(tbl, max_rows=max_rows, sheet_name=f"Planilha{idx + 1}")
                    for idx, tbl in enumerate(parser.tables)
                ]
        except Exception:
            pass

    # 3. Texto delimitado (TSV/CSV salvo com extensão .xls)
    if not data.startswith(b"\xd0\xcf\x11\xe0"):
        sample = stripped[:4096]
        delim = "\t" if "\t" in sample else (";" if sample.count(";") >= sample.count(",") else ",")
        reader = csv.reader(io.StringIO(text), delimiter=delim)
        rows = [list(r) for r in reader]
        if rows:
            return [_normalize_sheet_matrix(rows, max_rows=max_rows, sheet_name="Planilha1")]

    return []


def parse_spreadsheet_bytes(
    data: bytes,
    filename: str,
    max_rows: int = 500,
) -> list[StorageSpreadsheetSheetPreview]:
    """Extrai as abas e linhas de arquivos .xlsx, .xlsm, .ods ou .xls para visualização em grade."""
    safe_max_rows = max(1, min(2000, int(max_rows or 500)))
    if not data:
        return [StorageSpreadsheetSheetPreview(name="Planilha1", total_rows=0, total_cols=0, rows=[])]

    if zipfile.is_zipfile(io.BytesIO(data)):
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            names = set(zf.namelist())
            if "xl/workbook.xml" in names:
                sheets = _parse_xlsx_zip(zf, max_rows=safe_max_rows)
                if sheets:
                    return sheets
            if "content.xml" in names:
                sheets = _parse_ods_zip(zf, max_rows=safe_max_rows)
                if sheets:
                    return sheets

    fallback_sheets = _parse_text_or_xml_xls_fallback(data, max_rows=safe_max_rows)
    if fallback_sheets:
        return fallback_sheets

    raise AppException(
        message=(
            f"Não foi possível extrair a grade da planilha '{filename}'. "
            "Verifique se o arquivo é um .xlsx ou .ods válido."
        ),
        status_code=422,
    )


def _read_and_parse_spreadsheet_sync(
    storage_path: str,
    filename: str,
    max_rows: int,
) -> list[StorageSpreadsheetSheetPreview]:
    """Lê os bytes em disco e realiza o parse ZIP/XML fora da thread do event loop."""
    raw_bytes = read_bytes(storage_path)
    return parse_spreadsheet_bytes(raw_bytes, filename=filename, max_rows=max_rows)
