# Verification

`documents/verify.py` (`offline-anonymizer verify`) is the gate between `data/staging/` and `data/anonymized/`. A file is released only if every check passes; otherwise it stays in `data/staging/` and the problems are written to `data/errors.log`.

## Checks

| Check | PDF | Excel (`.xlsx`) | CSV / text |
|---|---|---|---|
| Re-run all detection rules on the content: nothing may be found | ✓ | ✓ (text and numeric cells, sheet names) | ✓ |
| Sensitive columns (by header) contain only labels | | ✓ | ✓ (CSV) |
| No date cells left | | ✓ | |
| Cross-check: no sensitive value from the original in `data/input/` appears in the output | ✓ | ✓ | ✓ |
| No word that is not data is missing: a redaction did not take out what was next to a value | ✓ | | |
| Metadata removed (info dict, XMP / document properties, custom properties) | ✓ | ✓ | |
| No annotations, form fields, links, embedded files, bookmarks | ✓ | | |
| No comments, hyperlinks, images, headers/footers | | ✓ | |
| No accessibility tree, hidden replacement text or layers | ✓ | | |
| No text outside the visible page (cropped or beyond its edges) | ✓ | | |
| Nothing but what is needed to show the pages: no page labels, named destinations or entries of other programs | ✓ | | |
| Nothing but cells inside the file: no charts, macros, pivot tables, drop-down lists, filters, conditional formats or defined names, and no text in number formats | | ✓ | |
| No images (if `pdf.remove_images`) and no scanned image-only pages | ✓ | | |

The original is found in `--source` (default `data/input/`) by name (`x.xls` or `x.xlsm` in `input/` matches `x.xlsx` in `staging/`). If it is missing, the cross-check is skipped and the console says so; the other checks still run.

**Layers of a PDF are dissolved.** What is in a layer that is turned off (text, drawings and images) is taken out, because a reader does not show it but it can be copied. The rest stays in the page and is anonymized. What counts is how the document opens: a layer that the reader would have to turn on is lost.

**Slanted text of a PDF** (a watermark) is hidden letter by letter, so the lines that it crosses stay. If there is no way to do it without touching them, the file is rejected. A watermark may itself lose letters that are not data. The check of missing words does not look at slanted text, nor at the pages of a tagged PDF with replacement text (`ActualText`).

**Text files and CSV** are read in UTF-8, UTF-16, UTF-32 (with their mark) or Windows-1252, and always written in UTF-8. A file with null bytes and no mark is not read as text: it is skipped, never released.

A file that cannot be opened or raises an error during verification fails: it is never released.

## errors.log

Rewritten on every run and deleted when everything passes. Values are partially masked so the log does not leak the data it reports:

```
Verification run: 2026-11-12 19:41:52

staging/acuerdo_laboral.pdf
  - page 1: DNI detected: '50*****6K'
  - page 1: PERSONA detected: 'Ja**************iz'
  - metadata not removed: ['author', 'title']
```

`errors.log` is git-ignored and blocked by the pre-commit hook.

## Exit codes

- `0`: every file passed (or `staging/` was empty).
- `1`: at least one file failed.

## Options

```
offline-anonymizer verify -s data/staging/ -o data/anonymized/ --source data/input/ --log data/errors.log
```
