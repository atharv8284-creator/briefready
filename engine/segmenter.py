"""Sentence and clause segmentation preserving exact (start, end) spans."""

from dataclasses import dataclass
import re
from typing import List


@dataclass(frozen=True)
class TextSpan:
    """A contiguous slice of the original client text with exact offsets."""

    index: int
    text: str
    start: int
    end: int


# Sentence boundaries: . ! ? or newlines. Avoid splitting inside decimals (e.g. 2.5) or abbreviations (Rs., Mr., e.g.)
# while ALWAYS allowing splits after 4-digit years like "2027. We don't need..."
_SENTENCE_SPLIT_RE = re.compile(
    r"(?<=[!?])\s+|\n+|(?<!\bRs)(?<!\bMr)(?<!\bMs)(?<!\bDr)(?<!\be\.g)(?<!\bi\.e)(?<!\betc)(?<!\bvs)(?:(?<=\b\d{4})|(?<!\d))\.(?:\s+|$)",
    re.IGNORECASE,
)

# Contrast / clause boundaries inside a sentence so negations stay scoped to their own clause.
_CONTRAST_CLAUSE_RE = re.compile(
    r"\s*;\s*|\s+\b(?:but|however|although|whereas|yet|except)\b\s+",
    re.IGNORECASE,
)

# Soft clause boundaries for comma / conjunction lists when analysing individual mentions.
_LIST_CLAUSE_RE = re.compile(
    r"\s*,\s*|\s+\b(?:and|plus|also)\b\s+",
    re.IGNORECASE,
)


def _trim_span(original: str, start: int, end: int) -> TextSpan | None:
    s, e = start, end
    while s < e and original[s].isspace():
        s += 1
    while e > s and original[e - 1].isspace():
        e -= 1
    if s >= e:
        return None
    # Preserve trailing punctuation inside sentence unless it's pure whitespace
    return TextSpan(index=0, text=original[s:e], start=s, end=e)


def segment_sentences(original: str) -> List[TextSpan]:
    """Split text into sentence spans with exact offsets into `original`."""
    if not original or not original.strip():
        return []

    raw_spans: List[TextSpan] = []
    cursor = 0

    for match in _SENTENCE_SPLIT_RE.finditer(original):
        split_end = match.start()
        # Keep the period/exclamation/question mark attached if the separator starts with it
        matched_text = match.group(0)
        if matched_text.startswith("."):
            split_end = match.start() + 1
        span = _trim_span(original, cursor, split_end)
        if span:
            raw_spans.append(span)
        cursor = match.end()

    tail = _trim_span(original, cursor, len(original))
    if tail:
        raw_spans.append(tail)

    return [
        TextSpan(index=i, text=sp.text, start=sp.start, end=sp.end)
        for i, sp in enumerate(raw_spans)
    ]


def segment_clauses(original: str, sentence: TextSpan) -> List[TextSpan]:
    """Split a sentence into contrast-scoped clauses (e.g. around 'but', 'however', ';')."""
    clauses: List[TextSpan] = []
    local_cursor = sentence.start

    for match in _CONTRAST_CLAUSE_RE.finditer(sentence.text):
        abs_start = sentence.start + match.start()
        abs_end = sentence.start + match.end()
        span = _trim_span(original, local_cursor, abs_start)
        if span:
            clauses.append(span)
        local_cursor = abs_end

    tail = _trim_span(original, local_cursor, sentence.end)
    if tail:
        clauses.append(tail)

    if not clauses:
        return [sentence]

    return [
        TextSpan(index=i, text=cl.text, start=cl.start, end=cl.end)
        for i, cl in enumerate(clauses)
    ]


def segment_subclauses(original: str, clause: TextSpan) -> List[TextSpan]:
    """Further split a clause on commas and 'and/also/plus' for tight negation/hedging scoping."""
    parts: List[TextSpan] = []
    local_cursor = clause.start

    # Avoid splitting numeric commas like ₹25,000
    for match in _LIST_CLAUSE_RE.finditer(clause.text):
        abs_start = clause.start + match.start()
        abs_end = clause.start + match.end()
        if match.group(0).strip() == ",":
            prev_ch = original[abs_start - 1] if abs_start > 0 else ""
            next_ch = original[abs_end] if abs_end < len(original) else ""
            if prev_ch.isdigit() and next_ch.isdigit():
                continue
        span = _trim_span(original, local_cursor, abs_start)
        if span:
            parts.append(span)
        local_cursor = abs_end

    tail = _trim_span(original, local_cursor, clause.end)
    if tail:
        parts.append(tail)

    if not parts:
        return [clause]

    return [
        TextSpan(index=i, text=p.text, start=p.start, end=p.end)
        for i, p in enumerate(parts)
    ]
