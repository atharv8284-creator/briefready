# BriefReady (v2 — Hybrid Gemini AI)

> **"From vague requests to clear agreements."**
> Built by **Team AI avengers** — Hybrid AI Project Requirement Clarification Platform.

BriefReady converts messy, incomplete, and contradictory client messages (WhatsApp messages, emails, project notes) into structured, editable, traceable, and verifiable project briefs using a **hybrid Google Gemini AI + deterministic Python validation architecture** — with automatic rule-based fallback whenever Gemini is unavailable.

---

## Key Features

- **Hybrid Gemini AI + Deterministic Python Validator** — Uses the official `google-genai` Interactions API (`gemini-4-hydrogen` by default, configurable via `GEMINI_MODEL`, `store=False` for privacy) with Pydantic structured JSON outputs. Every AI-extracted quote is verified verbatim against the original message by Python; hallucinated quotes, invented budgets, and misclassified hedging/exclusions are automatically downgraded or overridden.
- **Automatic Rule-Based Fallback Mode** — If `GEMINI_API_KEY` is unset, timed out, rate-limited, or unreachable, BriefReady automatically switches to its deterministic Python NLP engine, displays a clear amber fallback banner with the exact reason, and offers a one-click **Retry with Gemini AI** button.
- **Unsupported Assumption Detection** — Flags implicit expectations (e.g., *"similar to Notion"*, *"high traffic"*, *"affordable"*, *"ASAP"*, unverified AI quotes, and unstated tax/compliance rules) so neither side assumes unscoped work.
- **Trace to Source** — Every verified requirement stores exact `[start, end]` character offsets into the original client message. Click any requirement card to highlight and scroll to its exact supporting words—or click highlighted text in the original message to jump to the linked card.
- **Adaptive Clarification Chatbot** — Asks one prioritised question at a time with smart branching logic AND adaptive Gemini follow-up questions tailored to previous confirmed answers, explaining *why* each question matters. Every reply tracks its source: *Confirmed by client*, *My suggestion*, or *Still undecided*.
- **Supports Websites, Mobile Apps, SaaS Products & Software Projects** — Tailored missing-field detection across e-commerce, bakery/local websites, event sites, Android/iOS mobile apps (store accounts, OS support, offline sync), SaaS platforms (subscription tiers, RBAC, multi-tenancy), and custom software projects.
- **Client-Friendly Review & Approval Mode** — Dedicated jargon-free client view showing snapshot, *What's Included*, *What's Not Included*, *Still Needs Confirmation*, *Assumptions to Double-Check*, and an interactive sign-off panel (**Approve This Scope** / **Request Changes**, blocked when conflicts remain).
- **Copy Questions for Client** — Generates a polite, copy-ready WhatsApp/Email message containing up to 5 prioritised unresolved questions.
- **Explainable Brief Readiness Score (0–100)** — Weighted across 8 categories (Project objective 15%, Core functionality 25%, Scope & boundaries 15%, Budget 10%, Timeline 10%, Content & responsibilities 10%, Design preferences 5%, Acceptance criteria 10%). Skipping questions never increases the score.
- **Scope Change Review** — Compare follow-up client messages side-by-side against the current agreed scope using Gemini + deterministic guards. Detects *new requirements*, *previously excluded requirements*, *modified requirements*, *removed requirements*, *existing requirements*, and *manual review* items without inventing prices, hours, or dates.
- **Live 18-Section Project Brief, Confirmed-Only Checklist & PDF Export** — Updates dynamically on every clarification with dedicated A4 `print.css` PDF export.
- **5 Built-in Sample Scenarios** — *Bakery Website*, *Online Clothing Store*, *College Event Website*, *Fitness Tracking Mobile App*, and *Team SaaS Dashboard*.

---

## Project Structure

```text
.
├── app.py                      # Flask app, REST API endpoints, isolated per-session store
├── requirements.txt            # Python dependencies (flask, gunicorn, pytest)
├── Procfile                    # Production start command for PaaS platforms
├── render.yaml                 # Render deployment blueprint
├── .env.example                # Environment variable template
├── README.md                   # Documentation
├── TESTING.md                  # Executed automated test report
├── engine/
│   ├── __init__.py
│   ├── preprocessor.py         # Offset-safe text preprocessing
│   ├── segmenter.py            # Sentence & clause segmentation with exact spans
│   ├── knowledge.py            # Feature ontology, lexicons, sample scenarios, score weights
│   ├── classifier.py           # Clause-scoped confirmation / uncertainty / exclusion classifier
│   ├── extractor.py            # Requirement extractor across 20+ categories
│   ├── conflict_detector.py    # Contradiction, multi-date & budget conflict detection
│   ├── missing_detector.py     # Project-type-aware missing information detection
│   ├── question_generator.py   # Prioritised question queue + client message formatter
│   ├── scorer.py               # Explainable weighted Brief Readiness Score
│   ├── brief_generator.py      # 18-section brief + confirmed-only checklist generator
│   ├── scope_detector.py       # Deterministic scope change comparator
│   └── analyzer.py             # Main orchestrator
├── templates/
│   └── index.html              # Responsive SPA interface
├── static/
│   ├── css/
│   │   ├── style.css           # Design system (light & dark themes, 8px spacing)
│   │   └── print.css           # A4 Print / PDF export stylesheet
│   └── js/
│       ├── api.js              # REST API client with isolated X-Session-ID
│       ├── state.js            # Client store + opt-in sessionStorage persistence
│       └── app.js              # UI controller with XSS-safe DOM rendering
└── tests/
    ├── __init__.py
    └── test_engine.py          # 15 automated pytest tests
```

---

## Local Setup & Run

### 1. Create a virtual environment and install dependencies

**Windows (PowerShell):**
```powershell
python -m venv .venv
.venv\Scripts\pip.exe install -r requirements.txt
```

**macOS / Linux:**
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### 2. Run the application locally

**Windows:**
```powershell
.venv\Scripts\python.exe app.py
```

**macOS / Linux:**
```bash
.venv/bin/python app.py
```

Open `http://127.0.0.1:5000` in your browser. No registration or API keys required.

### 3. Run the automated test suite

```bash
.venv\Scripts\python.exe -m pytest -v
```

---

## Environment Configuration

Copy `.env.example` to `.env` if you want to customise runtime variables (all have safe defaults):

| Variable | Default | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | *(empty — fallback active)* | Backend Google Gemini API key (enables Hybrid AI mode) |
| `GEMINI_MODEL` | `gemini-4-hydrogen` | Gemini model used by `google-genai` Interactions API |
| `SECRET_KEY` | Random bytes per process | Flask session secret |
| `PORT` | `5000` | Server port |
| `FLASK_DEBUG` | `false` | Debug mode (keep `false` in production) |
| `MAX_INPUT_CHARS` | `20000` | Maximum allowed client message length |
| `SESSION_TTL_SECONDS` | `21600` (6 hours) | Auto-expiry for inactive in-memory sessions |

> **Security Note:** Never commit `.env` or expose `GEMINI_API_KEY` in frontend JavaScript. Client messages are never logged by the server, and Gemini calls set `store=False`.

---

## Deployment (Render / Railway / Gunicorn)

A `Procfile` and `render.yaml` are included out of the box.

**Production start command:**
```bash
gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 8 --timeout 60
```

> **Important:** Keep `--workers 1 --threads 8` when using the built-in in-memory session store so all requests from a user session share the same process memory. To scale across multiple workers, back `_sessions` with Redis or a database.

---

## REST API Reference

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Health check including `gemini_configured` status |
| `GET` | `/api/ai-status` | Live Gemini hybrid availability check (no secrets exposed) |
| `GET` | `/api/samples` | Retrieve the 5 built-in sample project messages |
| `GET` | `/api/state` | Fetch current session state |
| `POST` | `/api/analyse` | Hybrid Gemini + rule-based analysis (`{ "message": "..." }`) |
| `POST` | `/api/retry-ai` | Retry Gemini hybrid analysis on the preserved original message |
| `POST` | `/api/clarify` | Record reply, skip, ask later, or mark N/A with adaptive follow-ups |
| `POST` | `/api/update-requirement` | Edit requirement, add manual suggestion, toggle checklist item, edit brief section |
| `POST` | `/api/client-review` | Record client review decision (`approve` or `request_changes`) |
| `POST` | `/api/generate-brief` | Recompute and return live 18-section brief & checklist |
| `POST` | `/api/check-scope` | Hybrid scope change check against current scope |
| `POST` | `/api/scope-action` | Apply `request_confirmation`, `accept`, `future_phase`, or `reject` to a scope change |
| `POST` | `/api/restore` | Restore opt-in browser `sessionStorage` snapshot after refresh |
| `POST` | `/api/reset` | Clear the current user session's state |

---

## License & Attribution

Built for Hackathon Round 2 by **Team AI avengers**.
