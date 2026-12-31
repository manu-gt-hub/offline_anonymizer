# offline_anonymizer

Hides personal data on your own computer, in two places:

- **Before calling an LLM.** Your program sends `Escribe a Laura Martínez, laura@example.com`; the model receives `Escribe a [PERSONA_1], [EMAIL_1]`; your program gets the answer with the real data back.
- **In documents.** PDF, Excel, CSV and text files get their personal data removed for real (not covered), and a second step only releases the files where nothing is left.

It is made for Spanish data (DNI, NIE, CIF, social security, addresses, names, companies) and also finds international formats (IBAN, cards, phones, emails, IPs).

## Ask your AI assistant to set it up

Clone the repository, open it with your assistant (Claude Code, Cursor, Copilot...) and say, for example:

> Read this repository and help me anonymize the PDF I left in C:\Documents\contract.pdf

> Read this repository and put it before the LLM calls of my project

[The guide it follows](docs/use-with-an-ai-assistant.md) tells it to ask you before installing anything, and never to open your documents.

## Use it before calling an LLM

Requires Python 3.11+.

```bash
pip install "offline-anonymizer[gateway] @ git+https://github.com/manu-gt-hub/offline_anonymizer"
```

### From Python

```python
from offline_anonymizer import Prefilter

prefilter = Prefilter()
hidden = prefilter.hide("Escribe a Laura Martínez, laura@example.com")
hidden.data                 # 'Escribe a [PERSONA_1], [EMAIL_1]'
answer = call_your_llm(hidden.data)
hidden.restore(answer)      # the answer with the real data again
```

`hide` accepts a text or any JSON (a list of messages, the arguments of a tool). For a whole request in Anthropic's or OpenAI's format use `hide_request(request)` or `hide_request(request, openai=True)`: it also tells the model what the labels are and rejects images and files.

### From any language: the gateway

```bash
offline-anonymizer gateway          # http://127.0.0.1:8090, only for this computer
```

Change the URL of your client and nothing else. Your program keeps sending its own key:

```python
Anthropic(base_url="http://127.0.0.1:8090")
OpenAI(base_url="http://127.0.0.1:8090/openai/v1")       # or /openrouter/v1, or /local/v1
```

`local` is a model in your own network, set in `LOCAL_LLM_URL` (for example Ollama, `http://127.0.0.1:11434/v1`). For other providers, or if you make the call yourself, `POST /hide` and `POST /restore` do only the hiding.

- If something cannot be checked (an image, a file, an error while hiding), **the request is not sent**.
- The gateway stores no keys, messages or mappings, and its log only has how many values were hidden.
- **Not supported yet:** streaming (`stream: true`) and OpenAI's Responses API. They return an error.

### See what would be sent

```bash
offline-anonymizer hide "Soy Laura Martínez, DNI 12345678Z"
```

## Use it with documents

```bash
pip install "offline-anonymizer[documents] @ git+https://github.com/manu-gt-hub/offline_anonymizer"
offline-anonymizer pipeline --generate    # try it with fictitious samples
offline-anonymizer pipeline               # data/input/ -> data/staging/ -> data/anonymized/
```

Put your files in `data/input/`, in the folder you run it from, or point to a file or folder with `-i`. Names of people in the file name are replaced too. Files with something left stay in `data/staging/`, with the reason in `data/errors.log` (values masked). Formats and checks: [docs/verification.md](docs/verification.md).

## Your own words

No rule can guess the name of your client or your project. Write them in a file, one entry per thing:

```yaml
hide:
  - {type: EMPRESA, words: [Acme, Acme Norte]}
  - {type: PROYECTO, words: [Fénix]}
ignore: [Mercedes]        # never hide this word
```

Use it with `--dictionary dictionary.yaml`, `ANONYMIZER_DICTIONARY=...` or `Prefilter("dictionary.yaml")`. Start from [dictionary.example.yaml](dictionary.example.yaml). The real file is git-ignored.

## What finds the data

| Source | Finds | When |
|---|---|---|
| [rules.yaml](src/offline_anonymizer/rules.yaml) | Spanish identifiers, names with context or in word lists, addresses, companies, amounts, API keys | always |
| [Presidio](https://github.com/microsoft/presidio) | emails, phones, IBAN, cards, IPs and DNI/NIE, with their control digits | always |
| Your dictionary | the words you choose | if you give one |
| [GLiNER](https://huggingface.co/onnx-community/gliner_multi_pii-v1) | more names, also in lower case; not all of them | `--names` |

GLiNER is a model that runs on your computer. Install the extra `[names]` and download it once with `offline-anonymizer download-model` (550 MB). It needs about 1.3 GB of memory and is slow on a small machine: about 4 seconds per short message on a Raspberry Pi 4 with two cores, against 5 milliseconds without it.

Dates, places and job titles stay visible for the LLM, because it needs them to answer well; documents hide them too. Change it in `llm.keep`: [docs/configuration.md](docs/configuration.md).

## Disclaimer

- **It lowers the risk; it does not remove it.** It can miss data: a name in no list, or a text that identifies somebody without naming them. Always review the result before you share or send it. [Known limits](docs/detection-rules.md#limitations).
- **"Anonymized" here is a technical word, not a legal one.** What reaches an LLM is pseudonymised, and in the GDPR that is still personal data. A document may be too, if somebody can be recognised from the rest of the text.
- **You are responsible for the data you process:** that you may use it, that you inform people when the law requires it, and that you follow the terms of your LLM provider. This is not legal advice, and using it does not make you compliant with any law.
- **No warranty.** It is provided "as is", under the [MIT licence](LICENSE), without support or liability for damages. Test it with fictitious data first, and keep your originals.
- **Do not use it to hide evidence, or to process data you have no right to.**
- It is a personal project, not affiliated with or endorsed by Microsoft, Anthropic, OpenAI, OpenRouter, Hugging Face or any other company named here. All the people and data in the examples are fictitious.

To report a security flaw, or a case where personal data gets through, use the [private channel](https://github.com/manu-gt-hub/offline_anonymizer/security/advisories/new), not an issue. For anything else, open an issue. **Never paste real data in either.**

## Licences

The code is [MIT](LICENSE). The `documents` extra installs [PyMuPDF](https://pymupdf.readthedocs.io), which is AGPL or commercial: check it before you distribute a closed product with that extra. The LLM prefilter does not install it.

The lists of names in [`names.txt`](src/offline_anonymizer/names.txt) come in part from [Faker](https://github.com/joke2k/faker), MIT, © 2012 Daniele Faraglia; its licence text is at the top of that file.

## Development

[docs/runbooks/operations.md](docs/runbooks/operations.md) to set it up, [docs/architecture/overview.md](docs/architecture/overview.md) to understand it, and [AGENTS.md](AGENTS.md) before contributing.
