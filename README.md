# ◎ Atlas

A production-style full-stack project workspace with **JWT auth**, a **REST API**, a **SQL database**,
**AI task planning** and **AWS deployment**. Create projects, manage tasks on a kanban board, and let AI
break a goal into tasks or write a status summary.

| Layer | Tech |
|---|---|
| Frontend | React 18, React Router, Vite, CSS |
| Backend | Python, Flask, SQLAlchemy, Flask-JWT-Extended |
| Database | PostgreSQL (SQLite for local dev/tests) |
| Auth | JWT access tokens + rotating httpOnly refresh cookies, hashed passwords, lockout, email reset |
| AI | Anthropic Messages API, with offline fallback |
| Deploy | Docker Compose on AWS EC2 (Free Tier), nginx |
| CI | GitHub Actions (tests + build) |

## Features
- Complete login system: register, log in, **silent session refresh**, real logout, "log out everywhere", **forgot / reset password**,
  password policy with live hints, and account lockout after repeated failures
- Every user sees only their own data
- Projects with progress bars and a dashboard (todo / in progress / done / overdue)
- Kanban board: add, edit, move, delete tasks; search and priority filter; priorities and due dates with overdue detection
- **AI:** suggest tasks (preview → add all), status summary, and **ask questions about your project**
- Drag-and-drop between columns, tags, per-task comments, and a project activity feed
- **Time tracking** (start/stop timer, manual logging, estimates vs actual), **per-task history** of every change, and
  **project analytics** (burndown, velocity, on-time rate, time per day/task)
- **Real-time sync**: changes made in one tab or device appear in others in about 100 ms (Server-Sent Events)
- A full task form (title, description, status, priority, due date, tags, estimate) with tabs for time, history and comments
- Export tasks to CSV or JSON; profile page with password change; dark mode
- Rate-limited auth and AI endpoints, security headers
- Works without an AI key (labelled "offline planner")

## Run locally

**Backend** (Python 3.11+)
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-...   # optional
python wsgi.py                    # http://localhost:5000
pytest                            # run tests
```

**Frontend** (Node 20+)
```bash
cd frontend
npm install
npm run dev                       # http://localhost:5173 (proxies /api to :5000)
```

**Everything with Docker**
```bash
cp .env.example .env              # fill in secrets
docker compose up --build         # http://localhost
```

## Deploy
- **GitHub + Vercel** (frontend, API and Postgres in one Vercel project): [`deploy/VERCEL_DEPLOYMENT.md`](deploy/VERCEL_DEPLOYMENT.md)
- **AWS EC2 + Docker Compose** (everything on one server, ~15 minutes): [`deploy/AWS_DEPLOYMENT.md`](deploy/AWS_DEPLOYMENT.md)

## Docs
- [API reference](docs/API.md)
- [Architecture & design decisions](docs/ARCHITECTURE.md)

## Project structure
```
backend/    Flask app (app/auth.py, projects.py, ai.py, models.py) + pytest suite
frontend/   React SPA (src/pages, api.js, auth.jsx)
deploy/     EC2 setup script and AWS guide
docs/       API and architecture
.github/    CI workflow
```

## Live demo
`https://<your-project>.vercel.app`  ← add your URL after deploying
