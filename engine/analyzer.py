"""Main BriefReady hybrid AI + deterministic analysis orchestrator."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .preprocessor import preprocess
from .extractor import extract_requirements
from .conflict_detector import detect_conflicts
from .missing_detector import detect_missing_requirements
from .assumption_detector import detect_unsupported_assumptions
from .question_generator import build_question_queue, format_client_questions_message
from .scorer import calculate_readiness_score
from .brief_generator import generate_project_brief, build_confirmed_checklist
from .scope_detector import detect_scope_changes
from .gemini_service import GeminiService
from .validator import validate_and_merge_ai_analysis, validate_ai_scope_check


def _now_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")


class BriefAnalyzer:
    """Orchestrates hybrid Gemini + deterministic Python requirement analysis."""

    def __init__(self, gemini_service: Optional[GeminiService] = None):
        self.gemini = gemini_service if gemini_service is not None else GeminiService()

    def get_ai_status(self) -> Dict[str, Any]:
        return self.gemini.get_status()

    def analyse(self, raw_message: str, use_ai: bool = True) -> Dict[str, Any]:
        prep = preprocess(raw_message)
        extracted = extract_requirements(prep)

        det_reqs = extracted["requirements"]
        det_conflicts = detect_conflicts(
            det_reqs,
            extracted["extracted_dates"],
            extracted["extracted_budgets"],
        )
        det_missing = detect_missing_requirements(
            extracted["project_type"],
            det_reqs,
            det_conflicts,
            extracted["named_pages"],
            extracted["page_count"],
        )
        det_assumptions = detect_unsupported_assumptions(prep.original)
        det_unmatched = extracted["unmatched_segments"]

        # Attempt hybrid Gemini analysis when enabled & configured
        engine_mode = "rule_based_fallback"
        fallback_active = True
        fallback_reason: Optional[str] = None
        active_model: Optional[str] = None
        latency_ms: Optional[int] = None
        validation_stats = {
            "verified_quotes": sum(1 for r in det_reqs if isinstance(r.get("start"), int)),
            "flagged_unverified": 0,
            "python_overrides": 0,
        }

        project_type = extracted["project_type"]
        requirements = det_reqs
        missing = det_missing
        conflicts = det_conflicts
        assumptions = det_assumptions
        unmatched = det_unmatched

        if use_ai:
            ai_res = self.gemini.analyse_request(prep.original)
            if ai_res.get("ok") and ai_res.get("data"):
                active_model = ai_res.get("model")
                latency_ms = ai_res.get("latency_ms")
                merged = validate_and_merge_ai_analysis(
                    original_message=prep.original,
                    ai_data=ai_res["data"],
                    det_project_type=extracted["project_type"],
                    det_requirements=det_reqs,
                    det_missing=det_missing,
                    det_conflicts=det_conflicts,
                    det_assumptions=det_assumptions,
                    det_unmatched=det_unmatched,
                    model_name=active_model or "gemini",
                )
                project_type = merged["project_type"]
                requirements = merged["requirements"]
                missing = merged["missing"]
                conflicts = merged["conflicts"]
                assumptions = merged["assumptions"]
                unmatched = merged["unmatched_segments"]
                validation_stats = merged["validation_stats"]
                engine_mode = "gemini_hybrid"
                fallback_active = False
                fallback_reason = None
            else:
                fallback_reason = ai_res.get("error_reason") or "Gemini API unavailable. Using Python rule-based fallback."
        else:
            fallback_reason = "Rule-based analysis explicitly requested."

        mode_label = f"Hybrid AI ({active_model})" if not fallback_active else "Python rule-based fallback"
        revision_history = [
            {
                "version": 1,
                "timestamp": _now_stamp(),
                "summary": (
                    f"Initial analysis via {mode_label} "
                    f"({len(requirements)} extracted, {len(missing)} missing, "
                    f"{len(conflicts)} conflict(s), {len(assumptions)} assumption(s))."
                ),
            }
        ]

        state: Dict[str, Any] = {
            "original_message": prep.original,
            "project_type": project_type,
            "requirements": requirements,
            "missing": missing,
            "conflicts": conflicts,
            "assumptions": assumptions,
            "unmatched_segments": unmatched,
            "conversation": [],
            "custom_questions": [],
            "resolved_question_targets": [],
            "dismissed_question_targets": [],
            "checklist_checked": {},
            "brief_overrides": {},
            "scope_checks": [],
            "client_reviews": [],
            "analysis_meta": {
                "engine_mode": engine_mode,
                "model": active_model,
                "fallback_active": fallback_active,
                "fallback_reason": fallback_reason,
                "gemini_configured": self.gemini.is_configured,
                "latency_ms": latency_ms,
                "validation_stats": validation_stats,
                "last_checked_at": _now_stamp(),
            },
            "version": 1,
            "client_approved": False,
            "revision_history": revision_history,
            "created_at": _now_stamp(),
            "updated_at": _now_stamp(),
        }

        return self.recompute(state)

    def retry_ai(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """Re-run analysis on the preserved original message using Gemini hybrid mode."""
        original = state.get("original_message", "")
        if not original.strip():
            raise ValueError("No original client message available to re-analyse.")
        fresh = self.analyse(original, use_ai=True)
        # Preserve checklist checkmarks and existing scope check logs when helpful
        if state.get("brief_overrides"):
            fresh["brief_overrides"] = dict(state["brief_overrides"])
        if state.get("scope_checks"):
            fresh["scope_checks"] = list(state["scope_checks"])
        if state.get("client_reviews"):
            fresh["client_reviews"] = list(state["client_reviews"])
        fresh["version"] = state.get("version", 1) + 1
        meta = fresh["analysis_meta"]
        fresh["revision_history"] = list(state.get("revision_history", [])) + [
            {
                "version": fresh["version"],
                "timestamp": _now_stamp(),
                "summary": (
                    f"Re-analysed with Gemini Hybrid AI ({meta.get('model')})."
                    if not meta.get("fallback_active")
                    else f"AI retry failed — remained in fallback mode: {meta.get('fallback_reason')}"
                ),
            }
        ]
        return self.recompute(fresh)

    def recompute(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """Recompute score, question queue, copyable client message, checklist, brief, and summary counts."""
        requirements = state.get("requirements", [])
        missing = state.get("missing", [])
        conflicts = state.get("conflicts", [])
        assumptions = state.get("assumptions", [])
        project_type = state.get("project_type", {"type": "general", "label": "General Software / Digital Project"})

        resolved_set = set(state.get("resolved_question_targets", []))
        dismissed_set = set(state.get("dismissed_question_targets", []))

        questions = build_question_queue(
            conflicts=conflicts,
            requirements=requirements,
            missing=missing,
            resolved_ids=resolved_set,
            dismissed_ids=dismissed_set,
            custom_questions=state.get("custom_questions", []),
        )
        score_info = calculate_readiness_score(requirements, missing, conflicts, project_type)
        checklist = build_confirmed_checklist(requirements, state.get("checklist_checked", {}))
        brief = generate_project_brief(
            project_type_info=project_type,
            requirements=requirements,
            missing=missing,
            conflicts=conflicts,
            score_info=score_info,
            revision_history=state.get("revision_history", []),
            checklist=checklist,
            overrides=state.get("brief_overrides", {}),
            version=state.get("version", 1),
            client_approved=state.get("client_approved", False),
            original_message=state.get("original_message", ""),
        )

        # Compute exact dashboard summary counts from real state
        confirmed_count = sum(
            1 for r in requirements
            if r.get("status") == "confirmed" and not r.get("conflict_id")
        )
        unclear_count = sum(
            1 for r in requirements
            if r.get("status") == "unclear" and not r.get("conflict_id") and not r.get("not_applicable")
        )
        excluded_count = sum(
            1 for r in requirements
            if r.get("status") == "excluded" and not r.get("conflict_id")
        )
        missing_count = sum(
            1 for m in missing
            if m.get("status") == "missing" and not m.get("not_applicable")
        )
        conflict_count = sum(1 for c in conflicts if not c.get("resolved"))
        assumption_count = sum(
            1 for a in assumptions
            if a.get("status") == "assumption" and not a.get("not_applicable")
        )
        dev_suggestion_count = sum(
            1 for r in requirements
            if r.get("source_type") == "developer_suggestion" and not r.get("confirmed_by_user")
        )

        # Keep live gemini_configured accurate in analysis_meta
        meta = state.setdefault("analysis_meta", {
            "engine_mode": "rule_based_fallback",
            "model": None,
            "fallback_active": True,
            "fallback_reason": None if self.gemini.is_configured else "GEMINI_API_KEY is not configured in the backend environment.",
            "gemini_configured": self.gemini.is_configured,
            "validation_stats": {"verified_quotes": 0, "flagged_unverified": 0, "python_overrides": 0},
        })
        meta["gemini_configured"] = self.gemini.is_configured

        state["questions"] = questions
        state["client_questions_message"] = format_client_questions_message(questions, max_questions=5)
        state["readiness"] = score_info
        state["checklist"] = checklist
        state["brief"] = brief
        state["summary"] = {
            "confirmed": confirmed_count,
            "missing": missing_count,
            "unclear": unclear_count,
            "conflicts": conflict_count,
            "excluded": excluded_count,
            "assumptions": assumption_count,
            "developer_suggestions": dev_suggestion_count,
            "unmatched": len(state.get("unmatched_segments", [])),
            "readiness_score": score_info["score"],
            "checklist_total": len(checklist),
            "checklist_done": sum(1 for c in checklist if c.get("checked")),
        }
        state["updated_at"] = _now_stamp()
        return state

    def apply_clarification(
        self,
        state: Dict[str, Any],
        target_id: str,
        target_type: str,
        answer_text: str,
        answer_source: str,
        action: str = "answer",
        question_text: str = "",
    ) -> Dict[str, Any]:
        """Apply a clarification response with source tracking and adaptive AI/rule follow-ups."""
        answer_text = (answer_text or "").strip()
        resolved_targets = state.setdefault("resolved_question_targets", [])
        dismissed_targets = state.setdefault("dismissed_question_targets", [])
        requirements = state.setdefault("requirements", [])
        missing = state.setdefault("missing", [])
        conflicts = state.setdefault("conflicts", [])
        assumptions = state.setdefault("assumptions", [])
        custom_qs = state.setdefault("custom_questions", [])
        conversation = state.setdefault("conversation", [])

        # Locate target item
        target_item: Optional[Dict[str, Any]] = None
        if target_type == "conflict":
            target_item = next((c for c in conflicts if c["id"] == target_id), None)
        elif target_type == "missing":
            target_item = next((m for m in missing if m["id"] == target_id), None)
        elif target_type == "requirement":
            target_item = next((r for r in requirements if r["id"] == target_id), None)
        elif target_type == "assumption":
            target_item = next((a for a in assumptions if a["id"] == target_id), None)
        elif target_type == "custom":
            target_item = next((q for q in custom_qs if q["id"] == target_id), None)

        if target_item is None:
            for lst, ttype in (
                (conflicts, "conflict"),
                (missing, "missing"),
                (requirements, "requirement"),
                (assumptions, "assumption"),
                (custom_qs, "custom"),
            ):
                found = next((x for x in lst if x["id"] == target_id), None)
                if found:
                    target_item = found
                    target_type = ttype
                    break

        if target_item is None:
            raise ValueError(f"Clarification target '{target_id}' was not found.")

        q_label = question_text or target_item.get("question") or target_item.get("requirement", "")
        concept = target_item.get("concept", "")
        now = _now_stamp()

        if action in ("skip", "ask_later"):
            if target_id not in dismissed_targets:
                dismissed_targets.append(target_id)
            conversation.append({
                "id": f"MSG-{len(conversation) + 1:03d}",
                "target_id": target_id,
                "target_type": target_type,
                "question": q_label,
                "answer": "Skipped for now" if action == "skip" else "Saved to ask client later",
                "answer_source": "still_undecided",
                "action": action,
                "timestamp": now,
            })
            return self.recompute(state)

        if action == "not_applicable":
            target_item["not_applicable"] = True
            target_item["status"] = "not_applicable"
            if target_id not in resolved_targets:
                resolved_targets.append(target_id)
            if target_type == "conflict":
                target_item["resolved"] = True
                target_item["resolution"] = "Marked not applicable"
            conversation.append({
                "id": f"MSG-{len(conversation) + 1:03d}",
                "target_id": target_id,
                "target_type": target_type,
                "question": q_label,
                "answer": "Marked as not applicable",
                "answer_source": "confirmed_by_client",
                "action": action,
                "timestamp": now,
            })
            state["version"] = state.get("version", 1) + 1
            state.setdefault("revision_history", []).append({
                "version": state["version"],
                "timestamp": now,
                "summary": f"Marked '{target_item.get('requirement', target_id)}' as not applicable.",
            })
            return self.recompute(state)

        if not answer_text:
            raise ValueError("Please enter or select an answer before saving.")

        lower_ans = answer_text.lower()
        if "not decided" in lower_ans:
            answer_source = "still_undecided"

        is_client_confirmed = answer_source == "confirmed_by_client"
        is_dev_suggestion = answer_source == "developer_suggestion"
        is_undecided = answer_source == "still_undecided"

        is_exclusion_answer = any(
            k in lower_ans
            for k in ["exclude", "not needed", "no online", "not required", "view products only", "do not include", "don't include", "not requested"]
        )
        is_future_answer = any(k in lower_ans for k in ["future phase", "phase 2", "later", "keep for a future"])

        if is_undecided:
            if target_id not in dismissed_targets:
                dismissed_targets.append(target_id)
        else:
            if target_id not in resolved_targets and is_client_confirmed:
                resolved_targets.append(target_id)
            if is_dev_suggestion and target_id not in dismissed_targets:
                dismissed_targets.append(target_id)

        def add_or_update_req(
            new_concept: str,
            category: str,
            label: str,
            new_status: str,
            score_bucket: Optional[str] = None,
        ) -> None:
            existing = next(
                (r for r in requirements if r.get("concept") == new_concept and r.get("source_type") == "clarification_answer"),
                None,
            )
            src_type = "developer_suggestion" if is_dev_suggestion else "clarification_answer"
            if existing:
                existing["requirement"] = label
                existing["status"] = new_status
                existing["source_quote"] = answer_text
                existing["source_type"] = src_type
                existing["confirmed_by_user"] = is_client_confirmed
                existing.setdefault("revision_history", []).append({
                    "action": "clarified",
                    "status": new_status,
                    "note": f"Updated via clarification ({answer_source}): {answer_text}",
                })
                return
            rid = f"REQ-{len(requirements) + 1:03d}"
            requirements.append({
                "id": rid,
                "concept": new_concept,
                "category": category,
                "requirement": label,
                "status": new_status,
                "source_quote": answer_text,
                "source_type": src_type,
                "start": None,
                "end": None,
                "explanation": (
                    f"Recorded from follow-up answer to: \"{q_label}\""
                    + (" (Developer suggestion — awaiting client confirmation.)" if is_dev_suggestion else "")
                ),
                "priority": target_item.get("priority", "medium"),
                "question": None,
                "confirmed_by_user": is_client_confirmed,
                "score_bucket": score_bucket or target_item.get("score_bucket"),
                "meta": {"from_question_target": target_id, "answer_source": answer_source, "original_question": q_label},
                "revision_history": [{"action": "clarified", "status": new_status, "note": f"Added from clarification ({answer_source})"}],
            })

        if target_type == "conflict":
            if is_client_confirmed:
                target_item["resolved"] = True
                target_item["resolution"] = answer_text
                resolved_status = "excluded" if is_exclusion_answer else ("unclear" if is_future_answer else "confirmed")
                for rid in target_item.get("related_req_ids", []):
                    for r in requirements:
                        if r["id"] == rid:
                            r["conflict_id"] = None
                            r["status"] = resolved_status
                            r["confirmed_by_user"] = True
                            r.setdefault("revision_history", []).append({
                                "action": "conflict_resolved",
                                "status": resolved_status,
                                "note": f"Conflict resolved via client confirmation: {answer_text}",
                            })
                add_or_update_req(
                    concept or "conflict_resolution",
                    target_item.get("category", "Scope"),
                    f"Resolved: {answer_text}",
                    resolved_status,
                    target_item.get("score_bucket"),
                )
            elif is_dev_suggestion:
                target_item["suggested_resolution"] = answer_text
                add_or_update_req(
                    f"{concept}_suggestion",
                    target_item.get("category", "Scope"),
                    f"Suggested resolution: {answer_text}",
                    "unclear",
                    target_item.get("score_bucket"),
                )

        elif target_type == "missing":
            if is_client_confirmed:
                target_item["status"] = "resolved"
                target_item["resolution"] = answer_text
                target_item["confirmed_by_user"] = True
                add_or_update_req(
                    concept,
                    target_item.get("category", "Scope"),
                    f"{target_item['requirement']}: {answer_text}",
                    "excluded" if is_exclusion_answer else ("unclear" if is_future_answer else "confirmed"),
                    target_item.get("score_bucket"),
                )
            elif is_dev_suggestion:
                add_or_update_req(
                    concept,
                    target_item.get("category", "Scope"),
                    f"{target_item['requirement']}: {answer_text}",
                    "unclear",
                    target_item.get("score_bucket"),
                )

        elif target_type == "assumption":
            if is_client_confirmed:
                target_item["status"] = "resolved"
                target_item["resolution"] = answer_text
                target_item["confirmed_by_user"] = True
                add_or_update_req(
                    concept or f"asm_{target_id.lower()}",
                    "Scope",
                    f"Assumption verified: {answer_text}",
                    "excluded" if is_exclusion_answer else ("unclear" if is_future_answer else "confirmed"),
                    "scope",
                )

        elif target_type == "requirement":
            if is_client_confirmed:
                new_status = "excluded" if is_exclusion_answer else ("unclear" if is_future_answer else "confirmed")
                target_item["status"] = new_status
                target_item["confirmed_by_user"] = True
                target_item["follow_up_answer"] = answer_text
                target_item["follow_up_question"] = q_label
                if target_item.get("concept", "").startswith("vague_"):
                    target_item["requirement"] = f"{target_item['category']}: {answer_text}"
                    if target_item["concept"] == "vague_budget":
                        target_item["concept"] = "budget"
                    elif target_item["concept"] == "vague_timeline":
                        target_item["concept"] = "deadline_date"
                target_item.setdefault("revision_history", []).append({
                    "action": "clarified",
                    "status": new_status,
                    "note": f"Confirmed via follow-up reply: {answer_text}",
                })
            elif is_dev_suggestion:
                target_item["developer_suggestion"] = answer_text
                target_item.setdefault("revision_history", []).append({
                    "action": "suggestion_recorded",
                    "status": target_item.get("status", "unclear"),
                    "note": f"Developer suggestion recorded (awaiting client confirmation): {answer_text}",
                })

        elif target_type == "custom":
            if is_client_confirmed:
                add_or_update_req(
                    concept or "custom_clarification",
                    target_item.get("category", "Feature"),
                    f"{target_item.get('requirement', 'Clarified detail')}: {answer_text}",
                    "excluded" if is_exclusion_answer else ("unclear" if is_future_answer else "confirmed"),
                    target_item.get("score_bucket", "functionality"),
                )

        # Deterministic smart branching (always runs cleanly)
        if concept == "visitor_action_mode" and is_client_confirmed:
            if "view products only" in lower_ans:
                if not any(r.get("concept") == "online_ordering" for r in requirements):
                    add_or_update_req("online_ordering", "Feature", "Online ordering (view-only site)", "excluded", "scope")
                state["custom_questions"] = [
                    q for q in custom_qs if q.get("concept") not in ("online_order_payments", "online_order_delivery")
                ]
            elif "place orders online" in lower_ans:
                existing_concepts = {q.get("concept") for q in custom_qs}
                if "online_order_payments" not in existing_concepts:
                    custom_qs.append({
                        "id": "CUST-PAY-001",
                        "target_id": "CUST-PAY-001",
                        "target_type": "custom",
                        "concept": "online_order_payments",
                        "category": "Payment",
                        "requirement": "Payment methods for online orders",
                        "status": "missing",
                        "priority": "high",
                        "question": "How should customers pay when placing orders online (UPI/cards via gateway, cash on delivery, or pay on pickup)?",
                        "why_it_matters": "Since online ordering is requested, payment methods define checkout and compliance scope.",
                        "options": ["Razorpay / UPI / Cards", "Cash on delivery only", "Pay on store pickup", "Not decided yet"],
                        "score_bucket": "functionality",
                    })
                if "online_order_delivery" not in existing_concepts:
                    custom_qs.append({
                        "id": "CUST-DEL-001",
                        "target_id": "CUST-DEL-001",
                        "target_type": "custom",
                        "concept": "online_order_delivery",
                        "category": "Integration",
                        "requirement": "Order delivery & pickup arrangements",
                        "status": "missing",
                        "priority": "high",
                        "question": "Will orders be delivered locally, shipped by courier, or collected in store?",
                        "why_it_matters": "Fulfillment determines address fields, delivery zones, and fee logic.",
                        "options": ["Local delivery + pickup", "Store pickup only", "Courier shipping", "Not decided yet"],
                        "score_bucket": "functionality",
                    })
            elif "whatsapp" in lower_ans:
                existing_concepts = {q.get("concept") for q in custom_qs}
                if "whatsapp_number" not in existing_concepts:
                    custom_qs.append({
                        "id": "CUST-WA-001",
                        "target_id": "CUST-WA-001",
                        "target_type": "custom",
                        "concept": "whatsapp_number",
                        "category": "Integration",
                        "requirement": "WhatsApp business enquiry number",
                        "status": "missing",
                        "priority": "medium",
                        "question": "Which WhatsApp number (with country code) should receive customer enquiries?",
                        "why_it_matters": "Required to wire up the WhatsApp enquiry button accurately.",
                        "options": ["Client will share WhatsApp number", "Use standard business phone number", "Not decided yet"],
                        "score_bucket": "functionality",
                    })

        # Adaptive Gemini follow-up generation (only when client confirmed an answer and AI is active)
        if is_client_confirmed and not state.get("analysis_meta", {}).get("fallback_active", True):
            existing_concepts = list(
                {q.get("concept", "") for q in custom_qs}
                | {r.get("concept", "") for r in requirements if r.get("status") in ("confirmed", "excluded")}
                | {m.get("concept", "") for m in missing if m.get("status") == "missing"}
            )
            fu = self.gemini.generate_adaptive_followups(
                original_message=state.get("original_message", ""),
                project_type_label=state.get("project_type", {}).get("label", "Project"),
                requirements=requirements,
                conversation=conversation,
                existing_question_concepts=existing_concepts,
                latest_question=q_label,
                latest_answer=answer_text,
            )
            if fu.get("ok") and fu.get("questions"):
                seen_c = set(existing_concepts)
                for fq in fu["questions"]:
                    fc = (fq.get("concept") or "").strip().lower()
                    if not fc or fc in seen_c:
                        continue
                    seen_c.add(fc)
                    qid = f"AI-FU-{len(custom_qs) + 1:03d}"
                    custom_qs.append({
                        "id": qid,
                        "target_id": qid,
                        "target_type": "custom",
                        "concept": fc,
                        "category": fq.get("category", "Feature"),
                        "requirement": fq.get("requirement", "Follow-up clarification"),
                        "status": "missing",
                        "priority": fq.get("priority", "high"),
                        "question": fq.get("question", ""),
                        "why_it_matters": fq.get("why_it_matters", "Generated adaptively from your previous answer."),
                        "options": list(fq.get("options") or []),
                        "score_bucket": fq.get("score_bucket", "functionality"),
                        "origin": "gemini_adaptive",
                    })

        conversation.append({
            "id": f"MSG-{len(conversation) + 1:03d}",
            "target_id": target_id,
            "target_type": target_type,
            "question": q_label,
            "answer": answer_text,
            "answer_source": answer_source,
            "action": action,
            "timestamp": now,
        })

        state["version"] = state.get("version", 1) + 1
        src_label = {
            "confirmed_by_client": "client-confirmed",
            "developer_suggestion": "developer suggestion",
            "still_undecided": "still undecided",
        }.get(answer_source, answer_source)
        state.setdefault("revision_history", []).append({
            "version": state["version"],
            "timestamp": now,
            "summary": f"Clarification saved ({src_label}) for '{target_item.get('requirement', target_id)}'.",
        })

        return self.recompute(state)

    def update_requirement(
        self,
        state: Dict[str, Any],
        req_id: str,
        updates: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Edit an existing requirement, update checklist state, or add a manual developer suggestion."""
        requirements = state.setdefault("requirements", [])
        missing = state.setdefault("missing", [])
        conflicts = state.setdefault("conflicts", [])
        assumptions = state.setdefault("assumptions", [])
        now = _now_stamp()

        if req_id == "__new__":
            title = (updates.get("requirement") or "").strip()
            if not title:
                raise ValueError("Requirement text is required.")
            is_client_confirmed = updates.get("source_type") == "confirmed_by_client"
            new_status = updates.get("status", "confirmed" if is_client_confirmed else "unclear")
            rid = f"REQ-{len(requirements) + 1:03d}"
            requirements.append({
                "id": rid,
                "concept": f"manual_{rid.lower()}",
                "category": updates.get("category", "Feature"),
                "requirement": title,
                "status": new_status,
                "source_quote": (
                    updates.get("source_quote")
                    or ("Confirmed manually by user." if is_client_confirmed else "Developer suggestion — awaiting client confirmation.")
                ),
                "source_type": "clarification_answer" if is_client_confirmed else "developer_suggestion",
                "start": None,
                "end": None,
                "explanation": updates.get("explanation") or (
                    "Manually added and marked as client-confirmed."
                    if is_client_confirmed
                    else "Developer suggestion — awaiting client confirmation."
                ),
                "priority": updates.get("priority", "medium"),
                "question": None,
                "confirmed_by_user": is_client_confirmed,
                "revision_history": [{"action": "manually_added", "status": new_status, "note": "Added by user in workspace."}],
            })
            state["version"] = state.get("version", 1) + 1
            state.setdefault("revision_history", []).append({
                "version": state["version"],
                "timestamp": now,
                "summary": f"Added requirement: {title}.",
            })
            return self.recompute(state)

        if updates.get("checklist_task_id"):
            tid = updates["checklist_task_id"]
            state.setdefault("checklist_checked", {})[tid] = bool(updates.get("checked"))
            return self.recompute(state)

        if updates.get("brief_section_key"):
            skey = updates["brief_section_key"]
            state.setdefault("brief_overrides", {})[skey] = str(updates.get("content", ""))
            state["version"] = state.get("version", 1) + 1
            state.setdefault("revision_history", []).append({
                "version": state["version"],
                "timestamp": now,
                "summary": f"Edited brief section: {skey.replace('_', ' ').title()}.",
            })
            return self.recompute(state)

        if "client_approved" in updates:
            active_conflicts = [c for c in conflicts if not c.get("resolved")]
            if updates["client_approved"] and active_conflicts:
                raise ValueError("Resolve all critical conflicts before recording final client approval.")
            state["client_approved"] = bool(updates["client_approved"])
            state["version"] = state.get("version", 1) + 1
            state.setdefault("revision_history", []).append({
                "version": state["version"],
                "timestamp": now,
                "summary": "Client approval recorded." if state["client_approved"] else "Client approval withdrawn (reverted to draft).",
            })
            return self.recompute(state)

        target = next((r for r in requirements if r["id"] == req_id), None)
        target_list_name = "requirement"
        if target is None:
            target = next((m for m in missing if m["id"] == req_id), None)
            target_list_name = "missing"
        if target is None:
            target = next((c for c in conflicts if c["id"] == req_id), None)
            target_list_name = "conflict"
        if target is None:
            target = next((a for a in assumptions if a["id"] == req_id), None)
            target_list_name = "assumption"
        if target is None:
            raise ValueError(f"Item '{req_id}' not found.")

        old_status = target.get("status")
        if "requirement" in updates and str(updates["requirement"]).strip():
            target["requirement"] = str(updates["requirement"]).strip()
        if "category" in updates and str(updates["category"]).strip():
            target["category"] = str(updates["category"]).strip()
        if "priority" in updates and updates["priority"] in ("critical", "high", "medium", "low"):
            target["priority"] = updates["priority"]
        if "explanation" in updates:
            target["explanation"] = str(updates["explanation"]).strip()
        if "status" in updates and updates["status"] in ("confirmed", "unclear", "excluded", "missing", "resolved", "not_applicable", "assumption"):
            new_status = updates["status"]
            target["status"] = new_status
            if target_list_name == "conflict" and new_status in ("confirmed", "excluded", "resolved"):
                target["resolved"] = True
                target["resolution"] = f"Manually resolved as {new_status}"
                for rid in target.get("related_req_ids", []):
                    for r in requirements:
                        if r["id"] == rid:
                            r["conflict_id"] = None
                            r["status"] = "confirmed" if new_status in ("confirmed", "resolved") else "excluded"
                            r["confirmed_by_user"] = True
            if target_list_name in ("requirement", "assumption") and new_status in ("confirmed", "excluded"):
                target["confirmed_by_user"] = bool(updates.get("confirmed_by_client", True))
                if not updates.get("confirmed_by_client", True):
                    target["source_type"] = "developer_suggestion"
            target["not_applicable"] = new_status == "not_applicable"
            if new_status in ("confirmed", "excluded", "resolved", "not_applicable") and req_id not in state.setdefault("resolved_question_targets", []):
                state["resolved_question_targets"].append(req_id)

        target.setdefault("revision_history", []).append({
            "action": "edited",
            "status": target.get("status"),
            "note": f"Edited by user ({old_status} → {target.get('status')}).",
        })

        state["version"] = state.get("version", 1) + 1
        state.setdefault("revision_history", []).append({
            "version": state["version"],
            "timestamp": now,
            "summary": f"Updated '{target.get('requirement', req_id)}' ({old_status} → {target.get('status')}).",
        })
        return self.recompute(state)

    def record_client_review(
        self,
        state: Dict[str, Any],
        reviewer_name: str,
        decision: str,
        comment: str = "",
    ) -> Dict[str, Any]:
        """Record a client-friendly review sign-off ('approve' | 'request_changes')."""
        reviewer = (reviewer_name or "").strip() or "Client Reviewer"
        comment = (comment or "").strip()
        if decision not in ("approve", "request_changes"):
            raise ValueError("Decision must be 'approve' or 'request_changes'.")

        active_conflicts = [c for c in state.get("conflicts", []) if not c.get("resolved")]
        if decision == "approve" and active_conflicts:
            raise ValueError(
                f"Cannot approve scope while {len(active_conflicts)} unresolved conflict(s) remain. "
                "Please request changes or resolve conflicts first."
            )

        now = _now_stamp()
        entry = {
            "id": f"REV-{len(state.get('client_reviews', [])) + 1:03d}",
            "reviewer_name": reviewer,
            "decision": decision,
            "comment": comment,
            "timestamp": now,
        }
        state.setdefault("client_reviews", []).insert(0, entry)
        state["client_approved"] = decision == "approve"
        state["version"] = state.get("version", 1) + 1
        action_text = "approved this brief" if decision == "approve" else "requested changes"
        note = f"Client review: {reviewer} {action_text}" + (f" — \"{comment}\"" if comment else ".")
        state.setdefault("revision_history", []).append({
            "version": state["version"],
            "timestamp": now,
            "summary": note,
        })
        return self.recompute(state)

    def check_scope(self, state: Dict[str, Any], new_message: str) -> Dict[str, Any]:
        """Run hybrid Gemini + deterministic scope change analysis."""
        det_result = detect_scope_changes(state.get("requirements", []), new_message)
        if det_result.get("error"):
            return det_result

        engine_mode = "rule_based_fallback"
        fallback_reason: Optional[str] = None
        result = det_result

        ai_res = self.gemini.check_scope_change(
            original_message=state.get("original_message", ""),
            current_requirements=state.get("requirements", []),
            new_message=new_message,
        )
        if ai_res.get("ok") and ai_res.get("data"):
            result = validate_ai_scope_check(
                new_message=new_message.strip(),
                ai_scope_data=ai_res["data"],
                det_scope_result=det_result,
                current_requirements=state.get("requirements", []),
            )
            engine_mode = "gemini_hybrid"
        else:
            fallback_reason = ai_res.get("error_reason")

        check_id = f"SC-{len(state.get('scope_checks', [])) + 1:03d}"
        result["id"] = check_id
        result["timestamp"] = _now_stamp()
        result["engine_mode"] = engine_mode
        result["fallback_reason"] = fallback_reason
        state.setdefault("scope_checks", []).insert(0, result)
        return self.recompute(state)

    def apply_scope_action(
        self,
        state: Dict[str, Any],
        check_id: str,
        change_id: str,
        action: str,
    ) -> Dict[str, Any]:
        valid_actions = {"request_confirmation", "accept", "future_phase", "reject"}
        if action not in valid_actions:
            raise ValueError(f"Unsupported scope action '{action}'.")

        check = next((sc for sc in state.get("scope_checks", []) if sc["id"] == check_id), None)
        if check is None:
            raise ValueError("Scope check not found.")
        change = next((ch for ch in check.get("changes", []) if ch["id"] == change_id), None)
        if change is None:
            raise ValueError("Scope change item not found.")

        change["action_status"] = action
        now = _now_stamp()
        requirements = state.setdefault("requirements", [])

        if action == "accept" and change.get("classification") != "existing_requirement":
            if change.get("classification") == "removed_requirement":
                for r in requirements:
                    if r.get("concept") == change.get("concept"):
                        r["status"] = "excluded"
                        r.setdefault("revision_history", []).append({
                            "action": "scope_change_removed",
                            "status": "excluded",
                            "note": f"Removed via accepted scope change ({change['id']}).",
                        })
            else:
                rid = f"REQ-{len(requirements) + 1:03d}"
                requirements.append({
                    "id": rid,
                    "concept": change.get("concept", f"scope_{rid.lower()}"),
                    "category": change.get("category", "Feature"),
                    "requirement": change.get("title", change.get("proposed_change", "Accepted change")),
                    "status": "confirmed",
                    "source_quote": change.get("source_quote", ""),
                    "source_type": "scope_change_accepted",
                    "start": None,
                    "end": None,
                    "explanation": "Accepted into revised project scope from Scope Change Review.",
                    "priority": "high",
                    "question": None,
                    "confirmed_by_user": True,
                    "revision_history": [{
                        "action": "scope_change_accepted",
                        "status": "confirmed",
                        "note": f"Accepted into revised scope from {check_id} / {change_id}.",
                    }],
                })
        elif action == "future_phase":
            rid = f"REQ-{len(requirements) + 1:03d}"
            requirements.append({
                "id": rid,
                "concept": change.get("concept", f"future_{rid.lower()}"),
                "category": change.get("category", "Feature"),
                "requirement": f"{change.get('title', 'Future item')} (Future phase)",
                "status": "unclear",
                "source_quote": change.get("source_quote", ""),
                "source_type": "scope_change_future",
                "start": None,
                "end": None,
                "explanation": "Parked for a future phase outside the current agreed release.",
                "priority": "low",
                "question": None,
                "confirmed_by_user": False,
                "revision_history": [{"action": "scope_change_future", "status": "unclear", "note": "Saved for future phase."}],
            })

        action_label = {
            "request_confirmation": "Requested client confirmation",
            "accept": "Accepted into revised scope",
            "future_phase": "Saved for future phase",
            "reject": "Rejected scope change",
        }[action]
        state["version"] = state.get("version", 1) + 1
        state.setdefault("revision_history", []).append({
            "version": state["version"],
            "timestamp": now,
            "summary": f"{action_label}: {change.get('title', change_id)}.",
        })
        return self.recompute(state)
