# Progress

Session log, **newest entry first**. Never delete past entries. The top entry is the handoff for the next session.

Entry format:

```markdown
## YYYY-MM-DD — <topic or issue #N>
**Done:** what changed
**Verified:** commands run and their real result
**Next / open questions:** what the next session should do or ask
```

---

## 2026-11-12 — Offline anonymization pipeline (first version)
**Done:** Imported the anonymizer into the repo: `anonymize.py` (input/ → staging/), `verify.py` (staging/ → anonymized/ or errors.log), shared engine `pii.py`, format helpers `formats.py` (PDF, xlsx/xlsm, xls, csv, txt/md), all rules in `sensitive_fields.yaml`, sample generator `generate_contracts.py` (2 PDFs, 2 Excel, 1 CSV, 1 TXT, fictitious). Detection extended to names without titles (first-name/surname lists, upper case, initials, one label per person), content-based column classification, DNI with dots, handles, GPS, MAC, BIC, employee IDs. Metadata scrubbing for PDF and Excel. Tests (62), ruff, CI with Python 3.12, `.gitignore` + pre-commit block for `input/`, `staging/`, `anonymized/`, `errors.log`. Filled PROJECT_CONTEXT, compliance.yml and docs.
**Verified:** `bash scripts/check.sh` → ruff OK, 62 tests passed. Full pipeline on the samples: 6/6 files anonymized and released by `verify.py`. Negative test: original files copied into staging are rejected and logged with masked values. Legacy `.xls` checked manually with a temporary file (xlwt not added as a dependency).
**Next / open questions:** Confirm client/controller in `compliance.yml`. Decide whether OCR (local Tesseract) and `.docx` support are needed. Grow the name lists with real-world misses (reported by users, never by sharing the documents).
