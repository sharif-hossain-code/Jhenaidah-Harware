"""Shop search: forgiving matching and typo correction.

Shoppers type words in any order, leave words out and misspell. Every word must match
somewhere (name, Arabic name, description or brand); an exact SKU or barcode matches on
its own. When nothing matches, each unknown word is corrected to the closest word in the
store's own catalogue, so "cemnt" finds cement. The catalogue is small enough to do this
in Python without a search service.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Iterable

from django.db.models import Q

MAX_WORDS = 6
MIN_WORD = 3
# How close a word must be to count as a typo of a catalogue word (0..1).
CUTOFF = 0.75

_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text or "")]


def query_filter(q: str) -> Q:
    """Each word must appear in one of the text fields; or the whole query is a SKU or barcode."""
    terms = words(q)[:MAX_WORDS]
    every = Q()
    for term in terms:
        every &= (
            Q(name__icontains=term)
            | Q(name_ar__icontains=term)
            | Q(description__icontains=term)
            | Q(brand__name__icontains=term)
        )
    exact = Q(variants__sku__iexact=q) | Q(variants__barcodes__code=q)
    return (every | exact) if terms else exact


def vocabulary(texts: Iterable[str | None]) -> set[str]:
    return {w for text in texts for w in words(text or "") if len(w) >= MIN_WORD}


def correct(q: str, vocab: set[str]) -> str | None:
    """The query with unknown words replaced by their closest catalogue word, or None."""
    changed = False
    out: list[str] = []
    for term in words(q)[:MAX_WORDS]:
        if len(term) < MIN_WORD or any(term in w for w in vocab):
            out.append(term)
            continue
        match = difflib.get_close_matches(term, vocab, n=1, cutoff=CUTOFF)
        if match:
            out.append(match[0])
            changed = True
        else:
            out.append(term)
    return " ".join(out) if changed else None


def rank(name: str, q: str) -> tuple[int, str]:
    """Relevance: names starting with the query, then whole-word matches, then the rest."""
    lowered = name.lower()
    terms = words(q)
    if lowered.startswith(q.lower()):
        tier = 0
    elif terms and all(t in words(name) for t in terms):
        tier = 1
    elif terms and all(t in lowered for t in terms):
        tier = 2
    else:
        tier = 3
    return (tier, lowered)
