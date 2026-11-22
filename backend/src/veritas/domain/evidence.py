"""Quote location: the mechanical check behind "every requirement points at a real quote".

When an LLM extracts a requirement it also returns the sentence it came from. We never trust
that sentence: we look for it in the source text ourselves. If it is not there, it was
hallucinated and must be rejected. Pure Python, no dependencies.
"""

from __future__ import annotations

import re


def locate_quote(text: str, quote: str) -> tuple[int, int] | None:
    """Find ``quote`` inside ``text``; return ``(start, end)`` offsets into ``text``.

    Tries an exact match first, then a match that ignores differences in whitespace (so a
    model that re-wrapped a line break still verifies). Surrounding whitespace on the quote is
    ignored. If the quote appears more than once, the first occurrence wins. Returns ``None``
    when the quote is not in the text at all; callers must treat that as a hallucinated quote.
    """
    quote = quote.strip()
    if not quote:
        return None

    idx = text.find(quote)
    if idx != -1:
        return idx, idx + len(quote)

    pattern = r"\s+".join(re.escape(token) for token in quote.split())
    match = re.search(pattern, text)
    if match:
        return match.start(), match.end()
    return None
