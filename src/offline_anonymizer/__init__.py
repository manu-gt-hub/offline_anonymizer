"""Hide personal data in documents and before calling an LLM. Everything runs locally."""

__version__ = "0.2.0"

from offline_anonymizer.dictionary import Dictionary  # noqa: E402
from offline_anonymizer.prefilter import Hidden, Prefilter, UnsupportedContent, restore  # noqa: E402

__all__ = ["Dictionary", "Hidden", "Prefilter", "UnsupportedContent", "restore"]
