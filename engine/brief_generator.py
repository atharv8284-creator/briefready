"""Structured live project brief generator and confirmed-only checklist builder."""

from datetime import datetime, timezone
from typing import Any, Dict, List


TBC = "To be confirmed"


def _fmt_item_line(item: Dict[str, Any]) -> str:
    text = item.get("requirement", "")
    src = item.get("source_type", "")
    if src == "developer_suggestion" and not item.get("confirmed_by_user"):
        return f"{text} (Developer suggestion — awaiting client confirmation)"
    return text


def build_confirmed_checklist(
    requirements: List[Dict[str, Any]],
    existing_checked: Dict[str, bool] | None = None,
) -> List[Dict[str, Any]]:
    """
    Build an actionable project checklist strictly from CLIENT-CONFIRMED deliverables only.
    Never includes excluded, unclear, missing, conflicted, or unconfirmed developer suggestions.
    """
    existing_checked = existing_checked or {}
    checklist: List[Dict[str, Any]] = []
    seen_labels: set[str] = set()

    skip_concepts = {
        "budget", "deadline_date", "deadline_relative", "target_audience",
        "content_photos_client", "content_text_client", "content_logo_client",
        "acceptance_criteria", "page_count",
    }

    for req in requirements:
        if req.get("status") != "confirmed":
            continue
        if req.get("conflict_id"):
            continue
        if req.get("source_type") == "developer_suggestion" and not req.get("confirmed_by_user"):
            continue
        concept = req.get("concept", "")
        if concept in skip_concepts or concept.startswith("project_type_") or concept.startswith("vague_"):
            continue

        label = req.get("requirement", "").strip()
        if not label:
            continue

        # Convert concise nouns into crisp action items
        if concept == "contact_form":
            task_text = "Implement contact form"
        elif concept == "product_listings":
            task_text = "Build product listings"
        elif concept == "shopping_cart":
            task_text = "Implement shopping cart"
        elif concept == "online_payments":
            task_text = "Integrate online payments"
        elif concept == "online_ordering":
            task_text = "Implement online ordering flow"
        elif concept == "customer_login":
            task_text = "Implement customer login & user accounts"
        elif concept == "event_registration":
            task_text = "Build event registration flow"
        elif concept == "booking_system":
            task_text = "Implement booking / appointment system"
        elif concept == "admin_dashboard":
            task_text = "Build admin dashboard"
        elif concept.startswith("page_"):
            task_text = f"Create {label}"
        else:
            task_text = f"Deliver: {label}"

        norm = task_text.lower()
        if norm in seen_labels:
            continue
        seen_labels.add(norm)

        task_id = f"TASK-{req['id']}"
        checklist.append({
            "id": task_id,
            "req_id": req["id"],
            "task": task_text,
            "category": req.get("category", "Feature"),
            "checked": bool(existing_checked.get(task_id, False)),
            "source_quote": req.get("source_quote"),
            "source_type": req.get("source_type", "original_client_message"),
        })

    # If a confirmed page count exists but named pages aren't listed individually yet
    page_count_req = next(
        (r for r in requirements if r.get("concept") == "page_count" and r.get("status") == "confirmed" and not r.get("conflict_id")),
        None,
    )
    has_named_pages = any(
        r.get("concept", "").startswith("page_") and r.get("concept") != "page_count" and r.get("status") == "confirmed"
        for r in requirements
    )
    if page_count_req and not has_named_pages:
        count = page_count_req.get("meta", {}).get("page_count")
        if count:
            tid = f"TASK-{page_count_req['id']}"
            checklist.insert(0, {
                "id": tid,
                "req_id": page_count_req["id"],
                "task": f"Build {count} agreed website page(s) (exact page names to be confirmed)",
                "category": "Pages",
                "checked": bool(existing_checked.get(tid, False)),
                "source_quote": page_count_req.get("source_quote"),
                "source_type": page_count_req.get("source_type", "original_client_message"),
            })

    return checklist


def generate_project_brief(
    project_type_info: Dict[str, Any],
    requirements: List[Dict[str, Any]],
    missing: List[Dict[str, Any]],
    conflicts: List[Dict[str, Any]],
    score_info: Dict[str, Any],
    revision_history: List[Dict[str, Any]],
    checklist: List[Dict[str, Any]],
    overrides: Dict[str, str] | None = None,
    version: int = 1,
    client_approved: bool = False,
    original_message: str = "",
) -> Dict[str, Any]:
    """Generate the complete 18-section structured project brief."""
    overrides = overrides or {}

    confirmed = [
        r for r in requirements
        if r.get("status") == "confirmed" and not r.get("conflict_id")
    ]
    confirmed_client_only = [
        r for r in confirmed
        if not (r.get("source_type") == "developer_suggestion" and not r.get("confirmed_by_user"))
    ]
    excluded = [r for r in requirements if r.get("status") == "excluded" and not r.get("conflict_id")]
    unclear = [r for r in requirements if r.get("status") == "unclear" and not r.get("conflict_id")]
    active_conflicts = [c for c in conflicts if not c.get("resolved")]
    open_missing = [m for m in missing if m.get("status") == "missing" and not m.get("not_applicable")]

    pt_label = project_type_info.get("label", "Project Brief")
    default_title = f"{pt_label} — Project Brief" if pt_label != "General Software / Digital Project" else "New Project Brief"

    # Extract key buckets
    pages_items = [r for r in confirmed_client_only if r.get("category") == "Pages"]
    func_items = [
        r for r in confirmed_client_only
        if r.get("category") in (
            "Feature", "Payment", "Authentication", "Booking", "Admin",
            "Integration", "Mobile Platform", "SaaS / Multi-tenancy",
        )
    ]
    design_items = [r for r in requirements if r.get("category") == "Design" and r.get("status") == "confirmed"]
    tech_items = [r for r in confirmed_client_only if r.get("category") in ("Technical", "Technical Constraint", "Hosting & Domain")]
    budget_items = [r for r in confirmed_client_only if r.get("category") == "Budget"]
    timeline_items = [r for r in confirmed_client_only if r.get("category") == "Timeline"]
    audience_items = [r for r in confirmed_client_only if r.get("category") == "Target Audience"]
    client_resp = [
        r for r in confirmed_client_only
        if r.get("category") == "Content Ownership" and r.get("meta", {}).get("owner") == "client"
    ]
    dev_resp = [
        r for r in confirmed_client_only
        if r.get("category") == "Content Ownership" and r.get("meta", {}).get("owner") == "developer"
    ]
    acceptance_items = [r for r in confirmed_client_only if r.get("category") == "Acceptance Criteria"]

    # Build overview strictly from confirmed facts (never invent!)
    if confirmed_client_only:
        deliverable_names = [
            r["requirement"] for r in func_items[:4]
        ]
        if deliverable_names:
            overview_text = (
                f"Confirmed scope covers a {pt_label.lower()} including: "
                + ", ".join(deliverable_names)
                + "."
            )
        else:
            overview_text = f"Client requested a {pt_label.lower()}. Specific deliverables are pending confirmation."
    else:
        overview_text = TBC

    # Pending clarifications list (conflicts + unclear + open missing)
    pending_list: List[str] = []
    for c in active_conflicts:
        pending_list.append(f"[Conflict] {c['requirement']}")
    for u in unclear:
        pending_list.append(f"[Unclear] {u['requirement']}")
    for m in open_missing:
        pending_list.append(f"[Missing] {m['requirement']}")

    # Developer responsibilities: explicitly state confirmed build tasks (only when confirmed tasks exist)
    dev_resp_lines = [_fmt_item_line(r) for r in dev_resp]
    if func_items or pages_items:
        dev_resp_lines.append("Design and develop the confirmed pages and functional deliverables listed in this brief.")
    if not dev_resp_lines:
        dev_resp_lines = [TBC]

    # Required pages
    pages_lines = [_fmt_item_line(r) for r in pages_items]
    if not pages_lines:
        pages_lines = [TBC]

    # Status label: NEVER imply approved unless user explicitly recorded client approval and no critical conflicts remain
    is_complete_and_approved = (
        client_approved
        and not active_conflicts
        and score_info.get("score", 0) >= 90
    )
    if is_complete_and_approved:
        doc_status = "Confirmed by client"
        doc_status_key = "approved"
    elif active_conflicts:
        doc_status = "Draft — conflicts require resolution"
        doc_status_key = "conflict"
    else:
        doc_status = "Draft — pending clarification"
        doc_status_key = "draft"

    # Build 18 structured sections
    def sec(key: str, number: int, title: str, content: str, items: List[str] | None = None, is_tbc: bool = False) -> Dict[str, Any]:
        overridden = overrides.get(key)
        final_content = overridden if overridden is not None and overridden.strip() else content
        return {
            "key": key,
            "number": number,
            "title": title,
            "content": final_content,
            "items": items if items is not None and overridden is None else [],
            "is_tbc": is_tbc and (overridden is None or not overridden.strip()),
            "edited": overridden is not None and overridden.strip() != "",
        }

    obj_lines = [r["requirement"] for r in confirmed_client_only if r.get("concept") == "project_objective"]
    obj_text = "; ".join(obj_lines) if obj_lines else (
        f"Deliver a {pt_label.lower()} matching the confirmed scope."
        if project_type_info.get("type", "general") != "general"
        else TBC
    )

    sections = [
        sec("title", 1, "Project Title", default_title),
        sec("overview", 2, "Project Overview", overview_text, is_tbc=(overview_text == TBC)),
        sec("objectives", 3, "Project Objectives", obj_text, is_tbc=(obj_text == TBC)),
        sec(
            "audience",
            4,
            "Target Audience",
            "; ".join(_fmt_item_line(r) for r in audience_items) if audience_items else TBC,
            is_tbc=not bool(audience_items),
        ),
        sec(
            "deliverables",
            5,
            "Confirmed Deliverables",
            "\n".join(f"• {c['task']}" for c in checklist) if checklist else TBC,
            items=[c["task"] for c in checklist] if checklist else None,
            is_tbc=not bool(checklist),
        ),
        sec(
            "functional_requirements",
            6,
            "Functional Requirements",
            "\n".join(f"• {_fmt_item_line(r)}" for r in func_items) if func_items else TBC,
            items=[_fmt_item_line(r) for r in func_items] if func_items else None,
            is_tbc=not bool(func_items),
        ),
        sec(
            "required_pages",
            7,
            "Required Pages",
            "\n".join(f"• {p}" for p in pages_lines) if pages_lines != [TBC] else TBC,
            items=pages_lines if pages_lines != [TBC] else None,
            is_tbc=(pages_lines == [TBC]),
        ),
        sec(
            "design_preferences",
            8,
            "Design Preferences",
            "\n".join(f"• {_fmt_item_line(r)}" for r in design_items) if design_items else TBC,
            items=[_fmt_item_line(r) for r in design_items] if design_items else None,
            is_tbc=not bool(design_items),
        ),
        sec(
            "technical_constraints",
            9,
            "Technical Constraints",
            "\n".join(f"• {_fmt_item_line(r)}" for r in tech_items) if tech_items else TBC,
            items=[_fmt_item_line(r) for r in tech_items] if tech_items else None,
            is_tbc=not bool(tech_items),
        ),
        sec(
            "budget",
            10,
            "Budget",
            "; ".join(_fmt_item_line(r) for r in budget_items) if budget_items else TBC,
            is_tbc=not bool(budget_items),
        ),
        sec(
            "timeline",
            11,
            "Timeline",
            "\n".join(f"• {_fmt_item_line(r)}" for r in timeline_items) if timeline_items else TBC,
            items=[_fmt_item_line(r) for r in timeline_items] if timeline_items else None,
            is_tbc=not bool(timeline_items),
        ),
        sec(
            "client_responsibilities",
            12,
            "Client Responsibilities",
            "\n".join(f"• {_fmt_item_line(r)}" for r in client_resp) if client_resp else TBC,
            items=[_fmt_item_line(r) for r in client_resp] if client_resp else None,
            is_tbc=not bool(client_resp),
        ),
        sec(
            "developer_responsibilities",
            13,
            "Developer Responsibilities",
            "\n".join(f"• {d}" for d in dev_resp_lines) if dev_resp_lines != [TBC] else TBC,
            items=dev_resp_lines if dev_resp_lines != [TBC] else None,
            is_tbc=(dev_resp_lines == [TBC]),
        ),
        sec(
            "explicit_exclusions",
            14,
            "Explicit Exclusions (Out of Scope)",
            "\n".join(f"• {_fmt_item_line(r)}" for r in excluded) if excluded else "None explicitly stated yet.",
            items=[_fmt_item_line(r) for r in excluded] if excluded else None,
            is_tbc=False,
        ),
        sec(
            "pending_clarifications",
            15,
            "Pending Clarifications",
            "\n".join(f"• {p}" for p in pending_list) if pending_list else "No open clarifications remaining.",
            items=pending_list if pending_list else None,
            is_tbc=False,
        ),
        sec(
            "acceptance_criteria",
            16,
            "Acceptance Criteria",
            "\n".join(f"• {_fmt_item_line(r)}" for r in acceptance_items) if acceptance_items else TBC,
            items=[_fmt_item_line(r) for r in acceptance_items] if acceptance_items else None,
            is_tbc=not bool(acceptance_items),
        ),
        sec(
            "project_checklist",
            17,
            "Project Checklist (Confirmed Scope Only)",
            "\n".join(f"[{'x' if c['checked'] else ' '}] {c['task']}" for c in checklist) if checklist else "No confirmed deliverables yet.",
            items=[f"[{'x' if c['checked'] else ' '}] {c['task']}" for c in checklist] if checklist else None,
            is_tbc=not bool(checklist),
        ),
        sec(
            "revision_history",
            18,
            "Revision History",
            "\n".join(
                f"• v{rev.get('version', 1)} ({rev.get('timestamp', '')}): {rev.get('summary', '')}"
                for rev in revision_history
            ) if revision_history else f"• v{version}: Initial brief generated.",
            items=[
                f"v{rev.get('version', 1)} — {rev.get('summary', '')}"
                for rev in revision_history
            ] if revision_history else None,
            is_tbc=False,
        ),
    ]

    generated_at = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    return {
        "title": overrides.get("title") or default_title,
        "version": version,
        "generated_at": generated_at,
        "document_status": doc_status,
        "document_status_key": doc_status_key,
        "client_approved": is_complete_and_approved,
        "readiness_score": score_info.get("score", 0),
        "sections": sections,
        "checklist_total": len(checklist),
        "checklist_done": sum(1 for c in checklist if c.get("checked")),
    }
