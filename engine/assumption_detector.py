"""Deterministic unsupported assumption detector (runs in both hybrid & fallback modes)."""

import re
from typing import Any, Dict, List


_ASSUMPTION_RULES: List[Dict[str, Any]] = [
    {
        "concept": "assumption_competitor_clone",
        "requirement": "Unverified benchmark comparison",
        "patterns": [
            r"\b(?:like|similar\s+to|clone\s+of)\s+(?:uber|airbnb|amazon|flipkart|zomato|swiggy|instagram|netflix|notion|slack|shopify|whatsapp|stripe)\b",
            r"\bsimilar\s+to\s+other\s+(?:websites?|apps?|platforms?)\b",
        ],
        "risk": "Comparing to a major platform implies hundreds of unstated features unless exact core workflows are defined.",
        "question": "Which 3–5 specific features from that reference app are actually required for Version 1?",
        "options": ["Core listing & enquiry only", "Browse, checkout & notifications", "Minimal prototype / MVP", "Not decided yet"],
    },
    {
        "concept": "assumption_scale_traffic",
        "requirement": "Unstated scale & performance assumption",
        "patterns": [
            r"\bmillions?\s+of\s+users?\b",
            r"\bhigh\s+traffic\b",
            r"\bhandle\s+anything\b",
            r"\benterprise\s+scale\b",
            r"\bviral\b",
            r"\bunlimited\s+users?\b",
        ],
        "risk": "Implies distributed infrastructure, caching, and load-testing costs not scoped yet.",
        "question": "What realistic concurrent user count or launch traffic should Version 1 be designed for?",
        "options": ["Under 100 concurrent users", "100 – 1,000 concurrent users", "1,000+ (requires cloud scaling)", "Not decided yet"],
    },
    {
        "concept": "assumption_all_inclusive_budget",
        "requirement": "Implicit 'affordable / low cost' pricing assumption",
        "patterns": [
            r"\baffordable\b",
            r"\bcheap\b",
            r"\bbudget\s*-?\s*friendly\b",
            r"\bwithin\s+my\s+budget\b",
        ],
        "risk": "Developer and client often define 'affordable' very differently; assuming a budget risks pricing friction.",
        "question": "What concrete budget range (with currency) aligns with what you mean by affordable?",
        "options": ["Under ₹15,000", "₹15,000 – ₹35,000", "₹35,000 – ₹75,000", "Not decided yet"],
    },
    {
        "concept": "assumption_immediate_launch",
        "requirement": "Implicit immediate-delivery assumption",
        "patterns": [
            r"\basap\b",
            r"\bas\s+soon\s+as\s+possible\b",
            r"\bdeliver\s+it\s+quickly\b",
            r"\breally\s+fast\b",
            r"\bovernight\b",
            r"\bthis\s+weekend\b",
        ],
        "risk": "Rushed timelines assume instant client content delivery and zero feedback delays.",
        "question": "Can you confirm the exact target launch date and when final content/approvals will be ready?",
        "options": ["Within 2 weeks", "Within 1 month", "Within 2–3 months", "Flexible"],
    },
    {
        "concept": "assumption_ai_or_automation",
        "requirement": "Unscoped AI / automation expectation",
        "patterns": [
            r"\bsmart\s+(?:features?|recommendations?|automation|ai)\b",
            r"\bai\s*-?\s*powered\b",
            r"\bautomatic(?:ally)?\s+(?:everything|manage|handle)\b",
            r"\bjust\s+works?\b",
        ],
        "risk": "AI and automation features introduce third-party API costs, accuracy constraints, and ongoing maintenance.",
        "question": "Which exact task should be automated or AI-assisted, and are ongoing API costs approved?",
        "options": ["Simple rule-based automation", "External AI API (separate usage cost)", "Skip for Version 1", "Not decided yet"],
    },
    {
        "concept": "assumption_tax_compliance",
        "requirement": "Unstated legal / tax / compliance scope",
        "patterns": [
            r"\bgst\s+(?:invoic|billing|calculat)\w*\b",
            r"\bhandle\s+(?:all\s+)?taxes?\b",
            r"\bgdpr\b",
            r"\bhipaa\b",
            r"\bcompliance\b",
        ],
        "risk": "Regulatory, tax, and compliance requirements carry strict legal validation and specialist testing needs.",
        "question": "Which specific tax or compliance rules must the software enforce, and will you supply approved specs?",
        "options": ["Basic invoice/receipt only", "Full GST/tax rules (specs provided)", "Consult legal/compliance advisor", "Not decided yet"],
    },
]


def detect_unsupported_assumptions(original_message: str) -> List[Dict[str, Any]]:
    """Detect risky implicit assumptions deterministically with exact source offsets."""
    assumptions: List[Dict[str, Any]] = []
    idx = 1

    for rule in _ASSUMPTION_RULES:
        for pat in rule["patterns"]:
            m = re.search(pat, original_message, re.IGNORECASE)
            if m:
                start, end = m.start(), m.end()
                quote = original_message[start:end]
                assumptions.append({
                    "id": f"ASM-{idx:03d}",
                    "concept": rule["concept"],
                    "category": "Assumption",
                    "requirement": rule["requirement"],
                    "status": "assumption",
                    "source_quote": quote,
                    "source_type": "rule_based_assumption",
                    "verification_status": "verified",
                    "start": start,
                    "end": end,
                    "explanation": rule["risk"],
                    "risk": rule["risk"],
                    "priority": "medium",
                    "question": rule["question"],
                    "options": list(rule["options"]),
                    "confirmed_by_user": False,
                    "revision_history": [
                        {
                            "action": "detected_assumption",
                            "status": "assumption",
                            "note": "Flagged automatically as an unsupported assumption to verify.",
                        }
                    ],
                })
                idx += 1
                break

    return assumptions
