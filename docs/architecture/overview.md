# Architecture overview

One Python package with one detection engine and two uses. No database and no cloud.

```mermaid
flowchart LR
  subgraph detect["Detection (pii.py)"]
    rules["rules.yaml"] --> engine["detect()"]
    presidio["Presidio"] --> engine
    dict["User's dictionary"] --> engine
    gliner["GLiNER, optional"] -.-> engine
  end
  engine --> prefilter["prefilter.py<br/>hide · restore"]
  engine --> docs["documents/<br/>anonymize · verify"]
  prefilter --> lib["Your Python program"]
  prefilter --> gw["gateway.py<br/>127.0.0.1:8090"]
```

## A request through the gateway

```mermaid
sequenceDiagram
  participant P as Your program
  participant G as Gateway (your computer)
  participant L as LLM provider
  P->>G: "Escribe a laura@example.com" + your key
  G->>G: hide, keep [EMAIL_1] = laura@example.com in memory
  G->>L: "Escribe a [EMAIL_1]" + your key
  L->>G: "He escrito a [EMAIL_1]"
  G->>P: "He escrito a laura@example.com"
  Note over G: the mapping is forgotten
```

## Components

| Component | Responsibility |
|---|---|
| `pii.py` | Loads the rules, merges what the four sources find, resolves overlaps (dictionary first, then the order of `rules.yaml`, then the longest) and searches for a name found once in the rest of the text. |
| `characters.py` | Reads a text without the differences nobody sees: accents written apart and invisible characters. |
| `presidio.py` | Presidio's pattern recognizers, without its language models. |
| `dictionary.py` | The user's words to hide or to ignore. |
| `names.py` | GLiNER with ONNX Runtime, without PyTorch. |
| `prefilter.py` | `hide` and `restore` for a text, a JSON or a whole request. |
| `gateway.py` | The prefilter as an HTTP server, and the list of providers a request can go to. |
| `documents/` | `anonymize` (real redaction in PDF, cells in Excel, metadata), `verify` (independent check), `pipeline` (both), `layers` (takes out the PDF layers that are turned off), `formats`, `samples` (fictitious documents). |

## Key design points

- **Fail closed.** An error while hiding, or content that cannot be read (images, files), stops the request. An error while verifying keeps the document.
- **The gateway has no keys.** It passes on the one your program sends. Whoever reaches the port can spend nothing, and there is no secret to steal.
- **The whole request is read,** not only the messages: system prompt, tool definitions, tool arguments and results, field names and numbers. Only technical fields (`model`, `role`, `id`...) and the signed reasoning of the model are left as they are.
- **Real removal in PDF.** Redaction deletes the text from the file, and unused objects are dropped.

See [data-flows.md](data-flows.md) for what data goes where.
