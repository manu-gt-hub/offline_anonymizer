"""Take the layers that are turned off out of a PDF.

A reader does not show them, but their text and drawings are in the file. What is between "/OC /Name
BDC" and its EMC, and the forms and images with an /OC entry, belong to a layer. Only what draws is
taken out: the operators that change the state (fonts, positions, colours) stay, because what comes
after the layer may need them.
"""
from __future__ import annotations

import re
from collections.abc import Iterator

import pymupdf
from pymupdf import mupdf

_TOKEN = re.compile(
    rb"[\s\0]+|%[^\r\n]*|<<|>>|<[0-9A-Fa-f\s\0]*>|/[^\s\0<>()\[\]{}/%]*|[^\s\0<>()\[\]{}/%]+|[\[\]{}<>)]")
_IN_STRING = re.compile(rb"\\.|[()]", re.DOTALL)
_OPERAND = re.compile(rb"[+-]?[\d.][\d.+-]*|[+-]|true|false|null|[/<>\[\]{}(].*", re.DOTALL)
# The end of an inline image, whose data is binary: what follows has to look like text
_END_IMAGE = re.compile(rb"[\s\0]EI(?=[\s\0][\x09\x0a\x0d\x20-\x7e]{0,10}|$)")
_DRAWS = frozenset((b"Tj", b"TJ", b"Do", b"sh", b"BI", b"MP", b"DP"))
_PAINTS = frozenset((b"S", b"s", b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*"))


def remove_hidden_layers(doc: pymupdf.Document) -> None:
    groups = doc.get_ocgs()
    if not groups:
        return
    done: set[int] = set()
    off = {xref for xref in range(1, doc.xref_length()) if doc.xref_get_key(xref, "Type")[1] in
           ("/OCG", "/OCMD") and not _is_on(doc, xref, groups)}
    for page in doc:
        resources = mupdf.pdf_page_resources(pymupdf._as_pdf_page(page))
        content = page.read_contents()
        new = _clean(doc, content, resources, off, done)
        if new != content:
            xref = doc.get_new_xref()
            doc.update_object(xref, "<<>>")
            doc.update_stream(xref, new)
            page.set_contents(xref)


def _is_on(doc: pymupdf.Document, xref: int, groups: dict[int, dict]) -> bool:
    """A layer, or a condition about several (OCMD)."""
    if doc.xref_get_key(xref, "Type")[1] == "/OCG":
        return groups.get(xref, {}).get("on", True)
    # Read here: PyMuPDF's `get_ocmd` fails with the policies AnyOn and AllOn
    if (expression := doc.xref_get_key(xref, "VE"))[0] == "array":
        return _holds(_parse(expression[1]), groups)
    states = [groups[int(x)]["on"] for x in re.findall(r"(\d+) \d+ R", doc.xref_get_key(xref, "OCGs")[1])
              if int(x) in groups]
    if not states:
        return True
    return {"/AllOn": all(states), "/AnyOff": not all(states), "/AllOff": not any(states)}.get(
        doc.xref_get_key(xref, "P")[1], any(states))


def _parse(expression: str) -> list:
    """"[/And 12 0 R [/Not 15 0 R]]" -> ["And", 12, ["Not", 15]]"""
    stack: list[list] = [[]]
    for bracket, operator, layer in re.findall(r"([\[\]])|/(\w+)|(\d+) \d+ R", expression):
        if bracket == "[":
            stack.append([])
        elif bracket:
            inner = stack.pop()
            stack[-1].append(inner)
        else:
            stack[-1].append(operator or int(layer))
    return stack[0][0]


def _holds(expression: int | list, groups: dict[int, dict]) -> bool:
    if isinstance(expression, int):
        return groups.get(expression, {}).get("on", True)
    operator, *rest = expression
    values = [_holds(x, groups) for x in rest]
    return {"Not": not any(values), "Or": any(values)}.get(operator, all(values))


def _clean(doc: pymupdf.Document, content: bytes, resources: mupdf.PdfObj, off: set[int],
           done: set[int]) -> bytes:
    """`content` without what is hidden. The forms that it uses are changed in the document."""
    layers = {name for name, layer in _entries(resources, "Properties") if mupdf.pdf_to_num(layer) in off}
    objects = set()
    for name, item in _entries(resources, "XObject"):
        xref = mupdf.pdf_to_num(item)
        if mupdf.pdf_to_num(mupdf.pdf_dict_gets(item, "OC")) in off:
            objects.add(name)
        elif xref not in done and doc.xref_get_key(xref, "Subtype")[1] == "/Form":
            done.add(xref)
            own = mupdf.pdf_dict_gets(item, "Resources")
            old = doc.xref_stream(xref) or b""
            new = _clean(doc, old, own if own.m_internal else resources, off, done)
            if new != old:
                doc.update_stream(xref, new)
    if not layers and not objects:
        return content
    new = _without(content, layers, objects)
    for name in objects:
        mupdf.pdf_dict_dels(mupdf.pdf_dict_gets(resources, "XObject"), name)
    return new


def _entries(resources: mupdf.PdfObj, kind: str) -> list[tuple[str, mupdf.PdfObj]]:
    found = mupdf.pdf_dict_gets(resources, kind)
    if not found.m_internal:
        return []
    return [(mupdf.pdf_to_name(mupdf.pdf_dict_get_key(found, i)), mupdf.pdf_dict_get_val(found, i))
            for i in range(mupdf.pdf_dict_len(found))]


def _without(content: bytes, layers: set[str], objects: set[str]) -> bytes:
    out, copied = [], 0
    opened: list[bool] = []  # for each marked content that is open, if it starts a hidden layer
    for start, end, operator, operands in _operations(content):
        new = None
        hidden = any(opened)
        if operator in (b"BDC", b"BMC"):
            opened.append(operator == b"BDC" and operands[:1] == [b"/OC"] and _name(operands[1]) in layers)
            if hidden and operator == b"BDC":
                new = operands[0] + b" BMC"  # its properties can have a copy of the text
        elif operator == b"EMC":
            if opened:
                opened.pop()
        elif operator == b"Do" and operands and _name(operands[-1]) in objects:
            new = b""
        elif hidden:
            if operator in _DRAWS:
                new = b""
            elif operator in _PAINTS:
                new = b"n"  # the path may also be a clip
            elif operator == b"'":
                new = b"T*"
            elif operator == b'"':
                new = b"%s Tw %s Tc T*" % tuple(operands[:2])
        if new is not None:
            out += [content[copied:start], new]
            copied = end
    return b"".join(out) + content[copied:]


def _name(token: bytes) -> str:
    plain = re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes([int(m[1], 16)]), token[1:])
    return plain.decode("utf-8", "surrogateescape")


def _operations(content: bytes) -> Iterator[tuple[int, int, bytes, list[bytes]]]:
    """(start, end, operator, operands) of each operation; the start is that of its operands."""
    pos, start, operands = 0, None, []
    while pos < len(content):
        begin = pos
        if content[pos:pos + 1] == b"(":
            pos = _string_end(content, pos)
        else:
            pos = _TOKEN.match(content, pos).end()
        token = content[begin:pos]
        if not token.strip(b"\0\t\n\f\r ") or token[:1] == b"%":
            continue
        start = begin if start is None else start
        if _OPERAND.fullmatch(token) or token in (b">>", b")"):
            operands.append(token)
            continue
        if token == b"BI":
            data = re.compile(rb"[\s\0]ID[\s\0]").search(content, pos)
            last = _END_IMAGE.search(content, data.end() - 1) if data else None
            pos = last.end() if last else len(content)
        yield start, pos, token, operands
        start, operands = None, []


def _string_end(content: bytes, pos: int) -> int:
    depth = 0
    for m in _IN_STRING.finditer(content, pos):
        depth += {b"(": 1, b")": -1}.get(m.group(), 0)
        if depth == 0:
            return m.end()
    return len(content)
