"""Comments, activity feed and export."""
import csv
import io

from flask import Blueprint, Response, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from .extensions import db
from .models import Comment
from .projects import get_owned_project, get_owned_task, log_activity

bp = Blueprint("extras", __name__, url_prefix="/api")


@bp.get("/tasks/<int:task_id>/comments")
@jwt_required()
def list_comments(task_id):
    task = get_owned_task(task_id)
    if not task:
        return jsonify(error="Task not found"), 404
    return jsonify(comments=[c.to_dict() for c in task.comments])


@bp.post("/tasks/<int:task_id>/comments")
@jwt_required()
def add_comment(task_id):
    task = get_owned_task(task_id)
    if not task:
        return jsonify(error="Task not found"), 404
    body = ((request.get_json(silent=True) or {}).get("body") or "").strip()
    if not body:
        return jsonify(error="Comment cannot be empty"), 400
    if len(body) > 2000:
        return jsonify(error="Comment too long (max 2000 characters)"), 400
    comment = Comment(task_id=task.id, user_id=int(get_jwt_identity()), body=body)
    db.session.add(comment)
    log_activity(task.project_id, f"commented on '{task.title}'")
    db.session.commit()
    return jsonify(comment=comment.to_dict()), 201


@bp.delete("/comments/<int:comment_id>")
@jwt_required()
def delete_comment(comment_id):
    comment = db.session.get(Comment, comment_id)
    # Only the author, and only if they still own the parent project.
    if not comment or comment.user_id != int(get_jwt_identity()) or not get_owned_task(comment.task_id):
        return jsonify(error="Comment not found"), 404
    db.session.delete(comment)
    db.session.commit()
    return "", 204


@bp.get("/projects/<int:project_id>/activity")
@jwt_required()
def activity(project_id):
    project = get_owned_project(project_id)
    if not project:
        return jsonify(error="Project not found"), 404
    items = project.activity.limit(30).all()
    return jsonify(activity=[a.to_dict() for a in items])


@bp.get("/projects/<int:project_id>/export")
@jwt_required()
def export(project_id):
    project = get_owned_project(project_id)
    if not project:
        return jsonify(error="Project not found"), 404
    fmt = request.args.get("format", "csv")
    slug = "".join(c if c.isalnum() else "-" for c in project.name.lower()).strip("-") or "project"
    if fmt == "json":
        resp = jsonify(project=project.to_dict(with_tasks=True))
        resp.headers["Content-Disposition"] = f'attachment; filename="{slug}.json"'
        return resp
    if fmt != "csv":
        return jsonify(error="format must be csv or json"), 400
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "title", "description", "status", "priority", "due_date", "tags"])
    for t in project.tasks:
        # Prefix formula-looking cells so spreadsheet apps don't execute them (CSV injection).
        row = [t.id, t.title, t.description or "", t.status, t.priority,
               t.due_date.isoformat() if t.due_date else "", ";".join(t.to_dict()["tags"])]
        w.writerow([f"'{c}" if isinstance(c, str) and c[:1] in "=+-@" else c for c in row])
    return Response(
        buf.getvalue(), mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{slug}.csv"'},
    )
