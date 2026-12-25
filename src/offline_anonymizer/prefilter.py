"""Hide personal data before calling an LLM, and put it back in the answer.

    from offline_anonymizer import Prefilter

    prefilter = Prefilter()
    hidden = prefilter.hide("Escribe a Laura Martínez, laura@example.com")
    hidden.data               # "Escribe a [PERSONA_1], [EMAIL_1]"
    hidden.restore(answer)    # the answer of the LLM, with the real data again

`hide` takes a text or any JSON (a list of messages, the arguments of a tool...). The link
between label and value lives in the returned object: it is not stored or logged.
"""
from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from offline_anonymizer.dictionary import Dictionary
from offline_anonymizer.names import NameFinder
from offline_anonymizer.pii import LABEL_ANYWHERE, build_known, detect, load_rules, normalize

NOTE = (
    "Privacy: texts such as [PERSONA_1], [EMAIL_1] or [DNI_1] stand for real personal data that "
    "has been hidden from you. The same label is always the same data. Treat a label as if it "
    "were the data: copy it exactly, brackets included, also in tool arguments; do not translate "
    "or change it, do not mention that it is hidden and do not ask for the real data."
)
# Fields of a request with technical values: they are not read or changed. Only in the request
# itself: in the arguments of a tool, "id" can be somebody's DNI
TECHNICAL = {"model", "role", "type", "id", "tool_use_id", "tool_call_id", "cache_control"}
# What may travel inside a message. Images, files and audio cannot be checked: they are rejected.
BLOCKS = {"text", "tool_use", "tool_result", "thinking", "redacted_thinking", "refusal"}
# Written by the model, which only saw labels, and signed by the provider: any change breaks them
SIGNED = {"thinking", "redacted_thinking"}
TOOL_DATA = {"input", "arguments", "input_schema", "parameters"}


class UnsupportedContent(ValueError):
    """Something that cannot be checked, so it must not be sent."""


def _walk(value: Any, change: Callable[[Any], Any], protocol: bool) -> Any:
    """Apply `change` to every text, number and field name of a JSON, in order. `protocol`: it is
    a request or an answer of an LLM API, with fields that must stay as they are."""
    if isinstance(value, dict):
        if protocol and value.get("type") in SIGNED:
            return value
        out = {}
        for k, v in value.items():
            if protocol and k in TECHNICAL and isinstance(v, str | None):
                out[k] = v
            elif k == "arguments" and isinstance(v, str):  # OpenAI: a JSON written inside a text
                out[k] = _inside_json(v, change)
            else:
                out[change(k)] = _walk(v, change, protocol and k not in TOOL_DATA)
        return out
    if isinstance(value, list | tuple):
        return [_walk(v, change, protocol) for v in value]
    if value is None or isinstance(value, bool):
        return value
    return change(value)


def _inside_json(text: str, change: Callable[[Any], Any]) -> str:
    try:
        return json.dumps(_walk(json.loads(text), change, False), ensure_ascii=False)
    except ValueError:
        return change(text)


class Hidden:
    """The data without personal data, and what is needed to restore an answer."""

    def __init__(self, data: Any, mapping: dict[str, str], protocol: bool = False):
        self.data = data
        self._protocol = protocol
        self.mapping = mapping  # label -> real value

    def restore(self, answer: Any) -> Any:
        return restore(answer, self.mapping, self._protocol)

    def count(self) -> dict[str, int]:
        """How many different values of each type were hidden. Safe to log."""
        return dict(Counter(label[1:].rsplit("_", 1)[0] for label in self.mapping))


def restore(answer: Any, mapping: dict[str, str], protocol: bool = False) -> Any:
    """Put the real values back in a text or JSON. A label that is not in `mapping` stays."""
    def change(value):
        if not isinstance(value, str):
            return value
        if value.lstrip().startswith(("{", "[{")):  # structured output: a value may have quotes
            try:
                parsed = json.loads(value)
            except ValueError:
                pass
            else:
                return json.dumps(_walk(parsed, change, False), ensure_ascii=False)
        return LABEL_ANYWHERE.sub(lambda m: mapping.get(m.group(), m.group()), value)

    return _walk(answer, change, protocol)


class Prefilter:
    def __init__(self, dictionary: Dictionary | str | Path | None = None, *, names: bool = False,
                 rules: Path | None = None):
        """`dictionary`: a file or a Dictionary (default: $ANONYMIZER_DICTIONARY).
        `names`: also use GLiNER. `rules`: your own copy of rules.yaml."""
        if not isinstance(dictionary, Dictionary):
            dictionary = Dictionary.load(dictionary)
        options = {"path": rules} if rules else {}
        self.rules = load_rules(**options, dictionary=dictionary, for_llm=True)
        if names:
            self.rules.detectors.append(NameFinder().find)

    def hide(self, data: Any) -> Hidden:
        """A text or any JSON."""
        return self._hide(data, protocol=False)

    def _hide(self, data: Any, protocol: bool) -> Hidden:
        texts: list[str] = []

        def collect(value):
            texts.append(str(value))
            return value

        _walk(data, collect, protocol)
        # A name found once ("Dña. Laura Martínez") is hidden everywhere ("dile a Laura")
        known = build_known([m for t in dict.fromkeys(texts) for m in detect(t, self.rules)], self.rules)
        # A label the user wrote is not ours: its number is not used
        taken = {label for t in texts for label in LABEL_ANYWHERE.findall(t)}
        mapping: dict[str, str] = {}
        labels: dict[tuple[str, str], str] = {}
        numbers: Counter = Counter()

        def label_for(match, written: str) -> str:
            # Unlike in documents, "Martínez" and "Laura Martínez" get different labels: they
            # could be two people, and each one has to come back exactly as it was written.
            key = (match.kind, match.key if match.main else normalize(match.value))
            if key not in labels:
                while True:
                    numbers[match.kind] += 1
                    label = f"[{match.kind}_{numbers[match.kind]}]"
                    if label not in taken:
                        break
                labels[key] = label
                mapping[label] = match.main or written
            return labels[key]

        done: dict[str, Any] = {}

        def change(value):
            text = str(value)
            if text not in done:
                out = text
                matches = detect(text, self.rules, known)
                # Labels are numbered in reading order, and replaced from the end
                for m, label in reversed([(m, label_for(m, text[m.start:m.end])) for m in matches]):
                    out = out[:m.start] + label + out[m.end:]
                done[text] = out
            return value if done[text] == text else done[text]

        return Hidden(_walk(data, change, protocol), mapping, protocol)

    def hide_request(self, request: dict, *, openai: bool = False) -> Hidden:
        """A whole request in Anthropic's format (messages) or OpenAI's (chat completions), with
        a note that tells the model what the labels are. Raises UnsupportedContent."""
        for message in request.get("messages") or []:
            _check_blocks(message.get("content"))
        _check_blocks(request.get("system"))
        hidden = self._hide(request, protocol=True)
        hidden.data = _add_note(hidden.data, openai)
        return hidden


def _add_note(request: dict, openai: bool) -> dict:
    """The request with NOTE after the system prompt. Always, with or without labels: if it
    appeared in the middle of a conversation the provider could not reuse its cache."""
    if openai:
        messages = list(request.get("messages") or [])
        at = next((i for i, m in enumerate(messages) if m.get("role") not in ("system", "developer")),
                  len(messages))
        return request | {"messages": [*messages[:at], {"role": "system", "content": NOTE}, *messages[at:]]}
    system = request.get("system") or []
    if isinstance(system, str):
        system = [{"type": "text", "text": system}]
    return request | {"system": [*system, {"type": "text", "text": NOTE}]}


def _check_blocks(content: Any) -> None:
    if content is None or isinstance(content, str):
        return
    for block in content:
        if not isinstance(block, dict) or block.get("type") not in BLOCKS:
            kind = block.get("type") if isinstance(block, dict) else type(block).__name__
            raise UnsupportedContent(f"content of type {kind} cannot be checked, so it is not sent")
        if block["type"] == "tool_result":
            _check_blocks(block.get("content"))
