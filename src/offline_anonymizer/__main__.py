"""Command line of offline-anonymizer.

Before calling an LLM:
    offline-anonymizer hide "text"        show a text (or standard input) with its data hidden
    offline-anonymizer gateway            start the local gateway on http://127.0.0.1:8090
    offline-anonymizer download-model     download GLiNER once, for --names (550 MB)

Documents (PDF, Excel, CSV, text):
    offline-anonymizer pipeline           data/input/ -> data/staging/ -> data/anonymized/
    offline-anonymizer anonymize          only data/input/ -> data/staging/
    offline-anonymizer verify             only data/staging/ -> data/anonymized/
    offline-anonymizer generate           fictitious sample documents -> data/input/

Add -h after a command to see its options.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import sys

from offline_anonymizer.dictionary import add_options

DOCUMENTS = {"pipeline": "pipeline", "anonymize": "anonymize", "verify": "verify", "generate": "samples"}


def _prefilter(args):
    from offline_anonymizer.prefilter import Prefilter

    return Prefilter(args.dictionary, names=args.names or os.getenv("ANONYMIZER_NAMES") == "1")


def hide(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Show a text as an LLM would receive it.")
    ap.add_argument("text", nargs="?", help="default: standard input")
    ap.add_argument("--json", action="store_true", help="also print the mapping (it has the real data)")
    ap.add_argument("--names", action="store_true", help="also look for names with GLiNER")
    add_options(ap)
    args = ap.parse_args(argv)
    hidden = _prefilter(args).hide(args.text if args.text is not None else sys.stdin.read())
    if args.json:
        print(json.dumps({"data": hidden.data, "mapping": hidden.mapping}, ensure_ascii=False, indent=2))
    else:
        print(hidden.data)
    return 0


def gateway(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Local gateway between your program and its LLM provider.")
    ap.add_argument("--host", default="127.0.0.1", help="default: only this computer")
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--names", action="store_true", help="also look for names with GLiNER")
    add_options(ap)
    args = ap.parse_args(argv)
    from offline_anonymizer.gateway import serve

    serve(_prefilter(args), args.host, args.port)
    return 0


def download_model(argv: list[str]) -> int:
    argparse.ArgumentParser(description="Download GLiNER from Hugging Face.").parse_args(argv)
    from offline_anonymizer.names import download

    print(f"GLiNER is in {download()}")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    commands = {"hide": hide, "gateway": gateway, "download-model": download_model}
    if not argv or argv[0] not in commands | DOCUMENTS:
        print(__doc__.strip())
        return 0 if argv and argv[0] in ("-h", "--help") else 2
    command, rest = argv[0], argv[1:]
    sys.argv[0] = f"offline-anonymizer {command}"  # shown as the program name in -h / errors
    try:
        run = commands.get(command) or importlib.import_module(
            f"offline_anonymizer.documents.{DOCUMENTS[command]}").main
        return run(rest)
    except ModuleNotFoundError as e:
        extra = {"hide": "names", "download-model": "names", "gateway": "gateway"}.get(command, "documents")
        print(f"Missing library {e.name}: pip install 'offline-anonymizer[{extra}]'", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
