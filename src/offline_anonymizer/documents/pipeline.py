"""Run the whole pipeline in one go: anonymize, then verify, with a summary.

    data/input/  --anonymize-->  data/staging/  --verify-->  data/anonymized/
                                              |
                                              +-- failures stay in data/staging/ + data/errors.log

Each step is run as its own process (exactly as if launched by hand) and its
output is shown live. At the end a summary tells which files were released,
which were kept in staging and why (from the log, values already masked).

Nothing here sends data anywhere: both steps are offline.

Usage:
    offline-anonymizer pipeline                 # data/input/ -> data/staging/ -> data/anonymized/
    offline-anonymizer pipeline --generate      # first create the fictitious samples in data/input/
    offline-anonymizer pipeline -i in/ -s st/ -o out/ --log st/errors.log
Exit code: 0 if every file was anonymized and passed verification, 1 otherwise.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

from offline_anonymizer.dictionary import add_options
from offline_anonymizer.documents.formats import DATA_DIR

LINE = "=" * 72


def _header(title: str) -> None:
    print(f"\n{LINE}\n{title}\n{LINE}", flush=True)


def _run(command: str, args: list[str]) -> tuple[int, list[str], float]:
    """Run a step in its own process, echo its output live and return (code, lines, seconds)."""
    cmd = [sys.executable, "-X", "utf8", "-m", "offline_anonymizer", command, *args]
    start = time.perf_counter()
    lines: list[str] = []
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, encoding="utf-8", errors="replace") as proc:
        for line in proc.stdout:
            line = line.rstrip("\n")
            lines.append(line)
            print(f"  {line}", flush=True)
    return proc.returncode, lines, time.perf_counter() - start


def _log_problems(log: Path) -> dict[str, list[str]]:
    """{file name: [problems]} from errors.log (values in it are already masked)."""
    if not log.is_file():
        return {}
    problems: dict[str, list[str]] = {}
    current = None
    for line in log.read_text(encoding="utf-8").splitlines():
        if line.startswith("  - ") and current:
            problems[current].append(line[4:])
        elif line and not line.startswith((" ", "Verification run:")):
            current = Path(line).name
            problems[current] = []
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-i", "--input", type=Path, default=DATA_DIR / "input", help="a folder or one file")
    ap.add_argument("-s", "--staging", type=Path, default=DATA_DIR / "staging")
    ap.add_argument("-o", "--output", type=Path, default=DATA_DIR / "anonymized")
    ap.add_argument("--log", type=Path, default=DATA_DIR / "errors.log")
    ap.add_argument("--generate", action="store_true",
                    help="create the fictitious sample documents in the input folder first")
    ap.add_argument("--max-problems", type=int, default=5,
                    help="problems shown per failed file in the summary (all are in the log)")
    add_options(ap)
    ap.add_argument("--names", action="store_true", help="also look for names with GLiNER")
    args = ap.parse_args(argv)
    dictionary = ["--dictionary", str(args.dictionary)] if args.dictionary else []

    total_start = time.perf_counter()
    step, steps = 0, 3 if args.generate else 2

    if args.generate:
        step += 1
        _header(f"[{step}/{steps}] Generating fictitious samples -> {args.input}")
        code, _, secs = _run("generate", ["-o", str(args.input)])
        if code != 0:
            print(f"\nResult: FAILED - sample generation exited with code {code}.")
            return 1
        print(f"  ({secs:.1f}s)")

    step += 1
    _header(f"[{step}/{steps}] Anonymizing {args.input} -> {args.staging}")
    names = ["--names"] if args.names else []
    code, lines, secs = _run("anonymize", ["-i", str(args.input), "-o", str(args.staging),
                                                *dictionary, *names])
    print(f"  ({secs:.1f}s)")
    anonymized = [ln.split(" -> ")[0] for ln in lines if " -> " in ln and "items redacted" in ln]
    skipped = [ln[8:].split(": ")[0] for ln in lines if ln.startswith("SKIPPED ")]
    errored = [ln[8:].split(": ")[0] for ln in lines if ln.startswith("ERROR ")]
    warnings = [ln.strip() for ln in lines if ln.strip().startswith("WARNING:")]
    if not anonymized and not any(args.staging.glob("*")):
        print("\nResult: FAILED - nothing was anonymized, verification not run.")
        if not errored:
            print(f"Check that {args.input} exists and has a supported format, and run again.")
        return 1

    step += 1
    _header(f"[{step}/{steps}] Verifying {args.staging} -> {args.output}")
    v_code, v_lines, v_secs = _run("verify", ["-s", str(args.staging), "-o", str(args.output),
                                                 "--source", str(args.input), "--log", str(args.log),
                                                 *dictionary])
    print(f"  ({v_secs:.1f}s)")
    passed = [m.group(1) for ln in v_lines if (m := re.match(r"OK\s+.+? -> (.+)", ln))]
    failed = [m.group(1) for ln in v_lines if (m := re.match(r"FAIL\s+([^:]+):", ln))]
    problems = _log_problems(args.log) if failed else {}

    _header("Summary")
    print(f"Anonymized:            {len(anonymized)} file(s)")
    print(f"Passed verification:   {len(passed)} file(s) -> {args.output}")
    for name in passed:
        print(f"  OK    {name}")
    print(f"Failed verification:   {len(failed)} file(s), kept in {args.staging}")
    for name in failed:
        found = problems.get(name, [])
        print(f"  FAIL  {name}  ({len(found)} problem(s))")
        for p in found[:args.max_problems]:
            print(f"          - {p}")
        if len(found) > args.max_problems:
            print(f"          ... {len(found) - args.max_problems} more in {args.log.name}")
    if skipped:
        print(f"Skipped (unsupported): {', '.join(skipped)}")
    if errored:
        print(f"Could not be read:     {', '.join(errored)}")
    if warnings:
        print(f"Warnings:              {len(warnings)} (see the anonymize step above)")
    print(f"Time:                  {time.perf_counter() - total_start:.1f}s")

    ok = code == 0 and v_code == 0 and not failed and not errored and not skipped
    if ok:
        print("\nResult: OK - every file is anonymized and verified. Review the output before sharing it.")
        return 0
    print("\nResult: FAILED")
    if failed:
        print(f"  - Fix the detection (rules.yaml or your dictionary) for what {args.log.name} reports,")
        print("    then run this script again. Never edit the files in data/staging/ by hand.")
    if skipped:
        print("  - Some files have a format that is not supported: convert them to PDF first.")
    if errored:
        print("  - Some files could not be read (corrupt, password-protected...): see above.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
