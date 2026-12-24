# Verification

`documents/verify.py` (`offline-anonymizer verify`) is the gate between `data/staging/` and `data/anonymized/`. A file is released only if every check passes; otherwise it stays in `data/staging/` and the problems are written to `data/errors.log`.

## Checks

| Check | PDF | Excel (`.xlsx`) | CSV / text |
|---|---|---|---|
| Re-run all detection rules on the content: nothing may be found | ✓ | ✓ (text and numeric cells, sheet names) | ✓ |
| Sensitive columns (by header) contain only labels | | ✓ | ✓ (CSV) |
| No date cells left | | ✓ | |
| Cross-check: no sensitive value from the original in `data/input/` appears in the output | ✓ | ✓ | ✓ |
| Metadata removed (info dict, XMP / document properties, custom properties) | ✓ | ✓ | |
| No annotations, form fields, links, embedded files, bookmarks | ✓ | | |
| No comments, hyperlinks, images, headers/footers | | ✓ | |
| No accessibility tree, hidden replacement text, program notes or layer names | ✓ | | |
| Nothing but cells inside the file: no charts, macros, pivot tables, drop-down lists, filters, conditional formats or defined names, and no text in number formats | | ✓ | |
| No images (if `pdf.remove_images`) and no scanned image-only pages | ✓ | | |

The original is found in `--source` (default `data/input/`) by name (`x.xls` or `x.xlsm` in `input/` matches `x.xlsx` in `staging/`). If it is missing, the cross-check is skipped and the console says so; the other checks still run.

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
