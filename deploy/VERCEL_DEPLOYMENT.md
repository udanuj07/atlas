# Deploy Atlas on GitHub + Vercel (one project, one database)

Everything runs as a single Vercel project: the React app is served as static files and the Flask API runs as a Python
serverless function at `/api/*` (`api/index.py`). Data lives in a free Postgres database from Vercel's Storage tab.

```
Browser ──► Vercel project
              ├─ static React build            (frontend/dist)
              └─ /api/*  → api/index.py (Flask) ──► Vercel Postgres (Neon)
```

## 1. Put the code on GitHub
Create a repo, then either push from a terminal (`bash deploy/push-to-github.sh atlas`) or upload the files on github.com.

## 2. Import into Vercel
1. vercel.com → **Add New → Project** → import the repo. Leave **Root Directory** as the repo root (the root `vercel.json` already sets the build).
2. Before the first deploy (or right after): project → **Storage → Create Database → Postgres (Neon)** → connect it to the project.
   This adds `DATABASE_URL` / `POSTGRES_URL` automatically. Redeploy after connecting.
3. Optional environment variables (Settings → Environment Variables): `ANTHROPIC_API_KEY` for live AI, `SMTP_*` for password-reset emails,
   `SECRET_KEY` / `JWT_SECRET_KEY` to set your own signing keys (if unset, Atlas derives them from the database URL, which is secret and stable).

Tables are created automatically on the first request.

## 3. Check it
Open `https://<project>.vercel.app/api/health` → `{"database":"up","status":"ok"}`. Then register and use the app.

## How it differs from the AWS/Docker setup
- **No instant push.** Serverless functions can't hold a connection open, so the project page refreshes itself every 5 seconds
  (the badge says "Auto-refresh" instead of "Live"). Use the AWS/Docker setup for instant updates.
- **Rate limits are best-effort** (counters live in each function instance's memory).
- Free-tier limits and function timeouts (30 s here) are set by Vercel/Neon and change; check their pricing pages.

## Troubleshooting
| Symptom | Likely cause |
|---|---|
| `/api/health` returns 500 or `database: down` | Postgres not connected to the project, or not redeployed after connecting |
| `/api/...` returns the React page | Root Directory is not the repo root, or `vercel.json` is missing |
| Logged out on refresh | Site opened over http, or cookies blocked |
| Password reset email never arrives | No SMTP settings; the link is in the function logs |
