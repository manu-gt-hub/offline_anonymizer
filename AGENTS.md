# AGENTS.md

Rules for any AI agent (Claude Code, Cursor, Copilot, Codex…) working in this repository. Read it fully before acting.

## Before anything

If [docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md) still contains `TODO`, the project is not set up yet. Tell the user and offer to fill it by asking them short questions. Do not build features until it is filled.

## Golden rules

1. **Do only what the user asked.** No unrequested refactors, features, dependencies, renames or reformatting.
2. **Ask before doing anything extra**, and ask when a requirement is ambiguous or conflicts with PROJECT_CONTEXT.
3. **Run `bash scripts/check.sh` before every commit.** Never bypass git hooks (`--no-verify`).
4. **Never commit secrets** (`.env`, keys, tokens, real personal data).
5. **Never push to `main` directly, force-push or rewrite shared history** unless the user explicitly asks.
6. **Confirm destructive or outward-facing actions** (deleting files/branches/data, deploying, publishing, creating issues or PRs).
7. **Never fabricate results.** If a check fails or a step was skipped, say so with the real output.
8. **Keep [compliance.yml](compliance.yml) true.** If a change adds or alters personal data, special categories (health, biometrics…), AI features, payments, trackers, hosting regions or third parties, update `compliance.yml` in the same PR and say so in the PR description. Never send real personal data or client code to external services unless `evaluation.send_to_llm` is `true`.
9. **Write everything in the repo in English** (code, docs, commits), even if the user chats in another language, unless PROJECT_CONTEXT says otherwise.

## Workflow

1. **Start:** read [docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md) and the latest entry of [docs/PROGRESS.md](docs/PROGRESS.md). Confirm with the user what to work on.
2. **Branch:** `<type>/<short-slug>` (e.g. `feat/user-login`); add the issue number if there is one (`feat/42-user-login`).
3. **Plan:** for anything non-trivial, share a short plan (files, approach, tests) and wait for approval.
4. **Build:** add or update tests with the code. Keep docs in sync when behaviour or decisions change.
5. **Commit:** run `bash scripts/check.sh`; use [Conventional Commits](https://www.conventionalcommits.org) (`feat(auth): add login form (#42)`).
6. **End of session:** add an entry at the top of [docs/PROGRESS.md](docs/PROGRESS.md).

## Map

```
run.py                    single entry point: python run.py pipeline|anonymize|verify|generate
anonymizer/anonymize.py   data/input/ -> data/staging/ (PDF, Excel, CSV, text)
anonymizer/verify.py      data/staging/ -> data/anonymized/, or data/errors.log on failure
anonymizer/pipeline.py    runs anonymize + verify in sequence and prints a summary
anonymizer/pii.py         detection engine shared by both steps
anonymizer/formats.py     file readers/writers (xlsx, xls, csv, txt)
config/sensitive_fields.yaml  ALL detection rules (patterns, word lists, column keywords, options)
tools/generate_contracts.py   fictitious sample documents for manual and automated tests
data/                     local documents: input/, staging/, anonymized/, errors.log (git-ignored)
tests/                    unit tests (rules) + end-to-end pipeline tests
docs/configuration.md     YAML reference and how to add a new kind of data
docs/detection-rules.md   what is detected, how, and known limitations
docs/verification.md      checks performed by verify.py, errors.log format
AGENTS.md                 rules for agents (this file); CLAUDE.md imports it
docs/PROJECT_CONTEXT.md   what we build, stack, constraints, decisions
docs/PROGRESS.md          session log + current state (newest first)
docs/architecture/        architecture as Markdown + Mermaid (source of truth); slides/ for decks
compliance.yml            compliance profile: facts about the project, read by compliance-hub
scripts/check.sh          lint / format / test commands (used by pre-commit and CI)
.githooks/                pre-commit (secrets, document data, check.sh), commit-msg (Conventional Commits)
.github/workflows/ci.yml  runs scripts/check.sh on push and PR
.github/workflows/compliance.yml  opt-in compliance evaluation (PR, weekly, on rule updates)
```

## Project-specific rules

- **Offline only.** Never add an LLM, ML/NER model, cloud API or any network call to the anonymization or verification path. Detection must stay deterministic and rule-based (see Decisions in PROJECT_CONTEXT). Proposing such a change requires the user's explicit approval and a `compliance.yml` update.
- **Never commit documents.** Nothing under `data/` (`input/`, `staging/`, `anonymized/`, `errors.log`) may be committed, even anonymized and even with `git add -f`; the pre-commit hook blocks it. Test data must come from `tools/generate_contracts.py` (fictitious) inside a temp folder.
- **Never read real documents into the conversation or send them anywhere.** Inspect results through the scripts' summaries and `errors.log` (values are masked). Only the fictitious samples may be opened for debugging.
- **One source of truth for rules.** Detection rules live in `config/sensitive_fields.yaml`; do not hard-code patterns in Python. `anonymizer/anonymize.py` and `anonymizer/verify.py` must keep using the same rules (`pii.load_rules()`).
- **Never weaken verification to make a file pass.** If the verify step flags something, fix the detection (or add the word to `NOT_A_NAME` for a false positive) and add a test.
- **New kind of data checklist:** pattern in the YAML → test in `tests/test_detection.py` → example in `tools/generate_contracts.py` → row in `docs/detection-rules.md`.
- **Before a PR:** `bash scripts/check.sh` and the full pipeline (`python run.py pipeline --generate`, or `generate`/`anonymize`/`verify` by hand) must pass.
- **Labels** are `[TYPE_N]` with upper-case ASCII types; existing type names are part of the output format, do not rename them.
- User-facing document text (contract samples, Spanish keywords in the rules) is Spanish by nature; code, comments, docs and commits are English.
