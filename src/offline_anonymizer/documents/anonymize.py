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
from offline_anonymizer.documents.layers import remove_hidden_layers
from offline_anonymizer.names import NameFinder
from offline_anonymizer.pii import (
    Glyph,
    Labeler,
    Layout,
    Match,
    Rules,
    anonymize_text,
    build_known,
    detect,
    is_image_only_page,
    load_rules,
    normalize,
    pdf_page_text,
    pdf_structure,
)

# Properties written next to the text in a page: /Span <</ActualText (Laura)>> BDC
MARKED_CONTENT = re.compile(
    rb"(/[^\s<>()\[\]/]+)\s*<<(?:[^<>()]|<[0-9A-Fa-f\s]*>|\((?:[^()\\]|\\.)*\))*>>\s*BDC", re.DOTALL)
# Labels in a PDF, in points: size of the letter and space left before what is next to them.
LABEL_SIZE, LABEL_GAP = 8, 2
LABEL_NARROWEST = 0.5  # letters narrower than this are harder to read than smaller ones
UNSEEN = 10  # difference of grey, of 255, between a word and what is behind it: below, it is not seen
LABEL_FILL = (0.88, 0.88, 0.88)
# Neutral timestamp written to Excel properties instead of the real ones.
NEUTRAL_DATE = dt.datetime(2000, 1, 1)


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
def _match_rects(match: Match, words) -> list[pymupdf.Rect]:
    """Rectangles (one per line) covering the text span [start, end)."""
    rects: list[pymupdf.Rect] = []
    for rect, text, start, end, glyphs in words:
        if glyphs or end <= match.start or start >= match.end:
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


def _once(matches: list[Match], words) -> list[tuple[Match, list[pymupdf.Rect]]]:
    """Each match with its rectangles. A paragraph next to another column is read twice (see
    `pdf_page_text`): of the matches in the same place, the longest stays."""
    kept: list[tuple[Match, list[pymupdf.Rect]]] = []
    done: list[pymupdf.Rect] = []
    for m in sorted(matches, key=lambda m: m.start - m.end):
        rects = _match_rects(m, words)
        if not rects or not all(any((r + (1, 1, -1, -1)) in d for d in done) for r in rects):
            kept.append((m, rects))
            done += rects
    return sorted(kept, key=lambda k: k[0].start)


def _match_glyphs(match: Match, words) -> list[Glyph]:
    """The letters of a match in slanted text."""
    return [g for _, _, start, _, glyphs in words for i, g in enumerate(glyphs)
            if match.start <= start + i < match.end]


def _spot(glyph: Glyph, others: list[pymupdf.Rect]) -> pymupdf.Rect:
    """A point of a slanted letter to redact it with. A redaction takes out every letter that it
    touches, and the box of a slanted one covers the lines around it: a watermark would leave holes
    in the text that it crosses. So the point is, if there is one, where there is no other text."""
    box = pymupdf.Rect(glyph.box)
    near = [r for r in others if r.intersects(box)]
    # From the centre outwards, every point or so
    xs, ys = (sorted((start + length * n / parts for n in range(1, parts)), key=lambda v: abs(v - middle))
              for start, length, middle in ((box.x0, box.width, (box.x0 + box.x1) / 2),
                                            (box.y0, box.height, (box.y0 + box.y1) / 2))
              for parts in [min(max(int(length), 4), 60)])
    spots = [pymupdf.Rect(x - 0.1, y - 0.1, x + 0.1, y + 0.1) for y in ys for x in xs]
    return next((s for s in spots if not any(r.intersects(s) for r in near)), spots[0])


def _draw_slanted_label(page: pymupdf.Page, glyph: Glyph, label: str):
    """Along the text that it replaces, without a background: it may cross other lines."""
    start, (cos, sin) = pymupdf.Point(glyph.origin), glyph.direction
    page.insert_text(start, label, fontname="helv", fontsize=LABEL_SIZE, color=(0.15, 0.15, 0.15),
                     morph=(start, pymupdf.Matrix(cos, -sin, sin, cos, 0, 0)))


def _edges(page: pymupdf.Page) -> list[pymupdf.Rect]:
    """The vertical edges of the drawings and images, such as the sides of a table cell."""
    boxes = [image["bbox"] for image in page.get_image_info()]
    for drawing in page.get_cdrawings():
        for item in drawing["items"]:
            if item[0] == "re":
                boxes.append(item[1])
            elif item[0] == "l":
                (x0, y0), (x1, y1) = item[1], item[2]
                boxes.append((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))
    return [pymupdf.Rect(x, y0, x, y1) for x0, y0, x1, y1 in boxes for x in {x0, x1} if y1 > y0]


def _room(rect: pymupdf.Rect, taken: list[pymupdf.Rect], page: pymupdf.Rect) -> tuple[float, float]:
    """How far a label may go, left and right, without touching what is next to it."""
    left, right = page.x0 + LABEL_GAP, page.x1 - LABEL_GAP
    for r in taken:
        if r.y1 < rect.y0 + LABEL_GAP or r.y0 > rect.y1 - LABEL_GAP:
            continue  # another line
        if r.x0 >= rect.x1 - 0.5:
            right = min(right, r.x0 - LABEL_GAP)
        elif r.x1 <= rect.x0 + 0.5:
            left = max(left, r.x1 + LABEL_GAP)
    return min(left, rect.x0), max(right, rect.x1)


def _draw_labels(page: pymupdf.Page, pending: list[tuple[list[pymupdf.Rect], str]],
                 edges: list[pymupdf.Rect]):
    """Write each label where its value was, all of them with the same size of letter.

    A label longer than its value uses the free space next to it. If there is none, its letters
    are made narrower, and only then smaller: the text around it is never covered."""
    kept = [pymupdf.Rect(w[:4]) for w in page.get_text("words")]
    boxes = [r for rects, _ in pending for r in rects]
    for rects, label in pending:
        full = pymupdf.get_text_length(label, fontname="helv", fontsize=LABEL_SIZE)
        taken = edges + kept + [r for r in boxes if not any(r is own for own in rects)]
        rooms = [_room(r, taken, page.rect) for r in rects]
        # A value on two lines is labelled on the first one where the label fits
        n = next((i for i, (x0, x1) in enumerate(rooms) if x1 - x0 >= full),
                 max(range(len(rooms)), key=lambda i: rooms[i][1] - rooms[i][0]))
        for i, r in enumerate(rects):
            if i != n:
                page.draw_rect(r, color=None, fill=LABEL_FILL, overlay=True)
        rect, (left, right) = pymupdf.Rect(rects[n]), rooms[n]
        size = min(LABEL_SIZE, rect.height * 0.8)
        width = full * size / LABEL_SIZE
        rect.x1 = max(rect.x1, min(rect.x0 + width, right))
        rect.x0 = min(rect.x0, max(rect.x1 - width, left))
        boxes.append(rect)
        narrow = min(rect.width / width, 1)
        if narrow < LABEL_NARROWEST:
            size *= narrow / LABEL_NARROWEST
            narrow = LABEL_NARROWEST
        page.draw_rect(rect, color=None, fill=LABEL_FILL, overlay=True)
        start = pymupdf.Point(rect.x0, rect.y0 + (rect.height + size * 0.7) / 2)
        page.insert_text(start, label, fontname="helv", fontsize=size, color=(0.15, 0.15, 0.15),
                         morph=(start, pymupdf.Matrix(narrow, 1)))


def _scrub_pdf(doc: pymupdf.Document, remove_images: bool):
    """Remove everything that is not visible page content and may leak data."""
    # Images may contain signatures, ID card scans, photos or scanned text.
    if remove_images:
        for page in doc:
            for xref, *_ in page.get_images(full=True):
                page.delete_image(xref)
            # `delete_image` leaves an image of one pixel, and `verify` accepts none
            for image in page.get_images(full=True):
                name, owner = image[7], image[9] or page.xref
                doc.xref_set_key(owner, f"Resources/XObject/{name}", "null")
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


def only_what_is_seen(doc: pymupdf.Document) -> pymupdf.Document:
    """The document without the text that a reader does not show but the file keeps: in a layer that
    is turned off, cropped or out of the page. The other layers are dissolved: what they have stays
    in the page, so it is read and anonymized like the rest."""
    remove_hidden_layers(doc)
    for n, layer in enumerate(doc.get_ocgs(), start=1):
        doc.xref_set_key(layer, "Name", f"(Layer {n})")
    doc.xref_set_key(doc.pdf_catalog(), "OCProperties", "null")
    seen = pymupdf.open("pdf", doc.tobytes())  # opened again: the layers are read only once
    doc.close()
    for page in seen:
        page.clip_to_rect(page.rect)
        if hidden := _unseen_words(page):
            for rect in hidden:
                page.add_redact_annot(rect, fill=False)
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                                  graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    return seen


def _unseen_words(page: pymupdf.Page) -> list[pymupdf.Rect]:
    """Words with the colour of what is behind them, such as white on white, or under a black box:
    nobody sees them, but they can be copied. The page is drawn and each word looked at."""
    words = page.get_text("words")
    if not words:
        return []
    zoom = min(1.5, 3000 / max(page.rect.width, page.rect.height, 1))
    picture = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY)
    pixels, unseen = memoryview(picture.samples), []
    for x0, y0, x1, y1, text, *_ in words:
        # The top and the bottom may have the letters of another line
        margin = (y1 - y0) * 0.2
        left, right = max(int(x0 * zoom), 0), min(int(x1 * zoom) + 1, picture.width)
        rows = range(max(int((y0 + margin) * zoom), 0), min(int((y1 - margin) * zoom) + 1, picture.height))
        shades = [pixels[y * picture.stride + left:y * picture.stride + right] for y in rows]
        shades = [s for s in shades if len(s)]
        if any(c.isalnum() for c in text) and shades and (
                max(map(max, shades)) - min(map(min, shades)) < UNSEEN):
            unseen.append(pymupdf.Rect(x0, y0 + margin, x1, y1 - margin))
    return unseen


def _drop_unknown_entries(doc: pymupdf.Document) -> None:
    for xref, allowed in pdf_structure(doc):
        kept = [f"/{key} {doc.xref_get_key(xref, key)[1]}"
                for key in doc.xref_get_keys(xref) if key in allowed]
        doc.update_object(xref, f"<<{' '.join(kept)}>>")


def anonymize_pdf(src: Path, dst: Path, rules: Rules) -> tuple[Counter, list[str]]:
    doc = only_what_is_seen(pymupdf.open(src))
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
        pending, slanted = [], []
        level = [w[0] for w in words if not w[4]]
        for m, rects in _once(detect(text, rules, known), words):
            glyphs = _match_glyphs(m, words)
            label = labeler.label(m.kind, m.key)
            for g in glyphs:
                page.add_redact_annot(_spot(g, level), fill=False)
            if glyphs:
                slanted.append((glyphs[0], label))
            for r in rects:
                page.add_redact_annot(r, fill=(1, 1, 1))
            if rects:
                pending.append((rects, label))
        edges = _edges(page) if pending else []
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
                              graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
        _draw_labels(page, pending, edges)
        for glyph, label in slanted:
            _draw_slanted_label(page, glyph, label)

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
    layouts = {ws.title: Layout(ws, rules) for ws in wb.worksheets}

    # First pass: values of sensitive columns and free-text detections feed the
    # propagation list (a name in the "Empleado" column is also hidden inside
    # an "Observaciones" sentence).
    seeds: list[Match] = []
    for ws in wb.worksheets:
        layout = layouts[ws.title]
        for row in ws.iter_rows():
            name_cols = layout.name_columns(row[0].row)
            full_name = _full_name(row, name_cols)
            if full_name:
                seeds.append(Match("PERSONA", full_name, 0, len(full_name), normalize(full_name)))
            for cell in row:
                v = cell.value
                kind = layout.kind(cell)
                if kind and v not in (None, ""):
                    seeds.append(Match(kind, str(v), 0, len(str(v)), normalize(v)))
                elif isinstance(v, str):  # also a title or a header, which can have a name
                    seeds.extend(detect(v, rules))
    known = build_known(seeds, rules)

    # Second pass: replace values.
    for ws in wb.worksheets:
        layout = layouts[ws.title]
        for row in ws.iter_rows():
            name_cols = layout.name_columns(row[0].row)
            full_name = _full_name(row, name_cols)
            for cell in row:
                v = cell.value
                if v in (None, ""):
                    continue
                if full_name and cell.column in name_cols:
                    # "Nombre" + "Apellidos" of the same row are one person:
                    # both cells get the label of the full name.
                    cell.value = labeler.label("PERSONA", normalize(full_name))
                    cell.number_format = "General"
                elif kind := layout.kind(cell):
                    # Sensitive column: the whole value is replaced.
                    cell.value = labeler.label(kind, normalize(v))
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
