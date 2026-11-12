# Data flows

All flows stay on the user's machine. No third party receives any data and there are no network calls.

```mermaid
flowchart LR
  user([User]) -->|copies documents| input[/"data/input/ · local disk"/]
  input -->|read| anon[anonymize.py]
  anon -->|anonymized files| staging[/"data/staging/ · local disk"/]
  staging -->|read| verify[verify.py]
  input -->|read for cross-check| verify
  verify -->|clean files| out[/"data/anonymized/ · local disk"/]
  verify -->|masked findings| log[/"data/errors.log · local disk"/]
  out -->|user shares, outside the tool| ext([Recipients])
```

| Store / flow | Data categories (see `compliance.yml`) | Notes |
|---|---|---|
| `data/input/` | identification, contact, location, financial, employees; possibly health (sick leave mentions) | Originals provided by the user. Git-ignored, blocked by the pre-commit hook. The tool never deletes or modifies them. |
| `data/staging/` | Anonymized output pending verification; may still contain personal data if detection missed something | Git-ignored. Failing files stay here until fixed or removed by the user. |
| `data/anonymized/` | Output that passed verification | Git-ignored. Residual risk: data the rules cannot detect (see [detection-rules.md](../detection-rules.md#limitations)). |
| `data/errors.log` | Masked fragments of detected values (first and last two characters) | Git-ignored. Rewritten every run; deleted when all files pass. |
| Process memory | All of the above while running | No temporary files outside these folders; nothing is cached. |

## Third parties

None. Dependencies (PyMuPDF, openpyxl, xlrd, PyYAML, ReportLab) are local libraries installed from PyPI; they make no network calls during processing.
