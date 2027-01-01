# Configuration reference

All detection rules live in [`rules.yaml`](../src/offline_anonymizer/rules.yaml). `documents/anonymize.py` and `documents/verify.py` load the same file through `pii.load_rules()`, so whatever is anonymized is also what is verified.

## Top-level options

| Key | Default | Meaning |
|---|---|---|
| `disabled_types` | `[]` | Types that are neither anonymized nor checked, e.g. `[FECHA, IMPORTE]` to keep dates and amounts. |
| `llm.keep` | `[FECHA, LUGAR, CARGO]` | Types the LLM prefilter leaves visible. Documents ignore it. `[]` hides everything. |
| `propagate` | `[PERSONA, EMPRESA, DOMICILIO, LUGAR, CARGO]` | Once one of these values is found, it is searched literally in the whole file (a name found after "D." is also hidden in the signature). |
| `name_part_min_length` | `4` | Each name/surname of a detected person with at least this many letters is also searched on its own ("la Sra. Martínez"), in Title case and UPPER case, with or without its accents. Also in lower case, if it is on the lists of `names.txt` and is not an ordinary word ("ferrandiz", but not "marcos"). |
| `pdf.remove_images` | `true` | Remove every image from PDFs (signatures, ID scans, scanned pages). If `false`, image-only pages are left untouched and **fail verification**. |
| `excel_content_detection.enabled` | `true` | Classify spreadsheet columns with unknown headers by their contents. |
| `excel_content_detection.min_ratio` | `0.6` | Share of values that must each be a single sensitive item of the same type. |
| `excel_content_detection.min_values` | `2` | Minimum non-empty values needed to classify a column by content. |
| `verification.min_value_length` | `4` | Original values shorter than this are not searched literally in the output (an age `35` legitimately appears in `35 horas`). |

To change the rules without touching the package, copy `rules.yaml` and pass it: `Prefilter(rules=Path("my-rules.yaml"))`.

## The dictionary

A YAML file with your own words ([example](../dictionary.example.yaml)). It works for LLMs and documents.

- `hide`: entries with a `type` (any name, letters and `_`) and `words`. The words of one entry share a label, and an LLM answer gets the **first** one back. They win over every rule, except inside an email address or URL, which is hidden whole.
- `ignore`: words that are never hidden, for false positives.

Case and accents do not matter, and only whole words match. If the file is missing or has a mistake, nothing starts: going on without it would let your words out.

## Environment variables

| Variable | Meaning |
|---|---|
| `ANONYMIZER_DICTIONARY` | Path of your dictionary. |
| `ANONYMIZER_NAMES` | `1`: `hide` and `gateway` also use GLiNER, like `--names`. |
| `ANONYMIZER_MODEL_DIR` | Where GLiNER is (default `~/.cache/offline-anonymizer`). |
| `LOCAL_LLM_URL` | Gateway: a model in your network with OpenAI's format. It must be a private address. |

## `definitions`

Reusable regex fragments, referenced as `{{NAME}}` from patterns or from other definitions (expanded recursively). A list is joined with `|`, which is handy for alternatives such as `JOB_TITLES`.

Important ones:

- `UPPER` / `LOWER`: Spanish letter ranges.
- `NOT_A_NAME`: capitalized words that are never part of a person's name (`Fdo`, `Calle`, `Santa`…). Add words here when a phrase is wrongly detected as a person.
- `NAME_WORD`, `NAME_WORD_UPPER`, `NAME_LINK`: building blocks for person names.
- `PLACE`, `MONTHS`, `JOB_TITLES`.

## `gazetteers`

Word lists. Each entry is escaped, sorted longest first and matched as a whole word, case-sensitively. Every list `X` is also available in capitals as `{{X_UPPER}}`.

| List | Used for |
|---|---|
| `LOCATIONS` | Provinces, capitals, regions, large towns, countries (`LUGAR`). |
| `FIRST_NAMES` | Frequent first names that are not common words. Detected alone or followed by surnames. |
| `FIRST_NAMES_AMBIGUOUS` | First names that are also words or places (`Pilar`, `Victoria`…): only detected when followed by a surname. |
| `SURNAMES` | Frequent surnames, for `Pedro Martínez` and `J. Ortega`. Place names are excluded on purpose. |

## `patterns`

Ordered list of free-text rules applied to PDF text, text files and spreadsheet text cells:

```yaml
- {type: DNI, regex: '\b\d{8}[\s-]?[A-HJ-NP-TV-Z]\b'}
- type: PASAPORTE
  regex: '(?i:pasaporte)\D{0,20}?(?P<v>[A-Z]{2,3}\d{6,7})'
```

- `type` is the label written in the output (`[DNI_1]`). Use upper-case ASCII and `_`.
- If the regex has named groups (`v`, `v2`…), only the first group that matched is anonymized; the rest of the match is context that stays visible.
- **Order matters**: when two matches overlap, the one from the pattern listed first wins; on equal priority the longest wins. A shorter match fully inside a longer match of the same type is dropped (so `M. J. Sánchez Pérez` is hidden whole).
- `check: dni` or `check: iban` keeps only the matches whose control digits are right, so that the regex can accept any separators.
- Use single-quoted YAML strings (backslashes are literal; a single quote is `''`).

## `excel_columns`

Header keywords per type. Headers are compared lower-cased, without accents or punctuation, as whole words (`Nº Teléfono` → `n telefono` matches `telefono`). When several keywords match, the longest wins (`fecha nacimiento` beats `fecha`). Every non-empty cell below a matching header is replaced by a label.

Columns whose header matches nothing are classified by content (see `excel_content_detection`). When a sheet has two or more name columns (`Nombre`, `Apellidos`…), their values in the same row are treated as one person and share one label.

## Adding a new kind of data

1. Add the pattern(s) to `patterns` (and keywords to `excel_columns` if it appears as a column).
2. Add a positive and, if relevant, a negative case to `tests/test_detection.py`.
3. Add an example to `documents/samples.py` so the end-to-end tests cover it.
4. Document it in [detection-rules.md](detection-rules.md).
5. Run `uv run bash scripts/check.sh` and the full pipeline (`offline-anonymizer pipeline --generate`).
