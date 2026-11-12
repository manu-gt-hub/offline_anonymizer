# offline_anonymizer

Rule-based anonymizer for Spanish HR and legal documents (contracts, employee spreadsheets, time-clock exports, memos) that runs **100% offline**: no LLM, no ML model, no network calls. Personal data is detected with regular expressions, word lists and spreadsheet column analysis, then **removed** (not just covered) and replaced with consistent labels such as `[PERSONA_1]` or `[DNI_2]`. A separate verification step only releases files in which no personal data or metadata is left.

```
data/input/  ──anonymize──▶  data/staging/  ──verify──▶  data/anonymized/
                                       │
                                       └─ failures stay in data/staging/ + data/errors.log
```

## Quick start

```bash
pip install -r requirements.txt
python run.py pipeline              # data/input/ -> data/staging/ -> data/anonymized/, with a summary
python run.py pipeline --generate   # same, creating the fictitious samples in data/input/ first
```

`run.py pipeline` runs the two steps one after the other and ends with a summary: files released to `data/anonymized/`, files kept in `data/staging/` and why (values masked). It exits with code `1` if anything fails. The steps can also be run by hand:

```bash
python run.py generate    # optional: fictitious sample documents in data/input/
python run.py anonymize   # data/input/   -> data/staging/
python run.py verify      # data/staging/ -> data/anonymized/ (or data/errors.log)
```

Add `-h` after a command to see its options. Put your own documents in `data/input/` instead of (or next to) the samples. `run.py verify` exits with code `1` if any file fails, so the pipeline can be scripted.

## Supported files

| Format | What is anonymized |
|---|---|
| `.pdf` | Text is redacted for real; labels are drawn in its place. Images (signatures, scans) are removed. Scanned pages without a text layer are flagged (no OCR). |
| `.xlsx` / `.xlsm` / `.xls` | Sensitive columns (by header or by content) are replaced entirely; other text cells, numbers that look like identifiers, dates and sheet names go through the text rules. `.xls` is written back as `.xlsx`. |
| `.csv` | Same as Excel. Delimiter and encoding (UTF-8 / Windows-1252) are detected automatically. |
| `.txt` / `.md` | Free-text rules. |

Metadata (author, title, XMP, comments, hyperlinks, attachments, annotations, form fields, bookmarks, custom properties, headers/footers) is removed from every output.

## What is detected

Names (with titles, signatures, name lists, upper case, initials), DNI, NIE, NIF, CIF, passport, employee number, social security number (NSS), employer contribution account (CCC), IBAN, BIC, bank account, card number, phone, email, URL, social media handle, IP, MAC, GPS coordinates, street address, postal code, cities and regions, dates and date of birth, age, nationality, marital status, job title, company name, license plate and money amounts.

The full catalogue, with examples and known limitations, is in [docs/detection-rules.md](docs/detection-rules.md).

## Configuration

Every rule lives in one file shared by both scripts: [config/sensitive_fields.yaml](config/sensitive_fields.yaml) (patterns, word lists, spreadsheet header keywords, options such as `disabled_types` or `pdf.remove_images`). See [docs/configuration.md](docs/configuration.md).

## Repository layout

| Path | Purpose |
|---|---|
| `run.py` | Single entry point: `pipeline`, `anonymize`, `verify`, `generate` |
| `anonymizer/anonymize.py` | Anonymizes `data/input/` into `data/staging/` |
| `anonymizer/verify.py` | Verifies `data/staging/`, moves clean files to `data/anonymized/`, writes `data/errors.log` ([docs/verification.md](docs/verification.md)) |
| `anonymizer/pipeline.py` | Runs anonymize + verify in sequence and prints a summary |
| `anonymizer/pii.py` | Detection engine shared by both steps (loads the YAML) |
| `anonymizer/formats.py` | Readers/writers for PDF, Excel, legacy Excel, CSV and text |
| `config/sensitive_fields.yaml` | All detection rules |
| `tools/generate_contracts.py` | Generates fictitious sample documents for testing |
| `data/` | Local documents (`input/`, `staging/`, `anonymized/`, `errors.log`); never committed |
| `tests/` | Unit tests for the rules and end-to-end pipeline tests |
| `docs/` | Architecture, configuration, detection rules, verification, project context |

`data/` is git-ignored and blocked by the pre-commit hook: **documents are never committed**, anonymized or not.

## Development

```bash
pip install -r requirements.txt -r requirements-dev.txt
git config core.hooksPath .githooks   # once per clone
bash scripts/check.sh                 # ruff + pytest (also run by CI)
```

Read [AGENTS.md](AGENTS.md) before contributing (also applies to AI coding agents). Architecture: [docs/architecture/overview.md](docs/architecture/overview.md).

## Limitations

Rule-based detection cannot be perfect: a name that is not in the word lists, has no title ("D.", "Sra."…) or label ("Nombre:") and does not appear elsewhere in the file can be missed, and scanned PDFs need OCR. Always review the output before sharing it. Details in [docs/detection-rules.md](docs/detection-rules.md#limitations).

## License

[MIT](LICENSE)
