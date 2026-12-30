"""Deterministic Scope Change Detector comparing new client messages against agreed scope."""

import re
from typing import Any, Dict, List
from .preprocessor import preprocess
from .extractor import extract_requirements


_IMPACT_LABELS = {
    "cost": "May affect cost",
    "effort": "May affect development effort",
    "timeline": "May affect timeline",
    "security": "Adds security / compliance work",
    "content": "Requires additional content",
}

_REMOVAL_RE = re.compile(
    r"\b(?:remove|drop|cancel|no\s+longer\s+need|don'?t\s+need|scratch|take\s+out)\b",
    re.IGNORECASE,
)


def _format_impacts(raw_impacts: List[str], classification: str) -> List[str]:
    if classification == "existing_requirement":
        return ["Already in scope"]
    if classification == "previously_excluded":
        return ["Conflicts with prior exclusion", "May affect cost", "May affect development effort", "May affect timeline"]
    if classification == "removed_requirement":
        return ["Reduces agreed scope", "May affect development effort"]
    labels = [_IMPACT_LABELS[i] for i in raw_impacts if i in _IMPACT_LABELS]
    if not labels and classification in ("new_requirement", "modified_requirement"):
        labels = ["May affect development effort", "May affect timeline"]
    return labels


def detect_scope_changes(
    current_requirements: List[Dict[str, Any]],
    new_message: str,
) -> Dict[str, Any]:
    """
    Compare a new client follow-up message against the current agreed requirements.
    Never invents prices, hours, or delivery dates.
    Never automatically adds proposed changes to the confirmed checklist.
    """
    prep = preprocess(new_message)
    if not prep.original.strip():
        return {"error": "Please enter a new client message to compare.", "changes": [], "summary": {}}

    extracted = extract_requirements(prep)
    new_reqs = extracted["requirements"]
    unmatched = extracted["unmatched_segments"]

    # Map current requirements by canonical concept
    confirmed_by_concept: Dict[str, Dict[str, Any]] = {}
    excluded_by_concept: Dict[str, Dict[str, Any]] = {}
    unclear_by_concept: Dict[str, Dict[str, Any]] = {}

    for r in current_requirements:
        c = r.get("concept", "")
        if not c or c.startswith(("vague_", "project_type_")):
            continue
        if r.get("status") == "confirmed":
            confirmed_by_concept[c] = r
        elif r.get("status") == "excluded":
            excluded_by_concept[c] = r
        elif r.get("status") == "unclear":
            unclear_by_concept[c] = r

    changes: List[Dict[str, Any]] = []
    idx = 1

    def next_cid() -> str:
        nonlocal idx
        cid = f"CHG-{idx:03d}"
        idx += 1
        return cid

    seen_concepts: set[str] = set()

    for nr in new_reqs:
        concept = nr.get("concept", "")
        if not concept or concept.startswith(("project_type_", "vague_")):
            continue
        if concept in seen_concepts:
            continue
        seen_concepts.add(concept)

        raw_impacts = nr.get("meta", {}).get("scope_impact", [])
        quote = nr.get("source_quote", "")

        # Case 1: Explicit removal request targeting something currently confirmed
        if (nr.get("status") == "excluded" or _REMOVAL_RE.search(quote)) and concept in confirmed_by_concept:
            orig = confirmed_by_concept[concept]
            classification = "removed_requirement"
            changes.append({
                "id": next_cid(),
                "concept": concept,
                "category": nr["category"],
                "title": nr["requirement"],
                "classification": classification,
                "classification_label": "Removed requirement",
                "original_scope": f"Confirmed: {orig['requirement']}",
                "proposed_change": f"Client now asks to remove or exclude: {nr['requirement']}",
                "source_quote": quote,
                "start": nr.get("start"),
                "end": nr.get("end"),
                "impacts": _format_impacts(raw_impacts, classification),
                "action_status": "pending",
                "proposed_req": nr,
            })
            continue

        # Case 2: Re-requesting something previously explicitly excluded!
        if concept in excluded_by_concept and nr.get("status") in ("confirmed", "unclear"):
            orig = excluded_by_concept[concept]
            classification = "previously_excluded"
            changes.append({
                "id": next_cid(),
                "concept": concept,
                "category": nr["category"],
                "title": nr["requirement"],
                "classification": classification,
                "classification_label": "Previously excluded requirement",
                "original_scope": f"Explicitly excluded: \"{orig.get('source_quote', orig['requirement'])}\"",
                "proposed_change": f"Now requested: {nr['requirement']} (\"{quote}\")",
                "source_quote": quote,
                "start": nr.get("start"),
                "end": nr.get("end"),
                "impacts": _format_impacts(raw_impacts, classification),
                "action_status": "pending",
                "proposed_req": nr,
            })
            continue

        # Case 3: Already in confirmed scope — check if modified (e.g. budget, deadline, page count)
        if concept in confirmed_by_concept:
            orig = confirmed_by_concept[concept]
            if concept in ("budget", "deadline_date", "deadline_relative", "page_count") and (
                orig.get("requirement", "").lower() != nr.get("requirement", "").lower()
            ):
                classification = "modified_requirement"
                changes.append({
                    "id": next_cid(),
                    "concept": concept,
                    "category": nr["category"],
                    "title": nr["requirement"],
                    "classification": classification,
                    "classification_label": "Modified requirement",
                    "original_scope": orig["requirement"],
                    "proposed_change": nr["requirement"],
                    "source_quote": quote,
                    "start": nr.get("start"),
                    "end": nr.get("end"),
                    "impacts": _format_impacts(["cost", "timeline"] if concept in ("budget", "deadline_date") else ["effort", "timeline"], classification),
                    "action_status": "pending",
                    "proposed_req": nr,
                })
            else:
                classification = "existing_requirement"
                changes.append({
                    "id": next_cid(),
                    "concept": concept,
                    "category": nr["category"],
                    "title": nr["requirement"],
                    "classification": classification,
                    "classification_label": "Existing requirement",
                    "original_scope": f"Already confirmed: {orig['requirement']}",
                    "proposed_change": f"Mentioned again: {nr['requirement']}",
                    "source_quote": quote,
                    "start": nr.get("start"),
                    "end": nr.get("end"),
                    "impacts": _format_impacts(raw_impacts, classification),
                    "action_status": "acknowledged",
                    "proposed_req": nr,
                })
            continue

        # Case 4: Previously unclear, now clearly requested (or still tentative)
        if concept in unclear_by_concept:
            orig = unclear_by_concept[concept]
            classification = "modified_requirement"
            changes.append({
                "id": next_cid(),
                "concept": concept,
                "category": nr["category"],
                "title": nr["requirement"],
                "classification": classification,
                "classification_label": "Modified requirement",
                "original_scope": f"Previously unclear: {orig['requirement']}",
                "proposed_change": f"Updated mention ({nr['status']}): {nr['requirement']}",
                "source_quote": quote,
                "start": nr.get("start"),
                "end": nr.get("end"),
                "impacts": _format_impacts(raw_impacts, classification),
                "action_status": "pending",
                "proposed_req": nr,
            })
            continue

        # Case 5: Brand new requirement outside original scope
        if nr.get("status") != "excluded":
            classification = "new_requirement"
            changes.append({
                "id": next_cid(),
                "concept": concept,
                "category": nr["category"],
                "title": nr["requirement"],
                "classification": classification,
                "classification_label": "New requirement",
                "original_scope": "Not in original agreed scope",
                "proposed_change": f"Proposed addition: {nr['requirement']}",
                "source_quote": quote,
                "start": nr.get("start"),
                "end": nr.get("end"),
                "impacts": _format_impacts(raw_impacts, classification),
                "action_status": "pending",
                "proposed_req": nr,
            })

    # Unmatched sentences -> manual review
    for seg in unmatched:
        changes.append({
            "id": next_cid(),
            "concept": "manual_review",
            "category": "Manual Review",
            "title": "Unmatched client statement",
            "classification": "manual_review",
            "classification_label": "Needs manual review",
            "original_scope": "Not matched automatically",
            "proposed_change": seg["quote"],
            "source_quote": seg["quote"],
            "start": seg["start"],
            "end": seg["end"],
            "impacts": ["Requires manual scope review"],
            "action_status": "pending",
            "proposed_req": None,
        })

    new_count = sum(1 for c in changes if c["classification"] == "new_requirement")
    excl_conflict_count = sum(1 for c in changes if c["classification"] == "previously_excluded")
    modified_count = sum(1 for c in changes if c["classification"] == "modified_requirement")
    removed_count = sum(1 for c in changes if c["classification"] == "removed_requirement")
    existing_count = sum(1 for c in changes if c["classification"] == "existing_requirement")
    review_count = sum(1 for c in changes if c["classification"] == "manual_review")

    num_words = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six"}
    if new_count > 0:
        word = num_words.get(new_count, str(new_count))
        headline = (
            f"{word} new feature{'s were' if new_count != 1 else ' was'} requested "
            "outside the original project scope."
        )
    elif excl_conflict_count > 0:
        headline = f"{excl_conflict_count} previously excluded requirement(s) were requested again."
    elif modified_count > 0 or removed_count > 0:
        headline = "Proposed modifications or removals were detected compared to the current scope."
    elif review_count > 0:
        headline = "Statement(s) require manual review against the current brief."
    elif existing_count > 0:
        headline = "All detected requests already exist in the current agreed scope."
    else:
        headline = "No distinct scope changes detected automatically."

    return {
        "new_message": prep.original,
        "headline": headline,
        "summary": {
            "new_requirement": new_count,
            "previously_excluded": excl_conflict_count,
            "modified_requirement": modified_count,
            "removed_requirement": removed_count,
            "existing_requirement": existing_count,
            "manual_review": review_count,
            "total": len(changes),
        },
        "changes": changes,
    }
