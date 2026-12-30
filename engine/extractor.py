"""Deterministic rule-based requirement extractor with exact source character spans."""

import re
from typing import Any, Dict, List, Optional, Tuple
from datetime import datetime

from .knowledge import (
    PROJECT_TYPE_RULES,
    FEATURE_CATALOG,
    VAGUE_TERMS,
    KNOWN_PAGES,
    NUMBER_WORDS,
    CONTENT_OWNERSHIP_PATTERNS,
)
from .preprocessor import PreprocessedText, find_exact_span
from .segmenter import TextSpan, segment_sentences, segment_clauses, segment_subclauses
from .classifier import classify_local_context


# Date extraction patterns
_MONTH_MAP = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

_DATE_DMY_RE = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t|tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)(?:\s+(\d{4}))?\b",
    re.IGNORECASE,
)
_DATE_MDY_RE = re.compile(
    r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t|tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?\b",
    re.IGNORECASE,
)
_DATE_ISO_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_RELATIVE_TIMELINE_RE = re.compile(
    r"\b(?:in|within|by|over|next)\s+(\d+|one|two|three|four|five|six|a)\s+(days?|weeks?|months?)\b",
    re.IGNORECASE,
)

# Budget extraction patterns (explicit currency amounts and ranges)
_CURRENCY_NUM = r"(?:₹|Rs\.?\s*|INR\s*|\$|USD\s*|€|EUR\s*|£|GBP\s*)\s*\d[\d,]*(?:\.\d+)?(?:\s*[kKlL])?"
_BUDGET_RANGE_RE = re.compile(
    rf"({_CURRENCY_NUM})\s*(?:-|–|—|to)\s*({_CURRENCY_NUM}|\d[\d,]*(?:\.\d+)?(?:\s*[kKlL])?)",
    re.IGNORECASE,
)
_BUDGET_SINGLE_RE = re.compile(_CURRENCY_NUM, re.IGNORECASE)
_BUDGET_WORD_RE = re.compile(
    r"\b(\d[\d,]*)\s*(dollars?|usd|rupees?|inr|euros?|pounds?)\b",
    re.IGNORECASE,
)

# Page count pattern
_PAGE_COUNT_RE = re.compile(
    r"\b(one|two|three|four|five|six|seven|eight|nine|ten|single|\d+)\s*[-\s]?\s*pages?\b",
    re.IGNORECASE,
)

# Technical stack / constraint patterns
_TECH_STACK_RE = re.compile(
    r"\b(wordpress|shopify|webflow|wix|squarespace|react|next\.?js|vue|angular|flutter|python|flask|django|node\.?js|firebase|supabase|stripe|razorpay|paypal|aws|vercel|render|netlify|mongodb|postgresql|mysql|sqlite)\b",
    re.IGNORECASE,
)

# Target audience pattern
_AUDIENCE_RE = re.compile(
    r"\b(?:for|targeting|aimed\s+at)\s+((?:college\s+students?|students?|local\s+customers?|small\s+business(?:es)?|customers?|shoppers?|patients?|parents?|kids|children|tourists?|beginners?|professionals?|developers?|freelancers?|teams?|b2b\s+clients?|startups?|members?|attendees?|visitors?)(?:\s+in\s+[A-Z][a-zA-Z\s]+)?)",
    re.IGNORECASE,
)

# Acceptance criteria cue pattern
_ACCEPTANCE_RE = re.compile(
    r"\b(?:acceptance\s+criteria|success\s+criteria|ready\s+when|must\s+pass|approved\s+when|sign[\s-]*off\s+(?:when|after)|complete\s+when|before\s+(?:final\s+)?approval)\b",
    re.IGNORECASE,
)


def _overlaps(start: int, end: int, occupied: List[Tuple[int, int]]) -> bool:
    for s, e in occupied:
        if start < e and end > s:
            return True
    return False


def _find_subclause_for_pos(
    original: str, sentence: TextSpan, abs_start: int, abs_end: int
) -> Tuple[TextSpan, TextSpan]:
    """Return (clause, subclause) containing the given absolute offset range."""
    clauses = segment_clauses(original, sentence)
    chosen_clause = sentence
    for cl in clauses:
        if cl.start <= abs_start and abs_end <= cl.end:
            chosen_clause = cl
            break
    subclauses = segment_subclauses(original, chosen_clause)
    chosen_sub = chosen_clause
    for sc in subclauses:
        if sc.start <= abs_start and abs_end <= sc.end:
            chosen_sub = sc
            break
    return chosen_clause, chosen_sub


def _normalize_date(year: Optional[str], month: int, day: int) -> Optional[str]:
    try:
        y = int(year) if year else None
        if y is None:
            return None
        dt = datetime(y, month, day)
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return None


def _detect_date_role(sentence_text: str, local_start: int) -> str:
    """Infer whether a date sounds like a launch date, hard deadline, or milestone."""
    window = sentence_text[max(0, local_start - 45) : local_start + 35].lower()
    if any(k in window for k in ["launch date", "should launch", "launch on", "launch by", "go live on"]):
        return "launch_date"
    if any(k in window for k in ["must be live", "deadline", "due by", "no later than", "final date"]):
        return "deadline"
    if any(k in window for k in ["beta", "demo", "prototype", "draft", "review", "mvp", "phase 1"]):
        return "milestone"
    if any(k in window for k in ["event date", "event on", "starts on"]):
        return "event_date"
    return "deadline_unspecified"


def _make_req(
    req_id: str,
    concept: str,
    category: str,
    requirement: str,
    status: str,
    span_dict: Dict[str, Any],
    explanation: str,
    priority: str = "medium",
    question: Optional[str] = None,
    meta: Optional[Dict[str, Any]] = None,
    source_type: str = "original_client_message",
) -> Dict[str, Any]:
    return {
        "id": req_id,
        "concept": concept,
        "category": category,
        "requirement": requirement,
        "status": status,
        "source_quote": span_dict["quote"],
        "source_type": source_type,
        "start": span_dict["start"],
        "end": span_dict["end"],
        "explanation": explanation,
        "priority": priority,
        "question": question,
        "confirmed_by_user": status == "confirmed",
        "score_bucket": None,
        "meta": meta or {},
        "revision_history": [
            {
                "action": "extracted",
                "status": status,
                "note": "Extracted from original client message",
            }
        ],
    }


def _detect_project_type(original: str, sentences: List[TextSpan]) -> Dict[str, Any]:
    """Identify the primary project type and its exact source quote."""
    for rule in PROJECT_TYPE_RULES:
        for pat in rule["patterns"]:
            match = re.search(pat, original, re.IGNORECASE)
            if match:
                span = find_exact_span(original, match.start(), match.end())
                # Find containing sentence for display quote
                sent_text = original
                for s in sentences:
                    if s.start <= span["start"] and span["end"] <= s.end:
                        sent_text = s.text
                        break
                return {
                    "type": rule["type"],
                    "label": rule["label"],
                    "display_noun": rule["display_noun"],
                    "start": span["start"],
                    "end": span["end"],
                    "quote": span["quote"],
                    "sentence_quote": sent_text,
                }
    return {
        "type": "general",
        "label": "General Software / Digital Project",
        "display_noun": "project",
        "start": None,
        "end": None,
        "quote": None,
        "sentence_quote": None,
    }


def extract_requirements(prep: PreprocessedText) -> Dict[str, Any]:
    """
    Extract all structured requirements, metadata, and unmatched segments
    from preprocessed client text.
    """
    original = prep.original
    sentences = segment_sentences(original)
    project_type = _detect_project_type(original, sentences)

    requirements: List[Dict[str, Any]] = []
    occupied_spans: List[Tuple[int, int]] = []
    matched_sentence_indices: set[int] = set()
    extracted_dates: List[Dict[str, Any]] = []
    extracted_budgets: List[Dict[str, Any]] = []
    named_pages: List[str] = []
    page_count_value: Optional[int] = None

    counter = 1

    def next_id() -> str:
        nonlocal counter
        rid = f"REQ-{counter:03d}"
        counter += 1
        return rid

    # 1. Project Type requirement (confirmed if explicitly mentioned and not negated/hedged)
    if project_type["quote"]:
        pt_start, pt_end = project_type["start"], project_type["end"]
        pt_sent = next(
            (s for s in sentences if s.start <= pt_start and pt_end <= s.end),
            TextSpan(0, original, 0, len(original)),
        )
        cl, sc = _find_subclause_for_pos(original, pt_sent, pt_start, pt_end)
        status, expl = classify_local_context(
            sc.text, cl.text, pt_sent.text, pt_start - sc.start, pt_end - sc.start
        )
        req_title = project_type["label"]
        # Use cleaner sentence quote when short enough for readability
        pt_span = {"start": pt_start, "end": pt_end, "quote": project_type["quote"]}
        requirements.append(
            _make_req(
                req_id=next_id(),
                concept=f"project_type_{project_type['type']}",
                category="Project Type",
                requirement=req_title,
                status=status,
                span_dict=pt_span,
                explanation=expl,
                priority="high",
                meta={"project_type": project_type["type"]},
            )
        )
        matched_sentence_indices.add(pt_sent.index)
        # Keep project_type recorded, but don't block feature extractor from also extracting
        # explicit features (e.g. "booking system") that happen to match a project type noun.

    # 2. Extract Content Ownership first (so "I'll send the photos" doesn't double-match vaguely)
    for sent in sentences:
        for rule in CONTENT_OWNERSHIP_PATTERNS:
            for pat in rule["patterns"]:
                for m in re.finditer(pat, sent.text, re.IGNORECASE):
                    abs_s = sent.start + m.start()
                    abs_e = sent.start + m.end()
                    if _overlaps(abs_s, abs_e, occupied_spans):
                        continue
                    cl, sc = _find_subclause_for_pos(original, sent, abs_s, abs_e)
                    status, expl = classify_local_context(
                        sc.text, cl.text, sent.text, abs_s - sc.start, abs_e - sc.start
                    )
                    span_dict = find_exact_span(original, abs_s, abs_e)
                    requirements.append(
                        _make_req(
                            req_id=next_id(),
                            concept=rule["concept"],
                            category=rule["category"],
                            requirement=rule["label"],
                            status=status,
                            span_dict=span_dict,
                            explanation=expl,
                            priority="medium",
                            meta={"owner": rule["owner"]},
                        )
                    )
                    occupied_spans.append((span_dict["start"], span_dict["end"]))
                    matched_sentence_indices.add(sent.index)

    # 3. Extract Budget (ranges before singles)
    for sent in sentences:
        local_budget_ranges: List[Tuple[int, int]] = []
        for m in _BUDGET_RANGE_RE.finditer(sent.text):
            abs_s = sent.start + m.start()
            abs_e = sent.start + m.end()
            cl, sc = _find_subclause_for_pos(original, sent, abs_s, abs_e)
            status, expl = classify_local_context(
                sc.text, cl.text, sent.text, abs_s - sc.start, abs_e - sc.start
            )
            span_dict = find_exact_span(original, abs_s, abs_e)
            label = f"Budget range: {span_dict['quote']}"
            req = _make_req(
                req_id=next_id(),
                concept="budget",
                category="Budget",
                requirement=label,
                status=status,
                span_dict=span_dict,
                explanation=expl,
                priority="high",
                meta={"amount_text": span_dict["quote"], "is_range": True},
            )
            requirements.append(req)
            extracted_budgets.append({"req_id": req["id"], "text": span_dict["quote"], "span": span_dict, "is_range": True})
            local_budget_ranges.append((m.start(), m.end()))
            occupied_spans.append((span_dict["start"], span_dict["end"]))
            matched_sentence_indices.add(sent.index)

        for regex in (_BUDGET_SINGLE_RE, _BUDGET_WORD_RE):
            for m in regex.finditer(sent.text):
                if any(m.start() < e and m.end() > s for s, e in local_budget_ranges):
                    continue
                abs_s = sent.start + m.start()
                abs_e = sent.start + m.end()
                if _overlaps(abs_s, abs_e, occupied_spans):
                    continue
                cl, sc = _find_subclause_for_pos(original, sent, abs_s, abs_e)
                status, expl = classify_local_context(
                    sc.text, cl.text, sent.text, abs_s - sc.start, abs_e - sc.start
                )
                span_dict = find_exact_span(original, abs_s, abs_e)
                # Ensure it's not part of a non-budget phrase (like "price per item")
                ctx_around = sent.text[max(0, m.start() - 25) : min(len(sent.text), m.end() + 20)].lower()
                is_unit_price = any(u in ctx_around for u in ["per item", "each product", "per ticket", "entry fee"])
                category_label = "Pricing Constraint" if is_unit_price else "Budget"
                concept_name = "unit_pricing" if is_unit_price else "budget"
                label = f"{'Pricing note' if is_unit_price else 'Budget'}: {span_dict['quote']}"
                req = _make_req(
                    req_id=next_id(),
                    concept=concept_name,
                    category=category_label,
                    requirement=label,
                    status=status,
                    span_dict=span_dict,
                    explanation=expl,
                    priority="high" if not is_unit_price else "medium",
                    meta={"amount_text": span_dict["quote"], "is_range": False},
                )
                requirements.append(req)
                if not is_unit_price:
                    extracted_budgets.append({"req_id": req["id"], "text": span_dict["quote"], "span": span_dict, "is_range": False})
                local_budget_ranges.append((m.start(), m.end()))
                occupied_spans.append((span_dict["start"], span_dict["end"]))
                matched_sentence_indices.add(sent.index)

    # 4. Extract explicit dates and relative deadlines
    for sent in sentences:
        local_date_hits: List[Tuple[int, int]] = []
        # DMY e.g. 15 February 2027
        for m in _DATE_DMY_RE.finditer(sent.text):
            day = int(m.group(1))
            month = _MONTH_MAP[m.group(2).lower()]
            year = m.group(3)
            iso = _normalize_date(year, month, day)
            abs_s = sent.start + m.start()
            abs_e = sent.start + m.end()
            cl, sc = _find_subclause_for_pos(original, sent, abs_s, abs_e)
            status, expl = classify_local_context(
                sc.text, cl.text, sent.text, abs_s - sc.start, abs_e - sc.start
            )
            role = _detect_date_role(sent.text, m.start())
            role_label = {
                "launch_date": "Launch target",
                "deadline": "Deadline",
                "milestone": "Milestone date",
                "event_date": "Event date",
                "deadline_unspecified": "Target deadline",
            }.get(role, "Target date")
            span_dict = find_exact_span(original, abs_s, abs_e)
            req = _make_req(
                req_id=next_id(),
                concept="deadline_date",
                category="Timeline",
                requirement=f"{role_label}: {span_dict['quote']}",
                status=status,
                span_dict=span_dict,
                explanation=expl,
                priority="high",
                meta={"date_iso": iso, "date_text": span_dict["quote"], "role": role, "sentence_quote": sent.text},
            )
            requirements.append(req)
            extracted_dates.append({
                "req_id": req["id"],
                "date_iso": iso,
                "date_text": span_dict["quote"],
                "role": role,
                "span": span_dict,
                "sentence_quote": sent.text,
            })
            local_date_hits.append((m.start(), m.end()))
            occupied_spans.append((span_dict["start"], span_dict["end"]))
            matched_sentence_indices.add(sent.index)

        # MDY e.g. February 15, 2027
        for m in _DATE_MDY_RE.finditer(sent.text):
            if any(m.start() < e and m.end() > s for s, e in local_date_hits):
                continue
            month = _MONTH_MAP[m.group(1).lower()]
            day = int(m.group(2))
            year = m.group(3)
            iso = _normalize_date(year, month, day)
            abs_s = sent.start + m.start()
            abs_e = sent.start + m.end()
            cl, sc = _find_subclause_for_pos(original, sent, abs_s, abs_e)
            status, expl = classify_local_context(
                sc.text, cl.text, sent.text, abs_s - sc.start, abs_e - sc.start
            )
            role = _detect_date_role(sent.text, m.start())
            role_label = {
                "launch_date": "Launch target",
                "deadline": "Deadline",
                "milestone": "Milestone date",
                "event_date": "Event date",
                "deadline_unspecified": "Target deadline",
            }.get(role, "Target date")
            span_dict = find_exact_span(original, abs_s, abs_e)
            req = _make_req(
                req_id=next_id(),
                concept="deadline_date",
                category="Timeline",
                requirement=f"{role_label}: {span_dict['quote']}",
                status=status,
                span_dict=span_dict,
                explanation=expl,
                priority="high",
                meta={"date_iso": iso, "date_text": span_dict["quote"], "role": role, "sentence_quote": sent.text},
            )
            requirements.append(req)
            extracted_dates.append({
                "req_id": req["id"],
                "date_iso": iso,
                "date_text": span_dict["quote"],
                "role": role,
                "span": span_dict,
                "sentence_quote": sent.text,
            })
            local_date_hits.append((m.start(), m.end()))
            occupied_spans.append((span_dict["start"], span_dict["end"]))
            matched_sentence_indices.add(sent.index)

        # ISO e.g. 2027-05-12
        for m in _DATE_ISO_RE.finditer(sent.text):
            if any(m.start() < e and m.end() > s for s, e in local_date_hits):
                continue
            iso = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
            abs_s = sent.start + m.start()
            abs_e = sent.start + m.end()
            cl, sc = _find_subclause_for_pos(original, sent, abs_s, abs_e)
            status, expl = classify_local_context(
                sc.text, cl.text, sent.text, abs_s - sc.start, abs_e - sc.start
            )
            role = _detect_date_role(sent.text, m.start())
            span_dict = find_exact_span(original, abs_s, abs_e)
            req = _make_req(
                req_id=next_id(),
                concept="deadline_date",
                category="Timeline",
                requirement=f"Target deadline: {span_dict['quote']}",
                status=status,
                span_dict=span_dict,
                explanation=expl,
                priority="high",
                meta={"date_iso": iso, "date_text": span_dict["quote"], "role": role, "sentence_quote": sent.text},
            )
            requirements.append(req)
            extracted_dates.append({
                "req_id": req["id"],
                "date_iso": iso,
                "date_text": span_dict["quote"],
                "role": role,
                "span": span_dict,
                "sentence_quote": sent.text,
            })
            occupied_spans.append((span_dict["start"], span_dict["end"]))
            matched_sentence_indices.add(sent.index)

        # Relative durations e.g. "within 2 weeks"
        for m in _RELATIVE_TIMELINE_RE.finditer(sent.text):
            if any(m.start() < e and m.end() > s for s, e in local_date_hits):
                continue
            abs_s = sent.start + m.start()
            abs_e = sent.start + m.end()
            if _overlaps(abs_s, abs_e, occupied_spans):
                continue
            cl, sc = _find_subclause_for_pos(original, sent, abs_s, abs_e)
            status, expl = classify_local_context(
                sc.text, cl.text, sent.text, abs_s - sc.start, abs_e - sc.start
            )
            span_dict = find_exact_span(original, abs_s, abs_e)
            requirements.append(
                _make_req(
                    req_id=next_id(),
                    concept="deadline_relative",
                    category="Timeline",
                    requirement=f"Delivery window: {span_dict['quote']}",
                    status=status,
                    span_dict=span_dict,
                    explanation=expl,
                    priority="high",
                    meta={"duration_text": span_dict["quote"]},
                )
            )
            occupied_spans.append((span_dict["start"], span_dict["end"]))
            matched_sentence_indices.add(sent.index)

    # 5. Extract Page Count (e.g. "two-page", "5 pages")
    for sent in sentences:
        for m in _PAGE_COUNT_RE.finditer(sent.text):
            abs_s = sent.start + m.start()
            abs_e = sent.start + m.end()
            raw_num = m.group(1).lower()
            count = int(raw_num) if raw_num.isdigit() else NUMBER_WORDS.get(raw_num)
            if count is None:
                continue
            page_count_value = count
            cl, sc = _find_subclause_for_pos(original, sent, abs_s, abs_e)
            status, expl = classify_local_context(
                sc.text, cl.text, sent.text, abs_s - sc.start, abs_e - sc.start
            )
            span_dict = find_exact_span(original, abs_s, abs_e)
            word_label = "page" if count == 1 else "pages"
            requirements.append(
                _make_req(
                    req_id=next_id(),
                    concept="page_count",
                    category="Pages",
                    requirement=f"{count} {word_label} website",
                    status=status,
                    span_dict=span_dict,
                    explanation=expl,
                    priority="high",
                    meta={"page_count": count},
                )
            )
            occupied_spans.append((span_dict["start"], span_dict["end"]))
            matched_sentence_indices.add(sent.index)
            break

    # 6. Extract named pages when explicitly listed as pages
    page_name_pattern = re.compile(
        r"\b(" + "|".join(re.escape(p) for p in sorted(KNOWN_PAGES, key=len, reverse=True)) + r")\s+page\b",
        re.IGNORECASE,
    )
    for sent in sentences:
        for m in page_name_pattern.finditer(sent.text):
            pname = m.group(1).title()
            if pname not in named_pages:
                named_pages.append(pname)
            abs_s = sent.start + m.start()
            abs_e = sent.start + m.end()
            if not _overlaps(abs_s, abs_e, occupied_spans):
                cl, sc = _find_subclause_for_pos(original, sent, abs_s, abs_e)
                status, expl = classify_local_context(
                    sc.text, cl.text, sent.text, abs_s - sc.start, abs_e - sc.start
                )
                span_dict = find_exact_span(original, abs_s, abs_e)
                requirements.append(
                    _make_req(
                        req_id=next_id(),
                        concept=f"page_{m.group(1).lower().replace(' ', '_')}",
                        category="Pages",
                        requirement=f"{pname} page",
                        status=status,
                        span_dict=span_dict,
                        explanation=expl,
                        priority="medium",
                        meta={"page_name": pname},
                    )
                )
                occupied_spans.append((span_dict["start"], span_dict["end"]))
                matched_sentence_indices.add(sent.index)

    # 7. Extract Features from FEATURE_CATALOG (per-sentence, preserving multiple mentions across clauses for conflict detection!)
    seen_concept_status: set[Tuple[str, str]] = set()
    for sent in sentences:
        # Collect matches sorted by start position and preferring longer matches when overlapping
        hits: List[Tuple[int, int, Dict[str, Any]]] = []
        for feat in FEATURE_CATALOG:
            for pat in feat["patterns"]:
                for m in re.finditer(pat, sent.text, re.IGNORECASE):
                    hits.append((m.start(), m.end(), feat))

        # Sort by start asc, length desc
        hits.sort(key=lambda h: (h[0], -(h[1] - h[0])))
        local_used: List[Tuple[int, int]] = []

        for ls, le, feat in hits:
            if any(ls < ue and le > us for us, ue in local_used):
                continue
            abs_s = sent.start + ls
            abs_e = sent.start + le
            # Allow overlapping with project_type ONLY if it's not a pure duplicate — usually skip occupied spans
            if _overlaps(abs_s, abs_e, occupied_spans):
                continue
            cl, sc = _find_subclause_for_pos(original, sent, abs_s, abs_e)
            status, expl = classify_local_context(
                sc.text,
                cl.text,
                sent.text,
                abs_s - sc.start,
                abs_e - sc.start,
                force_unclear=bool(feat.get("vague_only")),
            )
            if feat.get("vague_only"):
                expl = feat.get("explanation", expl)

            # Deduplicate identical (concept, status) pairs to avoid noisy duplicates
            key = (feat["concept"], status)
            if key in seen_concept_status:
                local_used.append((ls, le))
                continue

            span_dict = find_exact_span(original, abs_s, abs_e)
            seen_concept_status.add(key)
            requirements.append(
                _make_req(
                    req_id=next_id(),
                    concept=feat["concept"],
                    category=feat["category"],
                    requirement=feat["label"],
                    status=status,
                    span_dict=span_dict,
                    explanation=expl,
                    priority=feat.get("priority", "medium"),
                    question=feat.get("question"),
                    meta={"scope_impact": feat.get("scope_impact", [])},
                )
            )
            local_used.append((ls, le))
            occupied_spans.append((span_dict["start"], span_dict["end"]))
            matched_sentence_indices.add(sent.index)

    # 8. Extract explicit Technical Constraints / platforms
    seen_tech: set[str] = set()
    for sent in sentences:
        for m in _TECH_STACK_RE.finditer(sent.text):
            tech = m.group(1)
            tech_key = tech.lower()
            if tech_key in seen_tech:
                continue
            abs_s = sent.start + m.start()
            abs_e = sent.start + m.end()
            if _overlaps(abs_s, abs_e, occupied_spans):
                continue
            cl, sc = _find_subclause_for_pos(original, sent, abs_s, abs_e)
            status, expl = classify_local_context(
                sc.text, cl.text, sent.text, abs_s - sc.start, abs_e - sc.start
            )
            span_dict = find_exact_span(original, abs_s, abs_e)
            seen_tech.add(tech_key)
            requirements.append(
                _make_req(
                    req_id=next_id(),
                    concept=f"tech_{tech_key}",
                    category="Technical Constraint",
                    requirement=f"Platform / technology: {tech}",
                    status=status,
                    span_dict=span_dict,
                    explanation=expl,
                    priority="medium",
                )
            )
            occupied_spans.append((span_dict["start"], span_dict["end"]))
            matched_sentence_indices.add(sent.index)

    # 9. Extract Target Audience if explicitly stated
    for sent in sentences:
        for m in _AUDIENCE_RE.finditer(sent.text):
            abs_s = sent.start + m.start()
            abs_e = sent.start + m.end()
            if _overlaps(abs_s, abs_e, occupied_spans):
                continue
            cl, sc = _find_subclause_for_pos(original, sent, abs_s, abs_e)
            status, expl = classify_local_context(
                sc.text, cl.text, sent.text, abs_s - sc.start, abs_e - sc.start
            )
            span_dict = find_exact_span(original, abs_s, abs_e)
            requirements.append(
                _make_req(
                    req_id=next_id(),
                    concept="target_audience",
                    category="Target Audience",
                    requirement=f"Target audience: {m.group(1).strip()}",
                    status=status,
                    span_dict=span_dict,
                    explanation=expl,
                    priority="low",
                )
            )
            occupied_spans.append((span_dict["start"], span_dict["end"]))
            matched_sentence_indices.add(sent.index)
            break

    # 10. Extract Acceptance Criteria if stated
    for sent in sentences:
        if _ACCEPTANCE_RE.search(sent.text):
            span_dict = find_exact_span(original, sent.start, sent.end)
            requirements.append(
                _make_req(
                    req_id=next_id(),
                    concept="acceptance_criteria",
                    category="Acceptance Criteria",
                    requirement="Acceptance criteria mentioned",
                    status="confirmed",
                    span_dict=span_dict,
                    explanation="Explicit approval or completion criteria were provided in this sentence.",
                    priority="medium",
                )
            )
            matched_sentence_indices.add(sent.index)

    # 11. Extract Vague Terms (always marked 'unclear')
    seen_vague: set[str] = set()
    for sent in sentences:
        for vrule in VAGUE_TERMS:
            if vrule["concept"] in seen_vague:
                continue
            for pat in vrule["patterns"]:
                m = re.search(pat, sent.text, re.IGNORECASE)
                if m:
                    abs_s = sent.start + m.start()
                    abs_e = sent.start + m.end()
                    if _overlaps(abs_s, abs_e, occupied_spans):
                        continue
                    span_dict = find_exact_span(original, abs_s, abs_e)
                    seen_vague.add(vrule["concept"])
                    requirements.append(
                        _make_req(
                            req_id=next_id(),
                            concept=vrule["concept"],
                            category=vrule["category"],
                            requirement=vrule["label"],
                            status="unclear",
                            span_dict=span_dict,
                            explanation=vrule["explanation"],
                            priority="high" if vrule["category"] in ("Budget", "Timeline") else "medium",
                            question=vrule["question"],
                        )
                    )
                    occupied_spans.append((span_dict["start"], span_dict["end"]))
                    matched_sentence_indices.add(sent.index)
                    break

    # 12. Identify unmatched / unsupported sentences for manual review (never silently drop content!)
    unmatched_segments: List[Dict[str, Any]] = []
    for sent in sentences:
        if sent.index not in matched_sentence_indices and len(sent.text.strip()) >= 4:
            # Skip pure polite sign-offs
            if re.match(r"^(?:thanks?|thank\s+you|regards|hi|hello|hey|please\s+let\s+me\s+know)[.!,\s]*$", sent.text.strip(), re.IGNORECASE):
                continue
            unmatched_segments.append({
                "start": sent.start,
                "end": sent.end,
                "quote": sent.text,
            })

    return {
        "project_type": project_type,
        "sentences": [
            {"index": s.index, "text": s.text, "start": s.start, "end": s.end}
            for s in sentences
        ],
        "requirements": requirements,
        "extracted_dates": extracted_dates,
        "extracted_budgets": extracted_budgets,
        "named_pages": named_pages,
        "page_count": page_count_value,
        "unmatched_segments": unmatched_segments,
    }
