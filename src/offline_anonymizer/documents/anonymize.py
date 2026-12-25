"""Anonymize the files in data/input/ and write the results to data/staging/.

Detection is 100% local (see pii.py): no LLM, no network calls, no external services.

PDF:        sensitive text is removed for real through redaction (the original
            text no longer exists in the file) and replaced with labels such as
            [PERSONA_1]. Scanned (image-only) pages cannot be read without OCR:
            their images are removed and a warning is printed.
Excel/CSV:  columns whose header is sensitive (Nombre, DNI, Teléfono, IBAN...)
            or whose contents are mostly one sensitive type are fully replaced
            with labels; any other text cell goes through the free-text
            patterns; date cells are replaced as well. Legacy .xls files are
            written as .xlsx.
Text:       .txt / .md files go through the free-text patterns.

The same value always gets the same label within a file, so the result stays
readable. Metadata is removed from every output file.

Files in staging/ must then be checked with the verify step, which moves them to
anonymized/ only if no sensitive data is left.

Usage:
    offline-anonymizer anonymize                  # data/input/ -> data/staging/
    offline-anonymizer anonymize -i other/ -o out/
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from collections import Counter
from pathlib import Path

import pymupdf
from openpyxl import Workbook

from offline_anonymizer.dictionary import Dictionary, add_options
from offline_anonymizer.documents.formats import (
    DATA_DIR,
    PDF_EXT,
    TABLE_EXT,
    TEXT_EXT,
    cells_only,
    is_ignored,
    load_table,
    output_name,
    read_text,
    save_table,
)
from offline_anonymizer.names import NameFinder
from offline_anonymizer.pii import (
    Labeler,
    Match,
    Rules,
    anonymize_text,
    build_known,
    detect,
    is_image_only_page,
    load_rules,
    name_part_columns,
    normalize,
    pdf_page_text,
    pdf_structure,
    sensitive_columns,
)

# Properties written next to the text in a page: /Span <</ActualText (Laura)>> BDC
MARKED_CONTENT = re.compile(
    rb"(/[^\s<>()\[\]/]+)\s*<<(?:[^<>()]|<[0-9A-Fa-f\s]*>|\((?:[^()\\]|\\.)*\))*>>\s*BDC", re.DOTALL)
# Neutral timestamp written to Excel properties instead of the real ones.
NEUTRAL_DATE = dt.datetime(2000, 1, 1)


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
def _match_rects(match: Match, words) -> list[pymupdf.Rect]:
    """Rectangles (one per line) covering the text span [start, end)."""
    rects: list[pymupdf.Rect] = []
    for rect, text, start, end in words:
        if end <= match.start or start >= match.end:
            continue
        r = pymupdf.Rect(rect)
        n = max(len(text), 1)
        # Proportional trim when the match covers only part of the word
        # (e.g. "12345678Z," -> keep the comma visible).
        a, b = max(match.start - start, 0), min(match.end - start, n)
        r.x0, r.x1 = rect.x0 + rect.width * a / n, rect.x0 + rect.width * b / n
        if rects and abs(rects[-1].y0 - r.y0) < 2 and r.x0 >= rects[-1].x0:
            rects[-1] |= r  # same line: extend the previous rectangle
        else:
            rects.append(r)
    return rects


def _draw_label(page: pymupdf.Page, rect: pymupdf.Rect, label: str | None):
    page.draw_rect(rect, color=None, fill=(0.88, 0.88, 0.88), overlay=True)
    if not label:
        return
    width_at_1pt = pymupdf.get_text_length(label, fontname="helv", fontsize=1)
    size = max(min(rect.height * 0.8, 9, rect.width / width_at_1pt), 4)
    y = rect.y0 + (rect.height + size * 0.7) / 2
    page.insert_text((rect.x0, y), label, fontname="helv", fontsize=size, color=(0.15, 0.15, 0.15))


def _scrub_pdf(doc: pymupdf.Document, remove_images: bool):
    """Remove everything that is not visible page content and may leak data."""
    # Images may contain signatures, ID card scans, photos or scanned text.
    if remove_images:
        for page in doc:
            for xref, *_ in page.get_images(full=True):
                page.delete_image(xref)
    # Document info dict, XMP metadata, attachments, embedded files, JavaScript,
    # links, annotations, form fields and their values, thumbnails, hidden text.
    doc.scrub(attached_files=True, clean_pages=True, embedded_files=True, hidden_text=True,
              javascript=True, metadata=True, redactions=True, remove_links=True,
              reset_fields=True, reset_responses=True, thumbnails=True, xml_metadata=True)
    for page in doc:
        for annot in list(page.annots() or []):
            page.delete_annot(annot)
        for widget in list(page.widgets() or []):
            page.delete_widget(widget)
    doc.set_metadata({})
    doc.del_xml_metadata()
    doc.set_toc([])  # bookmark titles may contain names
    for xref in range(1, doc.xref_length()):
        if doc.xref_is_stream(xref) and doc.xref_get_key(xref, "Subtype")[1] != "/Image":
            stream = doc.xref_stream(xref)
            if stream and b"BDC" in stream:
                doc.update_stream(xref, MARKED_CONTENT.sub(rb"\1 BMC", stream))


def _only_what_is_seen(doc: pymupdf.Document) -> pymupdf.Document:
    """The document without the text that a reader does not show but the file keeps: cropped or
    out of the page. Layers are dissolved: their text stays in the page, also if it was turned
    off, so it is read and anonymized like the rest."""
    for n, layer in enumerate(doc.get_ocgs(), start=1):
        doc.xref_set_key(layer, "Name", f"(Layer {n})")
    doc.xref_set_key(doc.pdf_catalog(), "OCProperties", "null")
    seen = pymupdf.open("pdf", doc.tobytes())  # opened again: the layers are read only once
    doc.close()
    for page in seen:
        page.clip_to_rect(page.rect)
    return seen


def _drop_unknown_entries(doc: pymupdf.Document) -> None:
    for xref, allowed in pdf_structure(doc):
        kept = [f"/{key} {doc.xref_get_key(xref, key)[1]}"
                for key in doc.xref_get_keys(xref) if key in allowed]
        doc.update_object(xref, f"<<{' '.join(kept)}>>")


def anonymize_pdf(src: Path, dst: Path, rules: Rules) -> tuple[Counter, list[str]]:
    doc = _only_what_is_seen(pymupdf.open(src))
    pages = [pdf_page_text(p) for p in doc]
    warnings = []
    for n, page in enumerate(doc, start=1):
        if is_image_only_page(page):
            action = "its images are removed" if rules.pdf_remove_images else \
                     "it is NOT anonymized (pdf.remove_images is false)"
            warnings.append(f"page {n} is a scanned image without text (OCR needed): {action}")

    # First pass: collect values that must be propagated across the document.
    known = build_known([m for text, _ in pages for m in detect(text, rules)], rules)

    # Second pass: redact.
    labeler = Labeler()
    for page, (text, words) in zip(doc, pages, strict=True):
        pending = []
        for m in detect(text, rules, known):
            label = labeler.label(m.kind, m.key)
            rects = _match_rects(m, words)
            for r in rects:
                page.add_redact_annot(r, fill=(1, 1, 1))
            pending.append((rects, label))
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
                              graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
        for rects, label in pending:
            for i, r in enumerate(rects):
                _draw_label(page, r, label if i == 0 else None)

    _scrub_pdf(doc, rules.pdf_remove_images)
    _drop_unknown_entries(doc)
    # garbage=4 + clean drop unused objects (e.g. old text streams) from the file.
    doc.save(dst, garbage=4, deflate=True, clean=True)
    doc.close()
    return labeler.summary, warnings


# ---------------------------------------------------------------------------
# Excel / CSV
# ---------------------------------------------------------------------------
def _scrub_properties(wb: Workbook):
    p = wb.properties
    for attr in ("creator", "lastModifiedBy", "title", "subject", "description", "keywords",
                 "category", "identifier", "contentStatus", "version", "revision", "language"):
        setattr(p, attr, None)
    p.created = p.modified = p.lastPrinted = NEUTRAL_DATE


def _full_name(row, name_cols: list[int]) -> str | None:
    """Join the name-part cells of a row ("Laura" + "Martínez Gómez")."""
    parts = [str(c.value).strip() for c in row if c.column in name_cols and c.value not in (None, "")]
    return " ".join(parts) if parts else None


def anonymize_workbook(wb: Workbook, rules: Rules) -> Counter:
    labeler = Labeler()
    layout = {ws.title: sensitive_columns(ws, rules) for ws in wb.worksheets}

    # First pass: values of sensitive columns and free-text detections feed the
    # propagation list (a name in the "Empleado" column is also hidden inside
    # an "Observaciones" sentence).
    seeds: list[Match] = []
    for ws in wb.worksheets:
        header_row, cols = layout[ws.title]
        name_cols = name_part_columns(ws, header_row, cols)
        for row in ws.iter_rows():
            if header_row and row[0].row <= header_row:  # a title or a header can have a name
                seeds.extend(m for c in row if isinstance(c.value, str) for m in detect(c.value, rules))
                continue
            full_name = _full_name(row, name_cols)
            if full_name:
                seeds.append(Match("PERSONA", full_name, 0, len(full_name), normalize(full_name)))
            for cell in row:
                v = cell.value
                if cell.column in cols and v not in (None, ""):
                    seeds.append(Match(cols[cell.column], str(v), 0, len(str(v)), normalize(v)))
                elif isinstance(v, str):
                    seeds.extend(detect(v, rules))
    known = build_known(seeds, rules)

    # Second pass: replace values.
    for ws in wb.worksheets:
        header_row, cols = layout[ws.title]
        name_cols = name_part_columns(ws, header_row, cols)
        for row in ws.iter_rows():
            full_name = _full_name(row, name_cols) if header_row and row[0].row > header_row else None
            for cell in row:
                v = cell.value
                if v in (None, ""):
                    continue
                if full_name and cell.column in name_cols:
                    # "Nombre" + "Apellidos" of the same row are one person:
                    # both cells get the label of the full name.
                    cell.value = labeler.label("PERSONA", normalize(full_name))
                    cell.number_format = "General"
                elif header_row and cell.row > header_row and cell.column in cols:
                    # Sensitive column: the whole value is replaced.
                    cell.value = labeler.label(cols[cell.column], normalize(v))
                    cell.number_format = "General"
                elif isinstance(v, (dt.datetime, dt.date)) and "FECHA" in rules.types:
                    cell.value = labeler.label("FECHA", normalize(v))
                    cell.number_format = "General"
                elif isinstance(v, str):
                    cell.value = anonymize_text(v, rules, known, labeler)
                elif isinstance(v, (int, float)) and not isinstance(v, bool):
                    # Numbers can be identifiers too (a phone stored as 654321987).
                    found = detect(str(v), rules)
                    if found:
                        cell.value = labeler.label(found[0].kind, found[0].key)
                        cell.number_format = "General"
        # Sheet names may contain names too ("Laura Martínez"); [ ] are not
        # allowed in sheet titles, so labels are written without brackets.
        title = anonymize_text(ws.title, rules, known, labeler)
        if title != ws.title:
            ws.title = title.replace("[", "").replace("]", "")[:31]
    return labeler.summary


def anonymize_table(src: Path, dst: Path, rules: Rules) -> tuple[Counter, list[str]]:
    wb, info = load_table(src)
    summary = anonymize_workbook(wb, rules)
    if info["format"] == "xlsx":
        wb = cells_only(wb)
        _scrub_properties(wb)
    save_table(wb, dst, info)
    return summary, []


# ---------------------------------------------------------------------------
# Plain text
# ---------------------------------------------------------------------------
def anonymize_text_file(src: Path, dst: Path, rules: Rules) -> tuple[Counter, list[str]]:
    text, _ = read_text(src)
    known = build_known(detect(text, rules), rules)
    labeler = Labeler()
    dst.write_text(anonymize_text(text, rules, known, labeler), encoding="utf-8")
    return labeler.summary, []


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def anonymize_file(src: Path, dst: Path, rules: Rules) -> tuple[Counter, list[str]]:
    ext = src.suffix.lower()
    if ext in PDF_EXT:
        return anonymize_pdf(src, dst, rules)
    if ext in TABLE_EXT:
        return anonymize_table(src, dst, rules)
    if ext in TEXT_EXT:
        return anonymize_text_file(src, dst, rules)
    raise ValueError(f"unsupported file type: {ext}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-i", "--input", type=Path, default=DATA_DIR / "input", help="a folder or one file")
    ap.add_argument("-o", "--output", type=Path, default=DATA_DIR / "staging")
    add_options(ap)
    ap.add_argument("--names", action="store_true",
                    help="also look for names with GLiNER (run `offline-anonymizer download-model` first)")
    args = ap.parse_args(argv)

    rules = load_rules(dictionary=Dictionary.load(args.dictionary))
    if args.names:
        rules.detectors.append(NameFinder().find)
    if args.input.is_file():
        files = [args.input]
    else:
        files = sorted(f for f in args.input.iterdir() if f.is_file() and not is_ignored(f)) \
            if args.input.is_dir() else []
    if not files:
        print(f"No files found in {args.input}")
        return 1
    args.output.mkdir(parents=True, exist_ok=True)

    failed = 0
    for src in files:
        dst = args.output / output_name(src.name)
        try:
            summary, warnings = anonymize_file(src, dst, rules)
        except ValueError as exc:
            print(f"SKIPPED {src.name}: {exc}")
            continue
        except Exception as exc:  # keep processing the other files
            failed += 1
            print(f"ERROR   {src.name}: {type(exc).__name__}: {exc}")
            continue
        detail = ", ".join(f"{k}: {n}" for k, n in sorted(summary.items()))
        shown = dst.relative_to(Path.cwd()) if dst.is_relative_to(Path.cwd()) else dst
        print(f"{src.name} -> {shown}  ({sum(summary.values())} items redacted; {detail})")
        for w in warnings:
            print(f"  WARNING: {w}")
    print("Next step: offline-anonymizer verify")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
