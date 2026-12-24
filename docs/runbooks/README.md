# Runbooks

How to run, check, deploy and repair this project **by hand, without an AI assistant and,
where possible, without network**. Written for a person with a terminal, git and a browser.

| Runbook | Use it when |
|---|---|
| [operations.md](operations.md) | Setting up a machine, the everyday flow, deploying, the scheduled jobs |
| [troubleshooting.md](troubleshooting.md) | Something failed: a commit is blocked, CI is red, a governance report is missing, the app is down |
| [recovery.md](recovery.md) | Something is badly broken: undo a bad merge, a leaked secret, roll back a deploy, restore data |

Sections marked `TODO` depend on the stack and must be filled when it is chosen (and kept
true afterwards: update the runbook in the same PR that changes a command, a setting or the
deployment).

## Thirty-second triage

| Symptom | Go to |
|---|---|
| `git commit` refused | [troubleshooting › Commit blocked](troubleshooting.md#commit-blocked-by-a-hook) |
| CI red on a PR | [troubleshooting › CI fails](troubleshooting.md#ci-fails) |
| Compliance / Architecture workflow fails or does nothing | [troubleshooting › Governance workflows](troubleshooting.md#governance-workflows-compliance-and-architecture) |
| The app does not start or is down | [troubleshooting › The app](troubleshooting.md#the-app) |
| A bad change reached `main` | [recovery › Undo a merge](recovery.md#undo-a-bad-merge) |
| A secret was committed | [recovery › Leaked secret](recovery.md#a-secret-was-committed) |
