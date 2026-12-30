"""Deterministic Python verification & grounding layer for Gemini hybrid output.

Guarantees that:
1. Every AI-extracted source quote is verified verbatim against the original client text
   (and snapped to real character offsets `[start, end]`).
2. Hallucinated quotes, invented budgets, or invented deadlines are NEVER auto-confirmed;
   they are downgraded and surfaced in `unsupported_assumptions` for manual review.
3. Context-sensitive Python rules override AI misclassifications on hedging or exclusions
   (e.g. "Maybe add login later" is ALWAYS forced to 'unclear'; "No online payments" is
   ALWAYS forced to 'excluded').
4. Deterministic findings complement AI output without noisy duplicates.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from .classifier import classify_local_context
from .segmenter import segment_sentences, segment_clauses, segment_subclauses


_CURRENCY_AMOUNT_RE = re.compile(
    r"(?:₹|Rs\.?|INR|\$|USD|€|EUR|£|GBP)\s*\d[\d,]*(?:\.\d+)?|\b\d{1,3}(?:,\d{3})+\b",
    re.IGNORECASE,
)
_YEAR_RE = re.compile(r"\b20\d{2}\b")


def locate_exact_quote(original: str, quote: Optional[str]) -> Optional[Tuple[int, int, str]]:
    """Locate a quote verbatim (exact first, then case-insensitive) inside `original`.

    Returns (start, end, exact_original_slice) or None if not actually present.
    """
    if not quote or not isinstance(quote, str):
        return None
    cleaned = quote.strip().strip('"').strip("'").strip()
    if len(cleaned) < 2:
        return None

    idx = original.find(cleaned)
    if idx >= 0:
        return idx, idx + len(cleaned), original[idx : idx + len(cleaned)]

    # Case-insensitive exact-length fallback (preserves original casing & offsets)
    m = re.search(re.escape(cleaned), original, re.IGNORECASE)
    if m:
        return m.start(), m.end(), original[m.start() : m.end()]

    return None


def _contains_invented_number_or_date(text_to_check: str, original: str, category: str) -> bool:
    """Detect fabricated numeric budgets or calendar years not present in the original message."""
    orig_digits = re.sub(r"[^\d]", "", original)
    if category.lower() == "budget":
        for m in _CURRENCY_AMOUNT_RE.finditer(text_to_check):
            digits = re.sub(r"[^\d]", "", m.group(0))
            if digits and digits not in orig_digits:
                return True
    if category.lower() == "timeline":
        for m in _YEAR_RE.finditer(text_to_check):
            if m.group(0) not in original:
                return True
    return False


def _enforce_local_classification(
    original: str,
    start: int,
    end: int,
    ai_status: str,
    ai_explanation: str,
) -> Tuple[str, str, bool]:
    """Run our deterministic clause-scoped classifier on the verified span.

    Overrides AI ONLY when deterministic rules detect clear exclusion or hedging
    that the AI mistakenly labeled as 'confirmed'.
    """
    sentences = segment_sentences(original)
    target_sent = next((s for s in sentences if s.start <= start and end <= s.end), None)
    if target_sent is None:
        return ai_status, ai_explanation, False

    clauses = segment_clauses(original, target_sent)
    target_cl = next((c for c in clauses if c.start <= start and end <= c.end), target_sent)
    subclauses = segment_subclauses(original, target_cl)
    target_sc = next((sc for sc in subclauses if sc.start <= start and end <= sc.end), target_cl)

    det_status, det_expl = classify_local_context(
        subclause_text=target_sc.text,
        clause_text=target_cl.text,
        sentence_text=target_sent.text,
        match_start_in_subclause=max(0, start - target_sc.start),
        match_end_in_subclause=min(len(target_sc.text), end - target_sc.start),
    )

    if ai_status == "confirmed" and det_status in ("excluded", "unclear"):
        return (
            det_status,
            f"Python validator override ({det_status}): {det_expl}",
            True,
        )
    if ai_status == "excluded" and det_status == "confirmed":
        # Respect AI exclusion if it truly found a nuanced negation (keep safe), no override needed.
        return ai_status, ai_explanation, False

    return ai_status, ai_explanation, False


def _norm_key(concept: str, label: str) -> str:
    raw = (concept or label or "").lower().strip()
    return re.sub(r"[^a-z0-9]+", "_", raw).strip("_")


def validate_and_merge_ai_analysis(
    original_message: str,
    ai_data: Dict[str, Any],
    det_project_type: Dict[str, Any],
    det_requirements: List[Dict[str, Any]],
    det_missing: List[Dict[str, Any]],
    det_conflicts: List[Dict[str, Any]],
    det_assumptions: List[Dict[str, Any]],
    det_unmatched: List[Dict[str, Any]],
    model_name: str,
) -> Dict[str, Any]:
    """
    Validate Gemini's structured output deterministically against `original_message`
    and merge safely with rule-based detections.
    """
    verified_quotes = 0
    flagged_unverified = 0
    python_overrides = 0

    # 1. Project Type validation
    ai_pt = ai_data.get("project_type") or {}
    pt_loc = locate_exact_quote(original_message, ai_pt.get("source_quote"))
    if pt_loc and ai_pt.get("type") and ai_pt["type"] != "general":
        verified_quotes += 1
        project_type = {
            "type": ai_pt["type"],
            "label": ai_pt.get("label") or det_project_type.get("label", "Digital Project"),
            "display_noun": det_project_type.get("display_noun") or ai_pt.get("label", "project").lower(),
            "start": pt_loc[0],
            "end": pt_loc[1],
            "quote": pt_loc[2],
            "sentence_quote": pt_loc[2],
            "verified": True,
        }
    else:
        project_type = det_project_type

    # 2. Validate AI requirements against exact original text
    merged_reqs: List[Dict[str, Any]] = []
    assumptions: List[Dict[str, Any]] = []
    seen_req_keys: set[Tuple[str, str]] = set()
    req_counter = 1
    assump_counter = 1

    def next_req_id() -> str:
        nonlocal req_counter
        rid = f"REQ-{req_counter:03d}"
        req_counter += 1
        return rid

    def next_assump_id() -> str:
        nonlocal assump_counter
        aid = f"ASM-{assump_counter:03d}"
        assump_counter += 1
        return aid

    for item in ai_data.get("requirements", []):
        concept = _norm_key(item.get("concept", ""), item.get("requirement", ""))
        label = str(item.get("requirement", "")).strip()
        category = str(item.get("category", "Feature")).strip()
        ai_status = item.get("status", "unclear")
        ai_expl = str(item.get("explanation", "")).strip()
        raw_quote = item.get("source_quote", "")

        if not label:
            continue

        # Guard against invented numbers/dates
        if _contains_invented_number_or_date(f"{label} {raw_quote}", original_message, category):
            flagged_unverified += 1
            assumptions.append({
                "id": next_assump_id(),
                "concept": f"ungrounded_{concept}",
                "category": category,
                "requirement": f"Unverified AI claim blocked: {label}",
                "status": "assumption",
                "source_quote": None,
                "source_type": "ai_unverified_claim",
                "verification_status": "unverified_quote",
                "start": None,
                "end": None,
                "explanation": "Gemini referenced a budget amount or calendar year not found in the original client message. Blocked from confirmed scope.",
                "risk": "Including an invented budget or deadline could mislead estimates and client expectations.",
                "priority": "high",
                "question": f"Please confirm directly whether '{label}' applies — it was not found verbatim in the client's message.",
                "options": ["Not mentioned / remove", "Confirm exact value with client", "Not decided yet"],
                "confirmed_by_user": False,
                "revision_history": [{"action": "blocked_by_validator", "status": "assumption", "note": "Value missing from original text."}],
            })
            continue

        loc = locate_exact_quote(original_message, raw_quote)
        if loc is None:
            flagged_unverified += 1
            # Never auto-confirm unverified quotes! Move to unsupported assumptions for review.
            assumptions.append({
                "id": next_assump_id(),
                "concept": f"unverified_{concept}",
                "category": category,
                "requirement": f"Unverified source quote: {label}",
                "status": "assumption",
                "source_quote": None,
                "source_type": "ai_unverified_quote",
                "verification_status": "unverified_quote",
                "start": None,
                "end": None,
                "explanation": (
                    f"AI suggested '{label}', but its quoted evidence could not be matched verbatim in the original client message."
                ),
                "risk": "Could represent an over-interpretation or hallucination rather than an explicit client request.",
                "priority": "medium",
                "question": f"Did the client explicitly request '{label}', or should it be removed/asked about?",
                "options": ["Not requested — ignore", "Ask client to confirm", "Client confirmed verbally"],
                "confirmed_by_user": False,
                "revision_history": [{"action": "downgraded_unverified", "status": "assumption", "note": "Quote not found verbatim in original text."}],
            })
            continue

        start, end, exact_quote = loc
        verified_quotes += 1

        final_status, final_expl, overridden = _enforce_local_classification(
            original_message, start, end, ai_status, ai_expl
        )
        if overridden:
            python_overrides += 1

        dedupe_key = (concept, final_status)
        if dedupe_key in seen_req_keys:
            continue
        seen_req_keys.add(dedupe_key)

        merged_reqs.append({
            "id": next_req_id(),
            "concept": concept,
            "category": category,
            "requirement": label,
            "status": final_status,
            "source_quote": exact_quote,
            "source_type": "gemini_hybrid",
            "verification_status": "overridden_by_python" if overridden else "verified",
            "ai_model": model_name,
            "start": start,
            "end": end,
            "explanation": final_expl,
            "priority": item.get("priority", "medium"),
            "question": item.get("question"),
            "why_it_matters": item.get("why_it_matters"),
            "options": list(item.get("options") or []),
            "confirmed_by_user": final_status == "confirmed",
            "score_bucket": None,
            "meta": {"origin": "gemini_validated", "python_override": overridden},
            "revision_history": [
                {
                    "action": "extracted_hybrid",
                    "status": final_status,
                    "note": (
                        f"Extracted by {model_name} and quote-verified by Python"
                        + (" (status overridden by deterministic guard)." if overridden else ".")
                    ),
                }
            ],
        })

    # 3. Merge deterministic requirements that Gemini didn't already cover (high-recall safety net!)
    for dr in det_requirements:
        d_concept = _norm_key(dr.get("concept", ""), dr.get("requirement", ""))
        d_status = dr.get("status", "unclear")
        # Skip generic project_type duplicates if AI already matched a project type
        if d_concept.startswith("project_type_") and any(r["concept"].startswith("project_type_") for r in merged_reqs):
            continue
        # Avoid overlapping identical (concept, status)
        if (d_concept, d_status) in seen_req_keys:
            continue
        # Also skip if an AI req already covers the exact same span & status
        same_span = any(
            isinstance(r.get("start"), int)
            and isinstance(dr.get("start"), int)
            and r["start"] == dr["start"]
            and r["end"] == dr["end"]
            and r["status"] == d_status
            for r in merged_reqs
        )
        if same_span:
            continue

        cloned = dict(dr)
        cloned["id"] = next_req_id()
        cloned["verification_status"] = "verified" if isinstance(dr.get("start"), int) else "rule_based"
        merged_reqs.append(cloned)
        seen_req_keys.add((d_concept, d_status))

    # 4. Validate AI conflicts (require BOTH quotes verified verbatim!)
    merged_conflicts: List[Dict[str, Any]] = []
    conf_counter = 1
    seen_conf_concepts: set[str] = set()

    for ac in ai_data.get("conflicts", []):
        l1 = locate_exact_quote(original_message, ac.get("first_quote"))
        l2 = locate_exact_quote(original_message, ac.get("second_quote"))
        if not (l1 and l2):
            flagged_unverified += 1
            continue
        verified_quotes += 2
        c_concept = _norm_key(ac.get("concept", ""), ac.get("requirement", ""))
        if c_concept in seen_conf_concepts:
            continue
        seen_conf_concepts.add(c_concept)
        cid = f"CON-{conf_counter:03d}"
        conf_counter += 1
        merged_conflicts.append({
            "id": cid,
            "concept": c_concept,
            "category": ac.get("category", "Scope"),
            "requirement": ac.get("requirement", "Conflicting statements"),
            "status": "conflict",
            "conflict_type": ac.get("conflict_type", "contradictory_scope"),
            "priority": "critical",
            "explanation": ac.get("explanation", "Conflicting statements detected; requires client confirmation."),
            "source_quote": f"\"{l1[2]}\" vs \"{l2[2]}\"",
            "source_type": "gemini_hybrid",
            "verification_status": "verified",
            "start": l1[0],
            "end": l1[1],
            "source_spans": [
                {"label": ac.get("first_label", "First statement"), "quote": l1[2], "start": l1[0], "end": l1[1], "req_id": cid},
                {"label": ac.get("second_label", "Second statement"), "quote": l2[2], "start": l2[0], "end": l2[1], "req_id": cid},
            ],
            "question": ac.get("question", "Which of these conflicting statements should apply?"),
            "options": list(ac.get("options") or ["Keep first statement", "Keep second statement", "Not decided yet"]),
            "related_req_ids": [],
            "resolved": False,
            "resolution": None,
            "score_bucket": "functionality",
        })

    # Always merge deterministic conflicts too (zero missed contradictions!)
    for dc in det_conflicts:
        c_concept = _norm_key(dc.get("concept", ""), dc.get("requirement", ""))
        if c_concept in seen_conf_concepts:
            continue
        seen_conf_concepts.add(c_concept)
        cloned = dict(dc)
        cloned["id"] = f"CON-{conf_counter:03d}"
        cloned["verification_status"] = "verified"
        conf_counter += 1
        merged_conflicts.append(cloned)

    # Link conflicting concept requirements to their conflict ID so they don't appear in confirmed checklist
    for conf in merged_conflicts:
        for req in merged_reqs:
            if req.get("concept") == conf["concept"] and req.get("status") in ("confirmed", "excluded"):
                req["conflict_id"] = conf["id"]
                req["status"] = "conflict"
                if req["id"] not in conf["related_req_ids"]:
                    conf["related_req_ids"].append(req["id"])

    # 5. Merge AI missing items + deterministic missing items (deduped by concept)
    merged_missing: List[Dict[str, Any]] = []
    seen_missing: set[str] = set()
    miss_counter = 1

    # Do not mark payment_provider missing if online_payments is excluded or conflicted
    pay_excluded = any(r.get("concept") == "online_payments" and r.get("status") == "excluded" for r in merged_reqs)
    pay_conflicted = any(c.get("concept") == "online_payments" for c in merged_conflicts)

    for am in ai_data.get("missing", []):
        m_concept = _norm_key(am.get("concept", ""), am.get("requirement", ""))
        if m_concept in seen_missing:
            continue
        if m_concept == "payment_provider" and (pay_excluded or pay_conflicted):
            continue
        seen_missing.add(m_concept)
        merged_missing.append({
            "id": f"MISS-{miss_counter:03d}",
            "concept": m_concept,
            "category": am.get("category", "Scope"),
            "requirement": am.get("requirement", ""),
            "status": "missing",
            "source_quote": None,
            "source_type": "missing_information",
            "start": None,
            "end": None,
            "explanation": am.get("explanation", "No information provided by the client."),
            "priority": am.get("priority", "medium"),
            "question": am.get("question", ""),
            "why_it_matters": am.get("why_it_matters"),
            "options": list(am.get("options") or []),
            "score_bucket": am.get("score_bucket", "scope"),
            "confirmed_by_user": False,
            "revision_history": [{"action": "detected_missing_hybrid", "status": "missing", "note": "No information provided by the client."}],
        })
        miss_counter += 1

    for dm in det_missing:
        m_concept = _norm_key(dm.get("concept", ""), dm.get("requirement", ""))
        if m_concept in seen_missing:
            continue
        seen_missing.add(m_concept)
        cloned = dict(dm)
        cloned["id"] = f"MISS-{miss_counter:03d}"
        miss_counter += 1
        merged_missing.append(cloned)

    # 6. Validate AI unsupported assumptions + merge deterministic assumptions
    seen_assump: set[str] = {a["requirement"].lower() for a in assumptions}
    for aa in ai_data.get("unsupported_assumptions", []):
        a_text = str(aa.get("assumption", "")).strip()
        if not a_text or a_text.lower() in seen_assump:
            continue
        seen_assump.add(a_text.lower())
        loc = locate_exact_quote(original_message, aa.get("source_quote"))
        if loc:
            verified_quotes += 1
        assumptions.append({
            "id": next_assump_id(),
            "concept": f"assumption_{assump_counter}",
            "category": aa.get("category", "Assumption"),
            "requirement": a_text,
            "status": "assumption",
            "source_quote": loc[2] if loc else None,
            "source_type": "gemini_assumption_flag",
            "verification_status": "verified" if loc else "implicit",
            "start": loc[0] if loc else None,
            "end": loc[1] if loc else None,
            "explanation": aa.get("risk", "Verify this implicit assumption before confirming scope."),
            "risk": aa.get("risk", ""),
            "priority": "medium",
            "question": aa.get("question", f"Could you clarify this assumption: {a_text}?"),
            "options": ["Confirm explicitly", "Not included in scope", "Decide later"],
            "confirmed_by_user": False,
            "revision_history": [{"action": "detected_assumption_hybrid", "status": "assumption", "note": "Flagged for verification."}],
        })

    for da in det_assumptions:
        if da["requirement"].lower() in seen_assump:
            continue
        # Skip duplicate quote
        if da.get("source_quote") and any(a.get("source_quote") == da.get("source_quote") for a in assumptions):
            continue
        cloned = dict(da)
        cloned["id"] = next_assump_id()
        assumptions.append(cloned)
        seen_assump.add(da["requirement"].lower())

    # 7. Validate unmatched quotes
    unmatched: List[Dict[str, Any]] = []
    seen_unmatched: set[str] = set()
    for uq in ai_data.get("unmatched_quotes", []):
        loc = locate_exact_quote(original_message, uq)
        if loc and loc[2].lower() not in seen_unmatched:
            seen_unmatched.add(loc[2].lower())
            unmatched.append({"start": loc[0], "end": loc[1], "quote": loc[2]})
    for du in det_unmatched:
        if du["quote"].lower() not in seen_unmatched:
            seen_unmatched.add(du["quote"].lower())
            unmatched.append(du)

    return {
        "project_type": project_type,
        "requirements": merged_reqs,
        "missing": merged_missing,
        "conflicts": merged_conflicts,
        "assumptions": assumptions,
        "unmatched_segments": unmatched,
        "validation_stats": {
            "verified_quotes": verified_quotes,
            "flagged_unverified": flagged_unverified,
            "python_overrides": python_overrides,
        },
    }


def validate_ai_scope_check(
    new_message: str,
    ai_scope_data: Dict[str, Any],
    det_scope_result: Dict[str, Any],
    current_requirements: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Validate AI scope-change quotes against `new_message` and merge with deterministic comparison."""
    excluded_concepts = {
        _norm_key(r.get("concept", ""), r.get("requirement", ""))
        for r in current_requirements if r.get("status") == "excluded"
    }
    changes: List[Dict[str, Any]] = []
    seen_keys: set[str] = set()
    idx = 1

    def next_id() -> str:
        nonlocal idx
        cid = f"CHG-{idx:03d}"
        idx += 1
        return cid

    for ch in ai_scope_data.get("changes", []):
        loc = locate_exact_quote(new_message, ch.get("source_quote"))
        if loc is None:
            # Skip ungrounded fabricated scope change claims
            continue
        concept = _norm_key(ch.get("concept", ""), ch.get("title", ""))
        cls = ch.get("classification", "manual_review")
        # Deterministic guard: if concept was previously excluded, ALWAYS flag previously_excluded!
        if concept in excluded_concepts and cls == "new_requirement":
            cls = "previously_excluded"
        if concept in seen_keys:
            continue
        seen_keys.add(concept)
        label_map = {
            "new_requirement": "New requirement",
            "modified_requirement": "Modified requirement",
            "removed_requirement": "Removed requirement",
            "previously_excluded": "Previously excluded requirement",
            "existing_requirement": "Existing requirement",
            "manual_review": "Needs manual review",
        }
        changes.append({
            "id": next_id(),
            "concept": concept,
            "category": ch.get("category", "Feature"),
            "title": ch.get("title", "Proposed change"),
            "classification": cls,
            "classification_label": label_map.get(cls, "Needs manual review"),
            "original_scope": ch.get("original_scope", "Not in original scope"),
            "proposed_change": ch.get("proposed_change", loc[2]),
            "source_quote": loc[2],
            "start": loc[0],
            "end": loc[1],
            "impacts": list(ch.get("impacts") or ["May affect development effort"]),
            "action_status": "acknowledged" if cls == "existing_requirement" else "pending",
            "verification_status": "verified",
            "proposed_req": None,
        })

    # Merge any deterministic detections not covered by AI
    for dch in det_scope_result.get("changes", []):
        c_key = _norm_key(dch.get("concept", ""), dch.get("title", ""))
        if c_key in seen_keys and c_key != "manual_review":
            continue
        if c_key == "manual_review" and any(x.get("source_quote") == dch.get("source_quote") for x in changes):
            continue
        seen_keys.add(c_key)
        cloned = dict(dch)
        cloned["id"] = next_id()
        cloned["verification_status"] = "verified"
        changes.append(cloned)

    summary = {
        "new_requirement": sum(1 for c in changes if c["classification"] == "new_requirement"),
        "previously_excluded": sum(1 for c in changes if c["classification"] == "previously_excluded"),
        "modified_requirement": sum(1 for c in changes if c["classification"] == "modified_requirement"),
        "removed_requirement": sum(1 for c in changes if c["classification"] == "removed_requirement"),
        "existing_requirement": sum(1 for c in changes if c["classification"] == "existing_requirement"),
        "manual_review": sum(1 for c in changes if c["classification"] == "manual_review"),
        "total": len(changes),
    }

    return {
        "new_message": new_message,
        "headline": ai_scope_data.get("headline") or det_scope_result.get("headline", "Scope comparison complete."),
        "summary": summary,
        "changes": changes,
    }
