"""AI integration.

Two features, both calling the Anthropic Messages API when ANTHROPIC_API_KEY is
set, and falling back to a deterministic local planner when it is not (or when
the API call fails), so the app never hard-fails because of the AI provider.
"""
import json
import re

import requests
from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from .extensions import db, limiter
from .models import TASK_PRIORITIES, Task, TaskEvent
from .projects import get_owned_project

bp = Blueprint("ai", __name__, url_prefix="/api/projects")

API_URL = "https://api.anthropic.com/v1/messages"


def call_llm(system: str, prompt: str, max_tokens: int = 1200) -> str | None:
    """Return model text, or None if AI is unavailable / the call failed."""
    cfg = current_app.config
    if not cfg["ANTHROPIC_API_KEY"]:
        return None
    try:
        resp = requests.post(
            API_URL,
            headers={
                "x-api-key": cfg["ANTHROPIC_API_KEY"],
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": cfg["AI_MODEL"],
                "max_tokens": max_tokens,
                "system": system,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=cfg["AI_TIMEOUT"],
        )
        resp.raise_for_status()
        blocks = resp.json().get("content", [])
        return "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
    except (requests.RequestException, ValueError) as exc:
        current_app.logger.warning("AI call failed, using fallback: %s", exc)
        return None


# ---------- Task breakdown ----------
BREAKDOWN_SYSTEM = (
    "You are a project planning assistant. Break the project goal into 4-8 concrete, "
    "actionable tasks. Respond with ONLY a JSON array. Each item: "
    '{"title": str (max 80 chars), "description": str, "priority": "low"|"medium"|"high"}.'
)


def _parse_tasks(text: str) -> list[dict]:
    match = re.search(r"\[.*\]", text, re.DOTALL)
    if not match:
        raise ValueError("no JSON array in model output")
    items = json.loads(match.group(0))
    tasks = []
    for item in items[:10]:
        title = str(item.get("title", "")).strip()[:200]
        if not title:
            continue
        priority = item.get("priority", "medium")
        tasks.append(
            {
                "title": title,
                "description": str(item.get("description", "")).strip(),
                "priority": priority if priority in TASK_PRIORITIES else "medium",
            }
        )
    if not tasks:
        raise ValueError("model returned no usable tasks")
    return tasks


def fallback_breakdown(name: str, description: str) -> list[dict]:
    goal = name.strip() or "the project"
    return [
        {"title": f"Define scope and success criteria for {goal}"[:200],
         "description": "Write down what 'done' looks like and what is out of scope.",
         "priority": "high"},
        {"title": "List requirements and constraints",
         "description": description or "Capture users, deadlines, budget and dependencies.",
         "priority": "high"},
        {"title": "Break the work into milestones",
         "description": "Split into 2-4 milestones with a rough date for each.",
         "priority": "medium"},
        {"title": "Build the first working version",
         "description": "Deliver the smallest end-to-end slice that can be demoed.",
         "priority": "high"},
        {"title": "Test and gather feedback",
         "description": "Review with a real user or teammate and note issues.",
         "priority": "medium"},
        {"title": "Polish, document and ship",
         "description": "Fix top issues, write docs, release.",
         "priority": "low"},
    ]


@bp.post("/<int:project_id>/ai/breakdown")
@limiter.limit("20/minute")
@jwt_required()
def breakdown(project_id):
    project = get_owned_project(project_id)
    if not project:
        return jsonify(error="Project not found"), 404
    data = request.get_json(silent=True) or {}

    prompt = f"Project: {project.name}\nGoal/description: {project.description or '(none)'}"
    existing = [t.title for t in project.tasks]
    if existing:
        prompt += "\nExisting tasks (do not repeat): " + "; ".join(existing)

    source = "ai"
    tasks = None
    text = call_llm(BREAKDOWN_SYSTEM, prompt)
    if text:
        try:
            tasks = _parse_tasks(text)
        except (ValueError, TypeError, AttributeError) as exc:
            current_app.logger.warning("Bad AI output, using fallback: %s", exc)
    if tasks is None:
        tasks, source = fallback_breakdown(project.name, project.description), "fallback"

    created = []
    if data.get("apply"):
        for t in tasks:
            task = Task(project_id=project.id, **t)
            task.history.append(
                TaskEvent(user_id=int(get_jwt_identity()), field="created", new_value=t["title"][:200])
            )
            db.session.add(task)
            created.append(task)
        db.session.commit()
        return jsonify(source=source, tasks=[t.to_dict() for t in created]), 201
    return jsonify(source=source, suggestions=tasks)


# ---------- Status summary ----------
SUMMARY_SYSTEM = (
    "You are a concise project manager. Given a project and its tasks, write a "
    "3-5 sentence status update: progress, risks (overdue/blocked/high priority), "
    "and the single most important next step. Plain text, no markdown."
)


def fallback_summary(project) -> str:
    tasks = project.tasks
    if not tasks:
        return f"'{project.name}' has no tasks yet. Next step: add or generate a task breakdown."
    d = [t.to_dict() for t in tasks]
    done = sum(t["status"] == "done" for t in d)
    doing = sum(t["status"] == "in_progress" for t in d)
    overdue = [t for t in d if t["overdue"]]
    pct = round(100 * done / len(d))
    parts = [f"'{project.name}' is {pct}% complete ({done}/{len(d)} tasks done, {doing} in progress)."]
    if overdue:
        parts.append(f"{len(overdue)} task(s) are overdue, starting with '{overdue[0]['title']}'.")
    nxt = next((t for t in d if t["status"] == "in_progress"), None) or next(
        (t for t in sorted(d, key=lambda x: TASK_PRIORITIES.index(x["priority"]), reverse=True)
         if t["status"] == "todo"), None)
    if nxt:
        parts.append(f"Next step: {nxt['title']}.")
    else:
        parts.append("All tasks are done - time to review and ship.")
    return " ".join(parts)


@bp.post("/<int:project_id>/ai/summary")
@limiter.limit("20/minute")
@jwt_required()
def summary(project_id):
    project = get_owned_project(project_id)
    if not project:
        return jsonify(error="Project not found"), 404
    lines = [
        f"- [{t.status}] {t.title} (priority {t.priority}"
        + (f", due {t.due_date}" if t.due_date else "") + ")"
        for t in project.tasks
    ]
    prompt = f"Project: {project.name}\n{project.description or ''}\nTasks:\n" + (
        "\n".join(lines) or "(none)"
    )
    text = call_llm(SUMMARY_SYSTEM, prompt, max_tokens=400)
    if text and text.strip():
        return jsonify(source="ai", summary=text.strip())
    return jsonify(source="fallback", summary=fallback_summary(project))


# ---------- Ask about a project ----------
ASK_SYSTEM = (
    "You answer questions about a single project using only the task data provided. "
    "Be concise (max 5 sentences) and say so if the data does not contain the answer."
)


@bp.post("/<int:project_id>/ai/ask")
@jwt_required()
@limiter.limit("20/minute")
def ask(project_id):
    project = get_owned_project(project_id)
    if not project:
        return jsonify(error="Project not found"), 404
    question = ((request.get_json(silent=True) or {}).get("question") or "").strip()
    if not question:
        return jsonify(error="Question is required"), 400
    if len(question) > 500:
        return jsonify(error="Question too long (max 500 characters)"), 400
    lines = [
        f"- [{t.status}] {t.title} (priority {t.priority}"
        + (f", due {t.due_date}" if t.due_date else "")
        + (f", tags {t.tags}" if t.tags else "") + ")"
        for t in project.tasks
    ]
    prompt = (
        f"Project: {project.name}\n{project.description or ''}\nTasks:\n"
        + ("\n".join(lines) or "(none)")
        + f"\n\nQuestion: {question}"
    )
    text = call_llm(ASK_SYSTEM, prompt, max_tokens=500)
    if text and text.strip():
        return jsonify(source="ai", answer=text.strip())
    return jsonify(
        source="fallback",
        answer="(Offline mode - no AI key configured.) " + fallback_summary(project),
    )
