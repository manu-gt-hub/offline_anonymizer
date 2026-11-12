# Project context

> Read at the start of every session. While any `TODO` remains, the project is not set up.

## What

- **Name:** offline_anonymizer
- **Purpose / problem:** Share HR and legal documents (employment contracts, agreements, employee spreadsheets, time-clock exports, internal memos) without exposing personal data, without sending the documents to any external service.
- **Users:** People who need to hand over or analyse Spanish HR/legal documents with the personal data removed; they run the scripts locally on their own machine.
- **In scope (first version):** PDF, Excel (`.xlsx`, `.xlsm`, `.xls`), CSV and text files in Spanish; detection of identifiers, contact data, addresses, places, dates, names, job titles, company names, amounts; real removal + consistent labels; metadata removal; a verification gate (`staging/` → `anonymized/`) with `errors.log`; fictitious sample generator.
- **Out of scope:** OCR of scanned documents; `.docx`/`.odt`/images/e-mails; re-identification tables (label ↔ value mapping); any GUI or service; languages other than Spanish.

## Stack

- **Languages / frameworks:** Python 3.10+ (CI on 3.12). PyMuPDF (PDF redaction), openpyxl (Excel), xlrd (legacy `.xls`), PyYAML (rules), ReportLab (sample PDFs). Dev: ruff, pytest.
- **Data storage / hosting:** Local folders only (`data/input/`, `data/staging/`, `data/anonymized/`), all git-ignored. No database, no hosting.
- **External services:** None. The tool makes no network calls.

## Constraints

- **Security / secrets handling:** Documents never leave the machine and are never committed (`.gitignore` + pre-commit hook). `errors.log` masks the values it reports. No secrets are needed.
- **Access control (who can do what):** Whoever can read the local folders; the tool adds no access control of its own.
- **Cost limits:** None (no paid services).
- **Compliance:** see [compliance.yml](../compliance.yml).
- **Other (performance, UI…):** Command-line only. Detection must be deterministic and explainable (rules in `config/sensitive_fields.yaml`).

## Decisions

Record significant technical decisions here (newest first).

| Date | Decision | Why |
|---|---|---|
| 2026-11-12 | Classify spreadsheet columns by content when the header is unknown | Real exports often have unhelpful headers ("Ref", "Código"). |
| 2026-11-12 | Word lists of frequent first names/surnames + "same person" rule for label reuse | Detect names without titles while keeping one label per person and not merging people who share a surname. |
| 2026-11-12 | Two-step pipeline: `anonymize.py` → `staging/` → `verify.py` → `anonymized/` | Nothing reaches the output folder unless an independent check (re-detection, cross-check with the original, metadata) passes. |
| 2026-11-12 | All rules in one YAML shared by both scripts | One place to review and extend; anonymization and verification cannot drift apart. |
| 2026-11-12 | Real redaction (PyMuPDF) instead of drawing boxes; remove all PDF images by default | Covered text can still be extracted; images may be signatures or ID scans. |
| 2026-11-12 | Rule-based detection only: no LLM, no ML model, no network | Documents contain employees' personal data and must not leave the machine; results must be deterministic and auditable. |

## Open questions

- Who is the client / data controller for this project? (`compliance.yml` → `project.client`, `roles.controller`)
- Is OCR for scanned PDFs needed? It would require installing Tesseract locally (still offline).
- Is `.docx` support needed?
