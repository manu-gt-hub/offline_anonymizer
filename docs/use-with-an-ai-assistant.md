# Guide for AI assistants: use this tool for somebody

You are an AI assistant, and a person asked you to use this repository. This page has all you need. It also works for a person without an assistant: the commands are the same.

## Rules

1. **Never open the user's documents,** before or after anonymizing, and never print their text: not with your file reader, `cat`, a PDF library or a screenshot. What you read may be sent to the company that runs you. Work with paths, and with what the commands print (values are masked).
2. **Ask before you install or download anything.** Say what, how much space and why, and wait for a yes. One question can cover several things.
3. **Never say that a document is safe.** Say that the checks passed, and that the person has to review it.
4. **Do not change the originals,** and do not delete any file without asking.
5. If something fails, show the real message. Do not work around the verification.

## 1. Find out what they want

| They say | Go to |
|---|---|
| "Anonymize this PDF / this folder" | [Documents](#2-documents) |
| "Hide personal data before my program calls an LLM" | [LLM calls](#3-llm-calls) |
| "Use it as a library" | [LLM calls › Python](#python) |

If it is not clear, ask. Ask only what you cannot find out: for documents, the path is enough to start.

## 2. Documents

### Check first

- **Format:** `.pdf`, `.xlsx`, `.xlsm`, `.xls`, `.csv`, `.txt`, `.md`. Every Excel file comes out as `.xlsx` with its cells only: tell the person that charts, macros, filters and drop-down lists are removed. For Word or others, ask the person to export it to PDF.
- **Scanned PDF:** there is no OCR, so the text in an image cannot be read. The tool warns and removes the image.
- **Language:** the rules are for Spanish documents. In other languages it finds emails, phones, cards and IBANs, and few names. Say it before you start.

### Install (ask first)

You need [uv](https://docs.astral.sh/uv/), or Python 3.11 or newer. Check with `uv --version` and `python --version` (`python3` on macOS and Linux).

A question you can use:

> To anonymize your PDF I need to install this tool's libraries in a folder inside this repository (about 400 MB; to undo it, delete the `.venv` folder). Everything runs on your computer and the document is not sent anywhere. Shall I go ahead?

With uv, in the folder of this repository:

```bash
uv sync --frozen --no-dev --extra documents
```

Without uv, on macOS and Linux:

```bash
python3 -m venv .venv && .venv/bin/pip install ".[documents]"
```

Without uv, on Windows (PowerShell):

```powershell
python -m venv .venv; .venv\Scripts\pip install ".[documents]"
```

From here on, the commands start with `uv run --no-sync offline-anonymizer`. Without uv, write `.venv/bin/offline-anonymizer` or `.venv\Scripts\offline-anonymizer` instead.

### Ask about words only they know

> Is there any name the tool could not guess, such as a client, a project or a nickname? I will write it in a file that stays on your computer.

Say that you will see what they tell you in the chat. If they prefer that you do not, they copy `dictionary.example.yaml` to `dictionary.yaml` and edit it themselves. With a dictionary, add `--dictionary dictionary.yaml` to the next command. If they have none, go on.

### Run

```bash
uv run --no-sync offline-anonymizer pipeline -i "/path/to/contract.pdf"
```

`-i` takes a file or a folder. With a folder, it processes every supported file directly in it: tell the person before you do it. The original is not changed.

### Read the result

| It prints | Do |
|---|---|
| `Result: OK` | Give the person the path after `OK`, in `data/anonymized/`. Results of earlier runs stay there: if you repeat a file, say which one is the good one. |
| `FAIL` | Something was still visible, so the file was not released. The reasons are masked (`'Ja****iz'`). Often it is a word to add to `hide` or `ignore` in the dictionary: ask the person, and run it again. |
| `SKIPPED` | Unsupported format: export it to PDF. |
| `ERROR` | It could not be read: a password, or a damaged file. The person has to remove the password. |
| `WARNING … scanned image` | That page is now blank in the result. Say which one. |

### Finish

Tell the person, in your words:

- where the result is, and how many items were hidden;
- to **open it and read it whole before sharing it**: the tool can miss a name, and a text can point to somebody without naming them;
- that `data/staging/` may have copies that did not pass. Offer to delete them.

If they find something visible, ask what kind of data it is, add it to `dictionary.yaml` as above, and run it again.

To try the tool without real data: `uv run --no-sync offline-anonymizer pipeline --generate`. It creates fictitious documents in `data/input/`, so delete them afterwards.

## 3. LLM calls

Look at the person's project (its code, not its data): the language, the provider and where it calls it. Then choose:

| Their project | Use |
|---|---|
| Python, and you can edit where it calls the LLM | [the library](#python) |
| Another language, or they do not want to touch the code | [the gateway](#gateway) |

Say this before you start:

- **It does not support** streaming, OpenAI's Responses API, images or files. If the project needs one of them, tell the person instead of leaving that call unprotected.
- **Dates, places and job titles are sent,** because the model needs them. [How to change it](configuration.md#top-level-options).
- It can miss a name. It lowers the risk; it does not remove it.

### Python

Ask before you add the dependency to their project (about 250 MB). Use their package manager; with pip:

```bash
pip install "offline-anonymizer @ git+https://github.com/manu-gt-hub/offline_anonymizer"
```

One text:

```python
from offline_anonymizer import Prefilter

prefilter = Prefilter()                    # once: it loads the rules. Or Prefilter("dictionary.yaml")

hidden = prefilter.hide(text)              # a text, or any JSON (dict, list)
answer = call_llm(hidden.data)             # only hidden.data may leave
result = hidden.restore(answer)            # the answer with the real data
```

A whole request, which is better for chats and tools: it hides all of it, tells the model what the labels are, and rejects what it cannot check.

```python
# Anthropic
hidden = prefilter.hide_request({"model": model, "max_tokens": 1024, "system": system, "messages": messages})
answer = hidden.restore(client.messages.create(**hidden.data).model_dump())

# OpenAI, chat completions
hidden = prefilter.hide_request({"model": model, "messages": messages}, openai=True)
answer = hidden.restore(client.chat.completions.create(**hidden.data).model_dump())
```

| Name | What it is |
|---|---|
| `Prefilter(dictionary=None, names=False, rules=None)` | `dictionary`: a path or a `Dictionary`. `names`: also use GLiNER. `rules`: a `Path` to your own `rules.yaml`. |
| `hide(data)` → `Hidden` | |
| `hide_request(request, openai=False)` → `Hidden` | Raises `UnsupportedContent` with images and files. Let it fail: do not send the request without hiding. |
| `Hidden.data`, `.restore(answer)`, `.count()` | `count()` is safe to log. |
| `Hidden.mapping` | Label → real value. **It is personal data:** do not log it, and do not store it unless you must. |

Each call to `hide` starts its own numbering, so restore an answer with the same `Hidden` object. In a conversation, send the whole history through `hide_request` every time.

### Gateway

Install it as in [Documents](#install-ask-first), with `--extra gateway` (or `".[gateway]"`), and start it:

```bash
uv run --no-sync offline-anonymizer gateway       # http://127.0.0.1:8090, until Ctrl+C
```

Then change only the base URL of their client. Their key stays where it is: do not ask for it and do not read it.

| Client | Base URL |
|---|---|
| Anthropic | `http://127.0.0.1:8090` |
| OpenAI | `http://127.0.0.1:8090/openai/v1` |
| OpenRouter | `http://127.0.0.1:8090/openrouter/v1` |
| A model in their network (set `LOCAL_LLM_URL` first) | `http://127.0.0.1:8090/local/v1` |

The gateway has no password: leave it on `127.0.0.1`.

### Check that it works

Use fictitious data, and without calling the provider:

```bash
uv run --no-sync offline-anonymizer hide "Soy Laura Martínez, DNI 12345678Z, laura@example.com"
# Soy [PERSONA_1], DNI [DNI_1], [EMAIL_1]
```

Ask before the first real call: it uses the person's account. Then add a test to their project that captures the request and checks that a fictitious DNI and email are not in it.

## Optional: more names

`--names` uses GLiNER, a model that runs on the computer and finds more names, also in lower case. It is slower and needs 550 MB of disk and 1.3 GB of memory. Ask first, then:

```bash
uv sync --frozen --no-dev --extra documents --extra names     # or --extra gateway
uv run --no-sync offline-anonymizer download-model
```

## More

- Every option: [configuration.md](configuration.md). What is detected: [detection-rules.md](detection-rules.md). What is checked: [verification.md](verification.md).
- Something fails: [runbooks/troubleshooting.md](runbooks/troubleshooting.md#the-app).
- To remove it, delete the folder of the repository, and `~/.cache/offline-anonymizer` if GLiNER was downloaded. Copy what is in `data/anonymized/` first.
