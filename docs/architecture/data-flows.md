# Data flows

```mermaid
flowchart LR
  subgraph pc["Your computer"]
    prog["Your program"] <-->|real data| gw["Prefilter / gateway"]
    input[/"data/input/"/] --> anon["anonymize"] --> staging[/"data/staging/"/] --> verify["verify"] --> out[/"data/anonymized/"/]
    input -. cross-check .-> verify
  end
  gw <-->|labels instead of data| llm["LLM provider you chose"]
  hf["Hugging Face"] -->|GLiNER, only with download-model| pc
```

| Store / flow | Data categories (see `compliance.yml`) | Notes |
|---|---|---|
| Gateway → LLM provider | Pseudonymised text: what the detection missed, and the types in `llm.keep` (dates, places, job titles) | Only the providers in `gateway.py`: Anthropic, OpenAI, OpenRouter, or a model in your network. |
| Mapping label ↔ value | Every hidden value | Only in memory, while the request lasts. `/hide` gives it to the program that asked. |
| Dictionary | Names the user chose | A local file, git-ignored. |
| Log of the gateway | None: status, counts by type and times | |
| `data/input/` | identification, contact, location, financial, employees; possibly health | Originals. Never changed or deleted. |
| `data/staging/` | Anonymized, not verified yet | What fails stays here. |
| `data/anonymized/` | What passed verification | It may still have what the rules cannot detect. |
| `data/errors.log` | First and last two characters of each value | Rewritten on every run. |

Everything under `data/` is git-ignored and blocked by the pre-commit hook.

## Third parties

| Who | Receives | When |
|---|---|---|
| The LLM provider of the user (Anthropic, OpenAI, OpenRouter) | Pseudonymised requests, with the user's own key | Only through the gateway |
| Hugging Face | A download request, no user data | Only with `download-model` |
