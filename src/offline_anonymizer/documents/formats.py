"""File format helpers shared by anonymize.py and verify.py.

Supported inputs:
    .pdf                PDF documents (handled with PyMuPDF in the scripts)
    .xlsx / .xlsm       Excel workbooks (openpyxl)
    .xls                legacy Excel (read with xlrd, written back as .xlsx)
    .csv                delimited text (delimiter and encoding auto-detected)
    .txt / .md          plain text

Every tabular format is loaded into an in-memory openpyxl Workbook so the
same anonymization and verification logic applies to all of them.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
from pathlib import Path

import openpyxl
from openpyxl import Workbook

PDF_EXT = {".pdf"}
WORKBOOK_EXT = {".xlsx", ".xlsm"}
LEGACY_EXCEL_EXT = {".xls"}
CSV_EXT = {".csv"}
TEXT_EXT = {".txt", ".md"}
TABLE_EXT = WORKBOOK_EXT | LEGACY_EXCEL_EXT | CSV_EXT
SUPPORTED_EXT = PDF_EXT | TABLE_EXT | TEXT_EXT
# Working folders, under the folder the command is run from
DATA_DIR = Path.cwd() / "data"


def is_ignored(path: Path) -> bool:
    """Temporary/hidden files (Office lock files, .DS_Store...) are skipped."""
    return path.name.startswith(("~$", "."))


def output_name(name: str) -> str:
    """Name of the anonymized file: legacy .xls is written as .xlsx."""
    p = Path(name)
    return p.stem + ".xlsx" if p.suffix.lower() in LEGACY_EXCEL_EXT else p.name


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
    """(content, encoding). Tries UTF-8 first, then Windows-1252 (Spanish Excel CSVs)."""
    raw = path.read_bytes()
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
        return openpyxl.load_workbook(path, keep_vba=ext == ".xlsm"), {"format": "xlsx"}
    if ext in LEGACY_EXCEL_EXT:
        return _load_xls(path), {"format": "xlsx"}
    if ext in CSV_EXT:
        wb, delimiter = _load_csv(path)
        return wb, {"format": "csv", "delimiter": delimiter}
    raise ValueError(f"Not a table: {path.name}")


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
