"""File format helpers shared by anonymize.py and verify.py.

Supported inputs:
    .pdf                PDF documents (handled with PyMuPDF in the scripts)
    .xlsx / .xlsm       Excel workbooks (openpyxl)
    .xls                legacy Excel (read with xlrd)
    .csv                delimited text (delimiter and encoding auto-detected)
    .txt / .md          plain text

Every tabular format is loaded into an in-memory openpyxl Workbook so the
same anonymization and verification logic applies to all of them. Every Excel file is
written back as a new .xlsx with its cells only: see `cells_only`.
"""
from __future__ import annotations

import codecs
import copy
import csv
import datetime as dt
import io
from pathlib import Path

import openpyxl
from openpyxl import Workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula

PDF_EXT = {".pdf"}
WORKBOOK_EXT = {".xlsx", ".xlsm"}
LEGACY_EXCEL_EXT = {".xls"}
CSV_EXT = {".csv"}
TEXT_EXT = {".txt", ".md"}
TABLE_EXT = WORKBOOK_EXT | LEGACY_EXCEL_EXT | CSV_EXT
SUPPORTED_EXT = PDF_EXT | TABLE_EXT | TEXT_EXT
# First bytes of a text in UTF-16 or UTF-32. UTF-32 goes first: its mark starts like the other one
MARKS = ((codecs.BOM_UTF32_LE, "utf-32"), (codecs.BOM_UTF32_BE, "utf-32"),
         (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16"))
# Working folders, under the folder the command is run from
DATA_DIR = Path.cwd() / "data"


def is_ignored(path: Path) -> bool:
    """Temporary/hidden files (Office lock files, .DS_Store...) are skipped."""
    return path.name.startswith(("~$", "."))


def output_name(name: str) -> str:
    """Name of the anonymized file: every Excel format is written as .xlsx, without macros."""
    p = Path(name)
    return p.stem + ".xlsx" if p.suffix.lower() in WORKBOOK_EXT | LEGACY_EXCEL_EXT else p.name


def source_for(staged: Path, source_dir: Path) -> Path | None:
    """Original file in `source_dir` that produced `staged`, if any."""
    if not source_dir.is_dir():
        return None
    for candidate in source_dir.iterdir():
        if candidate.is_file() and not is_ignored(candidate) and output_name(candidate.name) == staged.name:
            return candidate
    return None


# ---------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------
def read_text(path: Path) -> tuple[str, str]:
    """(content, encoding). UTF-16 and UTF-32 by their mark, then UTF-8, then Windows-1252
    (Spanish Excel CSVs), which accepts almost any bytes: what is not text must stop before it."""
    raw = path.read_bytes()
    for mark, encoding in MARKS:
        if raw.startswith(mark):
            return raw.decode(encoding), encoding
    if b"\0" in raw:
        raise ValueError("not a text file, or its encoding is unknown: save it as UTF-8")
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise ValueError(f"Cannot decode {path.name}")


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------
def _load_csv(path: Path) -> tuple[Workbook, str]:
    text, _ = read_text(path)
    try:
        delimiter = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|").delimiter
    except csv.Error:
        delimiter = ","
    wb = Workbook()
    ws = wb.active
    ws.title = "data"
    for row in csv.reader(io.StringIO(text), delimiter=delimiter):
        ws.append(row)
    return wb, delimiter


def _load_xls(path: Path) -> Workbook:
    import xlrd  # only needed for legacy .xls files

    book = xlrd.open_workbook(str(path))
    wb = Workbook()
    wb.remove(wb.active)
    for sheet in book.sheets():
        ws = wb.create_sheet(sheet.name[:31])
        for r in range(sheet.nrows):
            row = []
            for c in range(sheet.ncols):
                cell = sheet.cell(r, c)
                if cell.ctype == xlrd.XL_CELL_DATE:
                    row.append(xlrd.xldate_as_datetime(cell.value, book.datemode))
                elif cell.ctype == xlrd.XL_CELL_NUMBER and float(cell.value).is_integer():
                    row.append(int(cell.value))
                elif cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                    row.append(None)
                elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                    row.append(bool(cell.value))
                else:
                    row.append(cell.value)
            ws.append(row)
    return wb


def load_table(path: Path) -> tuple[Workbook, dict]:
    """Load any supported table as an openpyxl Workbook.

    Returns (workbook, info) where info holds what is needed to save it back
    in the right format (e.g. the CSV delimiter)."""
    ext = path.suffix.lower()
    if ext in WORKBOOK_EXT:
        wb = openpyxl.load_workbook(path)
        _plain_formulas(wb)
        return wb, {"format": "xlsx"}
    if ext in LEGACY_EXCEL_EXT:
        return _load_xls(path), {"format": "xlsx"}
    if ext in CSV_EXT:
        wb, delimiter = _load_csv(path)
        return wb, {"format": "csv", "delimiter": delimiter}
    raise ValueError(f"Not a table: {path.name}")


def _plain_formulas(wb: Workbook) -> None:
    """Array formulas are objects: as text, they go through the same rules as any other cell."""
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, ArrayFormula):
                    cell.value = cell.value.text
                elif isinstance(cell.value, DataTableFormula):
                    cell.value = None


def cells_only(wb: Workbook) -> Workbook:
    """A new workbook with the cells, their format and the layout, and nothing else.

    Charts, drop-down lists, filters, conditional formats, defined names, pivot tables, macros
    and links to other files keep their own copy of the data. Copying only what is known to be
    safe also leaves out what nobody has thought of."""
    new = Workbook()
    new.remove(new.active)
    for ws in wb.worksheets:
        out = new.create_sheet(ws.title)
        out.sheet_state = ws.sheet_state
        out.freeze_panes = ws.freeze_panes
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell, MergedCell) or (cell.value is None and not cell.has_style):
                    continue
                to = out.cell(cell.row, cell.column, cell.value)
                if cell.has_style:
                    to.font, to.fill = copy.copy(cell.font), copy.copy(cell.fill)
                    to.border, to.alignment = copy.copy(cell.border), copy.copy(cell.alignment)
                    # A format can have its own text: 0" h de Laura"
                    to.number_format = "General" if '"' in cell.number_format else cell.number_format
        for merged in ws.merged_cells.ranges:
            out.merge_cells(merged.coord)
        for key, column in ws.column_dimensions.items():
            size = out.column_dimensions[key]
            size.min, size.max = column.min, column.max
            size.width, size.hidden = column.width, column.hidden
        for key, line in ws.row_dimensions.items():
            if line.height or line.hidden:
                out.row_dimensions[key].height = line.height
                out.row_dimensions[key].hidden = line.hidden
    return new


def save_table(wb: Workbook, path: Path, info: dict):
    if info["format"] == "csv":
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh, delimiter=info["delimiter"])
            for row in wb.active.iter_rows(values_only=True):
                writer.writerow(["" if v is None else _csv_value(v) for v in row])
    else:
        wb.save(path)


def _csv_value(value):
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()
    return value
