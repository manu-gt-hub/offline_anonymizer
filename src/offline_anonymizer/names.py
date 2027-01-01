"""Optional: find names of people, companies and addresses with GLiNER, also in lower case
("he quedado con pablo"), which the rules cannot do.

The model runs on this computer with ONNX Runtime: no PyTorch and no network. It is downloaded
once, on purpose, with `offline-anonymizer download-model` (about 550 MB; it needs about 1.3 GB
of memory). This file does what the `gliner` library would do: split into words, build the prompt
with the labels, and decode the spans.
"""
from __future__ import annotations

import json
import os
import re
import threading
from functools import lru_cache
from pathlib import Path

REPO = "onnx-community/gliner_multi_pii-v1"
# Fixed revision: if somebody changes that repository, nothing new is downloaded here
REVISION = "2e0397a7e8a250d76c37122232b3cbde42c8d629"
MODEL = "onnx/model_fp16.onnx"  # the int8 and uint8 versions miss almost everything
FILES = ("tokenizer.json", "gliner_config.json", MODEL)
LABELS = {"person": "PERSONA", "organization": "EMPRESA", "location": "LUGAR", "address": "DOMICILIO"}
MIN_SCORE = 0.6  # below this it starts to report common words
WINDOW, OVERLAP = 200, 30  # words read at once, and shared between two readings
# The model takes "El trabajador" and "Doctor" for people. They are not names: there is an article
# and no capital letter after it, or there is only a title
_BEFORE_A_NOUN = frozenset("""el la los las un una unos unas lo al del mi mis tu tus su sus nuestro
nuestra nuestros nuestras este esta estos estas ese esa esos esas cada dicho dicha dichos dichas ningún
ninguna algún alguna otro otra cualquier estimado estimada
estimados estimadas querido querida queridos queridas the my your his her our their this that""".split())
_TITLES = frozenset("""señor señora señores señoras señorita sr sra don doña d doctor doctora dr dra
mr mrs ms miss sir madam""".split())
_WORD = re.compile(r"\w+(?:[-_]\w+)*|\S")


def model_dir() -> Path:
    return Path(os.getenv("ANONYMIZER_MODEL_DIR") or Path.home() / ".cache" / "offline-anonymizer")


def download() -> Path:
    """The only network call of the package that is not a request to the user's LLM provider."""
    from huggingface_hub import hf_hub_download

    for name in FILES:
        hf_hub_download(REPO, name, revision=REVISION, local_dir=model_dir())
    return model_dir()


def _is_name(text: str, start: int, end: int) -> bool:
    words = [m.group() for m in _WORD.finditer(text, start, end) if m.group()[0].isalpha()]
    before = re.search(r"(\w+)\s+$", text[max(start - 20, 0):start])
    after_article = bool(before) and before[1].lower() in _BEFORE_A_NOUN
    while words and words[0].lower() in _BEFORE_A_NOUN:
        after_article = True
        del words[0]
    while words and words[0].lower() in _TITLES:
        del words[0]
    return bool(words) and (not after_article or any(w[0].isupper() for w in words))


class NameFinder:
    def __init__(self, folder: Path | None = None):
        folder = folder or model_dir()
        if missing := [f for f in FILES if not (folder / f).is_file()]:
            raise FileNotFoundError(f"GLiNER is not in {folder} (missing {', '.join(missing)}): "
                                    "run `offline-anonymizer download-model`")
        import onnxruntime
        from tokenizers import Tokenizer

        self._width = json.loads((folder / "gliner_config.json").read_text(encoding="utf-8"))["max_width"]
        self._tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self._session = onnxruntime.InferenceSession(str(folder / MODEL), providers=["CPUExecutionProvider"])
        self._lock = threading.Lock()  # one reading at a time: each one uses every core
        self.find = lru_cache(maxsize=1024)(self._find)

    def _find(self, text: str) -> tuple[tuple[int, int, str], ...]:
        words = [m.span() for m in _WORD.finditer(text)]
        found: list[tuple[float, int, int, str]] = []
        with self._lock:
            for first in range(0, max(len(words) - OVERLAP, 1), WINDOW - OVERLAP):
                found += self._read(text, words[first:first + WINDOW])
        # The most certain wins an overlap: "Marta Ruiz" before "Marta"
        chosen: list[tuple[int, int, str]] = []
        for _, start, end, kind in sorted(found, reverse=True):
            if (kind != "PERSONA" or _is_name(text, start, end)) and all(
                    end <= a or start >= b for a, b, _ in chosen):
                chosen.append((start, end, kind))
        return tuple(sorted(chosen))

    def _read(self, text: str, words: list[tuple[int, int]]) -> list[tuple[float, int, int, str]]:
        import numpy as np

        if not words:
            return []
        labels = list(LABELS)
        prompt = [x for label in labels for x in ("<<ENT>>", label)] + ["<<SEP>>"]
        encoded = self._tokenizer.encode(prompt + [text[a:b] for a, b in words], is_pretokenized=True)
        ids = np.array([encoded.ids], dtype=np.int64)
        # The first token of each word of the text carries its number, from 1
        mask, seen = np.zeros_like(ids), set()
        for i, w in enumerate(encoded.word_ids):
            if w is not None and w >= len(prompt) and w not in seen:
                seen.add(w)
                mask[0, i] = w - len(prompt) + 1
        n = len(words)
        spans = [(i, i + k) for i in range(n) for k in range(self._width)]
        logits = self._session.run(None, {
            "input_ids": ids,
            "attention_mask": np.ones_like(ids),
            "words_mask": mask,
            "text_lengths": np.array([[n]], dtype=np.int64),
            "span_idx": np.array([spans], dtype=np.int64),
            "span_mask": np.array([[last < n for _, last in spans]]),
        })[0][0]  # [words, width, labels]
        scores = 1 / (1 + np.exp(-logits.astype(np.float32)))
        return [(float(scores[i, k, c]), words[i][0], words[i + k][1], LABELS[labels[c]])
                for i, k, c in zip(*np.where(scores >= MIN_SCORE), strict=True) if i + k < n]
