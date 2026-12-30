"""Text preprocessing utilities that preserve exact original character positions."""

from dataclasses import dataclass


@dataclass(frozen=True)
class PreprocessedText:
    """Holds original client text and offset-safe helpers."""

    original: str
    lower: str
    length: int
    word_count: int
    line_count: int


def normalize_line_endings(text: str) -> str:
    """Normalize CRLF/CR to LF once at the ingestion boundary so offsets remain exact."""
    if not isinstance(text, str):
        return ""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def preprocess(text: str) -> PreprocessedText:
    """Prepare text for rule-based analysis while preserving exact character offsets."""
    cleaned = normalize_line_endings(text)
    words = [w for w in cleaned.split() if w]
    lines = cleaned.splitlines() if cleaned else []
    # Keep length identical: python lower() is safe for ASCII and standard punctuation;
    # for strict offset safety on exotic Unicode, match regexes with re.IGNORECASE on original.
    return PreprocessedText(
        original=cleaned,
        lower=cleaned.lower(),
        length=len(cleaned),
        word_count=len(words),
        line_count=len(lines),
    )


def find_exact_span(original: str, start: int, end: int) -> dict:
    """Slice and return validated exact source span from original text."""
    safe_start = max(0, min(start, len(original)))
    safe_end = max(safe_start, min(end, len(original)))
    # Trim outer whitespace while keeping offsets exact
    while safe_start < safe_end and original[safe_start].isspace():
        safe_start += 1
    while safe_end > safe_start and original[safe_end - 1].isspace():
        safe_end -= 1
    return {
        "start": safe_start,
        "end": safe_end,
        "quote": original[safe_start:safe_end],
    }
