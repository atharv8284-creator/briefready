"""Project-type-aware missing information detector."""

from typing import Any, Dict, List
from .knowledge import MISSING_FIELD_RULES


def detect_missing_requirements(
    project_type_info: Dict[str, Any],
    requirements: List[Dict[str, Any]],
    conflicts: List[Dict[str, Any]],
    named_pages: List[str],
    page_count: int | None,
) -> List[Dict[str, Any]]:
    """
    Detect missing information relevant to the ACTUAL project type and active requirements.
    Never treats e-commerce features as mandatory for a simple informational site,
    and never fabricates source quotes for missing items.
    """
    ptype = project_type_info.get("type", "general")
    active_concepts = {
        r["concept"] for r in requirements if r["status"] in ("confirmed", "unclear")
    }
    confirmed_concepts = {
        r["concept"] for r in requirements if r["status"] == "confirmed"
    }
    excluded_concepts = {
        r["concept"] for r in requirements if r["status"] == "excluded"
    }
    conflict_concepts = {
        c["concept"] for c in conflicts if not c.get("resolved")
    }

    has_numeric_budget = any(
        r["concept"] == "budget" and r["status"] == "confirmed" for r in requirements
    )
    has_concrete_deadline = any(
        r["concept"] in ("deadline_date", "deadline_relative") and r["status"] in ("confirmed", "conflict")
        for r in requirements
    )
    has_written_owner = any(
        r["concept"] in ("content_text_client", "content_developer_writes") for r in requirements
    )
    has_media_owner = any(
        r["concept"] in ("content_photos_client", "content_logo_client") for r in requirements
    )
    has_acceptance = any(
        r["concept"] == "acceptance_criteria" for r in requirements
    )
    has_design_pref = any(
        r["category"] == "Design" for r in requirements
    )
    has_audience = any(
        r["concept"] == "target_audience" for r in requirements
    )
    has_hosting = "hosting_domain" in active_concepts or "hosting_domain" in excluded_concepts
    has_page_names = bool(named_pages) and (page_count is None or len(named_pages) >= page_count)
    is_web_project = ptype in ("bakery_food", "ecommerce", "event", "booking", "portfolio", "blog", "informational", "web_app", "general")
    has_mobile_platform = "mobile_platforms" in confirmed_concepts

    missing: List[Dict[str, Any]] = []
    idx = 1

    for rule in MISSING_FIELD_RULES:
        key = rule["id_key"]
        include = False

        if key == "page_names":
            include = is_web_project and not has_page_names
        elif key == "contact_form_fields":
            include = "contact_form" in confirmed_concepts
        elif key == "contact_form_recipient":
            include = "contact_form" in confirmed_concepts
        elif key == "written_content_owner":
            include = not has_written_owner and ptype not in ("software_project",)
        elif key == "media_assets_owner":
            # Only flag if client hasn't already addressed photos/logo
            include = not has_media_owner and ptype not in ("software_project",)
        elif key == "exact_launch_date":
            include = not has_concrete_deadline
        elif key == "budget":
            include = not has_numeric_budget and "budget_conflict" not in conflict_concepts
        elif key == "approval_criteria":
            include = not has_acceptance
        elif key == "target_audience":
            include = not has_audience and ptype in ("informational", "bakery_food", "portfolio", "blog", "web_app", "mobile_app", "saas", "general")
        elif key == "project_objective":
            # Only flag when project type itself is missing/generic
            include = ptype == "general"
        elif key == "design_preferences":
            # If user already gave a vague design term like 'modern', that's tracked as Unclear rather than duplicated as Missing
            include = not has_design_pref and ptype not in ("software_project",)
        elif key == "payment_provider":
            # Do NOT ask payment provider when online_payments is excluded or currently conflicted!
            include = ("online_payments" in confirmed_concepts or "subscription_billing" in confirmed_concepts) and "online_payments" not in conflict_concepts
        elif key == "delivery_arrangements":
            include = (
                (ptype == "ecommerce" or "online_ordering" in confirmed_concepts or "shopping_cart" in confirmed_concepts)
                and "delivery_shipping" not in confirmed_concepts
                and "delivery_shipping" not in excluded_concepts
            )
        elif key == "product_information":
            include = ptype == "ecommerce"
        elif key == "return_policies":
            include = ptype == "ecommerce"
        elif key == "registration_fields":
            include = "event_registration" in confirmed_concepts
        elif key == "registration_confirmation":
            include = "event_registration" in confirmed_concepts and "email_notifications" not in confirmed_concepts
        elif key == "visitor_action_mode":
            include = (
                ptype == "bakery_food"
                and "online_ordering" not in confirmed_concepts
                and "shopping_cart" not in confirmed_concepts
                and "online_ordering" not in excluded_concepts
            )
        elif key == "hosting_domain":
            include = not has_hosting and ptype not in ("bakery_food", "mobile_app")
        elif key == "app_store_accounts":
            include = ptype == "mobile_app"
        elif key == "target_os_versions":
            include = ptype == "mobile_app" and not has_mobile_platform
        elif key == "subscription_tiers":
            include = ptype == "saas" or "subscription_billing" in confirmed_concepts
        elif key == "role_definitions":
            include = ptype == "saas" or "rbac_permissions" in confirmed_concepts
        elif key == "deployment_environment":
            include = ptype == "software_project"
        elif key == "security_auth_requirements":
            include = ptype in ("saas", "software_project")

        if include:
            missing.append({
                "id": f"MISS-{idx:03d}",
                "concept": key,
                "category": rule["category"],
                "requirement": rule["requirement"],
                "status": "missing",
                "source_quote": None,
                "source_type": "missing_information",
                "start": None,
                "end": None,
                "explanation": rule["explanation"],
                "priority": rule["priority"],
                "question": rule["question"],
                "options": list(rule.get("options", [])),
                "score_bucket": rule.get("score_bucket", "scope"),
                "confirmed_by_user": False,
                "revision_history": [
                    {
                        "action": "detected_missing",
                        "status": "missing",
                        "note": "No information provided by the client.",
                    }
                ],
            })
            idx += 1

    return missing
