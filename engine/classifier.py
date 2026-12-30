"""Context-sensitive classification of requirement spans."""

import re
from typing import Tuple, Optional
from .knowledge import EXCLUSION_PATTERNS, UNCERTAINTY_PATTERNS, CONFIRMATION_PATTERNS

_EXCLUSION_RES = [re.compile(p, re.IGNORECASE) for p in EXCLUSION_PATTERNS]
_UNCERTAINTY_RES = [re.compile(p, re.IGNORECASE) for p in UNCERTAINTY_PATTERNS]
_CONFIRMATION_RES = [re.compile(p, re.IGNORECASE) for p in CONFIRMATION_PATTERNS]


def _match_cue(text: str, patterns: list[re.Pattern]) -> Optional[str]:
    for pat in patterns:
        m = pat.search(text)
        if m:
            return m.group(0).strip()
    return None


def classify_local_context(
    subclause_text: str,
    clause_text: str,
    sentence_text: str,
    match_start_in_subclause: int,
    match_end_in_subclause: int,
    force_unclear: bool = False,
) -> Tuple[str, str]:
    """
    Classify a matched requirement span into ('confirmed' | 'unclear' | 'excluded')
    using tightly scoped local context first so negations never leak into unrelated clauses.

    Returns (status, explanation).
    """
    if force_unclear:
        return (
            "unclear",
            "This phrase is subjective or vague and needs concrete client clarification before scoping.",
        )

    prefix = subclause_text[:match_start_in_subclause]
    prefix_plus_match = subclause_text[:match_end_in_subclause]
    suffix = subclause_text[match_end_in_subclause:]

    # 1. Check negation right before the match in the same subclause (highest precision).
    # Run regexes against `prefix_plus_match` so lookaheads like `(?=[a-z])` on `no ` see the matched word,
    # while requiring the negation match to START before `match_start_in_subclause`.
    last_pos = -1
    last_text = ""
    for pat in _EXCLUSION_RES:
        for m in pat.finditer(prefix_plus_match):
            if m.start() < match_start_in_subclause and m.start() > last_pos:
                last_pos = m.start()
                last_text = m.group(0).strip()
    if last_pos >= 0 and (match_start_in_subclause - last_pos) <= 45:
        return (
            "excluded",
            f"Explicitly excluded by the client using '{last_text}' in this clause.",
        )

    # Also check trailing negation like "online payments not required" or "payments: not needed"
    if re.search(r"^\s*(?:is|are|:|-)?\s*(?:not\s+(?:required|needed|necessary|included)|excluded|skipped)\b", suffix, re.IGNORECASE):
        return (
            "excluded",
            "Explicitly marked as not required or excluded by the client.",
        )

    # 2. Check uncertainty / hedging in the same subclause (before or after).
    unc_cue = _match_cue(subclause_text, _UNCERTAINTY_RES)
    if unc_cue:
        return (
            "unclear",
            f"Marked as tentative or future consideration due to hedging phrase '{unc_cue}'.",
        )

    # Check if the sentence opens with a framing question (e.g. "Can we add X?" or "Should it have X?")
    stripped_sent = sentence_text.strip()
    if stripped_sent.endswith("?") and re.match(
        r"^(?:can|could|should|would|might|do\s+you\s+think|is\s+it\s+possible)\b",
        stripped_sent,
        re.IGNORECASE,
    ):
        # Questions about going live ASAP or adding optional features are unclear/pending confirmation
        return (
            "unclear",
            "Phrased as a question rather than a finalized commitment; requires confirmation.",
        )

    # 3. Check explicit confirmation language in clause or sentence.
    conf_cue = _match_cue(clause_text, _CONFIRMATION_RES)
    if conf_cue:
        return (
            "confirmed",
            f"Explicitly stated by the client using '{conf_cue}'.",
        )

    # 4. If no uncertainty/exclusion/question cues are present in a declarative clause,
    # check if there is a strong sentence-level uncertainty cue ONLY when the clause is not clearly separated by 'but'/'however'.
    if clause_text.strip() == sentence_text.strip():
        sent_unc = _match_cue(sentence_text, _UNCERTAINTY_RES)
        if sent_unc:
            return (
                "unclear",
                f"Unclear status due to tentative phrasing '{sent_unc}' in the same sentence.",
            )

    return (
        "confirmed",
        "Directly stated as part of the client request without hedging or exclusion wording.",
    )
