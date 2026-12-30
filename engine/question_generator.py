"""Smart prioritised clarification question generator with branching and message export."""

from typing import Any, Dict, List, Set


def _priority_rank(item: Dict[str, Any]) -> tuple:
    """
    Order questions by impact:
    1. Conflicts
    2. Project objective / core scope / pages
    3. Major functionality
    4. Budget
    5. Timeline
    6. Content ownership
    7. Technical dependencies
    8. Acceptance criteria
    9. Design preferences
    """
    status = item.get("status", "")
    cat = item.get("category", "").lower()
    bucket = item.get("score_bucket", "")
    prio = item.get("priority", "medium")
    concept = item.get("concept", "")

    if status == "conflict" or prio == "critical":
        rank = 1
    elif concept in ("project_objective", "visitor_action_mode", "page_count", "page_names") or cat in ("core scope", "pages", "objective"):
        rank = 2
    elif cat in ("feature", "payment", "authentication", "booking", "admin", "mobile platform", "saas / multi-tenancy") or bucket == "functionality":
        rank = 3
    elif cat == "budget" or bucket == "budget":
        rank = 4
    elif cat == "timeline" or bucket == "timeline":
        rank = 5
    elif cat in ("content ownership", "content") or bucket == "content":
        rank = 6
    elif cat in ("hosting & domain", "technical", "technical constraint", "integration"):
        rank = 7
    elif cat == "acceptance criteria" or bucket == "acceptance":
        rank = 8
    elif cat == "design" or bucket == "design":
        rank = 9
    else:
        rank = 10

    prio_sub = {"critical": 0, "high": 1, "medium": 2, "low": 3}.get(prio, 2)
    return (rank, prio_sub, item.get("id", ""))


def _why_it_matters(item: Dict[str, Any]) -> str:
    if item.get("why_it_matters"):
        return str(item["why_it_matters"]).strip()
    if item.get("status") == "conflict":
        return "Resolving this contradiction prevents building the wrong scope or disputing deliverables later."
    cat = item.get("category", "").lower()
    concept = item.get("concept", "")
    if concept == "visitor_action_mode":
        return "Knowing whether visitors only browse or place orders determines if cart, delivery, or payments are needed."
    if cat in ("pages",):
        return "Exact page names define the site structure, design effort, and content required from the client."
    if cat in ("payment",):
        return "Payment integrations involve third-party accounts, security setup, and compliance steps."
    if cat in ("budget",):
        return "A clear budget range keeps feature recommendations realistic and aligned with expectations."
    if cat in ("timeline",):
        return "A firm launch date is required to confirm feasibility and sequence milestones."
    if cat in ("content ownership", "content"):
        return "Clarifying who supplies text and media prevents launch delays waiting for missing assets."
    if cat in ("acceptance criteria",):
        return "Agreed completion criteria define when the project is ready for sign-off and final handover."
    if cat in ("design",):
        return "Subjective style words need concrete references to avoid costly design revisions."
    if cat in ("feature", "authentication", "booking", "integration"):
        return "Confirming feature details prevents misunderstandings and hidden development effort."
    return "Answering this helps turn an assumption into a clear, verifiable project agreement."


def _default_options(item: Dict[str, Any]) -> List[str]:
    if item.get("options"):
        return list(item["options"])
    concept = item.get("concept", "")
    cat = item.get("category", "").lower()
    if concept == "customer_login":
        return ["Include in this launch", "Keep for Phase 2 / later", "Not needed at all", "Not decided yet"]
    if concept == "online_payments":
        return ["Include online payments", "Exclude online payments", "Keep for later phase", "Not decided yet"]
    if concept == "vague_budget":
        return ["Under ₹15,000", "₹15,000 – ₹35,000", "₹35,000 – ₹75,000", "Not decided yet"]
    if concept == "vague_timeline":
        return ["Within 2 weeks", "Within 1 month", "Within 2–3 months", "Flexible / no fixed date yet"]
    if cat == "design":
        return ["I'll share 2–3 reference websites", "Minimal & clean with brand colours", "Warm & welcoming visual style", "Open to developer suggestions"]
    if item.get("status") == "unclear":
        return ["Confirm for this release", "Move to a future phase", "Exclude from project", "Not decided yet"]
    return ["Confirm as suggested", "Need more details from client", "Not applicable"]


def _question_text_for(item: Dict[str, Any]) -> str:
    if item.get("question"):
        return item["question"]
    req = item.get("requirement", "this item")
    if item.get("status") == "conflict":
        return f"There are conflicting statements about {req.lower()}. Which option should apply?"
    if item.get("status") == "unclear":
        return f"You mentioned '{req}'. Should this be confirmed for the current launch, saved for later, or excluded?"
    return f"Could you clarify the details for: {req}?"


def build_question_queue(
    conflicts: List[Dict[str, Any]],
    requirements: List[Dict[str, Any]],
    missing: List[Dict[str, Any]],
    resolved_ids: Set[str] | None = None,
    dismissed_ids: Set[str] | None = None,
    custom_questions: List[Dict[str, Any]] | None = None,
) -> List[Dict[str, Any]]:
    """
    Build a clean, deduplicated, prioritised list of unresolved clarification questions.
    """
    resolved_ids = resolved_ids or set()
    dismissed_ids = dismissed_ids or set()
    custom_questions = custom_questions or []

    candidates: List[Dict[str, Any]] = []
    seen_concepts: Set[str] = set()
    seen_texts: Set[str] = set()

    def maybe_add(item: Dict[str, Any], target_type: str) -> None:
        item_id = item.get("id", "")
        if item_id in resolved_ids or item_id in dismissed_ids:
            return
        if item.get("not_applicable") or item.get("status") == "not_applicable":
            return
        concept = item.get("concept", "")
        # Avoid asking the exact same concept twice (e.g., conflicted feature & underlying reqs)
        dedupe_key = concept or item_id
        if dedupe_key in seen_concepts and target_type != "conflict":
            return
        # If there's a vague_timeline unclear question AND exact_launch_date missing question,
        # keep only one concrete deadline question (avoiding duplicate deadline questions!).
        if concept == "exact_launch_date" and "vague_timeline" in seen_concepts:
            return
        if concept == "budget" and "vague_budget" in seen_concepts:
            return
        if concept == "timeline_milestones" and "deadline_conflict" in seen_concepts:
            return

        q_text = _question_text_for(item)
        norm_q = q_text.strip().lower()
        if norm_q in seen_texts:
            return

        seen_concepts.add(dedupe_key)
        seen_texts.add(norm_q)

        # If a requirement is linked to an active conflict, let the conflict question handle it
        if target_type != "conflict" and item.get("conflict_id"):
            return

        candidates.append({
            "id": f"Q-{item_id}",
            "target_id": item_id,
            "target_type": target_type,
            "concept": concept,
            "category": item.get("category", "General"),
            "requirement": item.get("requirement", ""),
            "status": item.get("status", "missing"),
            "priority": item.get("priority", "medium"),
            "question": q_text,
            "why_it_matters": _why_it_matters(item),
            "options": _default_options(item),
            "source_quote": item.get("source_quote"),
            "source_spans": item.get("source_spans"),
            "score_bucket": item.get("score_bucket"),
            "_sort_key": _priority_rank(item),
        })

    # 1. Conflicts first
    for conf in conflicts:
        if not conf.get("resolved"):
            maybe_add(conf, "conflict")

    # 2. Unclear requirements (skip individual conflicting reqs)
    for req in requirements:
        if req.get("status") == "unclear" and not req.get("conflict_id"):
            maybe_add(req, "requirement")

    # 3. Missing requirements
    for m in missing:
        if m.get("status") == "missing":
            maybe_add(m, "missing")

    # 4. Dynamic follow-up custom questions (from branching answers)
    for cq in custom_questions:
        if cq.get("id") in resolved_ids or cq.get("id") in dismissed_ids:
            continue
        if cq.get("concept") in seen_concepts:
            continue
        seen_concepts.add(cq.get("concept", cq["id"]))
        candidates.append({
            **cq,
            "_sort_key": _priority_rank(cq),
        })

    candidates.sort(key=lambda c: c["_sort_key"])
    for c in candidates:
        c.pop("_sort_key", None)

    return candidates


def format_client_questions_message(questions: List[Dict[str, Any]], max_questions: int = 5) -> str:
    """Generate a polite, copy-ready WhatsApp/Email message with up to 5 prioritised questions."""
    top = questions[:max_questions]
    if not top:
        return (
            "Hi! Thanks for sharing the project details. "
            "I don't have any remaining open questions right now—I'll share the final brief for your confirmation shortly."
        )
    lines = ["Hi! Before I prepare the final estimate, could you please confirm a few details?", ""]
    for i, q in enumerate(top, start=1):
        lines.append(f"{i}. {q['question']}")
    lines.extend(["", "Thank you!"])
    return "\n".join(lines)
