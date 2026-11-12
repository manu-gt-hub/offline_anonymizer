"""Single entry point for the offline anonymizer.

    python run.py pipeline [--generate]   # data/input/ -> data/staging/ -> data/anonymized/
    python run.py anonymize               # data/input/ -> data/staging/
    python run.py verify                  # data/staging/ -> data/anonymized/ or data/errors.log
    python run.py generate                # fictitious sample documents -> data/input/

Add -h after a command to see its options (e.g. python run.py verify -h).
"""
from __future__ import annotations

import importlib
import sys

COMMANDS = {
    "pipeline": "anonymizer.pipeline",
    "anonymize": "anonymizer.anonymize",
    "verify": "anonymizer.verify",
    "generate": "tools.generate_contracts",
}


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in COMMANDS:
        print(__doc__.strip())
        return 0 if argv and argv[0] in ("-h", "--help") else 2
    command, rest = argv[0], argv[1:]
    sys.argv[0] = f"run.py {command}"  # shown as the program name in -h / errors
    return importlib.import_module(COMMANDS[command]).main(rest)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
