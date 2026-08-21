"""
Shared text utilities for the Information Friction Layer.

All engines depend on consistent tokenization, lexicon hit-counting, and
sentence segmentation. Centralising these avoids subtle drift between
engines (which would itself be ironic for a narrative-drift module).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from dataclasses import dataclass
from typing import Iterable

# ---------------------------------------------------------------------------
# TOKENIZATION
# ---------------------------------------------------------------------------

# Strip punctuation but preserve apostrophes inside words.
_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z'\-]+")
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


def tokenize(text: str) -> list[str]:
    """Lowercase word tokenizer. Keeps hyphenated terms intact."""
    if not text:
        return []
    return [t.lower() for t in _TOKEN_RE.findall(text)]


def split_sentences(text: str) -> list[str]:
    """Lightweight sentence splitter — good enough for narrative scoring.

    For production, swap in spaCy / NLTK if available. The IFL engines
    do not rely on perfect sentence boundaries — only on rough segmentation
    for variance / sub-document scoring.
    """
    if not text:
        return []
    raw = _SENTENCE_RE.split(text.strip())
    return [s.strip() for s in raw if s.strip()]


# ---------------------------------------------------------------------------
# LEXICON DENSITY
# ---------------------------------------------------------------------------


@dataclass
class LexiconHits:
    """Result of counting a lexicon against a text."""

    hits: int          # raw hit count (multi-word matches included)
    tokens: int        # total tokens in the text
    density: float     # hits / max(tokens, 1) — interpretable as per-token rate
    matched_terms: list[str]  # the actual matched terms (for explainability)


def count_lexicon(text: str, lexicon: Iterable[str]) -> LexiconHits:
    """Count lexicon hits in a text.

    Single-word lexicon entries are matched against the tokenized stream.
    Multi-word phrases (containing a space) are matched against the raw
    lowercased text. This dual strategy preserves recall on idioms like
    'wall of maturities' or 'forced selling'.
    """
    text_lower = (text or "").lower()
    tokens = tokenize(text_lower)
    token_set = set(tokens)

    matched: list[str] = []
    hits = 0
    for term in lexicon:
        if " " in term or "-" in term and term not in token_set:
            # multi-word or hyphenated phrase — substring match
            if term in text_lower:
                count = text_lower.count(term)
                matched.extend([term] * count)
                hits += count
        else:
            if term in token_set:
                count = tokens.count(term)
                matched.extend([term] * count)
                hits += count

    return LexiconHits(
        hits=hits,
        tokens=len(tokens),
        density=hits / max(len(tokens), 1),
        matched_terms=matched,
    )


def normalize_score(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    """Clip a value into [lo, hi]."""
    return max(lo, min(hi, value))


def safe_div(num: float, denom: float, default: float = 0.0) -> float:
    """Division with a default for zero-denominator cases."""
    return num / denom if denom else default


def utc_now() -> "datetime":
    """Current UTC time as a NAIVE datetime.

    Exactly what the deprecated `datetime.utcnow()` returned. Naive is
    deliberate: document timestamps in this layer are parsed naive, and an
    aware `now` would raise on subtraction against them.

    Duplicated from `utils.helpers` rather than imported, to keep the
    Information Friction Layer free of dependencies on the rest of `src` —
    the engines are meant to be liftable into another system as a unit.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)
