"""Names of people found with long word lists (names.txt), instead of the regexes of rules.yaml.

A regex with thousands of alternatives is slow, so here the text is read word by word. It is used
as one more pattern: rules.yaml says where, with `finder: people`, and so its priority.

A word on the lists is not enough on its own, because many names are also words ("rosa", "pilar",
"campos"). What counts is what goes with it: see `People._found`.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

NAMES_PATH = Path(__file__).with_name("names.txt")
# Letters that do not come apart from their stroke
_STROKES = str.maketrans("łŁđĐøØıİ", "lLdDoOiI")
# "Mª", "M.ª" (María), an initial ("Q."), or a word that may have hyphens or an apostrophe
_TOKEN = re.compile(r"[^\W\d_]\.?ª|[^\W\d_]\.(?![^\W\d_]{2})|[^\W\d_]+(?:['’-][^\W\d_]+)*")
_LINKS = frozenset("de del la las los y i e da do dos das di van von der den el al ben bin le du".split())
_SAINTS = frozenset(("san", "santa", "santo"))  # they start the name of a place or a hospital
_AND = frozenset("y i e".split())
# Capitalized words next to a name in a form or a letter, which are not part of it
_NEVER = frozenset("""
don dona sr sra srta senor senora senorita doctor doctora dr dra fdo firmado firma recibi domicilio
direccion centro grupo categoria empresa trabajador trabajadora periodo puesto cargo telefono movil
email correo fecha nombre apellidos apellido dni nie nif cif iban antiguedad concepto observaciones
importe total titular cuenta numero referencia expediente pasaporte edad nacionalidad provincia
localidad municipio poblacion codigo pais sexo estado calle avenida plaza paseo camino carretera
hospital colegio banco universidad instituto escuela hotel ley real decreto articulo boletin oficial
en el la los las un una con por para si no su sus mi tu yo que como cuando donde este esta estos estas
hoy ayer manana tambien pero asi se lo le al del de y o a e
""".split())
_VERBS = frozenset(("cesar", "barbara", "mauricio"))  # "sin cesar": names only with a capital letter
# Before a first name in lower case: "hablé con saturnino", "soy eulogio"
_BEFORE = frozenset("con a de para por soy llamo llama llamas".split())
# Endings that only surnames have
_ENDING = re.compile(r"\w{2}(?:enko|ovich|evich|ovic|evic|owski|ewski|owska|ewska|wicz|czyk|shvili|sson|oglu"
                     r"|etxea|etxeberri|goiti|goitia)")
MAX_WORDS = 6


def fold(word: str) -> str:
    """Lower case without accents."""
    parts = unicodedata.normalize("NFD", word.translate(_STROKES))
    return "".join(c for c in parts if not unicodedata.combining(c)).lower()


@lru_cache(maxsize=1)
def _lists() -> dict[str, frozenset[str]]:
    lists: dict[str, list[str]] = {}
    for line in NAMES_PATH.read_text(encoding="utf-8").splitlines():
        if title := re.match(r"\[(\w+)\]", line):
            current = lists.setdefault(title[1], [])
        elif line and not line.startswith("#"):
            current += line.split()
    return {title: frozenset(words) for title, words in lists.items()}


def is_word(name: str) -> bool:
    """Also an ordinary word, at least in lower case: "marcos", "nieves"."""
    return fold(name) in _lists()["also_words"] or fold(name) in _lists()["also_lower"]


def is_listed(name: str) -> bool:
    return any(fold(name) in _lists()[x] for x in ("first", "last", "first_other", "last_other"))


# The letters that `loose` takes for the same one
_ACCENTED: dict[str, str] = {}
for _c in map(chr, range(0xC0, 0x250)):
    if _c.islower() and len(_plain := fold(_c)) == 1 and _plain.isascii() and _c != _plain:
        _ACCENTED[_plain] = _ACCENTED.get(_plain, "") + _c


def loose(word: str, upper: bool = False) -> str:
    """Regex of a word with any accents or none. An "ñ" is another letter: "Peña" is not "Pena"."""
    out = []
    for c in word.lower():
        plain = c if c == "ñ" else fold(c)
        same = plain + _ACCENTED.get(plain, "").replace("ñ", "") if len(plain) == 1 else c
        same = "".join(x.upper() for x in same if len(x.upper()) == 1) if upper else same
        out.append(f"[{same}]" if len(same) > 1 else re.escape(same))
    return "".join(out)


class _Token:
    __slots__ = ("text", "start", "end", "folded", "parts", "capital", "upper", "initial")

    def __init__(self, m: re.Match):
        self.text, self.start, self.end = m.group(), m.start(), m.end()
        self.folded = fold(self.text)
        self.parts = re.split(r"['’-]", self.folded)
        self.initial = self.text[-1] in ".ª"
        self.capital = self.text[0].isupper()
        self.upper = len(self.text) > 1 and self.text.isupper()


class Found:
    """The part of `re.Match` that `pii.detect` uses."""

    def __init__(self, text: str, start: int, end: int):
        self._text, self._start, self._end = text[start:end], start, end

    def group(self, _=0) -> str:
        return self._text

    def start(self, _=0) -> int:
        return self._start

    def end(self, _=0) -> int:
        return self._end


class People:
    groupindex: dict[str, int] = {}

    def __init__(self):
        lists = _lists()
        self.words = lists["also_words"]
        self.first, self.last = lists["first"], lists["last"]
        self.any_first = self.first | lists["first_other"]
        self.any_last = self.last | lists["last_other"]

    def finditer(self, text: str) -> Iterator[Found]:
        tokens = [_Token(m) for m in _TOKEN.finditer(text)]
        i = 0
        while i < len(tokens):
            j = self._found(text, tokens, i)
            if j > i:
                start = i
                inverted = "," in text[tokens[i].end:tokens[j - 1].start]
                while (inverted and start and tokens[start - 1].capital and tokens[start - 1].folded in _LINKS
                       and _near(text, tokens[start - 1], tokens[start])):
                    start -= 1                          # "DE LA HOZ, INÉS"
                yield Found(text, tokens[start].start, tokens[j - 1].end)
                i = j
            else:
                i += 1

    # -- What a word is ------------------------------------------------------
    def _is(self, t: _Token, names: frozenset[str], sure: bool = False) -> bool:
        """On the list and, if `sure`, not an ordinary word too."""
        return any(p in names and not (sure and p in self.words) for p in t.parts)

    def _is_surname(self, t: _Token) -> bool:
        """A surname that is not a word, also alone: "Echevarría", "Lysenko"."""
        return self._is(t, self.last, sure=True) or any(_ENDING.fullmatch(p) for p in t.parts)

    def _run(self, text: str, tokens: list[_Token], i: int) -> int:
        """End of the capitalized words that follow each other from `i` ("Aitana Sanchis i Pla")."""
        end = i + 1
        k, words = i + 1, 1
        while k < len(tokens) and words < MAX_WORDS and _near(text, tokens[k - 1], tokens[k]):
            t = tokens[k]
            if t.folded in _LINKS and not (t.capital and not t.upper) and not t.initial:
                # "Laura Gómez y Pedro Ruiz" are two people; "Ortega y Gasset", one
                after = tokens[k + 1] if k + 1 < len(tokens) else None
                if t.folded in _AND and (
                        after is None or self._is(after, self.any_first, sure=True)
                        or t.folded != "i" and not self._is(after, self.any_last)):
                    break
                k += 1
                continue
            if not t.capital or t.folded in _NEVER:
                break
            if tokens[k - 1].initial and not t.initial and k > i + 1 and not self._is(
                    t, self.any_last | self.any_first):
                break                                   # "Paga Marisol Q. V. Escríbeme"
            k, end, words = k + 1, k + 1, words + 1
        return end

    # -- What is a person ----------------------------------------------------
    def _found(self, text: str, tokens: list[_Token], i: int) -> int:
        """End of the name that starts at `i`, or `i` if there is none."""
        t = tokens[i]
        if t.initial or t.folded in _NEVER or t.folded in _SAINTS or (
                i and (tokens[i - 1].folded in _SAINTS or _stuck(text, tokens[i - 1], t))):
            return i
        if not t.capital:
            return self._lower_case(text, tokens, i)
        end = self._run(text, tokens, i)
        names = [x for x in tokens[i + 1:end] if x.folded not in _LINKS and not x.initial]
        if inverted := self._surname_first(text, tokens, i, end):
            return inverted
        if self._is(t, self.any_first, sure=True) and names:
            return end                                  # "Aitana Sanchis i Pla"
        if self._is(t, self.any_first) and any(self._is(x, self.any_last, sure=True) for x in names):
            return end                                  # "Rosa Quintanilla", but not "Rosa Roja"
        if names and all(self._is(x, self.any_last | self.any_first) for x in [t, *names]) and any(
                self._is(x, self.any_last | self.any_first, sure=True) for x in [t, *names]):
            return end                                  # "Quintanilla Vega", "Nguyen Thi Hoa"
        first = self._is(t, self.first, sure=True) and len(t.text) > 2
        before = text[max(t.start - 5, 0):t.start].rstrip()[-1:]
        middle = before.isalnum() or before == ","      # a capital letter that no full stop explains
        if first and (end > i + 1 or middle):
            return end                                  # "se unió Zoe", "paga Marisol Q. V."
        if middle and max(map(len, t.parts)) > 3 and (
                self._is_surname(t) or names and len(names[0].text) > 3 and self._is_surname(names[0])):
            return end                                  # "avisa a Echevarría", "Aurembiaix Capdevila"
        return i

    def _surname_first(self, text: str, tokens: list[_Token], i: int, end: int) -> int:
        """"GARCÍA LÓPEZ, ANA", as in a list."""
        if end >= len(tokens) or text[tokens[end - 1].end:tokens[end].start] not in (", ", ","):
            return 0
        surnames = [x for x in tokens[i:end] if x.folded not in _LINKS]
        first = tokens[end]
        known = (all(self._is(x, self.any_last) for x in surnames)
                 and any(self._is(x, self.any_last, sure=True) for x in surnames))
        # A list in capitals: the first name is enough
        listed = all(x.upper for x in surnames) and first.upper and self._is(first, self.first)
        if not (first.capital and self._is(first, self.any_first) and surnames and (known or listed)):
            return 0
        if not tokens[i].upper and self._is(tokens[i], self.any_first, sure=True):
            return 0                                    # "Martina López, Ana y Eva": three people
        after = end + 1
        while after < min(len(tokens), end + 3) and _near(text, tokens[after - 1], tokens[after]) and (
                tokens[after].initial or self._is(tokens[after], self.first) and tokens[after].capital):
            after += 1
        if after < len(tokens) and tokens[after].capital and _near(text, tokens[after - 1], tokens[after]):
            return 0                                    # "Sanz, Irene Otero": the next one of a list
        return after

    def _lower_case(self, text: str, tokens: list[_Token], i: int) -> int:
        """"benito carrascosa": both have to be names, and nothing else."""
        t = tokens[i]
        if len(t.text) < 3 or t.folded in _VERBS or not self._is(t, self.first):
            return i
        if not self._is(t, self.first, sure=True):      # "amparo zabaleta", but not "rosa blanca"
            after = tokens[i + 1] if i + 1 < len(tokens) else None
            surname = after and not after.capital and len(after.text) > 4 and _near(text, t, after)
            return i + 2 if surname and self._is(after, self.last - self.first, sure=True) else i
        k = end = i + 1
        while k < min(len(tokens), i + 5) and _near(text, tokens[k - 1], tokens[k]):
            if self._is(tokens[k], self.last if end > i + 1 else self.last | self.first, sure=True) \
                    and len(tokens[k].text) > 2 and not tokens[k].capital:
                end = k + 1
            elif tokens[k].folded not in ("de", "del", "la"):
                break
            k += 1
        alone = i and tokens[i - 1].folded in _BEFORE and _near(text, tokens[i - 1], t) and len(t.text) > 3
        return end if end > i + 1 or alone else i


def _near(text: str, a: _Token, b: _Token) -> bool:
    """One space or one line break between them. Two are another column of a table."""
    gap = text[a.end:b.start]
    return gap in ("", " ", "\n", "\r\n", "\u00a0")


def _stuck(text: str, a: _Token, b: _Token) -> bool:
    return a.end == b.start and not a.initial
