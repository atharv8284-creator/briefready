"""Automated tests for the BriefReady NLP engine and Flask REST API."""

import pytest

from app import app as flask_app
from engine import BriefAnalyzer, SAMPLE_PROJECTS


@pytest.fixture
def analyzer():
    return BriefAnalyzer()


@pytest.fixture
def client():
    flask_app.config["TESTING"] = True
    with flask_app.test_client() as test_client:
        yield test_client


def _assert_exact_source_spans(state):
    """Every extracted requirement with start/end must slice the exact source_quote."""
    orig = state["original_message"]
    for req in state["requirements"]:
        if isinstance(req.get("start"), int) and isinstance(req.get("end"), int):
            sliced = orig[req["start"] : req["end"]]
            assert sliced == req["source_quote"], (
                f"Offset mismatch for {req['id']} ({req['requirement']}): "
                f"expected {req['source_quote']!r}, got {sliced!r}"
            )


def _find_reqs(state, concept=None, status=None):
    return [
        r for r in state["requirements"]
        if (concept is None or r.get("concept") == concept)
        and (status is None or r.get("status") == status)
    ]


# ------------------------------------------------------------------
# TC-01: Complete project request
# ------------------------------------------------------------------
def test_tc01_complete_project_request(analyzer):
    msg = (
        "We need a two-page website for our bakery with a Home page and Contact page. "
        "Please add a contact form. I will provide the text and I'll send the photos. "
        "No online payments. My budget is ₹20,000. Launch by 10 June 2027. "
        "Ready when both pages and the contact form work on mobile and desktop."
    )
    st = analyzer.analyse(msg)
    _assert_exact_source_spans(st)

    assert st["project_type"]["type"] == "bakery_food"
    assert _find_reqs(st, "contact_form", "confirmed")
    assert _find_reqs(st, "online_payments", "excluded")
    assert _find_reqs(st, "budget", "confirmed")
    assert _find_reqs(st, "deadline_date", "confirmed")
    assert _find_reqs(st, "acceptance_criteria", "confirmed")
    assert st["readiness"]["score"] >= 60
    assert st["readiness"]["has_critical_conflict"] is False
    # Checklist strictly contains confirmed deliverables, never online payments
    tasks = " ".join(c["task"].lower() for c in st["checklist"])
    assert "contact form" in tasks
    assert "payment" not in tasks


# ------------------------------------------------------------------
# TC-02: Extremely vague project request
# ------------------------------------------------------------------
def test_tc02_extremely_vague_request(analyzer):
    msg = (
        "I need a modern website for my business with some cool features. "
        "Make it affordable and deliver it quickly."
    )
    st = analyzer.analyse(msg)
    _assert_exact_source_spans(st)

    # Vague phrases must be unclear, NEVER confirmed!
    assert _find_reqs(st, "vague_design_modern", "unclear")
    assert _find_reqs(st, "cool_features", "unclear")
    assert _find_reqs(st, "vague_budget", "unclear")
    assert _find_reqs(st, "vague_timeline", "unclear")
    assert st["readiness"]["score"] < 40
    assert st["readiness"]["band"] == "Needs clarification"
    assert len(st["missing"]) >= 4


# ------------------------------------------------------------------
# TC-03: Explicit feature exclusion (Sample 1 — Bakery Website)
# ------------------------------------------------------------------
def test_tc03_bakery_sample_explicit_exclusion(analyzer):
    bakery_msg = SAMPLE_PROJECTS[0]["message"]
    st = analyzer.analyse(bakery_msg)
    _assert_exact_source_spans(st)

    assert st["project_type"]["type"] == "bakery_food"
    assert _find_reqs(st, "page_count", "confirmed")
    assert _find_reqs(st, "contact_form", "confirmed")
    assert _find_reqs(st, "content_photos_client", "confirmed")
    assert _find_reqs(st, "online_payments", "excluded")
    assert _find_reqs(st, "vague_design_modern", "unclear")
    assert _find_reqs(st, "vague_timeline", "unclear")

    missing_concepts = {m["concept"] for m in st["missing"]}
    assert {"page_names", "contact_form_fields", "contact_form_recipient", "written_content_owner", "budget", "approval_criteria"}.issubset(missing_concepts)
    # Must NOT ask for payment provider when online payments are excluded!
    assert "payment_provider" not in missing_concepts
    # Checklist must NOT contain online payments
    assert all("payment" not in c["task"].lower() for c in st["checklist"])
    # Missing items must never have fabricated source quotes
    for m in st["missing"]:
        assert m["source_quote"] is None


# ------------------------------------------------------------------
# TC-04: Tentative feature request (Sample 2 — Online Clothing Store)
# ------------------------------------------------------------------
def test_tc04_clothing_store_tentative_feature(analyzer):
    store_msg = SAMPLE_PROJECTS[1]["message"]
    st = analyzer.analyse(store_msg)
    _assert_exact_source_spans(st)

    assert st["project_type"]["type"] == "ecommerce"
    assert _find_reqs(st, "product_listings", "confirmed")
    assert _find_reqs(st, "shopping_cart", "confirmed")
    assert _find_reqs(st, "online_payments", "confirmed")
    assert _find_reqs(st, "budget", "confirmed")
    assert _find_reqs(st, "deadline_date", "confirmed")
    # Customer login MUST be unclear, NOT confirmed!
    assert _find_reqs(st, "customer_login", "unclear")
    assert not _find_reqs(st, "customer_login", "confirmed")

    missing_concepts = {m["concept"] for m in st["missing"]}
    assert {"payment_provider", "delivery_arrangements", "product_information", "return_policies"}.issubset(missing_concepts)
    # Checklist must NOT include tentative customer login!
    tasks = " ".join(c["task"].lower() for c in st["checklist"])
    assert "login" not in tasks
    assert "product listings" in tasks
    assert "shopping cart" in tasks
    assert "online payments" in tasks


# ------------------------------------------------------------------
# TC-05: Contradictory requirements (Sample 3 — College Event Website)
# ------------------------------------------------------------------
def test_tc05_college_event_contradiction_and_multi_date(analyzer):
    event_msg = SAMPLE_PROJECTS[2]["message"]
    st = analyzer.analyse(event_msg)
    _assert_exact_source_spans(st)

    assert st["project_type"]["type"] == "event"
    assert _find_reqs(st, "event_registration", "confirmed")
    # Contradiction between "don't need online payments" and "payment gateway"
    assert len(st["conflicts"]) >= 1
    pay_conflict = next(c for c in st["conflicts"] if c["concept"] == "online_payments")
    assert len(pay_conflict["source_spans"]) == 2
    assert st["readiness"]["has_critical_conflict"] is True
    # Must NOT auto-mark payments in checklist
    assert all("payment" not in c["task"].lower() for c in st["checklist"])
    # Compatible/ambiguous two dates (10 Jan launch target vs 20 Jan live-by deadline)
    # should be recorded as timeline clarification (NOT auto-flagged as hard conflict!)
    date_conflicts = [c for c in st["conflicts"] if c["conflict_type"] == "conflicting_dates"]
    assert len(date_conflicts) == 0
    assert _find_reqs(st, "timeline_milestones", "unclear")


# ------------------------------------------------------------------
# TC-06: Direct conflicting deadlines (same launch role)
# ------------------------------------------------------------------
def test_tc06_conflicting_launch_dates(analyzer):
    msg = "We need a website. Launch on 12 May 2027. The launch date is 19 May 2027."
    st = analyzer.analyse(msg)
    _assert_exact_source_spans(st)
    date_conflicts = [c for c in st["conflicts"] if c["conflict_type"] == "conflicting_dates"]
    assert len(date_conflicts) == 1
    assert "12 May 2027" in date_conflicts[0]["requirement"]
    assert "19 May 2027" in date_conflicts[0]["requirement"]


# ------------------------------------------------------------------
# TC-07: Missing budget
# ------------------------------------------------------------------
def test_tc07_missing_budget(analyzer):
    msg = "We need a portfolio website with a contact form. Launch by 10 August 2027."
    st = analyzer.analyse(msg)
    missing_concepts = {m["concept"] for m in st["missing"]}
    assert "budget" in missing_concepts
    assert any(s["key"] == "budget" and s["is_tbc"] for s in st["brief"]["sections"])


# ------------------------------------------------------------------
# TC-08: Missing project timeline
# ------------------------------------------------------------------
def test_tc08_missing_timeline(analyzer):
    msg = "I want a business website with a contact form. My budget is $1,500."
    st = analyzer.analyse(msg)
    missing_concepts = {m["concept"] for m in st["missing"]}
    assert "exact_launch_date" in missing_concepts
    assert any(s["key"] == "timeline" and s["is_tbc"] for s in st["brief"]["sections"])


# ------------------------------------------------------------------
# TC-09: Multiple features in a single sentence with negation isolation
# ------------------------------------------------------------------
def test_tc09_multiple_features_single_sentence(analyzer):
    msg = "I want a website with a contact form, photo gallery, booking system and WhatsApp integration, but no online payments."
    st = analyzer.analyse(msg)
    _assert_exact_source_spans(st)
    assert _find_reqs(st, "contact_form", "confirmed")
    assert _find_reqs(st, "gallery_photos", "confirmed")
    assert _find_reqs(st, "booking_system", "confirmed")
    assert _find_reqs(st, "whatsapp_integration", "confirmed")
    assert _find_reqs(st, "online_payments", "excluded")


# ------------------------------------------------------------------
# TC-10: Client clarification, branching, score integrity & brief update
# ------------------------------------------------------------------
def test_tc10_clarification_branching_and_skip_does_not_inflate_score(analyzer):
    st = analyzer.analyse(SAMPLE_PROJECTS[0]["message"])
    initial_score = st["readiness"]["score"]

    # Skip a question -> Readiness Score MUST NOT increase!
    first_q = st["questions"][0]
    st_skipped = analyzer.apply_clarification(
        st, first_q["target_id"], first_q["target_type"], "", "still_undecided", "skip", first_q["question"]
    )
    assert st_skipped["readiness"]["score"] <= initial_score

    # Record a developer suggestion -> MUST NOT become client-confirmed or earn credit!
    next_q = st_skipped["questions"][0]
    st_sug = analyzer.apply_clarification(
        st_skipped, next_q["target_id"], next_q["target_type"], "Home and Menu pages", "developer_suggestion", "answer", next_q["question"]
    )
    assert st_sug["summary"]["developer_suggestions"] >= 1
    assert st_sug["readiness"]["score"] <= initial_score

    # Record a client-confirmed answer -> score should increase or remain non-decreasing, version increments
    v_before = st_sug["version"]
    q3 = st_sug["questions"][0]
    st_conf = analyzer.apply_clarification(
        st_sug, q3["target_id"], q3["target_type"], "₹18,000 – ₹22,000", "confirmed_by_client", "answer", q3["question"]
    )
    assert st_conf["version"] == v_before + 1
    assert st_conf["conversation"][-1]["answer_source"] == "confirmed_by_client"

    # Branching: Bakery "View products only" -> no payment/delivery follow-ups
    st_b = analyzer.analyse(SAMPLE_PROJECTS[0]["message"])
    vis_q = next(q for q in st_b["questions"] if q["concept"] == "visitor_action_mode")
    st_view = analyzer.apply_clarification(
        st_b, vis_q["target_id"], vis_q["target_type"], "View products only", "confirmed_by_client", "answer", vis_q["question"]
    )
    assert not any(q["concept"] in ("online_order_payments", "online_order_delivery") for q in st_view["questions"])

    # Branching: Bakery "Place orders online" -> adds payment & delivery follow-ups!
    st_b2 = analyzer.analyse(SAMPLE_PROJECTS[0]["message"])
    vis_q2 = next(q for q in st_b2["questions"] if q["concept"] == "visitor_action_mode")
    st_order = analyzer.apply_clarification(
        st_b2, vis_q2["target_id"], vis_q2["target_type"], "Place orders online", "confirmed_by_client", "answer", vis_q2["question"]
    )
    q_concepts = {q["concept"] for q in st_order["questions"]}
    assert "online_order_payments" in q_concepts
    assert "online_order_delivery" in q_concepts


# ------------------------------------------------------------------
# TC-11: Newly introduced scope change (plus previously excluded re-request!)
# ------------------------------------------------------------------
def test_tc11_scope_change_detection(analyzer):
    st = analyzer.analyse("Two-page bakery website with a contact form. No online payments.")
    checklist_len_before = len(st["checklist"])

    st = analyzer.check_scope(st, "Can you also add online ordering, customer login and a payment gateway?")
    sc = st["scope_checks"][0]
    cls_map = {c["concept"]: c["classification"] for c in sc["changes"]}

    assert cls_map.get("online_ordering") == "new_requirement"
    assert cls_map.get("customer_login") == "new_requirement"
    assert cls_map.get("online_payments") == "previously_excluded"
    # Checklist MUST NOT automatically add proposed changes!
    assert len(st["checklist"]) == checklist_len_before

    # Accepting one change explicitly adds it to confirmed checklist
    order_chg = next(c for c in sc["changes"] if c["concept"] == "online_ordering")
    st = analyzer.apply_scope_action(st, sc["id"], order_chg["id"], "accept")
    assert len(st["checklist"]) == checklist_len_before + 1


# ------------------------------------------------------------------
# TC-12: Empty / invalid input handling via Flask API
# ------------------------------------------------------------------
def test_tc12_api_validation_and_full_lifecycle(client):
    # Health
    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.get_json()["status"] == "ok"

    # Empty input
    r_empty = client.post("/api/analyse", json={"message": "   "})
    assert r_empty.status_code == 400
    assert r_empty.get_json()["ok"] is False

    # Non-string input
    r_bad = client.post("/api/analyse", json={"message": 12345})
    assert r_bad.status_code == 400

    # Too long input
    r_long = client.post("/api/analyse", json={"message": "a" * 25000})
    assert r_long.status_code == 400

    # Session isolation between two users
    r1 = client.post("/api/analyse", json={"message": SAMPLE_PROJECTS[0]["message"]}, headers={"X-Session-ID": "session_user_alpha"})
    r2 = client.post("/api/analyse", json={"message": SAMPLE_PROJECTS[1]["message"]}, headers={"X-Session-ID": "session_user_beta"})
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.get_json()["state"]["project_type"]["type"] == "bakery_food"
    assert r2.get_json()["state"]["project_type"]["type"] == "ecommerce"

    # Reset alpha does NOT affect beta
    client.post("/api/reset", headers={"X-Session-ID": "session_user_alpha"})
    s_alpha = client.get("/api/state", headers={"X-Session-ID": "session_user_alpha"}).get_json()
    s_beta = client.get("/api/state", headers={"X-Session-ID": "session_user_beta"}).get_json()
    assert s_alpha["has_state"] is False
    assert s_beta["has_state"] is True

    # Brief endpoint returns 18 sections
    gb = client.post("/api/generate-brief", headers={"X-Session-ID": "session_user_beta"}).get_json()
    assert len(gb["brief"]["sections"]) == 18
    assert gb["brief"]["document_status"] == "Draft — pending clarification"


# ------------------------------------------------------------------
# TC-13: Duplicate question prevention & Client message cap (max 5)
# ------------------------------------------------------------------
def test_tc13_no_duplicate_questions_and_client_message(analyzer):
    st = analyzer.analyse(SAMPLE_PROJECTS[0]["message"])
    q_texts = [q["question"].lower().strip() for q in st["questions"]]
    assert len(q_texts) == len(set(q_texts)), "Duplicate questions detected!"
    msg_lines = [ln for ln in st["client_questions_message"].splitlines() if ln.strip()[:2] in ("1.", "2.", "3.", "4.", "5.", "6.")]
    assert 1 <= len(msg_lines) <= 5
    assert "6." not in st["client_questions_message"]


# ------------------------------------------------------------------
# TC-14: Score weighting totals 100 and approval guard
# ------------------------------------------------------------------
def test_tc14_score_weights_and_approval_guard(analyzer):
    from engine.knowledge import SCORE_WEIGHTS
    assert sum(SCORE_WEIGHTS.values()) == 100

    # Trying to approve a conflicted brief MUST raise ValueError!
    st = analyzer.analyse(SAMPLE_PROJECTS[2]["message"])
    with pytest.raises(ValueError, match="conflict"):
        analyzer.update_requirement(st, "", {"client_approved": True})
    assert st["brief"]["client_approved"] is False
    assert "Draft" in st["brief"]["document_status"]

    # Even on a non-conflicted low-score brief, document status must remain Draft until score >= 90
    st_low = analyzer.analyse(SAMPLE_PROJECTS[0]["message"])
    st_low = analyzer.update_requirement(st_low, "", {"client_approved": True})
    assert st_low["brief"]["client_approved"] is False
    assert "Draft" in st_low["brief"]["document_status"]


# ------------------------------------------------------------------
# TC-15: Requirement edit and brief section override
# ------------------------------------------------------------------
def test_tc15_edit_requirement_and_brief_section(analyzer):
    st = analyzer.analyse(SAMPLE_PROJECTS[0]["message"])
    contact_req = _find_reqs(st, "contact_form", "confirmed")[0]
    st = analyzer.update_requirement(st, contact_req["id"], {"requirement": "Enquiry contact form", "priority": "high"})
    updated = next(r for r in st["requirements"] if r["id"] == contact_req["id"])
    assert updated["requirement"] == "Enquiry contact form"

    # Manual add defaults to developer suggestion & unconfirmed
    st = analyzer.update_requirement(st, "__new__", {"requirement": "Newsletter signup", "category": "Feature", "source_type": "developer_suggestion"})
    added = next(r for r in st["requirements"] if r["requirement"] == "Newsletter signup")
    assert added["source_type"] == "developer_suggestion"
    assert added["confirmed_by_user"] is False

    # Brief section edit persists
    st = analyzer.update_requirement(st, "", {"brief_section_key": "title", "content": "Sweet Crust Bakery Website"})
    assert st["brief"]["title"] == "Sweet Crust Bakery Website"
