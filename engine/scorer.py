"""Explainable weighted Brief Readiness Score calculator (0-100)."""

from typing import Any, Dict, List
from .knowledge import SCORE_WEIGHTS, SCORE_CATEGORY_LABELS


def _infer_bucket(item: Dict[str, Any]) -> str:
    if item.get("score_bucket") in SCORE_WEIGHTS:
        return item["score_bucket"]
    cat = (item.get("category") or "").lower()
    concept = (item.get("concept") or "").lower()

    if cat in ("project type", "objective", "target audience") or concept in ("target_audience", "project_objective"):
        return "objective"
    if cat in ("feature", "payment", "authentication", "booking", "admin", "integration"):
        return "functionality"
    if cat in ("pages", "core scope", "hosting & domain", "technical", "technical constraint"):
        return "scope"
    if cat in ("budget",):
        return "budget"
    if cat in ("timeline",):
        return "timeline"
    if cat in ("content ownership", "content"):
        return "content"
    if cat in ("design",):
        return "design"
    if cat in ("acceptance criteria",):
        return "acceptance"
    return "scope"


def _score_band(score: int) -> Dict[str, str]:
    if score >= 90:
        return {"label": "Well defined", "key": "well_defined"}
    if score >= 70:
        return {"label": "Nearly ready", "key": "nearly_ready"}
    if score >= 40:
        return {"label": "Partially defined", "key": "partially_defined"}
    return {"label": "Needs clarification", "key": "needs_clarification"}


def calculate_readiness_score(
    requirements: List[Dict[str, Any]],
    missing: List[Dict[str, Any]],
    conflicts: List[Dict[str, Any]],
    project_type_info: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Calculate an explainable, weighted Brief Readiness Score from 0 to 100.

    Rules:
    - Confirmed items and resolved client-confirmed exclusions earn credit.
    - Developer suggestions (not yet client-confirmed) earn NO credit.
    - Missing, unclear, conflicted, skipped, or undecided items earn NO credit.
    - Truly non-applicable items (not_applicable) are excluded from the denominator.
    - Active critical conflicts always trigger a separate warning even if score is high.
    """
    buckets: Dict[str, Dict[str, Any]] = {
        key: {"resolved": 0, "total": 0, "unresolved_items": [], "resolved_items": []}
        for key in SCORE_WEIGHTS
    }

    def add_unit(bucket_key: str, label: str, is_resolved: bool, is_na: bool = False) -> None:
        if is_na:
            return
        if bucket_key not in buckets:
            bucket_key = "scope"
        buckets[bucket_key]["total"] += 1
        if is_resolved:
            buckets[bucket_key]["resolved"] += 1
            buckets[bucket_key]["resolved_items"].append(label)
        else:
            buckets[bucket_key]["unresolved_items"].append(label)

    # Track active conflicts separately for critical warning
    active_conflicts = [c for c in conflicts if not c.get("resolved")]
    has_critical_conflict = len(active_conflicts) > 0

    # Score extracted / added requirements (skip items duplicated by active conflict)
    for req in requirements:
        if req.get("not_applicable") or req.get("status") == "not_applicable":
            continue
        if req.get("conflict_id") and any(c["id"] == req["conflict_id"] and not c.get("resolved") for c in conflicts):
            continue
        # Developer suggestions awaiting client confirmation earn 0 credit
        is_dev_suggestion = req.get("source_type") == "developer_suggestion" and not req.get("confirmed_by_user")
        status = req.get("status", "unclear")
        bucket = _infer_bucket(req)
        label = req.get("requirement", "Requirement")

        if status == "confirmed" and not is_dev_suggestion:
            add_unit(bucket, label, is_resolved=True)
        elif status == "excluded" and not is_dev_suggestion:
            # Client-confirmed exclusions resolve scope boundaries without creating tasks
            add_unit("scope", f"Excluded: {label}", is_resolved=True)
        else:
            add_unit(bucket, label, is_resolved=False)

    # Score conflicts as unresolved (0 credit) until explicitly resolved
    for conf in active_conflicts:
        bucket = _infer_bucket(conf)
        add_unit(bucket, f"Conflict: {conf['requirement']}", is_resolved=False)

    # Score missing requirements
    for m in missing:
        if m.get("not_applicable") or m.get("status") == "not_applicable":
            continue
        bucket = _infer_bucket(m)
        if m.get("status") in ("confirmed", "resolved"):
            # Only grant credit if client confirmed, NOT if skipped or developer suggestion
            if m.get("source_type") == "developer_suggestion" and not m.get("confirmed_by_user"):
                add_unit(bucket, m["requirement"], is_resolved=False)
            else:
                add_unit(bucket, m["requirement"], is_resolved=True)
        else:
            add_unit(bucket, m["requirement"], is_resolved=False)

    # If project type is known and confirmed, ensure objective has at least 1 credit unit if not already counted
    if project_type_info.get("type", "general") != "general" and buckets["objective"]["total"] == 0:
        add_unit("objective", project_type_info["label"], is_resolved=True)

    # Calculate weighted score across applicable categories
    breakdown: List[Dict[str, Any]] = []
    applicable_weight_sum = 0.0
    earned_weight_sum = 0.0

    for key, weight in SCORE_WEIGHTS.items():
        b = buckets[key]
        if b["total"] == 0:
            # Exclude genuinely non-applicable empty categories from denominator
            breakdown.append({
                "key": key,
                "label": SCORE_CATEGORY_LABELS[key],
                "weight": weight,
                "earned": 0.0,
                "percentage": None,
                "resolved_count": 0,
                "total_count": 0,
                "applicable": False,
                "resolved_items": [],
                "unresolved_items": [],
            })
            continue
        ratio = b["resolved"] / b["total"]
        earned = round(weight * ratio, 1)
        applicable_weight_sum += weight
        earned_weight_sum += weight * ratio
        breakdown.append({
            "key": key,
            "label": SCORE_CATEGORY_LABELS[key],
            "weight": weight,
            "earned": earned,
            "percentage": round(ratio * 100),
            "resolved_count": b["resolved"],
            "total_count": b["total"],
            "applicable": True,
            "resolved_items": b["resolved_items"],
            "unresolved_items": b["unresolved_items"],
        })

    if applicable_weight_sum > 0:
        raw_score = (earned_weight_sum / applicable_weight_sum) * 100.0
        final_score = max(0, min(100, int(round(raw_score))))
    else:
        final_score = 0

    band = _score_band(final_score)

    # Build human-readable summary of what remains unresolved
    unresolved_summary: List[str] = []
    for c in active_conflicts:
        unresolved_summary.append(f"Conflict: {c['requirement']}")
    for m in missing:
        if m.get("status") == "missing" and not m.get("not_applicable"):
            unresolved_summary.append(m["requirement"])
    for req in requirements:
        if req.get("status") == "unclear" and not req.get("not_applicable") and not req.get("conflict_id"):
            unresolved_summary.append(f"Unclear: {req['requirement']}")

    return {
        "score": final_score,
        "band": band["label"],
        "band_key": band["key"],
        "has_critical_conflict": has_critical_conflict,
        "critical_conflict_count": len(active_conflicts),
        "conflict_warning": (
            f"{len(active_conflicts)} unresolved critical conflict(s) require client clarification before finalizing scope."
            if has_critical_conflict
            else None
        ),
        "breakdown": breakdown,
        "unresolved_summary": unresolved_summary[:15],
        "total_unresolved": len(unresolved_summary),
    }
