"""Verify the anonymized files in data/staging/ and release the clean ones.

For every file in staging/:
  1. Re-runs the detection (rules, Presidio, dictionary) on its content:
     nothing sensitive may be found.
  2. If the original file exists in input/, checks that none of the original
     sensitive values is still present in the anonymized file.
  3. Checks that metadata, comments, hyperlinks, attachments, annotations,
     scanned pages and (if configured) images have been removed.

Files that pass are copied to anonymized/ and deleted from staging/.
Files that fail stay in staging/ and every problem is written to errors.log
(sensitive values are partially masked in the log). errors.log is rewritten
on each run and removed when everything passes.

No LLM, no ML model and no network calls are used.

Usage:
    offline-anonymizer verify
    offline-anonymizer verify -s staging/ -o anonymized/ --source input/
Exit code: 0 if every file passed, 1 otherwise.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import sys
import zipfile
from bisect import bisect_left, bisect_right
from collections import Counter
from itertools import compress
from pathlib import Path

import pymupdf
from openpyxl import Workbook

from offline_anonymizer.characters import compose
from offline_anonymizer.dictionary import Dictionary, add_options
from offline_anonymizer.documents.anonymize import only_what_is_seen
from offline_anonymizer.documents.formats import (
    DATA_DIR,
    PDF_EXT,
    SUPPORTED_EXT,
    TABLE_EXT,
    TEXT_EXT,
    WORKBOOK_EXT,
    is_ignored,
    load_table,
    read_text,
    source_for,
)
from offline_anonymizer.pii import (
    LABEL_ANYWHERE,
    LABEL_RE,
    PARAGRAPH,
    Labeler,
    Layout,
    Match,
    Rules,
    build_known,
    detect,
    is_image_only_page,
    load_rules,
    mask,
    normalize,
    pdf_page_text,
    pdf_structure,
)

LOG_PATH = DATA_DIR / "errors.log"
# All that an anonymized .xlsx may have inside. Anything else (charts, macros, pivot tables,
# comments, drop-down lists, filters...) can keep a copy of the data out of the cells.
XLSX_PARTS = re.compile(
    r"\[Content_Types\]\.xml|_rels/\.rels|docProps/(app|core)\.xml|xl/_rels/workbook\.xml\.rels"
    r"|xl/(workbook|styles|sharedStrings|theme/theme1|worksheets/sheet\d+)\.xml")
XLSX_TAGS = {
    "xl/worksheets/": set("""worksheet sheetPr outlinePr pageSetUpPr dimension sheetViews sheetView pane
        selection sheetFormatPr cols col sheetData row c v f is t
        mergeCells mergeCell pageMargins""".split()),
    "xl/workbook.xml": set("""workbook workbookPr workbookProtection bookViews workbookView sheets sheet
        definedNames calcPr""".split()),
}


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", compose(text))


def _leftovers(original_values: set[str], staged_text: str, rules: Rules) -> list[str]:
    """Original values (long enough to be unambiguous) still present in the output."""
    # The number of a label is not data: "1000" is not left because there is a [TELEFONO_1000]
    staged = _squash(LABEL_ANYWHERE.sub("\0", staged_text))
    return sorted(v for v in original_values
                  if len(v.strip()) >= rules.min_value_length and _squash(v) in staged)


def _text_values(texts: list[str], rules: Rules, seeds: list[Match] | None = None) -> set[str]:
    """Every sensitive value found in a list of texts (with propagation)."""
    seeds = seeds or []
    known = build_known(seeds + [m for t in texts for m in detect(t, rules)], rules)
    return {m.value for m in seeds} | {m.value for t in texts for m in detect(t, rules, known)}


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
def _hidden_pdf_text(doc: pymupdf.Document) -> list[str]:
    """Copies of the text that no page shows: the accessibility tree and notes of programs."""
    found = set()
    keys = re.compile(r"/(StructTreeRoot|StructElem|ActualText|PieceInfo)\b(?!\s+null)")
    for xref in range(1, doc.xref_length()):
        found |= set(keys.findall(doc.xref_object(xref)))
        if doc.xref_is_stream(xref) and doc.xref_get_key(xref, "Subtype")[1] != "/Image":
            found |= {"ActualText"} if b"/ActualText" in (doc.xref_stream(xref) or b"") else set()
    errors = [f"hidden text present: {sorted(found)}"] if found else []
    if doc.xref_get_key(doc.pdf_catalog(), "OCProperties")[0] != "null":
        errors.append("layers present")
    if any(set(doc.xref_get_keys(xref)) - allowed for xref, allowed in pdf_structure(doc)):
        errors.append("unexpected entries in the document or its pages")
    return errors


def _lost_words(source: Path, staged_words: list[list[str]], rules: Rules) -> int:
    """How many words that are not data were in the source and are not in the output: a redaction
    may take out what is next to a value."""
    lost = 0
    with only_what_is_seen(pymupdf.open(source)) as doc:
        # Before taking out the fields: a name in one of them is hidden everywhere
        known = build_known([m for p in doc for m in detect(pdf_page_text(p)[0], rules)], rules)
        for page in doc:
            for extra in [*page.annots(), *page.widgets()]:
                page.delete_widget(extra) if isinstance(extra, pymupdf.Widget) else page.delete_annot(extra)
        pages = [pdf_page_text(p) for p in doc]
        # In a tagged PDF the text that is read may not be the one that is seen, and only that stays
        replaced = [b"/ActualText" in p.read_contents() for p in doc]
    checked = compress(zip(pages, staged_words, strict=True), [not r for r in replaced])
    for (text, words), staged in checked:
        once = len(text.split(PARAGRAPH)[0])  # the paragraphs that come twice are after it
        # A paragraph that comes twice has its words in the same place, and may be hidden in only one
        # of the times
        found = detect(text, rules, known)
        starts = [w[2] for w in words]
        hidden = {tuple(w[0]) for m in found
                  for w in words[max(bisect_right(starts, m.start) - 1, 0):bisect_left(starts, m.end)]
                  if w[3] > m.start}
        # Not the slanted ones: a watermark may lose the letters that are under a value
        # Nor the labels of a source that was anonymized before: they are taken out of both sides
        kept = Counter(part for place, w, start, _, glyphs in words
                       if start < once and not glyphs and tuple(place) not in hidden
                       for part in LABEL_ANYWHERE.sub(" ", w).split() if re.search(r"\w\w", part))
        lost += (kept - Counter(LABEL_ANYWHERE.sub(" ", " ".join(staged)).split())).total()
    return lost


def verify_pdf(path: Path, source: Path | None, rules: Rules) -> list[str]:
    errors: list[str] = []
    with pymupdf.open(path) as doc:
        texts, words = [], []
        for n, page in enumerate(doc, start=1):
            text, found = pdf_page_text(page)
            texts.append(text)
            words.append([w[1] for w in found if w[2] < len(text.split(PARAGRAPH)[0])])
            if any(not page.rect.intersects(w[:4])
                   for w in page.get_text("words", clip=pymupdf.INFINITE_RECT())):
                errors.append(f"page {n}: text outside the visible page")
            for m in detect(text, rules):
                errors.append(f"page {n}: {m.kind} detected: '{mask(m.value)}'")
            if is_image_only_page(page):
                errors.append(f"page {n}: scanned image without text, cannot be verified without OCR")
            elif rules.pdf_remove_images and page.get_images(full=True):
                errors.append(f"page {n}: {len(page.get_images(full=True))} embedded image(s) present")
            if list(page.annots() or []):
                errors.append(f"page {n}: annotations present")
            if list(page.widgets() or []):
                errors.append(f"page {n}: form fields present")
            if page.get_links():
                errors.append(f"page {n}: links present")

        meta = {k: v for k, v in (doc.metadata or {}).items() if v and k not in ("format", "encryption")}
        if meta:
            errors.append(f"metadata not removed: {sorted(meta)}")
        if doc.get_xml_metadata():
            errors.append("XMP metadata not removed")
        if doc.embfile_count():
            errors.append(f"{doc.embfile_count()} embedded file(s) present")
        if doc.get_toc():
            errors.append("bookmarks/outline present")
        errors += _hidden_pdf_text(doc)

    if source:
        with pymupdf.open(source) as src_doc:
            originals = _text_values([pdf_page_text(p)[0] for p in src_doc], rules)
        for v in _leftovers(originals, " ".join(texts), rules):
            errors.append(f"original value still present: '{mask(v)}'")
        if lost := _lost_words(source, words, rules):
            errors.append(f"{lost} word(s) that are not sensitive are missing")
    return errors


# ---------------------------------------------------------------------------
# Excel / CSV
# ---------------------------------------------------------------------------
def _table_original_values(src: Path, rules: Rules) -> set[str]:
    wb, _ = load_table(src)
    seeds: list[Match] = []
    texts: list[str] = [ws.title for ws in wb.worksheets]
    for ws in wb.worksheets:
        layout = Layout(ws, rules)
        for row in ws.iter_rows():
            name_cols = layout.name_columns(row[0].row)
            parts = [str(c.value).strip() for c in row if c.column in name_cols and c.value not in (None, "")]
            if parts:
                full = " ".join(parts)
                seeds.append(Match("PERSONA", full, 0, len(full), normalize(full)))
            for cell in row:
                v = cell.value
                if v in (None, ""):
                    continue
                if kind := layout.kind(cell):
                    seeds.append(Match(kind, str(v), 0, len(str(v)), normalize(v)))
                elif isinstance(v, str):
                    texts.append(v)
    return _text_values(texts, rules, seeds)


def _verify_package(path: Path, rules: Rules) -> list[str]:
    """What is inside the .xlsx besides the cells. It is read as it is, not through openpyxl,
    which ignores what it does not know."""
    errors = []
    with zipfile.ZipFile(path) as package:
        for name in package.namelist():
            if not XLSX_PARTS.fullmatch(name):
                errors.append(f"unexpected content in the workbook: {'/'.join(name.split('/')[:2])}")
                continue
            xml = package.read(name).decode("utf-8", "replace")
            allowed = next((tags for part, tags in XLSX_TAGS.items() if name.startswith(part)), None)
            if allowed:
                found = set(re.findall(r"<(?:\w+:)?(\w+)", xml)) - allowed
                if found:
                    errors.append(f"{name}: not only cells: {sorted(found)}")
            if "<definedName " in xml:
                errors.append(f"{name}: defined names present")
            for code in re.findall(r'formatCode="([^"]*)"', xml):
                if "&quot;" in code or detect(code, rules):
                    errors.append(f"{name}: text inside a number format")
    return errors


def _verify_workbook(wb: Workbook, rules: Rules, check_metadata: bool) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    all_text: list[str] = []
    for ws in wb.worksheets:
        all_text.append(ws.title)
        for m in detect(ws.title, rules):
            errors.append(f"sheet title '{mask(ws.title)}': {m.kind} detected")
        layout = Layout(ws, rules)
        for row in ws.iter_rows():
            for cell in row:
                v = cell.value
                where = f"{ws.title}!{cell.coordinate}"
                if cell.comment:
                    errors.append(f"{where}: comment present")
                if cell.hyperlink:
                    errors.append(f"{where}: hyperlink present")
                if v in (None, ""):
                    continue
                all_text.append(str(v))
                if kind := layout.kind(cell):
                    if not (isinstance(v, str) and LABEL_RE.match(v)):
                        errors.append(f"{where}: sensitive column ({kind}) not anonymized: "
                                      f"'{mask(v)}'")
                elif isinstance(v, (dt.datetime, dt.date)) and "FECHA" in rules.types:
                    errors.append(f"{where}: date value present")
                elif isinstance(v, (str, int, float)) and not isinstance(v, bool):
                    for m in detect(str(v), rules):
                        errors.append(f"{where}: {m.kind} detected: '{mask(m.value)}'")

        if not check_metadata:
            continue
        if ws._images:
            errors.append(f"{ws.title}: {len(ws._images)} image(s) present")
        hf = ws.HeaderFooter
        for part in (hf.oddHeader, hf.oddFooter, hf.evenHeader, hf.evenFooter,
                     hf.firstHeader, hf.firstFooter):
            if part and any(getattr(part, s).text for s in ("left", "center", "right")):
                errors.append(f"{ws.title}: header/footer text present")
                break

    if check_metadata:
        p = wb.properties
        filled = [a for a in ("creator", "lastModifiedBy", "title", "subject", "description", "keywords",
                              "category", "identifier", "contentStatus", "version", "language")
                  if getattr(p, a)]
        # openpyxl reports its own name as creator when the file has none.
        if p.creator == "openpyxl":
            filled.remove("creator")
        if filled:
            errors.append(f"metadata not removed: {filled}")
        if len(wb.custom_doc_props):
            errors.append(f"{len(wb.custom_doc_props)} custom document properties present")
    return errors, all_text


def verify_table(path: Path, source: Path | None, rules: Rules) -> list[str]:
    wb, _ = load_table(path)
    errors, all_text = _verify_workbook(wb, rules, check_metadata=path.suffix.lower() in WORKBOOK_EXT)
    if path.suffix.lower() in WORKBOOK_EXT:
        errors += _verify_package(path, rules)
    if source:
        for v in _leftovers(_table_original_values(source, rules), "\n".join(all_text), rules):
            errors.append(f"original value still present: '{mask(v)}'")
    return errors


# ---------------------------------------------------------------------------
# Plain text
# ---------------------------------------------------------------------------
def verify_text_file(path: Path, source: Path | None, rules: Rules) -> list[str]:
    text, _ = read_text(path)
    errors = [f"{m.kind} detected: '{mask(m.value)}'" for m in detect(text, rules)]
    if source:
        originals = _text_values([read_text(source)[0]], rules)
        errors += [f"original value still present: '{mask(v)}'" for v in _leftovers(originals, text, rules)]
    return errors


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def verify_file(path: Path, source: Path | None, rules: Rules) -> list[str]:
    ext = path.suffix.lower()
    if ext in PDF_EXT:
        return verify_pdf(path, source, rules)
    if ext in TABLE_EXT:
        return verify_table(path, source, rules)
    if ext in TEXT_EXT:
        return verify_text_file(path, source, rules)
    return [f"unsupported file type: {ext} (supported: {', '.join(sorted(SUPPORTED_EXT))})"]


def released_name(name: str, rules: Rules, folder: Path) -> str:
    """File names have names too: "Contrato_Laura Martínez.pdf" -> "Contrato_PERSONA_1.pdf"."""
    path = Path(compose(name))  # a Mac writes the accents of file names apart
    text = re.sub(r"[_.-]", " ", path.stem)
    found = detect(text, rules)
    if len(text.title()) == len(text):   # "contrato_laura_ruiz"
        found += [m for m in detect(text.title(), rules) if m.kind == "PERSONA"
                  and all(m.end <= f.start or m.start >= f.end for f in found)]
        found.sort(key=lambda m: m.start)
    if not found:
        return name
    labeler, stem = Labeler(), path.stem
    for m in reversed(found):
        stem = stem[:m.start] + labeler.label(m.kind, m.key).strip("[]") + stem[m.end:]
    new, n = stem + path.suffix, 1
    while (folder / new).exists():   # two contracts must not become the same file
        n += 1
        new = f"{stem} ({n}){path.suffix}"
    return new


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-s", "--staging", type=Path, default=DATA_DIR / "staging")
    ap.add_argument("-o", "--output", type=Path, default=DATA_DIR / "anonymized")
    ap.add_argument("--source", type=Path, default=DATA_DIR / "input",
                    help="folder with the original files, used for the cross-check")
    ap.add_argument("--log", type=Path, default=LOG_PATH, help="where to write the error log")
    add_options(ap)
    args = ap.parse_args(argv)
    if args.source.is_file():
        args.source = args.source.parent

    rules = load_rules(dictionary=Dictionary.load(args.dictionary))
    files = sorted(f for f in args.staging.glob("*") if f.is_file() and not is_ignored(f)) \
        if args.staging.is_dir() else []
    if not files:
        print(f"Nothing to verify in {args.staging}")
        return 0
    args.output.mkdir(parents=True, exist_ok=True)

    failures: dict[str, list[str]] = {}
    for path in files:
        source = source_for(path, args.source)
        try:
            errors = verify_file(path, source, rules)
        except Exception as exc:  # a corrupt file must never be released
            errors = [f"could not be verified: {type(exc).__name__}: {exc}"]
        if errors:
            failures[path.name] = errors
            print(f"FAIL {path.name}: {len(errors)} problem(s), kept in staging")
        else:
            name = released_name(path.name, rules, args.output)
            shutil.copy2(path, args.output / name)
            path.unlink()
            note = "" if source else " (original not found, cross-check skipped)"
            print(f"OK   {path.name} -> {args.output / name}{note}")

    if failures:
        stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        lines = [f"Verification run: {stamp}", ""]
        for name, errors in failures.items():
            lines.append(f"{args.staging.name}/{name}")
            lines += [f"  - {e}" for e in errors]
            lines.append("")
        args.log.write_text("\n".join(lines), encoding="utf-8")
        print(f"{len(failures)} file(s) failed. See {args.log.name}")
        return 1
    args.log.unlink(missing_ok=True)
    print("All files passed verification.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
