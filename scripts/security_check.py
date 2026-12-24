#!/usr/bin/env python3
"""Security gate shared by the git hooks, GitHub Actions and the deploy. Standard library only.

    python scripts/security_check.py             every file of the repository
    python scripts/security_check.py --staged    only what is about to be committed (pre-commit)
    python scripts/security_check.py --strict    CI and deploy: a check that cannot run is a failure

Checks (exit code 1 if any fails):
  1. secrets     keys, tokens and secret files
  2. personal    valid DNI/NIE/IBAN, real-looking emails, and your own private terms
  3. dependencies  versions in the lock files with a published vulnerability (OSV.dev, which
                 gathers GitHub, PyPA, npm and malicious-package advisories). Only package
                 names and versions are sent.
  4. code        insecure Python patterns (ruff, "S" rules = bandit), if ruff is installed

Exceptions are written down, never implicit: security-exceptions.toml for vulnerabilities
(with a reason and an expiry date) and a `security: allow` comment on the line for 1 and 2.

When Claude Code commits (CLAUDECODE=1), the first attempt at each different change is
stopped and prints security-rules.md, so the rules are read against that exact change.

This file is the same in every repository; new-repo-template holds the reference copy.
"""

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXCEPTIONS = ROOT / "security-exceptions.toml"
# Names, companies or places that must never be committed, one per line. Outside the repo.
PRIVATE_TERMS = Path.home() / ".config" / "security-check" / "private-terms.txt"
ALLOW = "security: allow"
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".ruff_cache"}
LOCKS = {"uv.lock", "package-lock.json"}

SECRETS = re.compile(
    r"AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{36}"
    r"|github_pat_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|\bsk-[A-Za-z0-9_-]{20,}"
    r"|AIza[0-9A-Za-z_-]{35}|\bhf_[A-Za-z0-9]{30,}"
)
SECRET_FILES = re.compile(
    r"(^|/)(\.env(\..*)?|config\.env|.*\.(pem|key|p12)|credentials.*\.json)$|(^|/)secrets/"
)
SAMPLE = re.compile(r"\.(example|sample|template)$")
DNI = re.compile(r"\b([XYZ]?)[\s.-]?(\d{1,2}[\s.]?\d{3}[\s.]?\d{3})[\s.-]?([A-Z])\b")
IBAN = re.compile(r"\bES\d{2}(?:\s?\d{4}){5}\b")
EMAIL = re.compile(r"\b[\w.+-]+@((?:[\w-]+\.)+[a-z]{2,})\b", re.IGNORECASE)
# Well-known fake values, and domains that are examples, hosts or bots rather than people
FAKE = {"12345678Z", "X1234567L", "00000000T", "ES9121000418450200051332"}
EMAIL_OK = re.compile(
    r"(^|\.)(example\.(com|org|net)|ejemplo\.(com|es)|test|local|noreply\.github\.com"
    r"|anthropic\.com|github\.com)$",
    re.IGNORECASE,
)


def git(*args: str, root: Path = ROOT) -> bytes:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True).stdout


def read_files(staged: bool, root: Path = ROOT) -> dict[str, str]:
    """Path -> text. Binary files are skipped. On the Pi there is no .git: walk the folder."""
    if staged:
        names = git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR").decode()
        raw = {n: git("show", f":{n}") for n in names.split("\0") if n}
    else:
        if (root / ".git").exists():
            names = [n for n in git("ls-files", "-z", root=root).decode().split("\0") if n]
        else:
            names = [
                p.relative_to(root).as_posix()
                for p in root.rglob("*")
                if p.is_file() and not SKIP_DIRS & set(p.relative_to(root).parts)
            ]
        raw = {n: (root / n).read_bytes() for n in names if (root / n).is_file()}
    return {n: b.decode("utf-8", "replace") for n, b in raw.items() if b"\0" not in b[:8000]}


def lines(files: dict[str, str]):
    for name, text in files.items():
        if Path(name).name not in LOCKS and not name.endswith(".svg"):
            for number, line in enumerate(text.splitlines(), 1):
                if ALLOW not in line:
                    yield f"{name}:{number}", line


def check_secrets(files: dict[str, str]) -> list[str]:
    bad = [f"{n}: secret file" for n in files if SECRET_FILES.search(n) and not SAMPLE.search(n)]
    return bad + [f"{at}: looks like a key or token" for at, s in lines(files) if SECRETS.search(s)]


def _personal(line: str, terms: re.Pattern | None) -> str | None:
    for prefix, number, letter in DNI.findall(line):
        digits = re.sub(r"\D", "", number)
        if len(digits) == (7 if prefix else 8) and prefix + digits + letter not in FAKE:
            value = int(f"{'XYZ'.index(prefix)}{digits}" if prefix else digits)
            if "TRWAGMYFPDXBNJZSQVHLCKE"[value % 23] == letter:
                return "valid DNI/NIE"
    for found in IBAN.findall(line):
        iban = re.sub(r"\s", "", found)
        if iban not in FAKE and int(iban[4:] + "1428" + iban[2:4]) % 97 == 1:
            return "valid IBAN"
    if any(not EMAIL_OK.search(domain) for domain in EMAIL.findall(line)):
        return "email address (use example.com)"
    return "one of your private terms" if terms and terms.search(line) else None


def check_personal(files: dict[str, str]) -> list[str]:
    terms = None
    if PRIVATE_TERMS.exists():
        words = [w.strip() for w in PRIVATE_TERMS.read_text(encoding="utf-8").splitlines()]
        if words := [re.escape(w) for w in words if w and not w.startswith("#")]:
            terms = re.compile(rf"(?<!\w)({'|'.join(words)})(?!\w)", re.IGNORECASE)
    # The value itself is never printed: this output ends up in CI logs
    return [f"{at}: {what}" for at, s in lines(files) if (what := _personal(s, terms))]


# ---------- dependencies ----------
def packages(files: dict[str, str]) -> set[tuple[str, str, str]]:
    found = set()
    for name, text in files.items():
        base = Path(name).name
        if base == "uv.lock":
            for p in tomllib.loads(text).get("package", []):
                if "registry" in p.get("source", {}):
                    found.add(("PyPI", p["name"], p["version"]))
        elif base == "package-lock.json":
            for path, p in json.loads(text).get("packages", {}).items():
                if "node_modules/" in path and p.get("version"):
                    found.add(("npm", path.rpartition("node_modules/")[2], p["version"]))
        elif re.fullmatch(r"requirements.*\.txt", base):
            for n, v in re.findall(r"^([\w.-]+)(?:\[.*?\])?==([\w.!+-]+)", text, re.MULTILINE):
                found.add(("PyPI", n, v))
    return found


def fetch(url: str, body: dict | None = None) -> dict:
    request = urllib.request.Request(url, data=json.dumps(body).encode() if body else None)
    with urllib.request.urlopen(request, timeout=20) as r:
        return json.load(r)


def load_exceptions(today: dt.date, path: Path = EXCEPTIONS) -> tuple[dict[str, str], list[str]]:
    """Accepted vulnerability -> reason, and the problems: no reason, no date or expired."""
    accepted, problems = {}, []
    if path.exists():
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        for e in data.get("vulnerability", []):
            if not (e.get("id") and e.get("reason") and isinstance(e.get("expires"), dt.date)):
                problems.append(f"{path.name}: {e.get('id')} needs id, reason and expires")
            elif e["expires"] < today:
                problems.append(f"{path.name}: {e['id']} expired on {e['expires']}")
            else:
                accepted[e["id"]] = e["reason"]
    return accepted, problems


def advisories(deps: list[tuple[str, str, str]]) -> list[dict]:
    """Published vulnerabilities of those exact versions, each once, with its links."""
    results = []
    queries = [{"package": {"ecosystem": e, "name": n}, "version": v} for e, n, v in deps]
    for i in range(0, len(queries), 500):
        batch = {"queries": queries[i : i + 500]}
        results += fetch("https://api.osv.dev/v1/querybatch", batch)["results"]
    hits = [(d, v["id"]) for d, r in zip(deps, results, strict=True) for v in r.get("vulns", [])]
    with ThreadPoolExecutor(8) as pool:
        details = list(pool.map(lambda h: fetch(f"https://api.osv.dev/v1/vulns/{h[1]}"), hits))
    found, seen = [], set()
    for ((ecosystem, name, version), id_), d in zip(hits, details, strict=True):
        ids = {id_, *d.get("aliases", [])}  # the same flaw has a GHSA, a CVE and a PYSEC id
        if d.get("withdrawn") or seen & {(name, version, i) for i in ids}:
            continue
        seen |= {(name, version, i) for i in ids}
        fixed = {
            event["fixed"]
            for a in d.get("affected", [])
            if a.get("package", {}).get("name", "").lower() == name.lower()
            for r in a.get("ranges", [])
            if r.get("type") != "GIT"
            for event in r.get("events", [])
            if "fixed" in event
        }
        found.append(
            {
                "ecosystem": ecosystem,
                "name": name,
                "version": version,
                "id": id_,
                "ids": sorted(ids),
                "summary": d.get("summary") or d.get("details", "")[:120],
                "severity": d.get("database_specific", {}).get("severity", ""),
                "fixed": sorted(fixed),
                "links": [r["url"] for r in d.get("references", []) if r.get("url")],
            }
        )
    return found


def check_dependencies(files: dict[str, str]) -> list[str]:
    accepted, problems = load_exceptions(dt.date.today())
    for a in advisories(sorted(packages(files))):
        if known := accepted.keys() & set(a["ids"]):
            print(f"       accepted: {a['name']} {min(known)} ({accepted[min(known)]})")
        else:
            problems.append(
                f"{a['name']} {a['version']}: {a['id']} {a['summary'][:90]} "
                f"(fixed in {', '.join(a['fixed']) or 'no version yet'})"
            )
    return problems


def check_code(files: dict[str, str]) -> list[str]:
    python = [n for n in files if n.endswith(".py") and (ROOT / n).is_file()]
    if not python:
        return []
    ruff = shutil.which("ruff")
    if not ruff:
        raise FileNotFoundError("ruff is not installed")
    # S310, S603 and S607 flag every URL opened and every program run, safe or not. In tests,
    # assert (S101) and made-up passwords (S105, S106) are normal.
    command = [ruff, "check", "--no-cache", "--select", "S", "--ignore", "S310,S603,S607"]
    command += ["--output-format", "concise", "--quiet"]
    command += [
        "--per-file-ignores",
        ",".join(f"**/tests/**:{r}" for r in ("S101", "S105", "S106")),
    ]
    r = subprocess.run([*command, *python], cwd=ROOT, capture_output=True, text=True, check=False)
    return (r.stdout or r.stderr).strip().splitlines() if r.returncode else []


# ---------- rules ----------
def rules_reviewed() -> bool:
    """True if Claude Code already saw the rules for this exact change (or it is a person)."""
    rules = next(
        (p for d in ("docs", "doc") if (p := ROOT / d / "security-rules.md").exists()), None
    )
    if os.environ.get("CLAUDECODE") != "1" or not rules:
        return True
    change = hashlib.sha256(git("diff", "--cached") + rules.read_bytes()).hexdigest()
    mark = ROOT / git("rev-parse", "--git-path", "security-rules-reviewed").decode().strip()
    if mark.exists() and mark.read_text() == change:
        return True
    mark.write_text(change)
    print(f"\n{rules.read_text(encoding='utf-8')}")
    print("STOPPED: check the staged change against each rule above, fix what breaks one,")
    print("and commit again. The same change passes the second time.")
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Security gate")
    parser.add_argument("--staged", action="store_true", help="only what is about to be committed")
    parser.add_argument("--strict", action="store_true", help="a check that cannot run fails")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    files = read_files(args.staged)
    failed = False
    for name, check in (
        ("secrets", check_secrets),
        ("personal data", check_personal),
        ("dependencies", check_dependencies),
        ("insecure code", check_code),
    ):
        try:
            problems = check(files)
        except (OSError, ValueError, KeyError) as e:
            # Offline or without ruff: a warning on the PC, a failure in CI and in the deploy
            print(f"[{'FAIL' if args.strict else 'skip'}] {name}: could not run ({e})")
            failed |= args.strict
            continue
        print(f"[{'FAIL' if problems else ' ok '}] {name}")
        for p in problems:
            print(f"       {p}")
        failed |= bool(problems)
    if failed or (args.staged and not rules_reviewed()):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
