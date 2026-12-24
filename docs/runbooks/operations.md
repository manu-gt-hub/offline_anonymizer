# Operations

## Set up a machine

Prerequisites: git and [uv](https://docs.astral.sh/uv/), which installs Python if needed.

```bash
git clone <repository url> && cd <repository>
git config core.hooksPath .githooks       # once per clone: pre-commit and commit-msg hooks
uv sync --all-extras                      # prefilter, gateway, GLiNER's libraries and documents
cp dictionary.example.yaml dictionary.yaml   # optional: your own words (git-ignored)
uv run bash scripts/check.sh                   # must end with every step [ ok ]
```

Offline: `uv sync --all-extras --offline` works if uv has already downloaded the packages once.

## Everyday flow

```bash
git switch main && git pull
git switch -c feat/<short-slug>           # never commit on main: the hook blocks it
# ... change code and tests ...
uv run bash scripts/check.sh              # the same checks the hook and CI run
git add <files> && git commit -m "feat(scope): what changed"   # Conventional Commits
git push -u origin feat/<short-slug>      # open the PR on github.com, wait for CI, merge
```

## Run the project

```bash
uv run offline-anonymizer hide "Soy Laura Martínez, DNI 12345678Z"
uv run offline-anonymizer gateway                 # http://127.0.0.1:8090, Ctrl+C stops it
curl http://127.0.0.1:8090/health
uv run offline-anonymizer pipeline --generate     # documents, with fictitious samples
```

The gateway writes its log to the terminal: status, how many values were hidden and times.

To use GLiNER, once: `uv run offline-anonymizer download-model`. Then add `--names`.

## Deploy

Nothing is deployed: each person runs it on their computer. The gateway also runs in a container:

```bash
docker build -t offline-anonymizer .
docker run --rm -p 127.0.0.1:8090:8090 \
  -v "$PWD/dictionary.yaml:/d.yaml:ro" -e ANONYMIZER_DICTIONARY=/d.yaml offline-anonymizer
```

Publish the port on `127.0.0.1`, as above. It has no password, so do not open it to a network.

To publish a version, change `__version__` in `src/offline_anonymizer/__init__.py`, merge, and create a tag `vX.Y.Z`.

## Scheduled and automatic jobs

| Workflow | When | What |
|---|---|---|
| `.github/workflows/ci.yml` | push to `main`, every PR | `scripts/check.sh` |
| `.github/workflows/governance.yml` | every PR, weekly (Monday 06:17 UTC), on demand | legal, architecture and published vulnerabilities reports from governance-bot: PR comments, or one issue each updated in place |
| `.github/workflows/security.yml` | push to `main`, every PR, weekly | security gate and secrets in the git history |

Every report is also attached to its run as an artifact (*Actions › the run › Artifacts*).

## Governance profiles

`compliance.yml` and `architecture.yml` (repository root) describe **facts** about the project.
Update them in the same PR that changes those facts (new personal data, AI feature, hosting,
component, test type…). Use `unknown` when unsure, never a guessed `false`. Confirm both every
six months and update `reviewed:`.

The evaluations are already enabled by `.github/workflows/governance.yml`. How to fill in the
profiles, and what each field means: [governance-bot's guide](https://github.com/manu-gt-hub/governance-bot/blob/main/docs/use-in-a-repository.md).

- Try it without a pull request: *Actions › Governance › Run workflow*.
- Switch it off for a while: *Actions › Governance › ··· › Disable workflow*.

## Routine (human)

| How often | Task |
|---|---|
| Each PR | read the governance-bot comments; act on "high" items or note why not |
| Weekly | read the "Architecture radar" and "Published vulnerabilities" issues; decide or close |
| Every 6 months | review `compliance.yml`, `architecture.yml` and these runbooks against reality |
| Every 3 months | `uv lock --upgrade`, run the checks, open a PR |
