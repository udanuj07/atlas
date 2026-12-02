"""Time tracking, task history and project analytics."""
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from .extensions import db
from .models import TimeEntry, _aware
from .projects import get_owned_project, get_owned_task, log_activity

bp = Blueprint("time", __name__, url_prefix="/api")

DAYS = 14


def _now():
    return datetime.now(timezone.utc)


def _uid():
    return int(get_jwt_identity())


def _fmt(seconds: int) -> str:
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m:02d}m" if h else (f"{m}m {s:02d}s" if m else f"{s}s")


def _running_entry():
    return TimeEntry.query.filter_by(user_id=_uid(), ended_at=None).first()


def _stop(entry: TimeEntry) -> None:
    entry.ended_at = _now()
    log_activity(entry.project_id, f"logged {_fmt(entry.seconds())} on '{entry.task.title}'")


# ---------- timer ----------
@bp.post("/tasks/<int:task_id>/timer/start")
@jwt_required()
def start_timer(task_id):
    task = get_owned_task(task_id)
    if not task:
        return jsonify(error="Task not found"), 404
    running = _running_entry()
    if running and running.task_id == task.id:
        return jsonify(error="Timer already running for this task"), 409
    if running:  # one timer at a time: starting a new one stops the previous
        _stop(running)
    entry = TimeEntry(task_id=task.id, project_id=task.project_id, user_id=_uid())
    db.session.add(entry)
    log_activity(task.project_id, f"started timer on '{task.title}'")
    db.session.commit()
    return jsonify(entry=entry.to_dict(), task=task.to_dict()), 201


@bp.post("/tasks/<int:task_id>/timer/stop")
@jwt_required()
def stop_timer(task_id):
    task = get_owned_task(task_id)
    if not task:
        return jsonify(error="Task not found"), 404
    running = _running_entry()
    if not running or running.task_id != task.id:
        return jsonify(error="No timer running for this task"), 409
    _stop(running)
    db.session.commit()
    return jsonify(entry=running.to_dict(), task=task.to_dict())


@bp.get("/timer")
@jwt_required()
def current_timer():
    running = _running_entry()
    if not running:
        return jsonify(timer=None)
    return jsonify(
        timer={
            **running.to_dict(),
            "task_title": running.task.title,
            "project_id": running.project_id,
            "server_time": _now().isoformat(),
        }
    )


# ---------- entries ----------
@bp.get("/tasks/<int:task_id>/time")
@jwt_required()
def list_time(task_id):
    task = get_owned_task(task_id)
    if not task:
        return jsonify(error="Task not found"), 404
    entries = sorted(task.time_entries, key=lambda e: e.id, reverse=True)
    return jsonify(entries=[e.to_dict() for e in entries], task=task.to_dict())


@bp.post("/tasks/<int:task_id>/time")
@jwt_required()
def log_time(task_id):
    """Add a finished block of time by hand (e.g. 'I worked 45 minutes on this')."""
    task = get_owned_task(task_id)
    if not task:
        return jsonify(error="Task not found"), 404
    data = request.get_json(silent=True) or {}
    minutes = data.get("minutes")
    if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= 1440:
        return jsonify(error="minutes must be a whole number between 1 and 1440"), 400
    now = _now()
    entry = TimeEntry(
        task_id=task.id, project_id=task.project_id, user_id=_uid(),
        started_at=now - timedelta(minutes=minutes), ended_at=now,
        note=(data.get("note") or "").strip()[:200],
    )
    db.session.add(entry)
    log_activity(task.project_id, f"logged {minutes}m on '{task.title}'")
    db.session.commit()
    return jsonify(entry=entry.to_dict(), task=task.to_dict()), 201


@bp.delete("/time/<int:entry_id>")
@jwt_required()
def delete_time(entry_id):
    entry = db.session.get(TimeEntry, entry_id)
    if not entry or not get_owned_task(entry.task_id):
        return jsonify(error="Time entry not found"), 404
    db.session.delete(entry)
    db.session.commit()
    return "", 204


# ---------- history ----------
@bp.get("/tasks/<int:task_id>/history")
@jwt_required()
def task_history(task_id):
    task = get_owned_task(task_id)
    if not task:
        return jsonify(error="Task not found"), 404
    return jsonify(history=[e.to_dict() for e in reversed(task.history)])  # newest first


# ---------- analytics ----------
@bp.get("/projects/<int:project_id>/analytics")
@jwt_required()
def analytics(project_id):
    project = get_owned_project(project_id)
    if not project:
        return jsonify(error="Project not found"), 404

    now = _now()
    today = now.date()
    days = [today - timedelta(days=i) for i in range(DAYS - 1, -1, -1)]
    tasks = project.tasks
    entries = [e for t in tasks for e in t.time_entries]

    created = Counter(_aware(t.created_at).date() for t in tasks if t.created_at)
    completed = Counter(_aware(t.completed_at).date() for t in tasks if t.completed_at)
    tracked = Counter()
    for e in entries:
        tracked[_aware(e.started_at).date()] += e.seconds(now)

    def day_end(d: date) -> datetime:
        return datetime.combine(d + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)

    per_day = []
    for d in days:
        end = day_end(d)
        made = sum(1 for t in tasks if t.created_at and _aware(t.created_at) < end)
        done = sum(1 for t in tasks if t.completed_at and _aware(t.completed_at) < end)
        per_day.append(
            {
                "date": d.isoformat(),
                "created": created.get(d, 0),
                "completed": completed.get(d, 0),
                "remaining": max(0, made - done),  # burndown: open tasks at end of that day
                "tracked_seconds": tracked.get(d, 0),
            }
        )

    task_dicts = [t.to_dict() for t in tasks]
    finished = [t for t in tasks if t.completed_at and t.due_date]
    on_time = sum(1 for t in finished if _aware(t.completed_at).date() <= t.due_date)
    last7 = sum(completed.get(d, 0) for d in days[-7:])

    by_task = sorted(
        (
            {"task_id": t["id"], "title": t["title"], "status": t["status"],
             "tracked_seconds": t["tracked_seconds"], "estimate_minutes": t["estimate_minutes"]}
            for t in task_dicts if t["tracked_seconds"] or t["estimate_minutes"]
        ),
        key=lambda x: x["tracked_seconds"], reverse=True,
    )
    return jsonify(
        summary={
            "total": len(tasks),
            "done": sum(t.status == "done" for t in tasks),
            "overdue": sum(t["overdue"] for t in task_dicts),
            "velocity_7d": round(last7 / 7, 2),  # tasks completed per day over the last week
            "on_time_rate": round(on_time / len(finished), 2) if finished else None,
            "estimate_minutes": sum(t.estimate_minutes or 0 for t in tasks),
            "tracked_seconds": sum(t["tracked_seconds"] for t in task_dicts),
        },
        by_status=dict(Counter(t.status for t in tasks)),
        by_priority=dict(Counter(t.priority for t in tasks)),
        per_day=per_day,
        by_task=by_task[:10],
    )
