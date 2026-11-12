# Architecture overview

`offline_anonymizer` is a local command-line tool: two scripts, a shared detection engine and one rules file. There is no server, database or network access.

```mermaid
flowchart LR
  subgraph local["User's machine (offline)"]
    input[/"data/input/<br/>originals"/] --> anon["anonymize.py"]
    anon --> staging[/"data/staging/<br/>anonymized, unverified"/]
    staging --> verify["verify.py"]
    input -. cross-check .-> verify
    verify -->|all checks pass| out[/"data/anonymized/"/]
    verify -->|any check fails| log["data/errors.log<br/>(masked values)"]
    rules[("config/sensitive_fields.yaml")] --> pii["pii.py<br/>detection engine"]
    pii --> anon
    pii --> verify
    formats["formats.py<br/>xlsx · xls · csv · txt"] --> anon
    formats --> verify
  end
```

## Components

| Component | Responsibility |
|---|---|
| `config/sensitive_fields.yaml` | Single source of truth: free-text patterns, word lists (places, first names, surnames), spreadsheet header keywords, options. |
| `anonymizer/pii.py` | Loads and compiles the rules; `detect()` returns non-overlapping matches; `build_known()` propagates values detected once (names, places, companies) to the whole file; `same_person()` decides when a shorter mention reuses a person's label; spreadsheet column classification by header and by content; PDF reading order. |
| `anonymizer/formats.py` | Loads every tabular format into an in-memory openpyxl workbook and writes it back (CSV keeps its delimiter, `.xls` becomes `.xlsx`); text decoding (UTF-8 / Windows-1252). |
| `anonymizer/anonymize.py` | Two passes per file: (1) detect and collect values to propagate, (2) replace. PDFs: PyMuPDF redaction + labels drawn in place + scrub (metadata, images, attachments, JS, links, annotations, forms, bookmarks). Spreadsheets: column/cell replacement + property/comment/hyperlink/image removal. |
| `anonymizer/verify.py` | Independent gate: re-detection on the output, cross-check against the original's values, metadata checks. Moves clean files, keeps failing ones, writes `errors.log`. |
| `anonymizer/pipeline.py` | Convenience runner: (optionally generates the samples,) runs anonymize then verify as separate processes (through `run.py`) and prints a summary with the masked problems from `errors.log`. Adds no logic of its own. |
| `run.py` | Single entry point that dispatches `pipeline`, `anonymize`, `verify` and `generate` to the modules' `main()`. |
| `tools/generate_contracts.py` | Fictitious samples covering every rule, with deliberately varied formats; used by the end-to-end tests. |

## Key design points

- **Real removal.** Redaction deletes the text from the PDF content stream; the file is saved with garbage collection so old objects are dropped. Labels are new text drawn on top.
- **Consistent labels.** `Labeler` maps `(type, canonical value)` to `[TYPE_N]` per file.
- **Priorities.** Patterns are ordered in the YAML; on overlap the earlier pattern wins, then the longer match. Places are listed before name-list rules so `Santa Cruz de Tenerife` is a place.
- **Reading order.** PDF words are regrouped into visual lines (labels drawn after redaction are stored at the end of the content stream).
- **Fail closed.** Any exception in verification fails the file; unsupported files are reported, never copied.

See [data-flows.md](data-flows.md) for what data goes where.
