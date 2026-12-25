# Troubleshooting

Each entry: **symptom → cause → fix**. For a failed GitHub run, open *Actions › the run › the
red step*; the error line usually names the cause.

## Commit blocked by a hook

| Message | Fix |
|---|---|
| `commits on 'main' are blocked` | `git switch -c fix/<slug>` and commit there (your changes move with you) |
| `secret files staged: …` | `git restore --staged <file>`; make sure it is in `.gitignore` |
| `possible secrets in staged changes` | remove the value from the code, read it from the environment instead; if it was a real secret, rotate it ([recovery.md](recovery.md#a-secret-was-committed)) |
| `checks failed` | run `bash scripts/check.sh` and fix the `[FAIL]` step |
| `not a Conventional Commit` | message like `fix(api): handle empty body`; types: feat fix chore docs style refactor perf test build ci revert |
| Hooks do nothing at all | they are not installed in this clone: `git config core.hooksPath .githooks` |

Never use `--no-verify`: CI runs the same checks and will fail anyway.

## CI fails

1. Reproduce locally: `bash scripts/check.sh`. It prints `[FAIL] <step> (<command>)`; run that
   command alone to see the full error.
2. Green locally, red in CI: usually a different tool version or a missing setup step in
   `.github/workflows/ci.yml` (toolchain, dependency install), or a file not committed
   (`git status`).
3. `[skip] …: no command configured`: `scripts/check.sh` still has empty `LINT`, `FORMAT` or
   `TEST`. Not an error, but nothing is being checked.
4. GitHub itself is failing (runs queued forever, `Internal error`): check
   githubstatus.com and re-run later.

The tests with the real GLiNER model are skipped in `ci.yml`, where it is not downloaded. They run in
`names.yml`, only when something that affects them changes or from *Actions > Names (GLiNER) > Run workflow*.

## Governance workflow (governance-bot)

`.github/workflows/governance.yml` calls the public repository `manu-gt-hub/governance-bot`.

| Symptom | Cause → fix |
|---|---|
| `workflow was not found` / `not allowed` | a typo in the `uses:` line, or the organisation restricts external actions: an administrator allows `manu-gt-hub/governance-bot` |
| `profile is not valid` | read the errors in the report; fix `compliance.yml` / `architecture.yml`: `reviewed: YYYY-MM-DD`, lists in `[...]`, values from the comments, `unknown` when unsure |
| "Incomplete profile" in the report | there are `TODO` or `unknown` fields left: fill them in |
| Red in `vulnerabilities / review` | the comment says which package or image and the version that fixes it. To accept it for a while: `security-exceptions.toml` ([how](https://github.com/manu-gt-hub/governance-bot/blob/main/docs/use-in-a-repository.md#accept-a-vulnerability-for-a-while)) |
| Green but no comment / issue | the workflow lacks `permissions: {contents: read, pull-requests: write, issues: write}`; issues disabled in the repo; or it updated the existing one in place |

Validate the profiles without GitHub: step 5 of [the guide](https://github.com/manu-gt-hub/governance-bot/blob/main/docs/use-in-a-repository.md).

## The app

| Symptom | Check | Fix |
|---|---|---|
| `Missing library …` | which extra it names | install that extra |
| `GLiNER is not in …` | `--names` or `ANONYMIZER_NAMES=1` without the model | `offline-anonymizer download-model` |
| `dictionary: …` or `FileNotFoundError` at start | the path and the format of your dictionary | compare it with `dictionary.example.yaml`; it does not start on purpose |
| `address already in use` | another program uses port 8090 | `offline-anonymizer gateway --port 8091` |
| 400 `content of type … cannot be checked` | the program sends an image or a file | send only text |
| 400 `streaming is not supported` | the program asks for `stream: true` | turn it off in the client |
| 401 from the provider | the key of your program: the gateway has none | set it in the client, as always |
| 500 `could not be checked` | the type of error in the gateway's log | nothing was sent; reproduce it with `offline-anonymizer hide` |
| A name is not hidden | `offline-anonymizer hide "…"` | add it to `hide` in your dictionary, or use `--names` |
| An ordinary word is hidden | the same | add it to `ignore` in your dictionary |
