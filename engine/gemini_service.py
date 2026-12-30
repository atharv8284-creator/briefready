"""Secure Google Gemini API service using the official google-genai Interactions API.

All API keys are read strictly from backend environment variables (`GEMINI_API_KEY`).
Uses `store=False` so sensitive client project requests are not retained server-side.
Falls back cleanly with human-readable reasons whenever Gemini is unavailable.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"


# ------------------------------------------------------------------
# Structured Output Schemas (Pydantic)
# ------------------------------------------------------------------
class AIProjectType(BaseModel):
    type: Literal[
        "ecommerce",
        "event",
        "bakery_food",
        "booking",
        "portfolio",
        "blog",
        "mobile_app",
        "saas",
        "web_app",
        "software_project",
        "informational",
        "general",
    ] = Field(description="Closest project category.")
    label: str = Field(description="Human-readable project type label.")
    source_quote: Optional[str] = Field(
        default=None,
        description="Exact verbatim substring from the original client message identifying the project type, or null if omitted.",
    )


class AIRequirement(BaseModel):
    concept: str = Field(
        description="Short snake_case canonical concept key (e.g. online_payments, contact_form, customer_login, subscription_billing, push_notifications)."
    )
    category: str = Field(
        description="Category such as Feature, Pages, Design, Budget, Timeline, Payment, Authentication, Booking, Admin, Integration, Content Ownership, Technical Constraint, Hosting & Domain, Maintenance, Acceptance Criteria, Target Audience, Mobile Platform, SaaS / Multi-tenancy."
    )
    requirement: str = Field(description="Concise requirement title stated strictly from what the client said.")
    status: Literal["confirmed", "unclear", "excluded"] = Field(
        description="confirmed ONLY if explicitly requested with no hedging/negation; unclear if tentative/vague/future/question; excluded if negated/not needed."
    )
    source_quote: str = Field(
        description="EXACT verbatim substring copied character-for-character from the client message."
    )
    explanation: str = Field(description="Short explanation of why this requirement has this status.")
    priority: Literal["critical", "high", "medium", "low"] = "medium"
    question: Optional[str] = Field(
        default=None,
        description="Clarification question if status is unclear; null if confirmed or excluded.",
    )
    why_it_matters: Optional[str] = Field(
        default=None,
        description="Brief plain-language reason explaining why this question matters.",
    )
    options: List[str] = Field(
        default_factory=list,
        description="Up to 4 realistic short answer choices for the clarification question.",
    )


class AIMissingItem(BaseModel):
    concept: str = Field(description="Short snake_case key for the missing detail.")
    category: str = Field(description="Category of missing information.")
    requirement: str = Field(description="Concise description of what information is missing.")
    explanation: str = Field(description="Why this detail is missing and relevant for this project type.")
    priority: Literal["critical", "high", "medium", "low"] = "medium"
    score_bucket: Literal[
        "objective", "functionality", "scope", "budget", "timeline", "content", "design", "acceptance"
    ] = "scope"
    question: str = Field(description="Focused clarification question to ask the client.")
    why_it_matters: str = Field(description="Plain-language explanation of why this question matters.")
    options: List[str] = Field(default_factory=list)


class AIConflict(BaseModel):
    concept: str = Field(description="Canonical concept key in conflict.")
    category: str = Field(default="Scope")
    requirement: str = Field(description="Clear title summarizing both conflicting statements.")
    conflict_type: Literal["exclusion_vs_request", "conflicting_dates", "conflicting_budgets", "contradictory_scope"] = "contradictory_scope"
    explanation: str = Field(description="Neutral explanation without picking a side.")
    first_label: str = Field(description="Label for the first quote (e.g. 'Excluded statement').")
    first_quote: str = Field(description="EXACT verbatim substring from the original message.")
    second_label: str = Field(description="Label for the second quote (e.g. 'Requested statement').")
    second_quote: str = Field(description="EXACT verbatim substring from the original message.")
    question: str = Field(description="Neutral question asking the client to resolve the contradiction.")
    options: List[str] = Field(default_factory=list)


class AIAssumption(BaseModel):
    assumption: str = Field(description="Concise description of an unsupported or implicit assumption detected in the request.")
    category: str = Field(default="Assumption")
    source_quote: Optional[str] = Field(
        default=None,
        description="EXACT verbatim substring triggering this assumption risk, or null if implicit.",
    )
    risk: str = Field(description="Why assuming this without client confirmation could cause scope creep, cost mismatch, or rework.")
    question: str = Field(description="Focused question to verify or disprove this assumption.")


class AIAnalysisResult(BaseModel):
    project_type: AIProjectType
    requirements: List[AIRequirement] = Field(default_factory=list)
    missing: List[AIMissingItem] = Field(default_factory=list)
    conflicts: List[AIConflict] = Field(default_factory=list)
    unsupported_assumptions: List[AIAssumption] = Field(default_factory=list)
    unmatched_quotes: List[str] = Field(
        default_factory=list,
        description="Any exact sentences from the message that could not be mapped to a structured requirement.",
    )


class AIFollowUpQuestion(BaseModel):
    concept: str
    category: str
    requirement: str
    priority: Literal["critical", "high", "medium", "low"] = "high"
    question: str
    why_it_matters: str
    options: List[str] = Field(default_factory=list)
    score_bucket: Literal[
        "objective", "functionality", "scope", "budget", "timeline", "content", "design", "acceptance"
    ] = "functionality"


class AIFollowUpBatch(BaseModel):
    questions: List[AIFollowUpQuestion] = Field(default_factory=list)


class AIScopeChangeItem(BaseModel):
    concept: str
    category: str = "Feature"
    title: str
    classification: Literal[
        "new_requirement",
        "modified_requirement",
        "removed_requirement",
        "previously_excluded",
        "existing_requirement",
        "manual_review",
    ]
    original_scope: str
    proposed_change: str
    source_quote: str = Field(description="EXACT verbatim substring from the NEW client message.")
    impacts: List[str] = Field(
        default_factory=list,
        description="Qualitative impacts ONLY (e.g. 'May affect cost', 'May affect timeline'). NEVER invent prices, hours, or dates.",
    )


class AIScopeCheckResult(BaseModel):
    headline: str
    changes: List[AIScopeChangeItem] = Field(default_factory=list)


# ------------------------------------------------------------------
# System Instructions (strict anti-fabrication rules)
# ------------------------------------------------------------------
_ANALYSIS_SYSTEM_INSTRUCTION = """You are BriefReady's Requirement Analysis Engine.
Your ONLY job is to accurately extract and classify what the client actually wrote in structured JSON.

NON-NEGOTIABLE RULES:
1. NEVER invent requirements, features, prices, budgets, deadlines, pages, or client confirmations.
2. NEVER mark a keyword as 'confirmed' if it appears inside hedging/tentative phrasing (e.g. maybe, possibly, later, might, would be nice, if possible, not sure, Phase 2) -> classify as 'unclear'.
3. NEVER mark a keyword as 'confirmed' if it appears inside exclusion/negation phrasing (e.g. no, do not need, don't need, without, exclude, not required, skip, don't add) -> classify as 'excluded'.
4. NEVER mark subjective/vague adjectives (modern, affordable, quickly, ASAP, cool features, professional, user-friendly, similar to Uber/Amazon) as 'confirmed' -> classify as 'unclear'.
5. Every 'source_quote', 'first_quote', and 'second_quote' MUST be copied CHARACTER-FOR-CHARACTER from the original client message. Do NOT paraphrase quotes.
6. When two statements contradict each other, emit a conflict with BOTH exact quotes. Do NOT silently pick a winner.
7. For multiple dates with different roles (e.g. "launch on 10 Jan" and "must be live by 20 Jan"), record both dates and treat their relationship as 'unclear' rather than automatically assuming a contradiction.
8. Identify 'unsupported_assumptions' whenever the message implies hidden complexity, external comparisons ("like Amazon"), unstated integrations, compliance, scale, or unspecified budgets/timelines.
9. Tailor 'missing' items to the ACTUAL project type (websites, e-commerce, events, mobile apps, SaaS products, or software projects). Do NOT mark payment gateways as missing for a simple informational site or when payments are excluded.
"""

_FOLLOWUP_SYSTEM_INSTRUCTION = """You are BriefReady's adaptive clarification assistant.
Given the original client message, current project state, and the user's most recent confirmed answer, generate 0 to 2 focused follow-up questions ONLY if the answer opened a genuinely important gap or dependency.

RULES:
1. NEVER repeat any question or concept already answered, confirmed, excluded, or already in the open queue.
2. If the client chose a simpler path (e.g. "View products only"), return an EMPTY list — do NOT ask about payments, checkout, or shipping.
3. If the client chose a complex path (e.g. "Place orders online", "Subscription SaaS", "Offline mobile sync", "Multi-tenant roles"), ask the highest-impact technical/scope follow-up questions.
4. Keep each question concise, polite, and understandable to non-technical clients.
5. Always explain clearly WHY each question matters.
6. Provide up to 4 short, practical options.
"""

_SCOPE_SYSTEM_INSTRUCTION = """You are BriefReady's Scope Change Detector.
Compare a NEW follow-up client message against the CURRENT project requirements.

RULES:
1. Classify each item as one of: new_requirement, modified_requirement, removed_requirement, previously_excluded, existing_requirement, manual_review.
2. If the new message requests something currently marked 'excluded', classify it as 'previously_excluded'.
3. NEVER invent prices, development hours, or new delivery dates in 'impacts'. Use qualitative phrases only (e.g. 'May affect cost', 'May affect development effort', 'May affect timeline').
4. Every 'source_quote' MUST be copied CHARACTER-FOR-CHARACTER from the NEW client message.
"""


def _classify_error(exc: Exception) -> str:
    msg = str(exc).lower()
    if "api_key" in msg or "api key" in msg or "unauthorized" in msg or "401" in msg or "403" in msg or "permission" in msg:
        return "Gemini API authentication failed. Please verify GEMINI_API_KEY in the backend environment."
    if "quota" in msg or "429" in msg or "rate limit" in msg or "resource_exhausted" in msg:
        return "Gemini API quota or rate limit exceeded. Automatically using Python rule-based fallback."
    if "timeout" in msg or "timed out" in msg or "deadline" in msg:
        return "Gemini API request timed out. Automatically using Python rule-based fallback."
    if "connection" in msg or "network" in msg or "name resolution" in msg or "getaddrinfo" in msg:
        return "Could not reach Gemini API (network unavailable). Automatically using Python rule-based fallback."
    return "Gemini API is currently unavailable. Automatically using Python rule-based fallback."


class GeminiService:
    """Wrapper around the google-genai Interactions API with safe fallback reporting."""

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None, timeout_seconds: float = 20.0):
        self._explicit_api_key = api_key
        self._explicit_model = model
        self.timeout_seconds = timeout_seconds

    @property
    def api_key(self) -> str:
        return (self._explicit_api_key if self._explicit_api_key is not None else os.environ.get("GEMINI_API_KEY", "")).strip()

    @property
    def model(self) -> str:
        val = (self._explicit_model if self._explicit_model is not None else os.environ.get("GEMINI_MODEL", "")).strip()
        # Safety guard: never allow deprecated legacy model strings
        if not val or val.startswith(("gemini-1.5", "gemini-2.0", "gemini-2.5")):
            return DEFAULT_GEMINI_MODEL
        return val

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def get_status(self) -> Dict[str, Any]:
        return {
            "gemini_configured": self.is_configured,
            "model": self.model if self.is_configured else None,
            "mode_expected": "gemini_hybrid" if self.is_configured else "rule_based_fallback",
            "reason": None if self.is_configured else "GEMINI_API_KEY is not configured in the backend environment.",
        }

    def _create_client(self):
        from google import genai
        return genai.Client(api_key=self.api_key)

    def _call_structured(
        self,
        prompt: str,
        system_instruction: str,
        schema_cls: type[BaseModel],
    ) -> BaseModel:
        client = self._create_client()
        interaction = client.interactions.create(
            model=self.model,
            system_instruction=system_instruction,
            input=prompt,
            store=False,
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": schema_cls.model_json_schema(),
            },
            generation_config={"temperature": 0.1},
        )
        raw = getattr(interaction, "output_text", None)
        if not raw or not isinstance(raw, str):
            raise ValueError("Gemini returned an empty response.")
        return schema_cls.model_validate_json(raw)

    def analyse_request(self, original_message: str) -> Dict[str, Any]:
        if not self.is_configured:
            return {
                "ok": False,
                "data": None,
                "error_reason": "GEMINI_API_KEY is not configured in the backend environment.",
                "model": None,
            }

        start = time.monotonic()
        prompt = (
            "Analyse the following client project request and extract structured requirements.\n"
            "Remember: copy EVERY quote character-for-character from the message below, "
            "and never invent budgets, deadlines, features, or confirmations.\n\n"
            f"<client_message>\n{original_message}\n</client_message>"
        )
        try:
            parsed: AIAnalysisResult = self._call_structured(
                prompt=prompt,
                system_instruction=_ANALYSIS_SYSTEM_INSTRUCTION,
                schema_cls=AIAnalysisResult,
            )  # type: ignore[assignment]
            latency_ms = int((time.monotonic() - start) * 1000)
            return {
                "ok": True,
                "data": parsed.model_dump(),
                "error_reason": None,
                "model": self.model,
                "latency_ms": latency_ms,
            }
        except Exception as exc:
            return {
                "ok": False,
                "data": None,
                "error_reason": _classify_error(exc),
                "model": self.model,
            }

    def generate_adaptive_followups(
        self,
        original_message: str,
        project_type_label: str,
        requirements: List[Dict[str, Any]],
        conversation: List[Dict[str, Any]],
        existing_question_concepts: List[str],
        latest_question: str,
        latest_answer: str,
    ) -> Dict[str, Any]:
        if not self.is_configured:
            return {
                "ok": False,
                "questions": [],
                "error_reason": "GEMINI_API_KEY is not configured in the backend environment.",
            }

        compact_reqs = [
            {"concept": r.get("concept"), "requirement": r.get("requirement"), "status": r.get("status")}
            for r in requirements[:25]
        ]
        compact_conv = [
            {"q": c.get("question"), "a": c.get("answer"), "source": c.get("answer_source")}
            for c in conversation[-8:]
        ]
        prompt = json.dumps(
            {
                "project_type": project_type_label,
                "original_message": original_message[:4000],
                "current_requirements": compact_reqs,
                "conversation_history": compact_conv,
                "existing_open_concepts": existing_question_concepts[:30],
                "latest_turn": {
                    "question": latest_question,
                    "confirmed_answer": latest_answer,
                },
            },
            ensure_ascii=False,
        )
        try:
            parsed: AIFollowUpBatch = self._call_structured(
                prompt=prompt,
                system_instruction=_FOLLOWUP_SYSTEM_INSTRUCTION,
                schema_cls=AIFollowUpBatch,
            )  # type: ignore[assignment]
            return {
                "ok": True,
                "questions": [q.model_dump() for q in parsed.questions[:2]],
                "error_reason": None,
                "model": self.model,
            }
        except Exception as exc:
            return {
                "ok": False,
                "questions": [],
                "error_reason": _classify_error(exc),
            }

    def check_scope_change(
        self,
        original_message: str,
        current_requirements: List[Dict[str, Any]],
        new_message: str,
    ) -> Dict[str, Any]:
        if not self.is_configured:
            return {
                "ok": False,
                "data": None,
                "error_reason": "GEMINI_API_KEY is not configured in the backend environment.",
            }

        compact_reqs = [
            {
                "concept": r.get("concept"),
                "category": r.get("category"),
                "requirement": r.get("requirement"),
                "status": r.get("status"),
                "source_quote": r.get("source_quote"),
            }
            for r in current_requirements[:35]
        ]
        prompt = json.dumps(
            {
                "original_message": original_message[:4000],
                "current_requirements": compact_reqs,
                "new_client_message": new_message[:4000],
            },
            ensure_ascii=False,
        )
        try:
            parsed: AIScopeCheckResult = self._call_structured(
                prompt=prompt,
                system_instruction=_SCOPE_SYSTEM_INSTRUCTION,
                schema_cls=AIScopeCheckResult,
            )  # type: ignore[assignment]
            return {
                "ok": True,
                "data": parsed.model_dump(),
                "error_reason": None,
                "model": self.model,
            }
        except Exception as exc:
            return {
                "ok": False,
                "data": None,
                "error_reason": _classify_error(exc),
            }
