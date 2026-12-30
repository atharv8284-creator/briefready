"""Deterministic contradiction and multi-date/budget conflict detector."""

from typing import Any, Dict, List


def detect_conflicts(
    requirements: List[Dict[str, Any]],
    extracted_dates: List[Dict[str, Any]],
    extracted_budgets: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Detect contradictions WITHOUT silently picking a winner:
    1. Same canonical concept both confirmed/requested and excluded.
    2. Multiple different dates with the same explicit role (conflict) vs
       different/ambiguous roles (timeline clarification note — NOT auto-flagged as contradiction!).
    3. Multiple distinct non-range budgets.
    """
    conflicts: List[Dict[str, Any]] = []
    conflict_counter = 1

    def next_conf_id() -> str:
        nonlocal conflict_counter
        cid = f"CON-{conflict_counter:03d}"
        conflict_counter += 1
        return cid

    # 1. Concept contradiction: confirmed vs excluded
    by_concept: Dict[str, List[Dict[str, Any]]] = {}
    for req in requirements:
        c = req.get("concept", "")
        if not c or c.startswith(("vague_", "project_type_", "page_")):
            continue
        by_concept.setdefault(c, []).append(req)

    for concept, items in by_concept.items():
        confirmed_items = [r for r in items if r["status"] == "confirmed"]
        excluded_items = [r for r in items if r["status"] == "excluded"]
        if confirmed_items and excluded_items:
            pos = confirmed_items[0]
            neg = excluded_items[0]
            cid = next_conf_id()

            # Mark both source requirements so UI & checklist know they are in active conflict
            pos["conflict_id"] = cid
            pos["status"] = "conflict"
            neg["conflict_id"] = cid
            neg["status"] = "conflict"

            conflicts.append({
                "id": cid,
                "concept": concept,
                "category": pos["category"],
                "requirement": f"Conflicting statements about {pos['requirement'].lower()}",
                "status": "conflict",
                "conflict_type": "exclusion_vs_request",
                "priority": "critical",
                "explanation": (
                    f"The client both excluded and requested {pos['requirement'].lower()}. "
                    "BriefReady will not choose between these statements automatically."
                ),
                "source_quote": f"\"{neg['source_quote']}\" vs \"{pos['source_quote']}\"",
                "source_type": "original_client_message",
                "start": pos["start"],
                "end": pos["end"],
                "source_spans": [
                    {
                        "label": "Excluded statement",
                        "quote": neg["source_quote"],
                        "start": neg["start"],
                        "end": neg["end"],
                        "req_id": neg["id"],
                    },
                    {
                        "label": "Requested statement",
                        "quote": pos["source_quote"],
                        "start": pos["start"],
                        "end": pos["end"],
                        "req_id": pos["id"],
                    },
                ],
                "question": (
                    f"You mentioned both excluding and including {pos['requirement'].lower()}. "
                    f"Should {pos['requirement'].lower()} be included in this project or excluded?"
                ),
                "options": [
                    f"Include {pos['requirement'].lower()}",
                    f"Exclude {pos['requirement'].lower()}",
                    "Keep as optional future phase",
                    "Not decided yet",
                ],
                "related_req_ids": [neg["id"], pos["id"]],
                "resolved": False,
                "resolution": None,
                "score_bucket": "functionality" if pos["category"] in ("Payment", "Feature", "Authentication", "Booking") else "scope",
            })

    # 2. Multiple / Conflicting Dates
    distinct_dates: List[Dict[str, Any]] = []
    seen_keys: set[str] = set()
    for d in extracted_dates:
        key = d.get("date_iso") or d.get("date_text", "").lower()
        if key not in seen_keys:
            seen_keys.add(key)
            distinct_dates.append(d)

    if len(distinct_dates) >= 2:
        d1, d2 = distinct_dates[0], distinct_dates[1]
        same_role = (
            d1.get("role") == d2.get("role")
            and d1.get("role") in ("launch_date", "deadline", "event_date")
        )
        # Also detect explicit wording like "launch date is ..." matching "launch on ..."
        if same_role:
            cid = next_conf_id()
            # Flag the timeline reqs as conflicted
            for req in requirements:
                if req["id"] in (d1["req_id"], d2["req_id"]):
                    req["status"] = "conflict"
                    req["conflict_id"] = cid
            conflicts.append({
                "id": cid,
                "concept": "deadline_conflict",
                "category": "Timeline",
                "requirement": f"Conflicting dates: {d1['date_text']} vs {d2['date_text']}",
                "status": "conflict",
                "conflict_type": "conflicting_dates",
                "priority": "critical",
                "explanation": (
                    f"Two different {d1['role'].replace('_', ' ')}s were stated "
                    f"({d1['date_text']} and {d2['date_text']}). Please confirm which date applies."
                ),
                "source_quote": f"\"{d1['date_text']}\" vs \"{d2['date_text']}\"",
                "source_type": "original_client_message",
                "start": d1["span"]["start"],
                "end": d1["span"]["end"],
                "source_spans": [
                    {
                        "label": "First date stated",
                        "quote": d1["date_text"],
                        "start": d1["span"]["start"],
                        "end": d1["span"]["end"],
                        "req_id": d1["req_id"],
                    },
                    {
                        "label": "Second date stated",
                        "quote": d2["date_text"],
                        "start": d2["span"]["start"],
                        "end": d2["span"]["end"],
                        "req_id": d2["req_id"],
                    },
                ],
                "question": (
                    f"You mentioned two different dates: {d1['date_text']} and {d2['date_text']}. "
                    "Which date is the confirmed launch date, or are these separate milestones?"
                ),
                "options": [
                    f"Use {d1['date_text']} as final launch date",
                    f"Use {d2['date_text']} as final launch date",
                    f"{d1['date_text']} is soft launch / target; {d2['date_text']} is final deadline",
                    "Not decided yet",
                ],
                "related_req_ids": [d1["req_id"], d2["req_id"]],
                "resolved": False,
                "resolution": None,
                "score_bucket": "timeline",
            })
        else:
            # Compatible / ambiguous multi-date scenario (e.g. launch target 10 Jan vs live-by 20 Jan):
            # DO NOT auto-mark as hard conflict; record both and add an UNCLEAR milestone clarification!
            earliest, latest = d1, d2
            if d1.get("date_iso") and d2.get("date_iso") and d1["date_iso"] > d2["date_iso"]:
                earliest, latest = d2, d1

            clarification_item = {
                "id": f"REQ-MULTI-DATE",
                "concept": "timeline_milestones",
                "category": "Timeline",
                "requirement": f"Two dates mentioned ({earliest['date_text']} & {latest['date_text']})",
                "status": "unclear",
                "source_quote": f"\"{earliest['sentence_quote']}\" / \"{latest['sentence_quote']}\"",
                "source_type": "original_client_message",
                "start": None,
                "end": None,
                "source_spans": [
                    {
                        "label": "Launch target",
                        "quote": earliest["date_text"],
                        "start": earliest["span"]["start"],
                        "end": earliest["span"]["end"],
                        "req_id": earliest["req_id"],
                    },
                    {
                        "label": "Latest deadline",
                        "quote": latest["date_text"],
                        "start": latest["span"]["start"],
                        "end": latest["span"]["end"],
                        "req_id": latest["req_id"],
                    },
                ],
                "explanation": (
                    f"Both {earliest['date_text']} and {latest['date_text']} appear in the request. "
                    "They may represent different milestones (e.g. target launch vs hard deadline) rather than a contradiction."
                ),
                "priority": "high",
                "question": (
                    f"You mentioned {earliest['date_text']} and {latest['date_text']}. "
                    "Do these represent different milestones (such as target launch vs. latest final deadline), or which date applies?"
                ),
                "options": [
                    f"{earliest['date_text']} is target launch; {latest['date_text']} is final deadline",
                    f"Target {earliest['date_text']} only",
                    f"Target {latest['date_text']} only",
                    "Not decided yet",
                ],
                "confirmed_by_user": False,
                "score_bucket": "timeline",
                "meta": {"multi_date": True, "earliest": earliest["date_text"], "latest": latest["date_text"]},
                "revision_history": [
                    {
                        "action": "extracted",
                        "status": "unclear",
                        "note": "Multiple dates recorded for milestone clarification",
                    }
                ],
            }
            requirements.append(clarification_item)

    # 3. Multiple distinct non-range budgets
    singles = [b for b in extracted_budgets if not b.get("is_range")]
    distinct_budget_texts = []
    seen_b = set()
    for b in singles:
        norm = b["text"].lower().replace(" ", "")
        if norm not in seen_b:
            seen_b.add(norm)
            distinct_budget_texts.append(b)

    if len(distinct_budget_texts) >= 2:
        b1, b2 = distinct_budget_texts[0], distinct_budget_texts[1]
        cid = next_conf_id()
        for req in requirements:
            if req["id"] in (b1["req_id"], b2["req_id"]):
                req["status"] = "conflict"
                req["conflict_id"] = cid
        conflicts.append({
            "id": cid,
            "concept": "budget_conflict",
            "category": "Budget",
            "requirement": f"Conflicting budgets: {b1['text']} vs {b2['text']}",
            "status": "conflict",
            "conflict_type": "conflicting_budgets",
            "priority": "critical",
            "explanation": (
                f"Two different budget amounts ({b1['text']} and {b2['text']}) were mentioned. "
                "Please confirm which figure is the approved budget."
            ),
            "source_quote": f"\"{b1['text']}\" vs \"{b2['text']}\"",
            "source_type": "original_client_message",
            "start": b1["span"]["start"],
            "end": b1["span"]["end"],
            "source_spans": [
                {
                    "label": "First budget stated",
                    "quote": b1["text"],
                    "start": b1["span"]["start"],
                    "end": b1["span"]["end"],
                    "req_id": b1["req_id"],
                },
                {
                    "label": "Second budget stated",
                    "quote": b2["text"],
                    "start": b2["span"]["start"],
                    "end": b2["span"]["end"],
                    "req_id": b2["req_id"],
                },
            ],
            "question": f"You mentioned both {b1['text']} and {b2['text']}. Which budget should apply to this project?",
            "options": [
                f"Use {b1['text']}",
                f"Use {b2['text']}",
                f"Range between {b1['text']} and {b2['text']}",
                "Not decided yet",
            ],
            "related_req_ids": [b1["req_id"], b2["req_id"]],
            "resolved": False,
            "resolution": None,
            "score_bucket": "budget",
        })

    return conflicts
