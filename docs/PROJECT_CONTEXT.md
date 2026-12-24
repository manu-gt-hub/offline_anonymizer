# Project context

> Read at the start of every session. While any `TODO` remains, the project is not set up.

## What

- **Name:** offline_anonymizer
- **Purpose / problem:** Keep personal data on the user's computer, both when a program calls an LLM and when a document has to be shared.
- **Users:** Developers who call an LLM from their own project (as a Python library or a local gateway), and people who share Spanish HR/legal documents.
- **In scope:** hiding and restoring in texts, JSON and requests in Anthropic's and OpenAI's formats; PDF, Excel, CSV and text files with real removal and a verification step; the user's own dictionary; fictitious samples.
- **Out of scope:** streaming, OpenAI's Responses API, images, OCR, `.docx`, a user interface, a hosted service.

## Stack

- **Languages / frameworks:** Python 3.11+, uv. Core: PyYAML, Presidio. Extra `gateway`: Starlette, Uvicorn, HTTPX2. Extra `names`: ONNX Runtime, Tokenizers (GLiNER). Extra `documents`: PyMuPDF, openpyxl, xlrd, ReportLab. Dev: ruff, pytest.
- **Data storage / hosting:** none; local folders, git-ignored.
- **External services:** the LLM provider the user chooses, only through the gateway.

## Constraints

- **Security / secrets handling:** see [security-rules.md](security-rules.md). The gateway stores no keys; logs have no content.
- **Access control (who can do what):** the gateway listens only on this computer by default. It has no password: do not publish its port.
- **Cost limits:** none of its own; the LLM is paid with the user's key.
- **Compliance:** see [compliance.yml](../compliance.yml)
- **Architecture profile:** see [architecture.yml](../architecture.yml)

## Decisions

Record significant technical decisions here (newest first).

| Date | Decision | Why |
|---|---|---|
| 2026-12-24 | The rule "no model and no network" now covers detection by default, not the whole project | The owner asked for an LLM prefilter with Presidio and GLiNER. GLiNER is optional and local; only the gateway talks to the LLM provider. |
| 2026-12-24 | The gateway passes on the key of each program instead of having its own | Nothing to steal or to spend if somebody reaches the port, and no password to manage. |
| 2026-12-24 | In LLM requests each written form has its own label | Restoring `Martínez` as `Laura Martínez` could point a tool at the wrong person. |
| 2026-12-24 | PyMuPDF only in the `documents` extra | It is AGPL: whoever uses only the prefilter does not install it. |
| 2026-12-24 | No streaming in the first version | A label can arrive cut in two; an error is safer than a half-restored answer. |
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
