from datetime import date, datetime, timezone

from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db

TASK_STATUSES = ("todo", "in_progress", "done")
TASK_PRIORITIES = ("low", "medium", "high")


def _now():
    return datetime.now(timezone.utc)


def _aware(dt):
    # SQLite returns naive datetimes; everything here is stored in UTC.
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=_now)
    failed_attempts = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime(timezone=True), nullable=True)

    projects = db.relationship(
        "Project", backref="owner", cascade="all, delete-orphan", lazy="dynamic"
    )

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def to_dict(self):
        return {"id": self.id, "email": self.email, "name": self.name}


class Project(db.Model):
    __tablename__ = "projects"

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    name = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime(timezone=True), default=_now)

    activity = db.relationship(
        "Activity", backref="project", cascade="all, delete-orphan",
        order_by="Activity.id.desc()", lazy="dynamic",
    )
    tasks = db.relationship(
        "Task",
        backref="project",
        cascade="all, delete-orphan",
        order_by="Task.id",
    )

    def to_dict(self, with_tasks=False):
        total = len(self.tasks)
        done = sum(1 for t in self.tasks if t.status == "done")
        data = {
            "id": self.id,
            "name": self.name,
            "description": self.description or "",
            "created_at": _aware(self.created_at).isoformat() if self.created_at else None,
            "task_count": total,
            "done_count": done,
        }
        if with_tasks:
            data["tasks"] = [t.to_dict() for t in self.tasks]
            data["server_time"] = _now().isoformat()  # lets the client correct for clock skew
        return data


class Task(db.Model):
    __tablename__ = "tasks"

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False, index=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, default="")
    status = db.Column(db.String(20), nullable=False, default="todo")
    priority = db.Column(db.String(20), nullable=False, default="medium")
    due_date = db.Column(db.Date, nullable=True)
    tags = db.Column(db.String(200), default="")
    estimate_minutes = db.Column(db.Integer, nullable=True)
    completed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    time_entries = db.relationship(
        "TimeEntry", backref="task", cascade="all, delete-orphan", order_by="TimeEntry.id"
    )
    history = db.relationship(
        "TaskEvent", backref="task", cascade="all, delete-orphan", order_by="TaskEvent.id"
    )
    comments = db.relationship(
        "Comment", backref="task", cascade="all, delete-orphan", order_by="Comment.id"
    )
    created_at = db.Column(db.DateTime(timezone=True), default=_now)

    def to_dict(self):
        now = _now()
        done_seconds = sum(e.seconds() for e in self.time_entries if e.ended_at)
        running = next((e for e in self.time_entries if not e.ended_at), None)
        return {
            "id": self.id,
            "project_id": self.project_id,
            "estimate_minutes": self.estimate_minutes,
            "completed_at": _aware(self.completed_at).isoformat() if self.completed_at else None,
            "time_done_seconds": done_seconds,
            "timer_started_at": _aware(running.started_at).isoformat() if running else None,
            "tracked_seconds": done_seconds + (running.seconds(now) if running else 0),
            "title": self.title,
            "description": self.description or "",
            "status": self.status,
            "priority": self.priority,
            "due_date": self.due_date.isoformat() if self.due_date else None,
            "tags": [t for t in (self.tags or "").split(",") if t],
            "comment_count": len(self.comments),
            "overdue": bool(
                self.due_date and self.status != "done" and self.due_date < date.today()
            ),
        }


class Comment(db.Model):
    __tablename__ = "comments"

    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey("tasks.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=_now)
    author = db.relationship("User")

    def to_dict(self):
        return {
            "id": self.id,
            "task_id": self.task_id,
            "user_id": self.user_id,
            "author": self.author.name if self.author else "?",
            "body": self.body,
            "created_at": _aware(self.created_at).isoformat() if self.created_at else None,
        }


class Activity(db.Model):
    """Append-only audit trail of what happened in a project."""

    __tablename__ = "activity"

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    text = db.Column(db.String(300), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=_now)
    user = db.relationship("User")

    def to_dict(self):
        return {
            "id": self.id,
            "text": self.text,
            "user": self.user.name if self.user else "?",
            "created_at": _aware(self.created_at).isoformat() if self.created_at else None,
        }


class RefreshToken(db.Model):
    """Server-side record of an issued refresh token (only its SHA-256 hash is stored)."""

    __tablename__ = "refresh_tokens"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    token_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=False)
    revoked = db.Column(db.Boolean, nullable=False, default=False)
    revoked_at = db.Column(db.DateTime(timezone=True), nullable=True)
    user_agent = db.Column(db.String(200), default="")
    created_at = db.Column(db.DateTime(timezone=True), default=_now)


class PasswordReset(db.Model):
    __tablename__ = "password_resets"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    token_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=False)
    used = db.Column(db.Boolean, nullable=False, default=False)


class TimeEntry(db.Model):
    """A block of time worked on a task. ended_at is NULL while the timer is running."""

    __tablename__ = "time_entries"

    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey("tasks.id"), nullable=False, index=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    started_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_now)
    ended_at = db.Column(db.DateTime(timezone=True), nullable=True)
    note = db.Column(db.String(200), default="")

    def seconds(self, now=None):
        end = _aware(self.ended_at) if self.ended_at else (now or _now())
        return max(0, int((end - _aware(self.started_at)).total_seconds()))

    def to_dict(self):
        return {
            "id": self.id,
            "task_id": self.task_id,
            "started_at": _aware(self.started_at).isoformat(),
            "ended_at": _aware(self.ended_at).isoformat() if self.ended_at else None,
            "seconds": self.seconds(),
            "note": self.note or "",
            "running": self.ended_at is None,
        }


class TaskEvent(db.Model):
    """Field-level change history for a task (who changed what, from what, to what)."""

    __tablename__ = "task_events"

    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey("tasks.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    field = db.Column(db.String(40), nullable=False)  # "created" or a task field name
    old_value = db.Column(db.String(200), nullable=True)
    new_value = db.Column(db.String(200), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=_now)
    user = db.relationship("User")

    def to_dict(self):
        return {
            "id": self.id,
            "user": self.user.name if self.user else "?",
            "field": self.field,
            "old": self.old_value,
            "new": self.new_value,
            "created_at": _aware(self.created_at).isoformat() if self.created_at else None,
        }
