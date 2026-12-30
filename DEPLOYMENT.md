# BriefReady — Public Deployment Guide

This guide gives you two clean options to publish **BriefReady** on a public HTTPS URL with zero localhost configuration.

---

## Step 1: Push to GitHub

1. Create a new empty repository on GitHub (e.g. `briefready`).
2. From the project root:
   ```bash
   git init
   git add .
   git commit -m "Initial BriefReady v2 release (Hybrid Gemini + ReportLab PDF + React/Flask)"
   git branch -M main
   git remote add origin https://github.com/<your-username>/briefready.git
   git push -u origin main
   ```
   > Verify `.env` and `.venv/` are ignored by `.gitignore` before pushing — never commit API keys!

---

## Option A — Recommended: One-Click Deploy on Render (Single Public HTTPS URL)

Because `app.py` automatically serves `frontend/dist` when built (and falls back seamlessly to the integrated web UI otherwise), **one Render Web Service** deploys both frontend and backend on the same HTTPS origin.

1. Go to [render.com](https://render.com) → **New** → **Blueprint** (or **Web Service** connected to your GitHub repo).
2. Render automatically reads `render.yaml`:
   - **Build command:** `pip install -r requirements.txt`
   - **Start command:** `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 8 --timeout 60`
   - **Health check:** `/api/health`
3. Set environment variables in Render Dashboard:
   - `GEMINI_API_KEY` = your Google AI Studio API key *(optional — app falls back cleanly to Python rules if left empty)*
   - `GEMINI_MODEL` = `gemini-4-hydrogen`
   - `FLASK_DEBUG` = `false`
   - `ALLOWED_ORIGINS` = `*` (or your custom domain)
4. Click **Deploy**. Your public HTTPS URL will be `https://<service-name>.onrender.com`.

> **Optional React/Vite build inside Render:** Install Node during build or switch to a Node+Python build:
> `cd frontend && npm install && npm run build && cd .. && pip install -r requirements.txt`
> Flask automatically serves `frontend/dist/index.html` and static assets with zero CORS setup!

---

## Option B — Split Deploy (Frontend on Vercel/Netlify + Backend on Render/Railway)

### Backend (Render or Railway)
- **Render:** Use Option A (`render.yaml`).
- **Railway:** Connect GitHub repo — Railway automatically detects `railway.json` and runs `/api/health` checks.
- Set `ALLOWED_ORIGINS` to your deployed frontend URL (e.g. `https://briefready.vercel.app`).

### Frontend (`frontend/` on Vercel or Netlify)
- Root directory: `frontend`
- Build command: `npm run build`
- Output directory: `dist`
- Environment variable:
  - `VITE_API_BASE_URL` = `https://<your-backend>.onrender.com` *(no trailing slash)*

---

## Post-Deploy Verification Checklist

- [ ] `GET https://<url>/api/health` returns `200 OK` with `"status": "ok"`
- [ ] Open `https://<url>` in an incognito browser (no login required)
- [ ] Run a sample scenario (*Bakery Website*, *Online Clothing Store*, *College Event Website*)
- [ ] Enter a custom client message and confirm source highlighting works
- [ ] Answer a clarification question and verify Readiness Score & brief update
- [ ] Click **Download PDF** and verify a valid ReportLab PDF downloads
- [ ] Open **Scope Review** and compare a follow-up message
- [ ] Confirm **AI Hybrid** or **Fallback Mode** banner accurately reflects whether `GEMINI_API_KEY` is configured
