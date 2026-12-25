"""The user's own words: names no rule can guess (a client, a project, a nickname).

A YAML file with two lists:

    hide:
      - {type: EMPRESA, words: [Acme, Acme Norte]}   # all of them are the same company
      - {type: PROYECTO, words: [Fénix]}             # any type name is valid
    ignore: [Mercedes]                               # never hide this word

Case and accents do not matter, and only whole words match. The file holds real names: it
stays on the user's computer and is never committed (.gitignore and the pre-commit hook).
"""
from __future__ import annotations

import argparse
import os
import re
import unicodedata
from pathlib import Path

import yaml

ENV = "ANONYMIZER_DICTIONARY"
_TYPE = re.compile(r"[A-Z]+(_[A-Z]+)*")


def fold(text: str) -> str:
    """Lower case without accents. Same length as `text`, so that positions stay valid."""
    return "".join(unicodedata.normalize("NFD", c)[0].lower()[0] for c in text)


def _word(value) -> str:
    """As `pii.detect` reads the texts: with each accent in the same character as its letter."""
    return fold(unicodedata.normalize("NFC", str(value).strip()))


class Dictionary:
    def __init__(self, hide: list[dict] | None = None, ignore: list[str] | None = None):
        self._entries: dict[str, tuple[str, str]] = {}  # folded word -> (type, main word)
        for entry in hide or []:
            kind = str(entry.get("type", "")).upper()
            words = [str(w).strip() for w in entry.get("words") or [] if str(w).strip()]
            if not _TYPE.fullmatch(kind) or not words:
                raise ValueError("dictionary: every entry of `hide` needs a type (letters and _) and words")
            for word in words:
                self._entries.setdefault(_word(word), (kind, words[0]))
        self._ignored = {_word(w) for w in ignore or []}
        longest_first = sorted(self._entries, key=len, reverse=True)
        self._pattern = re.compile(
            r"(?<!\w)(?:" + "|".join(map(re.escape, longest_first)) + r")(?!\w)") if longest_first else None

    @classmethod
    def load(cls, path: str | Path | None = None) -> Dictionary:
        """From `path` or $ANONYMIZER_DICTIONARY. A file that is missing or wrong is an error:
        going on without it would let the user's words through."""
        path = path or os.getenv(ENV)
        if not path:
            return cls()
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        if not isinstance(data, dict) or set(data) - {"hide", "ignore"}:
            raise ValueError("dictionary: only `hide` and `ignore` are allowed")
        return cls(data.get("hide"), data.get("ignore"))

    def find(self, text: str) -> list[tuple[int, int, str, str]]:
        """(start, end, type, main word of its entry)."""
        if not self._pattern:
            return []
        return [(m.start(), m.end(), *self._entries[m.group()]) for m in self._pattern.finditer(fold(text))]

    def ignores(self, value: str) -> bool:
        return bool(self._ignored) and _word(value) in self._ignored


def add_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--dictionary", type=Path, default=None,
                        help=f"your own words to hide or ignore (default: ${ENV})")
