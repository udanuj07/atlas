from datetime import date, datetime, timezone

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from .extensions import db
from .models import TASK_PRIORITIES, TASK_STATUSES, Activity, Project, Task, TaskEvent

bp = Blueprint("projects", __name__, url_prefix="/api")


def _uid() -> int:
    return int(get_jwt_identity())


def get_owned_project(project_id: int) -> Project | None:
    """Return the project only if it belongs to the current user."""
    return Project.query.filter_by(id=project_id, owner_id=_uid()).first()


def get_owned_task(task_id: int) -> Task | None:
    return (
        Task.query.join(Project)
        .filter(Task.id == task_id, Project.owner_id == _uid())
        .first()
    )


def log_activity(project_id: int, text: str) -> None:
    """Queue an activity row; the caller commits."""
    db.session.add(Activity(project_id=project_id, user_id=_uid(), text=text[:300]))


TRACKED_FIELDS = ("title", "description", "status", "priority", "due_date", "tags", "estimate_minutes")


def _snapshot(task: Task) -> dict:
    return {
        f: (None if getattr(task, f) in (None, "") else str(getattr(task, f))) for f in TRACKED_FIELDS
    }


def record_changes(task: Task, before: dict) -> None:
    """Append a TaskEvent for every tracked field that differs from `before`."""
    after = _snapshot(task)
    for f in TRACKED_FIELDS:
        if before[f] != after[f]:
            task.history.append(
                TaskEvent(
                    user_id=_uid(), field=f,
                    old_value=(before[f] or "")[:200] or None,
                    new_value=(after[f] or "")[:200] or None,
                )
            )


def _normalise_tags(value) -> str:
    if isinstance(value, str):
        value = value.split(",")
    seen = []
    for raw in value or []:
        tag = str(raw).strip().lower()[:20]
        if tag and tag not in seen:
            seen.append(tag)
    return ",".join(seen[:5])


def _parse_due(value):
    if value in (None, ""):
        return None
    return date.fromisoformat(value)


def _apply_task_fields(task: Task, data: dict):
    """Validate and apply task fields. Returns an error string or None."""
    if "title" in data:
        title = (data["title"] or "").strip()
        if not title:
            return "Title is required"
        task.title = title[:200]
    if "description" in data:
        task.description = data["description"] or ""
    if "status" in data:
        if data["status"] not in TASK_STATUSES:
            return f"status must be one of {', '.join(TASK_STATUSES)}"
        if data["status"] == "done" and task.status != "done":
            task.completed_at = datetime.now(timezone.utc)
        elif data["status"] != "done":
            task.completed_at = None
        task.status = data["status"]
    if "priority" in data:
        if data["priority"] not in TASK_PRIORITIES:
            return f"priority must be one of {', '.join(TASK_PRIORITIES)}"
        task.priority = data["priority"]
    if "estimate_minutes" in data:
        est = data["estimate_minutes"]
        if est in (None, ""):
            task.estimate_minutes = None
        elif isinstance(est, bool) or not isinstance(est, int) or not 0 <= est <= 100_000:
            return "estimate_minutes must be a whole number between 0 and 100000"
        else:
            task.estimate_minutes = est
    if "tags" in data:
        task.tags = _normalise_tags(data["tags"])
    if "due_date" in data:
        try:
            task.due_date = _parse_due(data["due_date"])
        except (TypeError, ValueError):
            return "due_date must be YYYY-MM-DD"
    return None


# ---------- Projects ----------
@bp.get("/projects")
@jwt_required()
def list_projects():
    projects = (
        Project.query.filter_by(owner_id=_uid()).order_by(Project.id.desc()).all()
    )
    return jsonify(projects=[p.to_dict() for p in projects])


@bp.post("/projects")
@jwt_required()
def create_project():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify(error="Project name is required"), 400
    project = Project(
        owner_id=_uid(), name=name[:160], description=data.get("description") or ""
    )
    db.session.add(project)
    db.session.flush()
    log_activity(project.id, f"created project '{project.name}'")
    db.session.commit()
    return jsonify(project=project.to_dict(with_tasks=True)), 201


@bp.get("/projects/<int:project_id>")
@jwt_required()
def get_project(project_id):
    project = get_owned_project(project_id)
    if not project:
        return jsonify(error="Project not found"), 404
    return jsonify(project=project.to_dict(with_tasks=True))


@bp.put("/projects/<int:project_id>")
@jwt_required()
def update_project(project_id):
    project = get_owned_project(project_id)
    if not project:
        return jsonify(error="Project not found"), 404
    data = request.get_json(silent=True) or {}
    if "name" in data:
        name = (data["name"] or "").strip()
        if not name:
            return jsonify(error="Project name is required"), 400
        project.name = name[:160]
    if "description" in data:
        project.description = data["description"] or ""
    db.session.commit()
    return jsonify(project=project.to_dict(with_tasks=True))


@bp.delete("/projects/<int:project_id>")
@jwt_required()
def delete_project(project_id):
    project = get_owned_project(project_id)
    if not project:
        return jsonify(error="Project not found"), 404
    db.session.delete(project)
    db.session.commit()
    return "", 204


# ---------- Tasks ----------
@bp.post("/projects/<int:project_id>/tasks")
@jwt_required()
def create_task(project_id):
    project = get_owned_project(project_id)
    if not project:
        return jsonify(error="Project not found"), 404
    data = request.get_json(silent=True) or {}
    if not (data.get("title") or "").strip():
        return jsonify(error="Title is required"), 400
    task = Task(project_id=project.id, title="x")
    err = _apply_task_fields(task, data)
    if err:
        return jsonify(error=err), 400
    task.history.append(TaskEvent(user_id=_uid(), field="created", new_value=task.title[:200]))
    db.session.add(task)
    log_activity(project.id, f"added task '{task.title}'")
    db.session.commit()
    return jsonify(task=task.to_dict()), 201


@bp.put("/tasks/<int:task_id>")
@jwt_required()
def update_task(task_id):
    task = get_owned_task(task_id)
    if not task:
        return jsonify(error="Task not found"), 404
    old_status = task.status
    before = _snapshot(task)
    err = _apply_task_fields(task, request.get_json(silent=True) or {})
    if err:
        db.session.rollback()
        return jsonify(error=err), 400
    record_changes(task, before)
    if task.status != old_status:
        log_activity(task.project_id, f"moved '{task.title}' to {task.status.replace('_', ' ')}")
    else:
        log_activity(task.project_id, f"edited task '{task.title}'")
    db.session.commit()
    return jsonify(task=task.to_dict())


@bp.delete("/tasks/<int:task_id>")
@jwt_required()
def delete_task(task_id):
    task = get_owned_task(task_id)
    if not task:
        return jsonify(error="Task not found"), 404
    log_activity(task.project_id, f"deleted task '{task.title}'")
    db.session.delete(task)
    db.session.commit()
    return "", 204


# ---------- Dashboard stats ----------
@bp.get("/stats")
@jwt_required()
def stats():
    tasks = Task.query.join(Project).filter(Project.owner_id == _uid()).all()
    return jsonify(
        projects=Project.query.filter_by(owner_id=_uid()).count(),
        tasks=len(tasks),
        todo=sum(t.status == "todo" for t in tasks),
        in_progress=sum(t.status == "in_progress" for t in tasks),
        done=sum(t.status == "done" for t in tasks),
        overdue=sum(t.to_dict()["overdue"] for t in tasks),
    )
