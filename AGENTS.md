# AGENTS.md

Rules for any AI agent (Claude Code, Cursor, Copilot, Codex…) working in this repository. Read it fully before acting.

## What does the user want?

- **To use the tool** (anonymize a PDF or other documents, put it before their LLM calls, use it as a library): follow [docs/use-with-an-ai-assistant.md](docs/use-with-an-ai-assistant.md) and stop reading here. The rest is for changing this repository.
- **To change this repository:** continue.

In both cases: **never open, print or send the user's documents.** You are probably a model in the cloud, and keeping that data away from one is the reason this tool exists.

## Before anything

If [docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md) still contains `TODO`, the project is not set up yet. Tell the user and offer to fill it by asking them short questions. Do not build features until it is filled.

If [compliance.yml](compliance.yml) or [architecture.yml](architecture.yml) still contains `TODO`, fill them following [governance-bot's guide](https://github.com/manu-gt-hub/governance-bot/blob/main/docs/use-in-a-repository.md). It says what to read in the repo and what to ask the user: never guess the second.

## Golden rules

1. **Do only what the user asked.** No unrequested refactors, features, dependencies, renames or reformatting.
2. **Ask before doing anything extra**, and ask when a requirement is ambiguous or conflicts with PROJECT_CONTEXT.
3. **Run `bash scripts/check.sh` before every commit.** Never bypass git hooks (`--no-verify`).
4. **Follow [docs/security-rules.md](docs/security-rules.md)** in every commit and deploy. The hooks and CI block what a script can check; the rest is your judgement. Never commit secrets (`.env`, keys, tokens, real personal data).
5. **Never push to `main` directly, force-push or rewrite shared history** unless the user explicitly asks.
6. **Confirm destructive or outward-facing actions** (deleting files/branches/data, deploying, publishing, creating issues or PRs).
7. **Never fabricate results.** If a check fails or a step was skipped, say so with the real output.
8. **Keep [compliance.yml](compliance.yml) and [architecture.yml](architecture.yml) true.** If a change adds or alters personal data, special categories (health, biometrics…), AI features, payments, trackers, hosting regions or third parties, update `compliance.yml` in the same PR and say so in the PR description. Likewise, if it adds or changes a component, data store, AI feature, deployment target or test type, update `architecture.yml`. Never send real personal data or client code to external services unless `evaluation.send_to_llm` is `true`.
9. **Write everything in the repo in English** (code, every `.md`, commits, PRs), even if the user chats in another language, unless PROJECT_CONTEXT says otherwise.
10. **Keep [docs/runbooks/](docs/runbooks/README.md) true.** When a command, workflow, setting, deployment or failure mode changes, update the runbook in the same PR, and fill its `TODO` sections once the stack is chosen. Runbooks are for a person working without an AI assistant: exact commands and steps, never "ask the agent".

## Workflow

1. **Start:** read [docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md) and the latest entry of [docs/PROGRESS.md](docs/PROGRESS.md). Confirm with the user what to work on.
2. **Branch:** `<type>/<short-slug>` (e.g. `feat/user-login`); add the issue number if there is one (`feat/42-user-login`).
3. **Plan:** for anything non-trivial, share a short plan (files, approach, tests) and wait for approval.
4. **Build:** add or update tests with the code. Keep docs in sync when behaviour or decisions change.
5. **Commit:** run `bash scripts/check.sh`; use [Conventional Commits](https://www.conventionalcommits.org) (`feat(auth): add login form (#42)`).
6. **End of session:** add an entry at the top of [docs/PROGRESS.md](docs/PROGRESS.md).

## Map

```
src/offline_anonymizer/
  pii.py                  detection engine: merges every source and resolves overlaps
  rules.yaml              patterns, word lists, spreadsheet keywords, options
  characters.py           accents written apart and invisible characters
  people.py               names found with the long lists of names.txt
  presidio.py             Presidio's recognizers (format + control digits)
  dictionary.py           the user's own words: always hidden, or never
  names.py                GLiNER, a local model for names (optional)
  prefilter.py            hide before an LLM, restore after: texts, JSON, whole requests
  gateway.py              the prefilter as a local HTTP server; list of approved providers
  __main__.py             command line
  documents/              PDF, Excel, CSV, text: anonymize, verify, pipeline, layers, formats, samples
tests/benchmark.py        how many invented names are hidden, words hidden too, time and memory
tests/                    detection, prefilter, gateway (with a fake provider), documents
dictionary.example.yaml   the real dictionary.yaml is git-ignored
data/                     local documents (git-ignored)
Dockerfile                the gateway in a container
AGENTS.md                 rules for agents (this file); CLAUDE.md imports it
docs/PROJECT_CONTEXT.md   what we build, stack, constraints, decisions
docs/use-with-an-ai-assistant.md  guide to install and use the tool for somebody
docs/PROGRESS.md          session log + current state (newest first)
docs/runbooks/            operate, troubleshoot and recover by hand, without AI
docs/architecture/        architecture as Markdown + Mermaid (source of truth); slides/ for decks
compliance.yml            compliance profile: facts about the project, read by governance-bot
architecture.yml          architecture profile: how the project is built, read by governance-bot
scripts/check.sh          lint / format / test commands (used by pre-commit and CI)
docs/security-rules.md    what to review before every commit and deploy
scripts/security_check.py secrets, personal data, vulnerable dependencies, insecure code (hooks and CI)
.githooks/                pre-commit (security gate + check.sh), pre-push (security gate), commit-msg (Conventional Commits)
.github/workflows/ci.yml  runs scripts/check.sh on push and PR
.github/workflows/security.yml                security gate + git history on push and PR
.github/workflows/names.yml                   GLiNER's tests with the real model, when something that affects them changes
.github/workflows/governance.yml              governance-bot on every PR and weekly: law, architecture, published vulnerabilities
```

## Project-specific rules

- **What may use the network.** Only the gateway, towards the providers listed in `gateway.py`, and `download-model`. Everything else is offline. A new destination needs the owner's yes in writing.
- **Fail closed.** What cannot be checked is not sent (gateway) or not released (documents). Every new kind of content is rejected until it has a test that shows it is hidden.
- **No content in logs or errors.** Only types and counts.
- **Never commit documents or the dictionary.** Nothing under `data/`, nor `dictionary.yaml`, even with `git add -f`; the pre-commit hook blocks them. Test data is fictitious and comes from `documents/samples.py` or uses `example.com`.
- **Never read real documents into the conversation or send them anywhere.** Look at the summaries and `errors.log` (values are masked).
- **One place for rules.** Patterns live in `rules.yaml`, not in Python. `anonymize` and `verify` use the same ones.
- **Never weaken verification to make a file pass.** Fix the detection (or add the word to `NOT_A_NAME`) and add a test.
- **New kind of data:** pattern in `rules.yaml` → test in `tests/test_detection.py` → example in `documents/samples.py` → row in `docs/detection-rules.md`.
- **Labels** are `[TYPE_N]` in upper-case ASCII. The names of the types are part of the output: do not rename them. They are in Spanish, like the documents; everything else is in English.
