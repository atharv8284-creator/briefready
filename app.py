"""BriefReady — Flask REST API backend."""

import io
import os
import re
import threading
import time
import uuid
from typing import Any, Dict, Optional

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request, send_file, send_from_directory
from flask_cors import CORS
from werkzeug.exceptions import HTTPException

from engine import BriefAnalyzer, SAMPLE_PROJECTS
from engine.pdf_generator import generate_brief_pdf

# Load backend environment variables from .env (never exposed to frontend)
load_dotenv()

FRONTEND_DIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "frontend", "dist")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 256 * 1024  # 256 KB max request payload
app.config["JSON_SORT_KEYS"] = False
app.secret_key = os.environ.get("SECRET_KEY") or os.urandom(32).hex()

# Configure CORS from environment (no hardcoded localhost in production!)
_raw_origins = os.environ.get("ALLOWED_ORIGINS", "*").strip()
_allowed_origins = "*" if _raw_origins == "*" else [o.strip() for o in _raw_origins.split(",") if o.strip()]
CORS(
    app,
    resources={r"/api/*": {"origins": _allowed_origins}},
    supports_credentials=True,
    allow_headers=["Content-Type", "X-Session-ID"],
    expose_headers=["Content-Disposition"],
)

MAX_INPUT_CHARS = int(os.environ.get("MAX_INPUT_CHARS", "20000"))
SESSION_TTL_SECONDS = int(os.environ.get("SESSION_TTL_SECONDS", str(6 * 3600)))
MAX_SESSIONS = 500

_SESSION_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{8,64}$")
_store_lock = threading.Lock()
_sessions: Dict[str, Dict[str, Any]] = {}

analyzer = BriefAnalyzer()


def _cleanup_expired_sessions(now: float) -> None:
    """Remove expired sessions to keep in-memory state bounded."""
    expired = [sid for sid, entry in _sessions.items() if now - entry["last_seen"] > SESSION_TTL_SECONDS]
    for sid in expired:
        _sessions.pop(sid, None)
    if len(_sessions) > MAX_SESSIONS:
        oldest = sorted(_sessions.items(), key=lambda kv: kv[1]["last_seen"])
        for sid, _ in oldest[: len(_sessions) - MAX_SESSIONS]:
            _sessions.pop(sid, None)


def _get_session_id(create: bool = True) -> str:
    """Resolve an isolated per-tab session ID from header, JSON, or cookie fallback."""
    header_sid = request.headers.get("X-Session-ID", "").strip()
    if header_sid and _SESSION_ID_RE.match(header_sid):
        return header_sid
    cookie_sid = request.cookies.get("briefready_sid", "").strip()
    if cookie_sid and _SESSION_ID_RE.match(cookie_sid):
        return cookie_sid
    return uuid.uuid4().hex if create else ""


def _read_state(sid: str) -> Optional[Dict[str, Any]]:
    now = time.time()
    with _store_lock:
        _cleanup_expired_sessions(now)
        entry = _sessions.get(sid)
        if not entry:
            return None
        entry["last_seen"] = now
        return entry["state"]


def _write_state(sid: str, state: Dict[str, Any]) -> None:
    now = time.time()
    with _store_lock:
        _cleanup_expired_sessions(now)
        _sessions[sid] = {"state": state, "last_seen": now}


def _delete_state(sid: str) -> None:
    with _store_lock:
        _sessions.pop(sid, None)


def _ok(payload: Dict[str, Any], sid: Optional[str] = None, status_code: int = 200):
    data = {"ok": True, **payload}
    if sid:
        data["session_id"] = sid
    resp = jsonify(data)
    resp.status_code = status_code
    if sid:
        resp.set_cookie(
            "briefready_sid",
            sid,
            httponly=True,
            samesite="Lax",
            max_age=SESSION_TTL_SECONDS,
        )
    return resp


def _err(message: str, status_code: int = 400, code: str = "bad_request"):
    return jsonify({"ok": False, "error": message, "code": code}), status_code


def _json_body() -> Dict[str, Any]:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return {}
    return data


@app.after_request
def _add_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.errorhandler(HTTPException)
def _handle_http_exception(exc: HTTPException):
    if request.path.startswith("/api/"):
        return _err(exc.description or "Request error.", exc.code or 500, "http_error")
    return exc


@app.errorhandler(Exception)
def _handle_unexpected_exception(_exc: Exception):
    # Deliberately do not log client messages or internal traces containing user input.
    if request.path.startswith("/api/"):
        return _err("An unexpected server error occurred. Please try again.", 500, "server_error")
    return "Internal server error", 500


@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def serve_app(path: str):
    # Serve built React+Vite frontend if present, otherwise render integrated Jinja workspace
    if os.path.isdir(FRONTEND_DIST):
        target = os.path.join(FRONTEND_DIST, path)
        if path and os.path.isfile(target):
            return send_from_directory(FRONTEND_DIST, path)
        index_file = os.path.join(FRONTEND_DIST, "index.html")
        if os.path.isfile(index_file):
            return send_from_directory(FRONTEND_DIST, "index.html")
    if path:
        return _err("Resource not found.", 404, "not_found")
    return render_template("index.html", samples=SAMPLE_PROJECTS)


@app.route("/api/health", methods=["GET"])
def health():
    ai_status = analyzer.get_ai_status()
    return _ok({
        "status": "ok",
        "service": "BriefReady",
        "version": "2.0.0",
        "engine": "gemini-hybrid+rule-fallback",
        "gemini_configured": ai_status["gemini_configured"],
        "model": ai_status["model"],
    })


@app.route("/api/ai-status", methods=["GET"])
def ai_status():
    return _ok({"ai": analyzer.get_ai_status()})


@app.route("/api/retry-ai", methods=["POST"])
def retry_ai():
    sid = _get_session_id(create=False)
    state = _read_state(sid) if sid else None
    if not state:
        return _err("No active project brief found. Please analyse a client request first.", 404, "no_session")

    try:
        updated = analyzer.retry_ai(state)
    except ValueError as exc:
        return _err(str(exc), 400, "retry_error")

    _write_state(sid, updated)
    return _ok({"state": updated, "analysis_meta": updated.get("analysis_meta")}, sid=sid)


@app.route("/api/client-review", methods=["POST"])
def client_review():
    sid = _get_session_id(create=False)
    state = _read_state(sid) if sid else None
    if not state:
        return _err("No active project brief found.", 404, "no_session")

    body = _json_body()
    reviewer_name = body.get("reviewer_name", "")
    decision = body.get("decision", "")
    comment = body.get("comment", "")

    if not isinstance(reviewer_name, str) or len(reviewer_name) > 120:
        return _err("Please provide a valid reviewer name (max 120 characters).", 400, "invalid_input")
    if decision not in ("approve", "request_changes"):
        return _err("Decision must be 'approve' or 'request_changes'.", 400, "invalid_decision")
    if not isinstance(comment, str) or len(comment) > 1500:
        return _err("Review comment must be text under 1,500 characters.", 400, "invalid_input")

    try:
        updated = analyzer.record_client_review(state, reviewer_name, decision, comment)
    except ValueError as exc:
        return _err(str(exc), 400, "review_error")

    _write_state(sid, updated)
    return _ok({"state": updated}, sid=sid)


@app.route("/api/samples", methods=["GET"])
def get_samples():
    return _ok({"samples": SAMPLE_PROJECTS})


@app.route("/api/state", methods=["GET"])
def get_state():
    sid = _get_session_id(create=False)
    if not sid:
        return _ok({"has_state": False, "state": None})
    state = _read_state(sid)
    if not state:
        return _ok({"has_state": False, "state": None}, sid=sid)
    return _ok({"has_state": True, "state": state}, sid=sid)


@app.route("/api/analyse", methods=["POST"])
def analyse():
    body = _json_body()
    raw_message = body.get("message")

    if not isinstance(raw_message, str):
        return _err("Please provide a valid text message in the 'message' field.", 400, "invalid_input")

    cleaned = raw_message.strip()
    if not cleaned:
        return _err("Please paste a client message before analysing.", 400, "empty_input")

    if len(raw_message) > MAX_INPUT_CHARS:
        return _err(
            f"The message exceeds the maximum length of {MAX_INPUT_CHARS:,} characters. Please shorten it and try again.",
            400,
            "input_too_long",
        )

    if len(cleaned) < 5:
        return _err(
            "Please provide a slightly more detailed project request (at least 5 characters).",
            400,
            "input_too_short",
        )

    sid = _get_session_id(create=True)
    state = analyzer.analyse(raw_message)
    _write_state(sid, state)
    return _ok({"state": state}, sid=sid)


@app.route("/api/clarify", methods=["POST"])
def clarify():
    sid = _get_session_id(create=False)
    state = _read_state(sid) if sid else None
    if not state:
        return _err("No active project brief found. Please analyse a client request first.", 404, "no_session")

    body = _json_body()
    target_id = body.get("target_id")
    target_type = body.get("target_type", "requirement")
    answer_text = body.get("answer", "")
    answer_source = body.get("answer_source", "confirmed_by_client")
    action = body.get("action", "answer")
    question_text = body.get("question_text", "")

    if not isinstance(target_id, str) or not target_id.strip():
        return _err("Missing target_id for clarification.", 400, "invalid_input")
    if action not in ("answer", "skip", "ask_later", "not_applicable"):
        return _err("Unsupported clarification action.", 400, "invalid_action")
    if answer_source not in ("confirmed_by_client", "developer_suggestion", "still_undecided"):
        return _err("Invalid answer_source value.", 400, "invalid_source")
    if not isinstance(answer_text, str):
        return _err("Clarification answer must be text.", 400, "invalid_input")
    if len(answer_text) > 2000:
        return _err("Clarification answer is too long (maximum 2,000 characters).", 400, "input_too_long")

    try:
        updated = analyzer.apply_clarification(
            state=state,
            target_id=target_id.strip(),
            target_type=str(target_type),
            answer_text=answer_text,
            answer_source=answer_source,
            action=action,
            question_text=str(question_text) if isinstance(question_text, str) else "",
        )
    except ValueError as exc:
        return _err(str(exc), 400, "clarify_error")

    _write_state(sid, updated)
    return _ok({"state": updated}, sid=sid)


@app.route("/api/update-requirement", methods=["POST"])
def update_requirement():
    sid = _get_session_id(create=False)
    state = _read_state(sid) if sid else None
    if not state:
        return _err("No active project brief found. Please analyse a client request first.", 404, "no_session")

    body = _json_body()
    req_id = body.get("id")
    updates = body.get("updates")
    if not isinstance(updates, dict):
        # Support flat payloads too for convenience
        updates = {k: v for k, v in body.items() if k != "id"}

    if req_id is None and not (updates.get("checklist_task_id") or updates.get("brief_section_key") or "client_approved" in updates):
        return _err("Missing requirement 'id' to update.", 400, "invalid_input")

    try:
        updated = analyzer.update_requirement(state, str(req_id or ""), updates)
    except ValueError as exc:
        return _err(str(exc), 400, "update_error")

    _write_state(sid, updated)
    return _ok({"state": updated}, sid=sid)


@app.route("/api/generate-brief", methods=["POST"])
def generate_brief():
    sid = _get_session_id(create=False)
    state = _read_state(sid) if sid else None
    if not state:
        return _err("No active project brief found. Please analyse a client request first.", 404, "no_session")

    updated = analyzer.recompute(state)
    _write_state(sid, updated)
    return _ok({
        "brief": updated["brief"],
        "checklist": updated["checklist"],
        "readiness": updated["readiness"],
        "summary": updated["summary"],
        "state": updated,
    }, sid=sid)


@app.route("/api/check-scope", methods=["POST"])
def check_scope():
    sid = _get_session_id(create=False)
    state = _read_state(sid) if sid else None
    if not state:
        return _err("No active project brief found. Analyse an initial project request first.", 404, "no_session")

    body = _json_body()
    new_message = body.get("message")
    if not isinstance(new_message, str) or not new_message.strip():
        return _err("Please paste the new client message to compare against the original scope.", 400, "empty_input")
    if len(new_message) > MAX_INPUT_CHARS:
        return _err(f"The message exceeds the maximum length of {MAX_INPUT_CHARS:,} characters.", 400, "input_too_long")

    updated = analyzer.check_scope(state, new_message)
    if isinstance(updated, dict) and updated.get("error"):
        return _err(updated["error"], 400, "scope_error")

    _write_state(sid, updated)
    latest_check = updated["scope_checks"][0] if updated.get("scope_checks") else None
    return _ok({"scope_check": latest_check, "state": updated}, sid=sid)


@app.route("/api/scope-action", methods=["POST"])
def scope_action():
    sid = _get_session_id(create=False)
    state = _read_state(sid) if sid else None
    if not state:
        return _err("No active project brief found.", 404, "no_session")

    body = _json_body()
    check_id = body.get("check_id")
    change_id = body.get("change_id")
    action = body.get("action")
    if not all(isinstance(v, str) and v.strip() for v in (check_id, change_id, action)):
        return _err("Missing check_id, change_id, or action.", 400, "invalid_input")

    try:
        updated = analyzer.apply_scope_action(state, check_id.strip(), change_id.strip(), action.strip())
    except ValueError as exc:
        return _err(str(exc), 400, "scope_action_error")

    _write_state(sid, updated)
    return _ok({"state": updated}, sid=sid)


@app.route("/api/restore", methods=["POST"])
def restore_state():
    """Restore an opt-in browser sessionStorage snapshot after refresh."""
    body = _json_body()
    incoming = body.get("state")
    if not isinstance(incoming, dict) or not isinstance(incoming.get("original_message"), str):
        return _err("Invalid state snapshot.", 400, "invalid_state")
    if len(incoming["original_message"]) > MAX_INPUT_CHARS:
        return _err("Snapshot message exceeds maximum allowed length.", 400, "input_too_long")

    sid = _get_session_id(create=True)
    recomputed = analyzer.recompute(incoming)
    _write_state(sid, recomputed)
    return _ok({"state": recomputed}, sid=sid)


@app.route("/api/export-pdf", methods=["POST"])
def export_pdf():
    """Generate and stream a real binary PDF using ReportLab."""
    sid = _get_session_id(create=False)
    state = _read_state(sid) if sid else None
    if not state:
        # Allow stateless PDF export if caller passes a validated brief state snapshot
        body = _json_body()
        incoming = body.get("state")
        if isinstance(incoming, dict) and isinstance(incoming.get("brief"), dict):
            state = analyzer.recompute(incoming)
        else:
            return _err("No active project brief found. Please analyse a client request first.", 404, "no_session")

    pdf_bytes, filename = generate_brief_pdf(state)
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
    )


@app.route("/api/reset", methods=["POST"])
def reset():
    sid = _get_session_id(create=False)
    if sid:
        _delete_state(sid)
    return _ok({"reset": True}, sid=sid or uuid.uuid4().hex)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    debug_mode = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug_mode)
