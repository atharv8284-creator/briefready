"""Automated tests for BriefReady's hybrid Gemini + deterministic validation layer."""

import pytest

from app import app as flask_app
from engine import BriefAnalyzer, GeminiService, SAMPLE_PROJECTS


class FakeGeminiService(GeminiService):
    """Configurable fake Gemini service for deterministic CI testing (zero network calls)."""

    def __init__(self, analyse_res=None, followup_res=None, scope_res=None, configured=True):
        super().__init__(api_key="fake-test-key" if configured else "", model="gemini-4-hydrogen")
        self._analyse_res = analyse_res
        self._followup_res = followup_res
        self._scope_res = scope_res

    def analyse_request(self, original_message: str):
        if callable(self._analyse_res):
            return self._analyse_res(original_message)
        return self._analyse_res or {"ok": False, "data": None, "error_reason": "Simulated outage."}

    def generate_adaptive_followups(self, **kwargs):
        return self._followup_res or {"ok": True, "questions": []}

    def check_scope_change(self, **kwargs):
        return self._scope_res or {"ok": False, "data": None, "error_reason": "Simulated outage."}


@pytest.fixture
def client():
    flask_app.config["TESTING"] = True
    with flask_app.test_client() as test_client:
        yield test_client


def test_fallback_mode_when_no_api_key():
    svc = GeminiService(api_key="")
    analyzer = BriefAnalyzer(gemini_service=svc)
    st = analyzer.analyse(SAMPLE_PROJECTS[0]["message"])

    meta = st["analysis_meta"]
    assert meta["engine_mode"] == "rule_based_fallback"
    assert meta["fallback_active"] is True
    assert meta["gemini_configured"] is False
    assert "GEMINI_API_KEY" in meta["fallback_reason"]


def test_hybrid_mode_verifies_quotes_and_blocks_hallucinations():
    msg = "We need a SaaS app for small teams with user login. Maybe add billing later. No public signup."
    fake_ai = {
        "ok": True,
        "model": "gemini-4-hydrogen",
        "latency_ms": 210,
        "data": {
            "project_type": {"type": "saas", "label": "SaaS Product", "source_quote": "SaaS app for small teams"},
            "requirements": [
                # Valid quote, genuinely confirmed
                {
                    "concept": "customer_login",
                    "category": "Authentication",
                    "requirement": "User login",
                    "status": "confirmed",
                    "source_quote": "user login",
                    "explanation": "Explicitly requested.",
                    "priority": "high",
                },
                # Misclassified hedged quote -> Python MUST override to 'unclear'!
                {
                    "concept": "subscription_billing",
                    "category": "SaaS / Multi-tenancy",
                    "requirement": "Billing",
                    "status": "confirmed",
                    "source_quote": "billing",
                    "explanation": "AI mistakenly confirmed hedged billing.",
                    "priority": "high",
                },
                # Misclassified excluded quote -> Python MUST override to 'excluded'!
                {
                    "concept": "public_signup",
                    "category": "Authentication",
                    "requirement": "Public signup",
                    "status": "confirmed",
                    "source_quote": "public signup",
                    "explanation": "AI missed negation.",
                    "priority": "medium",
                },
                # Completely hallucinated quote -> MUST be blocked from confirmed scope & flagged as assumption!
                {
                    "concept": "dark_mode_hallucinated",
                    "category": "Feature",
                    "requirement": "AI chatbot assistant",
                    "status": "confirmed",
                    "source_quote": "Please include an AI chatbot assistant",
                    "explanation": "Invented feature.",
                    "priority": "medium",
                },
                # Fabricated budget not in original message -> MUST be blocked!
                {
                    "concept": "budget",
                    "category": "Budget",
                    "requirement": "Budget: ₹99,999",
                    "status": "confirmed",
                    "source_quote": "Budget is ₹99,999",
                    "explanation": "Invented budget.",
                    "priority": "high",
                },
            ],
            "missing": [
                {
                    "concept": "role_definitions",
                    "category": "SaaS / Multi-tenancy",
                    "requirement": "Team role permissions",
                    "explanation": "Roles are not defined.",
                    "priority": "high",
                    "score_bucket": "functionality",
                    "question": "Which roles do teams need?",
                    "why_it_matters": "Controls data access across workspaces.",
                    "options": ["Admin & Member", "Owner, Admin, Viewer"],
                }
            ],
            "conflicts": [],
            "unsupported_assumptions": [],
            "unmatched_quotes": [],
        },
    }

    analyzer = BriefAnalyzer(gemini_service=FakeGeminiService(analyse_res=fake_ai))
    st = analyzer.analyse(msg)

    assert st["analysis_meta"]["engine_mode"] == "gemini_hybrid"
    assert st["analysis_meta"]["fallback_active"] is False
    vs = st["analysis_meta"]["validation_stats"]
    assert vs["flagged_unverified"] >= 2
    assert vs["python_overrides"] >= 2

    # Check Python overrides worked!
    billing = next(r for r in st["requirements"] if r["concept"] == "subscription_billing")
    assert billing["status"] == "unclear"
    assert billing["verification_status"] == "overridden_by_python"

    signup = next(r for r in st["requirements"] if r["concept"] == "public_signup")
    assert signup["status"] == "excluded"

    # Hallucinated chatbot & invented budget MUST NOT appear in confirmed requirements or checklist!
    assert not any("chatbot" in r["requirement"].lower() and r["status"] == "confirmed" for r in st["requirements"])
    assert not any("99,999" in r["requirement"] for r in st["requirements"])
    assert len(st["assumptions"]) >= 2

    # Exact offset invariant still holds for every verified span!
    for req in st["requirements"]:
        if isinstance(req.get("start"), int) and isinstance(req.get("end"), int):
            assert msg[req["start"] : req["end"]] == req["source_quote"]


def test_adaptive_followup_questions_on_confirmed_reply():
    fake_ai = {
        "ok": True,
        "model": "gemini-4-hydrogen",
        "data": {
            "project_type": {"type": "saas", "label": "SaaS Product", "source_quote": "SaaS web app"},
            "requirements": [],
            "missing": [],
            "conflicts": [],
            "unsupported_assumptions": [],
            "unmatched_quotes": [],
        },
    }
    fake_followup = {
        "ok": True,
        "questions": [
            {
                "concept": "sso_provider",
                "category": "Authentication",
                "requirement": "SSO identity provider",
                "priority": "high",
                "question": "Which SSO provider should enterprise teams use (Google Workspace, Okta, or Microsoft Entra)?",
                "why_it_matters": "Each identity provider requires separate OAuth/SAML configuration.",
                "options": ["Google Workspace", "Microsoft Entra", "Okta / SAML"],
                "score_bucket": "functionality",
            }
        ],
    }
    analyzer = BriefAnalyzer(gemini_service=FakeGeminiService(analyse_res=fake_ai, followup_res=fake_followup))
    st = analyzer.analyse("I need a SaaS web app with user login and team workspaces.")
    assert st["analysis_meta"]["engine_mode"] == "gemini_hybrid"

    first_q = st["questions"][0]
    st2 = analyzer.apply_clarification(
        st, first_q["target_id"], first_q["target_type"], "Google SSO login", "confirmed_by_client", "answer", first_q["question"]
    )
    assert any(q["concept"] == "sso_provider" for q in st2["questions"])


def test_mobile_saas_software_project_types_and_assumptions():
    analyzer = BriefAnalyzer(gemini_service=FakeGeminiService(configured=False))

    # Mobile app
    st_mob = analyzer.analyse(SAMPLE_PROJECTS[3]["message"])
    assert st_mob["project_type"]["type"] == "mobile_app"
    mob_missing = {m["concept"] for m in st_mob["missing"]}
    assert "app_store_accounts" in mob_missing
    assert any(r["concept"] == "offline_mode" and r["status"] == "unclear" for r in st_mob["requirements"])
    assert any(r["concept"] == "social_feed" and r["status"] == "excluded" for r in st_mob["requirements"])

    # SaaS product + unsupported assumption ("Similar to Notion", "high traffic")
    st_saas = analyzer.analyse(SAMPLE_PROJECTS[4]["message"])
    assert st_saas["project_type"]["type"] == "saas"
    saas_missing = {m["concept"] for m in st_saas["missing"]}
    assert {"subscription_tiers", "role_definitions"}.issubset(saas_missing)
    assump_concepts = {a["concept"] for a in st_saas["assumptions"]}
    assert "assumption_competitor_clone" in assump_concepts
    assert "assumption_scale_traffic" in assump_concepts

    # Software project
    st_sw = analyzer.analyse("We need custom software for inventory tracking and CSV import with role-based permissions.")
    assert st_sw["project_type"]["type"] == "software_project"
    sw_missing = {m["concept"] for m in st_sw["missing"]}
    assert "deployment_environment" in sw_missing


def test_client_review_mode_and_conflict_block(client):
    # Analyse conflicted College Event sample
    hdr = {"X-Session-ID": "review_mode_test_01"}
    res = client.post("/api/analyse", json={"message": SAMPLE_PROJECTS[2]["message"]}, headers=hdr)
    assert res.status_code == 200

    # Approval MUST be blocked while conflict remains!
    r_block = client.post(
        "/api/client-review",
        json={"reviewer_name": "Alex", "decision": "approve", "comment": "Looks fine"},
        headers=hdr,
    )
    assert r_block.status_code == 400
    assert "conflict" in r_block.get_json()["error"].lower()

    # Request changes works even with conflicts!
    r_chg = client.post(
        "/api/client-review",
        json={"reviewer_name": "Alex", "decision": "request_changes", "comment": "Please drop online payments."},
        headers=hdr,
    )
    assert r_chg.status_code == 200
    reviews = r_chg.get_json()["state"]["client_reviews"]
    assert len(reviews) == 1
    assert reviews[0]["decision"] == "request_changes"

    # AI status & retry endpoints work cleanly
    r_status = client.get("/api/ai-status", headers=hdr)
    assert r_status.status_code == 200
    assert "gemini_configured" in r_status.get_json()["ai"]

    r_retry = client.post("/api/retry-ai", headers=hdr)
    assert r_retry.status_code == 200
    assert "analysis_meta" in r_retry.get_json()


def test_gemini_scope_change_guards_excluded_feature():
    msg = "We want to add a payment gateway and loyalty rewards."
    fake_scope = {
        "ok": True,
        "data": {
            "headline": "New items requested.",
            "changes": [
                {
                    "concept": "online_payments",
                    "category": "Payment",
                    "title": "Payment gateway",
                    "classification": "new_requirement",  # AI mislabeled previously excluded item!
                    "original_scope": "Not in scope",
                    "proposed_change": "Add payment gateway",
                    "source_quote": "payment gateway",
                    "impacts": ["May affect cost"],
                },
                {
                    "concept": "loyalty_rewards",
                    "category": "Feature",
                    "title": "Loyalty rewards",
                    "classification": "new_requirement",
                    "original_scope": "Not in scope",
                    "proposed_change": "Add loyalty rewards",
                    "source_quote": "loyalty rewards",
                    "impacts": ["May affect effort"],
                },
                {
                    "concept": "fake_feature",
                    "category": "Feature",
                    "title": "Drone delivery",
                    "classification": "new_requirement",
                    "original_scope": "Not in scope",
                    "proposed_change": "Invented change",
                    "source_quote": "deliver by drone",  # NOT in msg -> must be filtered out!
                    "impacts": ["May affect cost"],
                },
            ],
        },
    }
    analyzer = BriefAnalyzer(gemini_service=FakeGeminiService(scope_res=fake_scope))
    st = analyzer.analyse("Two-page bakery website. No online payments.")
    st = analyzer.check_scope(st, msg)
    sc = st["scope_checks"][0]
    cls_map = {c["concept"]: c["classification"] for c in sc["changes"]}
    # Guard upgrades excluded item to 'previously_excluded'
    assert cls_map["online_payments"] == "previously_excluded"
    assert cls_map["loyalty_rewards"] == "new_requirement"
    # Hallucinated drone delivery MUST be stripped out!
    assert "fake_feature" not in cls_map


def test_reportlab_pdf_export_and_cors(client):
    hdr = {"X-Session-ID": "pdf_export_test_01", "Origin": "https://briefready-demo.example"}
    res = client.post("/api/analyse", json={"message": SAMPLE_PROJECTS[0]["message"]}, headers=hdr)
    assert res.status_code == 200
    assert res.headers.get("Access-Control-Allow-Origin") in ("*", "https://briefready-demo.example")

    pdf_res = client.post("/api/export-pdf", json={}, headers=hdr)
    assert pdf_res.status_code == 200
    assert pdf_res.mimetype == "application/pdf"
    assert "attachment" in (pdf_res.headers.get("Content-Disposition") or "").lower()
    assert pdf_res.data.startswith(b"%PDF-"), "Expected valid PDF binary header"
    assert len(pdf_res.data) > 2000, "Generated PDF looks unexpectedly small"

    # Also test College Event sample (with conflict alert box rendered in PDF!)
    hdr2 = {"X-Session-ID": "pdf_conflict_test_02"}
    client.post("/api/analyse", json={"message": SAMPLE_PROJECTS[2]["message"]}, headers=hdr2)
    pdf_res2 = client.post("/api/export-pdf", json={}, headers=hdr2)
    assert pdf_res2.status_code == 200
    assert pdf_res2.data.startswith(b"%PDF-")

