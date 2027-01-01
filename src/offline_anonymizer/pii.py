"""Personal data detection, shared by the documents pipeline and the LLM prefilter.

`detect()` merges four sources and resolves the overlaps:
  1. rules.yaml: regular expressions, word lists and spreadsheet header keywords
  2. presidio.py: Presidio's recognizers that check format and control digits
  3. dictionary.py: the user's own words (always hidden, or never hidden)
  4. names.py: GLiNER, a local model that finds names. Optional and off by default

Nothing here makes a network call.
"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path

import yaml

from offline_anonymizer import presidio
from offline_anonymizer.characters import compose, readings
from offline_anonymizer.dictionary import Dictionary
from offline_anonymizer.people import People, fold, is_listed, is_word, loose

RULES_PATH = Path(__file__).with_name("rules.yaml")
# Labels written in place of sensitive data, e.g. [PERSONA_1].
LABEL_RE = re.compile(r"^\[[A-Z_]+_\d+\]$")
LABEL_ANYWHERE = re.compile(r"\[[A-Z_]+_\d+\]")
# Written by `pdf_page_text` where a line jumps to another column. It is two characters, so that a
# number does not go on with the one of the next column, and names do not cross it (GAP in rules.yaml)
COLUMN = " \u2003"
# Before a paragraph that is read again on its own: nothing goes on across it
PARAGRAPH = "\n\u00b6\n"
# Finds (start, end, type) in a text, in addition to the patterns of rules.yaml
Detector = Callable[[str], Iterable[tuple[int, int, str]]]


@dataclass
class Match:
    kind: str
    value: str
    start: int
    end: int
    key: str           # canonical value, used to assign a stable label
    prio: int = 0      # lower wins when two matches overlap
    known: bool = False  # True if it comes from a value already detected elsewhere
    main: str = ""       # main word of its entry, if it comes from the user's dictionary


_DNI_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"


def _is_dni(value: str) -> bool:
    """A DNI or NIE with its right letter. A date is not one, whatever follows it."""
    plain = re.sub(r"[\W_]", "", value).upper()
    if re.match(r"\d{1,2}[.-]\d{1,2}[.-]\d{4}|\d{4}[.-]\d{2}[.-]\d{2}", value):
        return False
    digits = plain[:-1].translate(str.maketrans("XYZ", "012"))
    return len(digits) == 8 and digits.isdecimal() and _DNI_LETTERS[int(digits) % 23] == plain[-1]


def _is_iban(value: str) -> bool:
    plain = re.sub(r"[\W_]", "", value).upper()
    return int("".join(str(int(c, 36)) for c in plain[4:] + plain[:4])) % 97 == 1


CHECKS: dict[str, Callable[[str], bool]] = {"dni": _is_dni, "iban": _is_iban}


class Checked:
    """A pattern of rules.yaml with `check`: only the matches with the right control digits. That is
    why it can be looser than the others."""

    def __init__(self, pattern: re.Pattern, check: str):
        self._pattern, self._valid = pattern, CHECKS[check]
        self.groupindex = pattern.groupindex

    def finditer(self, text: str) -> Iterable[re.Match]:
        return (m for m in self._pattern.finditer(text) if self._valid(m.group()))


@dataclass
class Known:
    """A value detected once that must be searched literally everywhere."""
    pattern: re.Pattern
    kind: str
    key: str


@dataclass
class Rules:
    patterns: list[tuple[str, re.Pattern | People | Checked, int]]  # (type, regex, priority)
    type_priority: dict[str, int]                      # best priority of each type
    propagate: set[str]
    name_part_min_length: int
    excel_columns: list[tuple[str, re.Pattern, int]]  # (type, keyword regex, keyword length)
    content_detection: bool
    content_min_ratio: float
    content_min_values: int
    pdf_remove_images: bool
    min_value_length: int
    types: set[str] = field(default_factory=set)
    disabled: set[str] = field(default_factory=set)
    detectors: list[Detector] = field(default_factory=lambda: [presidio.find])
    dictionary: Dictionary = field(default_factory=Dictionary)


# ---------------------------------------------------------------------------
# Configuration loading
# ---------------------------------------------------------------------------
def _expand(template: str, defs: dict[str, str]) -> str:
    """Replace {{NAME}} placeholders (recursively) with their definitions."""
    for _ in range(10):
        new = re.sub(r"\{\{(\w+)\}\}", lambda m: defs[m.group(1)], template)
        if new == template:
            return new
        template = new
    raise ValueError(f"Placeholder recursion too deep in: {template[:80]}")


def normalize(value) -> str:
    return re.sub(r"\s+", " ", compose(value)).strip().upper()


def strip_accents(value) -> str:
    text = unicodedata.normalize("NFKD", str(value))
    return "".join(c for c in text if not unicodedata.combining(c))


def normalize_header(value) -> str:
    """Lowercase, strip accents and punctuation: 'Nº Teléfono' -> 'n telefono'."""
    return re.sub(r"[^a-z0-9]+", " ", strip_accents(value).lower()).strip()


def load_rules(path: Path = RULES_PATH, *, dictionary: Dictionary | None = None,
               for_llm: bool = False) -> Rules:
    """`for_llm` leaves visible the types in `llm.keep`: a model needs them to answer well."""
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    disabled = {t.upper() for t in cfg.get("disabled_types") or []}
    if for_llm:
        disabled |= {t.upper() for t in (cfg.get("llm") or {}).get("keep") or []}

    defs: dict[str, str] = {}
    for name, value in (cfg.get("definitions") or {}).items():
        defs[name] = "|".join(value) if isinstance(value, list) else str(value)
    for name, words in (cfg.get("gazetteers") or {}).items():
        words = sorted({str(w) for w in words}, key=len, reverse=True)  # longest first
        defs[name] = "|".join(re.escape(w) for w in words)
        # {{NAME_UPPER}}: the same list in capitals, for text written in upper case.
        defs[f"{name}_UPPER"] = "|".join(re.escape(w.upper()) for w in words)

    patterns: list[tuple[str, re.Pattern | People | Checked, int]] = []
    type_priority: dict[str, int] = {}
    for i, entry in enumerate(cfg["patterns"]):
        kind = entry["type"].upper()
        type_priority.setdefault(kind, i)
        if kind in disabled:
            continue
        try:
            if entry.get("finder") == "people":
                pattern = People()
            else:
                pattern = re.compile(_expand(entry["regex"], defs))
                if check := entry.get("check"):
                    pattern = Checked(pattern, check)
            patterns.append((kind, pattern, i))
        except re.error as exc:
            raise ValueError(f"Invalid regex for {kind} (pattern #{i + 1}): {exc}") from exc

    excel_columns = []
    for kind, keywords in (cfg.get("excel_columns") or {}).items():
        kind = kind.upper()
        type_priority.setdefault(kind, 10_000)
        if kind in disabled:
            continue
        for kw in keywords:
            norm = normalize_header(kw)
            excel_columns.append((kind, re.compile(rf"\b{re.escape(norm)}\b"), len(norm)))

    content = cfg.get("excel_content_detection") or {}
    return Rules(
        patterns=patterns,
        type_priority=type_priority,
        propagate={t.upper() for t in cfg.get("propagate") or []} - disabled,
        name_part_min_length=int(cfg.get("name_part_min_length", 4)),
        excel_columns=excel_columns,
        content_detection=bool(content.get("enabled", True)),
        content_min_ratio=float(content.get("min_ratio", 0.6)),
        content_min_values=int(content.get("min_values", 2)),
        pdf_remove_images=bool((cfg.get("pdf") or {}).get("remove_images", True)),
        min_value_length=int((cfg.get("verification") or {}).get("min_value_length", 4)),
        types={k for k, _, _ in patterns} | {k for k, _, _ in excel_columns},
        disabled=disabled,
        dictionary=dictionary or Dictionary(),
    )


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------
def detect(text: str, rules: Rules, known: list[Known] | None = None) -> list[Match]:
    """Return non-overlapping sensitive spans found in `text`. The positions are those of `text`;
    the values are composed (see `characters.compose`)."""
    found: list[Match] = []
    ways = readings(text)
    for composed, positions in ways:
        matches = _detect(composed, rules, known)
        for m in matches if positions else []:
            m.start, m.end = positions[m.start][0], positions[m.end - 1][1]
        found += matches
    return found if len(ways) == 1 else _joined(text, found)


def _joined(text: str, found: list[Match]) -> list[Match]:
    """What two readings of a text found. Matches that overlap become one that covers them all."""
    out: list[Match] = []
    for m in sorted(found, key=lambda m: (m.start, -m.end)):
        if out and m.start < out[-1].end:
            last = out[-1]
            longest = last if last.end - last.start >= m.end - m.start else m
            start, end = last.start, max(last.end, m.end)
            if (start, end) != (longest.start, longest.end):
                value = compose(text[start:end])
                longest = replace(longest, value=value, start=start, end=end)
            out[-1] = longest
        else:
            out.append(m)
    return out


def _detect(text: str, rules: Rules, known: list[Known] | None) -> list[Match]:
    candidates: list[Match] = []
    # Known values (already detected elsewhere in the file) take the best
    # priority of their type and go first, so on ties they win (stable sort):
    # a surname such as "Martínez" keeps the label of the full name.
    for k in known or []:
        prio = rules.type_priority.get(k.kind, 10_000)
        for m in k.pattern.finditer(text):
            candidates.append(Match(k.kind, m.group(0), m.start(), m.end(), k.key, prio, known=True))
    for kind, pattern, prio in rules.patterns:
        for m in pattern.finditer(text):
            # Use the first named group that matched ("v", "v2", ...) or the whole match.
            groups = [g for g in pattern.groupindex if m.group(g) is not None]
            g = groups[0] if groups else 0
            value = m.group(g)
            candidates.append(Match(kind, value, m.start(g), m.end(g), normalize(value), prio))
    labels = [m.span() for m in LABEL_ANYWHERE.finditer(text)]
    for find in rules.detectors:
        for start, end, kind in find(text):
            # A label such as [PERSONA_1] is already anonymized: a model may take it for a name.
            if kind not in rules.disabled and all(end <= a or start >= b for a, b in labels):
                value = text[start:end]
                prio = rules.type_priority.get(kind, 10_000)
                candidates.append(Match(kind, value, start, end, normalize(value), prio))
    candidates = [c for c in candidates if not rules.dictionary.ignores(c.value)]
    # The user's own words win over everything, except inside an email address or a URL, which
    # is hidden whole. They ignore `disabled_types`: the user asked for them by name.
    whole = [c for c in candidates if c.kind in ("EMAIL", "URL")]
    for start, end, kind, name in rules.dictionary.find(text):
        if not any(c.start <= start and end <= c.end for c in whole):
            candidates.append(Match(kind, text[start:end], start, end, normalize(name), -1,
                                    known=True, main=name))

    return [m for group in _groups(candidates) for m in _resolve(text, group, rules)]


def _groups(candidates: list[Match]) -> list[list[Match]]:
    """Matches that overlap, together. Only they compete, so a long text takes time in
    proportion to its length."""
    groups: list[list[Match]] = []
    limit = -1
    for c in sorted(candidates, key=lambda c: c.start):  # stable: ties keep their order
        if c.start >= limit:
            groups.append([])
        groups[-1].append(c)
        limit = max(limit, c.end)
    order = {id(c): i for i, c in enumerate(candidates)}
    return [sorted(g, key=lambda c: order[id(c)]) for g in groups]


def _resolve(text: str, candidates: list[Match], rules: Rules) -> list[Match]:
    """Choose the matches that stay among some that overlap."""
    # A match strictly inside a longer match of the same type is dropped, so
    # "M. J. Sánchez Pérez" is hidden whole instead of leaving "M. J." behind.
    # The longer match inherits the key of a known value it contains, so it
    # keeps the label of that person. A longer match that will lose against a
    # higher-priority match of another type does not hide the shorter one
    # ("gerente de Transportes García": the company wins, "gerente" stays).
    def beaten(d: Match) -> bool:
        return any(o.kind != d.kind and o.prio < d.prio and o.start < d.end and d.start < o.end
                   for o in candidates)

    longer: list[Match] = []
    for c in candidates:
        outer = next((d for d in candidates if d is not c and d.kind == c.kind
                      and d.start <= c.start and d.end >= c.end
                      and (d.end - d.start) > (c.end - c.start) and not beaten(d)), None)
        if outer is None:
            longer.append(c)
        elif c.known and not outer.known and (c.kind != "PERSONA" or same_person(outer.value, c.key)):
            outer.key, outer.known = c.key, True
    candidates = longer

    # Resolve overlaps: pattern priority first, then the longest match.
    candidates.sort(key=lambda c: (c.prio, -(c.end - c.start)))
    selected: list[Match] = []
    for c in candidates:
        if c.value.strip() and all(c.end <= s.start or c.start >= s.end for s in selected):
            selected.append(c)
    # A name that lost an overlap may stick out of the winner: what sticks out is hidden too.
    for c in [c for c in candidates if c.kind == "PERSONA"]:
        start, end = c.start, c.end
        for s in selected:
            if s.start <= start < s.end:
                start = s.end
            if s.start < end <= s.end:
                end = s.start
        rest = text[start:end]
        start, end = start + len(rest) - len(rest.lstrip()), end - len(rest) + len(rest.rstrip())
        if end - start >= rules.name_part_min_length and all(end <= s.start or start >= s.end
                                                             for s in selected):
            value = text[start:end]
            selected.append(Match(c.kind, value, start, end, normalize(value), c.prio))
    return sorted(selected, key=lambda c: c.start)


NAME_LINKS = {"DE", "DEL", "LA", "LAS", "LOS", "Y"}


def _name_tokens(value: str) -> tuple[set[str], list[str]]:
    """(name words, initials) of a person mention: 'M. J. Sánchez' ->
    ({'SANCHEZ'}, ['M', 'J'])."""
    names, initials = set(), []
    for tok in re.findall(r"[^\W\d_]+\.?", fold(compose(value)).upper()):
        word = tok.rstrip(".")
        if len(word) == 1:
            initials.append(word)
        elif word not in NAME_LINKS:
            names.add(word)
    return names, initials


def same_person(mention: str, person_key: str) -> bool:
    """True if `mention` can only be a shorter form of `person_key`: all its
    names belong to the person and its initials match some of their names
    ('J. Ortega' and 'Javier Ortega Ruiz'; but not 'Pedro Martínez' and
    'Laura Martínez Gómez')."""
    names, initials = _name_tokens(mention)
    person, _ = _name_tokens(person_key)
    return bool(names) and names <= person and all(any(p[0] == i for p in person) for i in initials)


def _in_lower_case(parts: list[str], i: int) -> re.Pattern:
    """The word `i` of a name as it is written in a chat ("ferrandiz"), with the words of the name that
    go with it ("eudald ferrandiz"), which alone could be ordinary ones. Not inside an address of
    the web, an email or a path, which are hidden whole."""
    before = after = ""
    for p in parts[:i]:
        before = rf"(?:{before}{loose(p)}[\s-])?"
    for p in reversed(parts[i + 1:]):
        after = rf"(?:[\s-]{loose(p)}{after})?"
    return re.compile(rf"(?<![\w@/._-]){before}{loose(parts[i])}{after}(?![\w@/_-]|\.\w)", re.IGNORECASE)


def build_known(matches: list[Match], rules: Rules) -> list[Known]:
    """Turn detected values of propagated types into literal patterns."""
    known: dict[tuple[str, str], Known] = {}
    # Longest person mentions first: a shorter mention of the same person
    # ("J. Ortega") is mapped to the full name ("Javier Ortega Ruiz").
    matches = sorted(matches, key=lambda m: -len(_name_tokens(m.value)[0]) if m.kind == "PERSONA" else 0)
    persons: list[str] = []
    for m in matches:
        if m.kind not in rules.propagate or not m.key.strip():
            continue
        key = m.key
        if m.kind == "PERSONA":
            key = next((p for p in persons if same_person(m.value, p)), None) or key
            if key == m.key and key not in persons:
                persons.append(key)
        tokens = m.key.split()
        # A whole name, also without its accents
        words = map(loose if m.kind == "PERSONA" and len(tokens) > 1 else re.escape, tokens)
        full = r"(?<!\w)" + r"\s+".join(words) + r"(?!\w)"
        known.setdefault((m.kind, m.key), Known(re.compile(full, re.IGNORECASE), m.kind, key))
        if m.kind == "PERSONA":
            parts = [p for p in re.split(r"[\s-]+", compose(m.value)) if p]
            for i, part in enumerate(parts):
                if len(part) >= rules.name_part_min_length and part[0].isupper():
                    # Case-sensitive: only capitalized mentions of the name/surname
                    # ("Laura") and its all-caps form ("LAURA", signatures/headers).
                    # With any accents, unless it is also a word: "Tomas" may not be "Tomás"
                    for variant in {part[0] + part[1:].lower(), part.upper()}:
                        regex = re.escape(variant) if is_word(part) else "".join(
                            loose(c, upper=c.isupper()) for c in variant)
                        pat = re.compile(rf"(?<!\w){regex}(?!\w)")
                        known.setdefault((m.kind, "part:" + regex), Known(pat, m.kind, key))
                    if is_listed(part) and not is_word(part):
                        known.setdefault((m.kind, "lower:" + loose(part)),
                                         Known(_in_lower_case(parts, i), m.kind, key))
                    if len(part) >= 6 and part.isalpha():
                        # With spaces inside: "Mari Sol", "Q u i n t a n i l l a"
                        first, rest = re.escape(part[0].upper()), "".join(rf"\s?(?i:{c})" for c in part[1:])
                        pat = re.compile(rf"(?<!\w)(?!{first}(?i:{part[1:]})(?!\w)){first}{rest}(?!\w)")
                        known.setdefault((m.kind, "spaced:" + part.upper()), Known(pat, m.kind, key))
    # Longest literals first so full names win over single surnames.
    return sorted(known.values(), key=lambda k: -len(k.pattern.pattern))


# ---------------------------------------------------------------------------
# Labelling
# ---------------------------------------------------------------------------
class Labeler:
    """Assigns stable labels: the same (type, value) always gets the same label."""

    def __init__(self):
        self.labels: dict[tuple[str, str], str] = {}
        self.counters: Counter = Counter()
        self.summary: Counter = Counter()

    def label(self, kind: str, key: str) -> str:
        if (kind, key) not in self.labels:
            self.counters[kind] += 1
            self.labels[(kind, key)] = f"[{kind}_{self.counters[kind]}]"
        self.summary[kind] += 1
        return self.labels[(kind, key)]


def anonymize_text(text: str, rules: Rules, known: list[Known], labeler: Labeler) -> str:
    """Replace every sensitive span in a plain string with its label."""
    out = text
    for m in reversed(detect(text, rules, known)):
        out = out[:m.start] + labeler.label(m.kind, m.key) + out[m.end:]
    return out


def mask(value) -> str:
    """Partially mask a value for logs, so errors.log does not leak data."""
    value = str(value)
    if len(value) <= 4:
        return "*" * len(value)
    return value[:2] + "*" * (len(value) - 4) + value[-2:]


# ---------------------------------------------------------------------------
# PDF helpers
# ---------------------------------------------------------------------------
@dataclass
class Glyph:
    """A letter of a slanted word. Its box also covers what is around: see `anonymize`."""
    box: tuple[float, float, float, float]
    origin: tuple[float, float]
    direction: tuple[float, float]


def _turned_lines(page) -> dict[tuple[int, int], list[list[Glyph]]]:
    """(block, line) of the text that is not written from left to right. If it is slanted, with
    the letters of each of its words."""
    import pymupdf

    turned: dict[tuple[int, int], list[list[Glyph]]] = {}
    flags = pymupdf.TEXTFLAGS_WORDS
    for b in page.get_text("dict", flags=flags)["blocks"]:
        for n, line in enumerate(b.get("lines", [])):
            if line["dir"][0] < 0.9995:  # about two degrees
                turned[b["number"], n] = []
    if any(min(map(abs, line["dir"])) > 0.03 for b in page.get_text("dict", flags=flags)["blocks"]
           for line in b.get("lines", [])):
        for b in page.get_text("rawdict", flags=flags)["blocks"]:
            for n, line in enumerate(b.get("lines", [])):
                if min(map(abs, line["dir"])) <= 0.03:
                    continue
                words: list[list[Glyph]] = [[]]
                for c in (c for span in line["spans"] for c in span["chars"]):
                    if c["c"].isspace():
                        words.append([])
                    else:
                        words[-1].append(Glyph(c["bbox"], c["origin"], line["dir"]))
                turned[b["number"], n] = [w for w in words if w]
    return turned


def _paragraphs(lines: list[list], jumps: list[list[bool]]) -> list[list[list]]:
    """The paragraphs that have another column next to them, each with its lines. Read line by line
    across the page, a value split between two of their lines has the other column in the middle."""
    done, last = [], []  # paragraphs, and those that the next line can go on with
    for line, wide in zip(lines, jumps, strict=True):
        starts = [0, *(i for i, jump in enumerate(wide) if jump), len(line)]
        now = []
        for a, b in zip(starts, starts[1:], strict=False):
            part = line[a:b]
            if not part:
                continue
            height = part[0][3] - part[0][1]
            above = next((p for p in last if abs(p[-1][0][0] - part[0][0]) < height
                          and part[0][1] - p[-1][0][3] < height), None)
            if above is None:
                above = []
                done.append((above, any(wide)))
            elif any(wide):
                done = [(p, beside or p is above) for p, beside in done]
            above.append(part)
            now.append(above)
        last = now
    # A column of a table is not a paragraph: its cells are short and must not be joined
    return [p for p, beside in done if beside and len(p) > 1 and max(map(len, p)) >= 4]


def pdf_page_text(page):
    """Join the page words with single spaces (also across lines, so data split
    over two lines is still detected) and keep each word's offset so text
    positions can be mapped back to page coordinates.

    Returns (text, [(rect, word, start, end, glyphs), ...]). `glyphs` is empty unless the word is
    slanted. The paragraphs of a page with columns come twice: see `_paragraphs`.
    """
    import pymupdf  # local import: only needed for PDFs

    # Rebuild the visual reading order: group words into lines by their
    # vertical centre and sort each line left to right. The PDF content order
    # is not reliable (e.g. labels drawn after redaction are stored at the end
    # of the page but must be read in place).
    raw = sorted(page.get_text("words"), key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    # Vertical and slanted text is read apart, each line in its own order
    turned = _turned_lines(page)
    vertical = [w for w in raw if w[5:7] in turned]
    raw = [w for w in raw if w[5:7] not in turned]
    lines: list[list] = []
    for w in raw:
        centre, height = (w[1] + w[3]) / 2, w[3] - w[1]
        if lines:
            last = lines[-1][0]
            if abs(centre - (last[1] + last[3]) / 2) < max(height, last[3] - last[1]) * 0.5:
                lines[-1].append(w)
                continue
        lines.append([w])
    for line in lines:
        line.sort(key=lambda w: w[0])
    for place in sorted({w[5:7] for w in vertical}):
        lines.append(sorted((w for w in vertical if w[5:7] == place), key=lambda w: w[7]))

    def jumps(line: list) -> list[bool]:
        """Whether there is a wide gap before each word."""
        return [i > 0 and w[0] - line[i - 1][2] > 1.5 * (w[3] - w[1]) for i, w in enumerate(line)]

    words, text, row = [], "", False
    level = lines[:len(lines) - len({w[5:7] for w in vertical})]
    again = _paragraphs(level, [jumps(line) for line in level])
    for line in lines:
        columns = jumps(line)
        if row and any(columns):
            columns[0] = True  # the next row of a table
        row = any(columns)
        # A word split at the end of a line ("Mar-" / "tínez"): its hyphen and the space become
        # invisible characters, so `detect` reads it both as one word and as two
        split = text[-2:-1].isalpha() and text[-1] in "-\u00ad\u2010\u2011" and line[0][4][0].isalpha()
        if split:
            text = text[:-1] + "\u00ad"
        for i, (x0, y0, x1, y1, txt, block, n, order) in enumerate(line):
            if text:
                text += "\u200b" if split and i == 0 else COLUMN if columns[i] else " "
            glyphs = turned.get((block, n)) or []
            words.append((pymupdf.Rect(x0, y0, x1, y1), txt, len(text), len(text) + len(txt),
                          glyphs[order] if order < len(glyphs) else []))
            text += txt
    for paragraph in again:
        text += PARAGRAPH
        for n, line in enumerate(paragraph):
            split = n and re.search(r"[^\W\d_][-\u00ad\u2010\u2011]$", text) and line[0][4][0].isalpha()
            if split:
                text = text[:-1] + "\u00ad"
            for i, (x0, y0, x1, y1, txt, *_) in enumerate(line):
                if n or i:
                    text += "\u200b" if split and i == 0 else " "
                words.append((pymupdf.Rect(x0, y0, x1, y1), txt, len(text), len(text) + len(txt), []))
                text += txt
    return text, words


# Entries of a PDF that say how to show it. The others can keep names: page labels, destinations
# of links, bookmarks, notes of programs...
_CATALOG = {"Type", "Pages", "Version", "PageLayout", "PageMode"}
_PAGES = {"Type", "Parent", "Kids", "Count", "Resources", "MediaBox", "CropBox", "Rotate"}
_PAGE = {"Type", "Parent", "Contents", "Resources", "MediaBox", "CropBox", "Rotate", "UserUnit", "Group"}


def pdf_structure(doc) -> list[tuple[int, set[str]]]:
    """(xref, entries it may have) of the catalog, the page tree and every page."""
    tree = [(xref, _PAGES) for xref in range(1, doc.xref_length())
            if doc.xref_get_key(xref, "Type")[1] == "/Pages"]
    return [(doc.pdf_catalog(), _CATALOG), *tree, *[(page.xref, _PAGE) for page in doc]]


def is_image_only_page(page) -> bool:
    """True for scanned pages: images but no extractable text (OCR would be needed)."""
    return not page.get_text("text").strip() and bool(page.get_images(full=True))


# ---------------------------------------------------------------------------
# Tabular helpers (Excel / CSV)
# ---------------------------------------------------------------------------
def classify_header(header, rules: Rules) -> str | None:
    """Sensitive type of a column from its header, or None."""
    if header is None:
        return None
    h = normalize_header(LABEL_ANYWHERE.sub(" ", str(header)))
    best: tuple[int, str] | None = None
    for kind, kw_re, length in rules.excel_columns:
        if kw_re.search(h) and (best is None or length > best[0]):
            best = (length, kind)
    return best[1] if best else None


def classify_by_content(values: list, rules: Rules) -> str | None:
    """Sensitive type of a column from its values: if most values are entirely
    one kind of data (all DNIs, all phone numbers, all full names...), the
    whole column is treated as sensitive even if its header is unknown."""
    texts = [str(v).strip() for v in values
             if v not in (None, "") and not isinstance(v, (dt.date, dt.datetime, bool))]
    texts = [t for t in texts if not LABEL_RE.match(t)]
    if len(texts) < rules.content_min_values:
        return None
    votes: Counter = Counter()
    for t in texts:
        for m in detect(t, rules):
            if (m.end - m.start) >= 0.8 * len(t):   # the value is essentially one item
                votes[m.kind] += 1
                break
    if not votes:
        return None
    kind, n = votes.most_common(1)[0]
    return kind if n >= rules.content_min_ratio * len(texts) else None


def find_header_row(ws, max_scan: int = 10) -> int | None:
    """First row (within the first rows) with at least two text cells."""
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, max_scan)):
        if sum(isinstance(c.value, str) and c.value.strip() != "" for c in row) >= 2:
            return row[0].row
    return None


@dataclass
class Table:
    header: int                # row
    cols: dict[int, str]       # sensitive columns from the next row on: {column: type}
    above: dict[int, str]      # those of the previous table
    names: list[int]           # columns with parts of one name


class Layout:
    """The tables of a worksheet and which of their cells are sensitive for being where they are.

    A column is sensitive if its header matches `excel_columns` or, failing that, if its contents
    are mostly one sensitive type. A sheet can have several tables, one under another. What a
    table made sensitive stays so further down: taking a row of data for a new header can hide
    too much, but it never shows more."""

    def __init__(self, ws, rules: Rules):
        self._rules = rules
        self._tables: list[Table] = []
        rows = [[None if v == "" else v for v in row] for row in ws.iter_rows(values_only=True)]
        first = find_header_row(ws)
        headers = [first] if first else []
        headers += [n for n in range((first or 0) + 1, len(rows) + 1) if self._is_header(rows, n)]
        for header, end in zip(headers, [*headers[1:], len(rows) + 1], strict=True):
            new = {}
            for i, value in enumerate(rows[header - 1]):
                kind = classify_header(value, rules)
                if kind is None and rules.content_detection:
                    kind = (classify_by_content([r[i] for r in rows[header:end - 1]], rules)
                            or classify_by_content([r[i] for r in rows[header:]], rules))
                if kind:
                    new[i + 1] = kind
            above = self._tables[-1].cols if self._tables else {}
            if new or header == first:
                self._tables.append(Table(header, above | new, above, name_part_columns(ws, header, new)))
        self._exact = {(t.header, i + 1) for t in self._tables
                       for i, value in enumerate(rows[t.header - 1]) if self._is_keyword(value)}

    def _is_keyword(self, value) -> bool:
        return isinstance(value, str) and any(
            keyword.fullmatch(normalize_header(value)) for _, keyword, _ in self._rules.excel_columns)

    def _is_header(self, rows: list[list], n: int) -> bool:
        """Short texts only, and either there is a gap or a title above, or they are clear headers."""
        values = [v for v in rows[n - 1] if v is not None]
        if len(values) < 2 or not all(isinstance(v, str) and len(v) <= 40 for v in values):
            return False
        above = [v for v in rows[n - 2] if v is not None] if n > 1 else []
        return len(above) <= 1 or sum(map(self._is_keyword, values)) >= 2

    def _table(self, row: int) -> Table | None:
        return next((t for t in reversed(self._tables) if t.header <= row), None)

    def kind(self, cell) -> str | None:
        """The type of a cell that has to be hidden whole, or None."""
        table = self._table(cell.row)
        if table is None:
            return None
        if cell.row == table.header:
            return None if (cell.row, cell.column) in self._exact else table.above.get(cell.column)
        return table.cols.get(cell.column)

    def name_columns(self, row: int) -> list[int]:
        table = self._table(row)
        return table.names if table and row > table.header else []


def name_part_columns(ws, header_row: int | None, cols: dict[int, str]) -> list[int]:
    """PERSONA columns that hold parts of one name ("Nombre", "Apellidos",
    "Primer apellido"...). Their values in a row form a single person."""
    if header_row is None:
        return []
    parts = []
    for col, kind in sorted(cols.items()):
        h = normalize_header(ws.cell(header_row, col).value)
        if kind == "PERSONA" and re.search(r"\b(nombre|apellidos?)\b", h) and "completo" not in h:
            parts.append(col)
    return parts if len(parts) >= 2 else []
