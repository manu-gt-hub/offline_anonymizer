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

## 2027-01-01 — Names in lower case or without accents, and case numbers
**Done:** (1) a name already found in a document is also hidden without its accents and, if it is on the lists, in lower case, with the words of the name that go with it. Not if it is also an ordinary word: new list `also_lower` in `names.txt` (1,141 words, found by comparing the lists with a Spanish and an English spelling dictionary). (2) `REFERENCIA` also finds numbers of court cases and medical records, and codes with letters, a year, a number and a "/" that have nothing before them.
**Verified:** on a Raspberry Pi 4, the tests of this version and the two hard PDFs, with the names found by GLiNER. In the new one, values of the answer key that are still readable whole: 25 before and 21 now (35 and 30 with the rules alone). In both PDFs, nothing else changed. Benchmark: the same as before, 63 of 97 words and 4 of 20 texts. Not tested with real documents.
**Next / open questions:** a name that is not on the lists ("garbi") is only hidden in lower case next to one that is. A name of one word that is also a common one ("Paz") was already hidden in lower case too, and still is. Land registry data (volume, book, page) is not looked for.

## 2027-01-01 — A document that was anonymized before
**Done:** `verify` rejected a PDF that already had labels, such as the output of a previous run ("180 word(s) that are not sensitive are missing"), although nothing was lost. The labels were taken out of the words of the output, but not of those of the source. Now they are taken out of both, and a word that is really lost is still reported.
**Verified:** on a Raspberry Pi 4, `tests/test_hard_cases.py` passes (133 tests), with a new one that anonymizes a PDF twice and then takes out some words. Two invented PDFs of 3 pages, already anonymized, were rejected before and pass now. The rest of the tests run in CI. Not tested with real documents.
**Next / open questions:** `verify` does not notice if a label of the source is missing in the output. The numbers of the labels start again in the second run, so a new `[PERSONA_1]` may not be the same person as an old one.

## 2027-01-01 — Card codes without their name, PDF layers and fewer words taken for names
**Done:** (1) `CLAVE` also finds the code of a card without the word CVV: "el código de detrás", "los tres números del reverso", or after the card number and its expiry date. (2) What is in a PDF layer that is turned off is taken out (`documents/layers.py`); before, it was anonymized and became visible. (3) GLiNER took "El trabajador" or "Doctor" for people: now a person found by the model needs a capital letter after an article, and something more than a title.
**Verified:** on a Raspberry Pi 4, 423 tests passed and 4 were skipped (they need the model), before the last small change to the filter. With the model's scores for the benchmark, asking only for people: 95 of 97 words hidden and 4 of 20 texts without data changed, the same 4 as with the rules alone. In 14 other invented texts, not seen while writing the filter, the model still took something for a person in 5. On that Raspberry Pi, GLiNER takes 20 s for a page of 3,000 characters and 1.3 GB of memory. Not tested with real documents.
**Next / open questions:** `verify` counts the words that `--names` hides in a PDF as lost, because it does not use the model: to be solved before using it with PDFs.

## 2026-12-31 — Text taken out by a watermark, and formats written loosely
**Done:** a second hard PDF, with other invented data. (1) A slanted value, such as a name in a watermark, was redacted with the rectangle around it, which took out the lines that it crosses, and `verify` did not see it. Now it is redacted letter by letter, and `verify` rejects a PDF that lost words that are not data. (2) `DNI`, `NIE` and `IBAN` with any separators, if their control digits are right (`check` in `rules.yaml`), and phones, emails, addresses (also of other countries), passwords, codes, cards and `IMEI` (new type) in more formats. (3) A value split between two lines of a column of a PDF: its paragraphs are read again on their own.
**Verified:** `bash scripts/check.sh` on Linux. The two hard PDFs pass `verify`; in the new one, 45 of 204 values are still seen, whole or in part (80 before, in a copy without the watermark, because the original was rejected). Not tested with real documents.
**Next / open questions:** what is left is mostly uncommon names, places without a clue, ages without "tiene" and case numbers. A DNI without its letter and without the word DNI is not found. Health data and indirect clues are not looked for.

## 2026-12-31 — Names, passwords and hidden text that got through
**Done:** a hard PDF, all invented, showed what was missed. (1) Names: long lists (`names.txt`, `people.py`), after a title, a relative or a role, in lower case, `SURNAMES, NAME`, letters of another alphabet or apart. (2) `CLAVE`: passwords, PIN, CVV and the user and password of a database address. (3) Text of the colour of its background is taken out of a PDF. (4) ID cards in boxes or in words, chassis number, land registry, passport lines, health card, phones and dates in words, vertical text. (5) False positives: "la ronda 3" is not an address, and two columns of a table are not joined. New `tests/benchmark.py`, which `names.yml` also runs with GLiNER.
**Verified:** `bash scripts/check.sh` on Linux. Benchmark with uncommon names, before and now: 11 and 63 of 97 words hidden, 5 and 4 of 20 texts without data changed, 0.02 and 0.11 s a page. Not tested with real documents.
**Next / open questions:** uncommon names with no clue are still missed: see what GLiNER adds in the output of `names.yml`.

## 2026-12-31 — Labels of one size, text that moved and codes
**Done:** (1) PyMuPDF 2.0 to 2.3 move to the left the text that follows a redacted word, and the label covered it: limited to `<2` until it is fixed there. (2) The labels of a PDF have one size of letter; they use the free space next to the value and never cover what is around. (3) New type `REFERENCIA`: codes after "Referencia", "Expediente", "Nº de cliente", "Contrato"…, in text and in columns. (4) A town before a date ("Santiago, 31 de diciembre de 2026") is `LUGAR`, also if it is a first name or is not in the list.
**Verified:** `bash scripts/check.sh` on Linux and invented PDFs looked at one by one, also rotated. Not tested with real documents.
**Next / open questions:** try again PyMuPDF 2.x when a new version comes out: `test_pdf_the_text_next_to_a_label_is_neither_moved_nor_covered` says if it is fixed.

## 2026-12-31 — Clean files that were not released
**Done:** `verify` rejected two kinds of files that had nothing left. (1) Any PDF with an image, such as a logo or a scanned page: `delete_image` leaves an image of one pixel in its place; now `anonymize` takes that out too, and `verify` still accepts none. (2) Tables with a thousand labels of a type: the number in `[TELEFONO_1000]` was taken for an original value "1000".
**Verified:** `bash scripts/check.sh` on Linux, with a test for each case (logo, repeated logo, letterhead, inherited resources). Not tested with real documents.
**Next / open questions:** big documents are slow: 60 dense pages took 35 s on a PC, and a table of 3,000 rows 16 s.

## 2026-12-25 — Split words, second tables, invisible characters and GLiNER
**Done:** (1) a name split by a hyphen between two lines of a PDF, (2) a second table in the same sheet (`pii.Layout`) and (3) invisible characters inside a value (`characters.py`) are now detected, in documents and, the last one, also before an LLM. Surnames joined by a hyphen ("Sánchez-Gómez") are hidden whole: the second one was left. New workflow `names.yml`: GLiNER's tests with the real model and invented names.
**Verified:** in CI, 245 passed and 4 skipped on Ubuntu and on Windows (the 4 need GLiNER), and GLiNER's 5 tests passed in `names.yml`: it hid the 20 words of the invented names and took "La base de datos" for a company. Not tested with real documents.
**Next / open questions:** in a PDF with several columns, a word split at the end of a column is not joined.

## 2026-12-25 — Files released with their data inside
**Done:** three cases that `anonymize` did not touch and `verify` did not see. (1) Texts in UTF-16 were read as Windows-1252: now they are read by their mark. (2) Accents written as two characters, as Macs do, matched no rule, in documents and in the LLM prefilter: `pii.detect` composes the text first and returns the positions of the original. (3) PDF: text cropped, beyond the edges of the page or in a layer turned off, page labels, named destinations and entries of other programs. Broken links to `rules.yaml` corrected.
**Verified:** the whole test suite in CI, on Ubuntu and Windows: 217 passed, 1 skipped on each, with a test for each case. Not run on the Raspberry Pi, which did not answer.
**Next / open questions:** a name split by a hyphen at the end of a line, a second table with its own header in the same sheet, and invisible characters inside a value can still be missed.

## 2026-12-24 — Names left outside the cells of a workbook
**Done:** charts, drop-down lists, filters, conditional formats, defined names and macros kept names that `anonymize` did not touch and `verify` did not see. Now the output is a new workbook with the cells only (`formats.cells_only`), always `.xlsx`, and `verify` reads the file itself and rejects anything it does not know. Headers are anonymized and verified too. The same in PDF: the accessibility tree of a tagged PDF, `ActualText`, `PieceInfo` and layer names are removed and verified. README: security flaws go to the private channel.
**Verified:** ruff and the whole test suite on Python 3.12 (Raspberry Pi 4): 198 passed, 1 skipped. A workbook with an invented name in each of those places, through the real pipeline: nothing left in the file.
**Next / open questions:** streaming and OpenAI's Responses API.

## 2026-12-24 — LLM prefilter, Presidio, GLiNER, dictionary
**Done:** `Prefilter` (library) and `gateway` (local server) hide personal data before an LLM call and restore it in the answer. Detection now merges the rules, Presidio, the user's dictionary and, optionally, GLiNER, for LLMs and documents. The package moved to `src/offline_anonymizer/` with the command `offline-anonymizer` (instead of `python run.py`) and uv. Repository aligned with new-repo-template: security gate, governance-bot, runbooks, `architecture.yml`. Fixed: two people joined by "y" were taken for one name and part of the second stayed visible; detection took quadratic time in long texts.
**Verified:** ruff and the whole test suite on Python 3.12 (Raspberry Pi 4), and a real gateway process with a fake local model.
**Before making it public:** full history reviewed (no keys or real data). Fixed: Presidio's email recognizer downloaded a list of domains on first use, long texts without spaces took quadratic time, a web page could call the gateway, and the names in file names were kept. Added the guide for AI assistants and the disclaimer.
**Next / open questions:** streaming and OpenAI's Responses API.

## 2026-11-12 — Repository layout reorganized
**Done:** Committed pending job-title false-positive fixes ("a cargo de", "puesto de trabajo") first. Then moved the code into the `anonymizer/` package (`anonymize`, `verify`, `pipeline` (was `run_pipeline.py`), `pii`, `formats`), the rules to `config/sensitive_fields.yaml`, the sample generator to `tools/`, and the local documents to `data/` (`input/`, `staging/`, `anonymized/`, `errors.log`). New single entry point `run.py` (`pipeline`, `anonymize`, `verify`, `generate`); the pipeline runs each step through it as a separate process. Updated `.gitignore` (`data/`, legacy root folders still ignored), pre-commit hook (blocks `data/` too), ruff exclude, `compliance.yml` evaluation globs, tests, README, AGENTS.md and docs. No change to detection or output format.
**Verified:** `bash scripts/check.sh` → ruff OK, 121 tests passed. `python run.py pipeline --generate` in a temp folder → 9/9 anonymized and verified.
**Next / open questions:** Commands changed: use `python run.py <command>` instead of the old root scripts.

## 2026-11-12 — Richer address / company / job-title detection, more samples, run_pipeline.py
**Done:** A document showed that addresses, company names and professional categories were left in clear (its content was not read; formats reproduced with fictitious phrases). `sensitive_fields.yaml`: addresses with comma before the number, `s/n`, lower-case `c/`, more street types, staircase/floor/door/unit tail, street without number after `domicilio en`/`Dirección:`/`Centro de trabajo:`; companies with comma before the legal form, legal forms without dots (`SL`, `SA`, `SLU`…), `S.L.L.`, `S.A.U.`, `C.B.`, organisation words (Fundación, Asociación, Transportes…) and context (`la mercantil`, `razón social:`); trades added to `JOB_TITLES`, lower-case titles after `como`/`categoría`/`puesto`, `de 1ª`/`de primera`; `FORM_LABELS` so labels in multi-column PDFs are not swallowed into names/companies/titles. `pii.detect`: a longer match that loses to another type no longer hides a shorter same-type match. `generate_contracts.py`: `main()` with `-o`, new payslip PDF, supplier workbook and company certificate, varied formats in the incident log and memo (9 samples). New `run_pipeline.py` (optional generation → anonymize → verify, live output, summary with masked problems, exit code).
**Verified:** `bash scripts/check.sh` → ruff OK, 102 tests passed. `python run_pipeline.py --generate` in a temp folder → 9/9 anonymized and verified; outputs of the fictitious samples reviewed by hand.
**Also:** lower-case job titles after an article (`JOB_TITLES_STRICT`, excludes words that are also adjectives), companies after employment verbs (`trabaja en`, `presta servicios para`…, not places or first names) and a `KNOWN_COMPANIES` word list.
**Next / open questions:** Run it again through `run_pipeline.py` and report remaining misses as formats (not values). Ambiguous lower-case titles without context and company names without any clue are still missed by design (documented in detection-rules.md); grow `KNOWN_COMPANIES` with the user's clients and suppliers.

## 2026-11-12 — Offline anonymization pipeline (first version)
**Done:** Imported the anonymizer into the repo: `anonymize.py` (input/ → staging/), `verify.py` (staging/ → anonymized/ or errors.log), shared engine `pii.py`, format helpers `formats.py` (PDF, xlsx/xlsm, xls, csv, txt/md), all rules in `sensitive_fields.yaml`, sample generator `generate_contracts.py` (2 PDFs, 2 Excel, 1 CSV, 1 TXT, fictitious). Detection extended to names without titles (first-name/surname lists, upper case, initials, one label per person), content-based column classification, DNI with dots, handles, GPS, MAC, BIC, employee IDs. Metadata scrubbing for PDF and Excel. Tests (62), ruff, CI with Python 3.12, `.gitignore` + pre-commit block for `input/`, `staging/`, `anonymized/`, `errors.log`. Filled PROJECT_CONTEXT, compliance.yml and docs.
**Verified:** `bash scripts/check.sh` → ruff OK, 62 tests passed. Full pipeline on the samples: 6/6 files anonymized and released by `verify.py`. Negative test: original files copied into staging are rejected and logged with masked values. Legacy `.xls` checked manually with a temporary file (xlwt not added as a dependency).
**Next / open questions:** Confirm client/controller in `compliance.yml`. Decide whether OCR (local Tesseract) and `.docx` support are needed. Grow the name lists with real-world misses (reported by users, never by sharing the documents).
