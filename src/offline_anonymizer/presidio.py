"""Microsoft Presidio's recognizers for data with a fixed format or control digits.

Only the pattern recognizers: they are deterministic and fast. Presidio's own name detection
needs a spaCy language model; names come from rules.yaml, the dictionary and names.py instead.
Its email recognizer is not used either: it downloads a list of domains the first time, and
nothing here may use the network. Emails are in rules.yaml.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from functools import lru_cache

MIN_SCORE = 0.4
TYPES = {
    "PHONE_NUMBER": "TELEFONO",
    "ES_NIF": "DNI",
    "ES_NIE": "NIE",
    "IBAN_CODE": "IBAN",
    "CREDIT_CARD": "TARJETA",
    "IP_ADDRESS": "IP",
}
# Presidio misses "12345678 z" and "12.345.678 - z": found here and checked with the letter.
_DOCUMENT = re.compile(r"\b(?:([XYZ])[\s.-]?)?(\d{1,2}(?:[\s.]?\d{3}){2})[\s.-]{0,3}([A-Z])\b", re.IGNORECASE)
_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"


@lru_cache(maxsize=1)
def _recognizers():
    # Imported on first use: it takes a few seconds
    from presidio_analyzer.predefined_recognizers import (
        CreditCardRecognizer,
        EsNieRecognizer,
        EsNifRecognizer,
        IbanRecognizer,
        IpRecognizer,
        PhoneRecognizer,
    )

    return [EsNifRecognizer(), EsNieRecognizer(), IbanRecognizer(), CreditCardRecognizer(),
            IpRecognizer(), PhoneRecognizer(supported_regions=["ES"])]


def _documents(text: str) -> Iterator[tuple[int, int, str]]:
    for m in _DOCUMENT.finditer(text):
        prefix, digits = (m[1] or "").upper(), re.sub(r"\D", "", m[2])
        if len(digits) != (7 if prefix else 8):
            continue
        number = int(f"{'XYZ'.index(prefix)}{digits}" if prefix else digits)
        if _LETTERS[number % 23] == m[3].upper():
            yield m.start(), m.end(), "NIE" if prefix else "DNI"


@lru_cache(maxsize=1024)  # a conversation is sent whole every time: do not analyse it twice
def find(text: str) -> tuple[tuple[int, int, str], ...]:
    """(start, end, type) of everything found; overlaps are resolved by `pii.detect`."""
    found = [(r.start, r.end, TYPES[r.entity_type])
             for recognizer in _recognizers()
             for r in recognizer.analyze(text, recognizer.supported_entities, None) or []
             if r.score >= MIN_SCORE and r.entity_type in TYPES]
    return tuple(found + list(_documents(text)))
