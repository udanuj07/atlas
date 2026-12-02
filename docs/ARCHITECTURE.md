# Architecture & design decisions

```
Browser ── React SPA (Vite build, served by nginx)
              │  /api/*  (nginx reverse proxy)
              ▼
          Flask + gunicorn ── JWT verification ── blueprints: auth, projects/tasks, ai
              │                                         │
              ▼                                         ▼
     PostgreSQL (SQLite in dev/test)        Anthropic Messages API (optional)
```

## Data model
`users 1─* projects 1─* tasks 1─* comments`, plus `projects 1─* activity` (append-only audit trail). Deleting a user or project cascades. Task `status` and `priority` are validated
server-side against fixed enums.

## Tracking and real-time design
- **Time entries** are rows (`started_at`, `ended_at`); a NULL `ended_at` means the timer is running. Elapsed time is computed, never stored, so there
  is no counter to drift. The client ticks a local clock corrected by the server's `server_time`, so a wrong device clock doesn't show wrong durations.
  One running timer per user is enforced in the API.
- **Task history** is an append-only `task_events` table written in the same transaction as the change, comparing a before/after snapshot,
  so it cannot disagree with the data.
- **Analytics** are computed from `created_at`, `completed_at` and time entries on request (fine at this scale; cache or pre-aggregate if projects get large).
- **Live updates:** a SQLAlchemy session hook collects which projects a transaction touched and, only after a successful commit, publishes a tiny
  "changed" event to that project's subscribers over SSE. Rolled-back writes publish nothing. Because the event has no payload, access control stays in
  the normal REST endpoints. Clients reconnect with backoff and refetch after every reconnect, so missed events self-heal.

## Security
- Passwords hashed with Werkzeug (scrypt), with a length/letter/number policy. Never stored or returned in plain text.
- **Two-token session model.** A 15-minute JWT access token is held only in browser memory (never localStorage).
  A random refresh token lives in an httpOnly, SameSite=Strict cookie scoped to `/api/auth`; only its SHA-256 hash is stored in the database.
- **Rotation + reuse detection.** Every refresh revokes the old token and issues a new one. If an already-rotated token is replayed
  (a sign it was stolen), all of that user's sessions are revoked. A 10 s grace window avoids false alarms when two tabs refresh at once.
- **Real logout.** Logout and "log out everywhere" revoke refresh tokens server-side. Changing or resetting a password revokes all other sessions.
- **Brute-force defence.** 5 wrong passwords lock the account for 15 minutes (counter resets on success), on top of per-IP rate limits.
- **Password reset.** Single-use, 60-minute tokens (hashed at rest); a new request invalidates older ones; `/auth/forgot` answers identically
  whether or not the email exists. Emails go through SMTP, or to the server log when SMTP is not configured.
- **Authorization is enforced in the query**: every project/task lookup filters by the current user's id, so
  another user's resource returns 404 (no existence leak). Covered by tests.
- Secrets come from environment variables; compose refuses to start without them.
- CORS restricted to `CORS_ORIGINS`.
- Flask-Limiter on login, register and AI routes; `nosniff` / `X-Frame-Options` / `Referrer-Policy` headers on every response.

## AI design
- One thin `call_llm()` wrapper around the Anthropic Messages API.
- The model is asked for strict JSON; output is parsed defensively and normalised (invalid priority → `medium`).
- **Graceful degradation**: no key / network error / malformed output → deterministic offline planner. The response
  carries `source` so the UI is honest about which one answered.
- Preview-then-apply flow for suggested tasks: the model never writes to the database without user confirmation.

## Known limitations (honest list)
- The access token is still a bearer token in memory, so a live XSS bug could use it for up to 15 minutes. The refresh cookie is not readable by JS.
- The refresh endpoint relies on SameSite=Strict (no separate CSRF token). Keep the API on the same site as the frontend, as the nginx setup does.
- No email verification at signup and no 2FA yet; those are the next steps for a public launch.
- The account lockout message reveals that an account exists once it is locked (a common usability trade-off).
- Rate limits (login 10/min, register 20/h, AI 20/min per IP) use in-memory storage, which is per-worker; set `RATELIMIT_STORAGE_URI` to Redis for a shared limit.
- Tables are created with `create_all()`; use Flask-Migrate for schema changes after first deploy.
- Schema changed in v1.2 (tags, comments, activity). A fresh database picks it up via `create_all()`; an existing one needs a migration (`flask db migrate`).
- **Live updates use an in-process broker**, so the backend runs as ONE gunicorn process with many threads (see `backend/Dockerfile`; each open
  stream holds a thread, 32 by default). To scale to several processes or hosts, replace `Broker` in `app/live.py` with Redis pub/sub.
- Analytics days are UTC dates.
- Single-host deployment (no autoscaling or HA).
