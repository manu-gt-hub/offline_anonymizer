"""Two texts that look the same can be written with different characters, and then no rule
matches: "í" as an "i" and an accent, as Macs do, or an invisible character inside a value.
Texts are read without those differences, and the positions are given back in the original."""
from __future__ import annotations

import re
import unicodedata

# They take no space on the screen: soft hyphen, zero-width characters, writing direction...
INVISIBLE = re.compile("[\u00ad\u034f\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064"
                       "\u2066-\u206f\ufe00-\ufe0f\ufeff\U000e0000-\U000e007f]")


# Cyrillic and Greek letters that look like a Latin one, and full-width characters
_TWINS = str.maketrans(
    "АВЕЅІЈКМНОРСТУХԚԜавеѕіјкмнорстухԛԝһԁɡΑΒΕΖΗΙΚΜΝΟΡΤΥΧαικνορυχ",
    "ABESIJKMHOPCTYXQWabesijkmhopctyxqwhdgABEZHIKMNOPTYXaikvopux")
_WIDE = {c: c - 0xFEE0 for c in range(0xFF01, 0xFF5F)}
_WORD = re.compile(r"[^\W\d_]+")


def _same_alphabet(text: str) -> str:
    """"Веnito", with the first two letters in Cyrillic, looks like "Benito" and is read like it.
    Only in a word that also has Latin letters: a text in Russian stays as it is. Same length."""
    if text.isascii():
        return text

    def latin(m: re.Match) -> str:
        word = m.group()
        return word.translate(_TWINS) if not word.isascii() and re.search("[A-Za-z]", word) else word

    return _WORD.sub(latin, text.translate(_WIDE))


def compose(value) -> str:
    """With each accent in the same character as its letter (NFC), as the rules are written, in one
    alphabet and without invisible characters."""
    return unicodedata.normalize("NFC", INVISIBLE.sub("", _same_alphabet(str(value))))


def readings(text: str) -> list[tuple[str, list[tuple[int, int]] | None]]:
    """The ways to read `text`, each with where its characters were in `text` (None: in the same
    place). There are two if it has invisible characters: they can be inside a word
    ("Mar|tínez") or be all that separates two ("Laura|Martínez")."""
    text = _same_alphabet(text)
    if INVISIBLE.search(text):
        return [_reading(text, invisible) for invisible in ("", " ")]
    return [(text, None) if unicodedata.is_normalized("NFC", text) else _reading(text, "")]


def _reading(text: str, invisible: str) -> tuple[str, list[tuple[int, int]]]:
    parts: list[str] = []
    positions: list[tuple[int, int]] = []
    letter, start, end = "", 0, 0
    for i, c in enumerate(text):
        if INVISIBLE.match(c):
            if not invisible or i and INVISIBLE.match(text[i - 1]):
                continue  # several together separate words only once
            c = invisible
        if letter and unicodedata.combining(c):
            letter, end = letter + c, i + 1
            continue
        parts.append(unicodedata.normalize("NFC", letter))
        positions += [(start, end)] * len(parts[-1])
        letter, start, end = c, i, i + 1
    parts.append(unicodedata.normalize("NFC", letter))
    positions += [(start, end)] * len(parts[-1])
    return "".join(parts), positions
