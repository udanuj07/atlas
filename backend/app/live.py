"""Real-time updates over Server-Sent Events.

Any committed change to a project's tasks / time entries / activity publishes a tiny
"changed" event to everyone watching that project; clients then refetch. The event carries
no data, so nothing sensitive is pushed and the normal ownership checks still apply.

Broker is in-process: run gunicorn with ONE worker process and several threads (see Dockerfile).
For multiple processes, swap Broker for Redis pub/sub.
"""
import json
import queue
import threading
import time
from collections import defaultdict

from flask import Blueprint, Response, current_app, jsonify
from flask_jwt_extended import jwt_required
from sqlalchemy import event
from sqlalchemy.orm import Session

from .models import Activity, Project, Task, TimeEntry
from .projects import get_owned_project

bp = Blueprint("live", __name__, url_prefix="/api")


class Broker:
    def __init__(self):
        self._subs = defaultdict(set)
        self._lock = threading.Lock()

    def subscribe(self, project_id: int) -> queue.Queue:
        q = queue.Queue(maxsize=100)
        with self._lock:
            self._subs[project_id].add(q)
        return q

    def unsubscribe(self, project_id: int, q: queue.Queue) -> None:
        with self._lock:
            self._subs[project_id].discard(q)
            if not self._subs[project_id]:
                del self._subs[project_id]

    def publish(self, project_id: int, payload: dict) -> None:
        with self._lock:
            targets = list(self._subs.get(project_id, ()))
        for q in targets:
            try:
                q.put_nowait(payload)
            except queue.Full:  # slow client: it will resync on its next event / reconnect
                pass

    def watchers(self, project_id: int) -> int:
        with self._lock:
            return len(self._subs.get(project_id, ()))


broker = Broker()


# ---- publish automatically after any commit that touched a project ----
@event.listens_for(Session, "before_flush")
def _collect_projects(session, flush_context, instances):
    pids = session.info.setdefault("live_pids", set())
    for obj in (*session.new, *session.dirty, *session.deleted):
        if isinstance(obj, (Task, Activity, TimeEntry)):
            pid = obj.project_id
        elif isinstance(obj, Project):
            pid = obj.id
        else:
            continue
        if pid:
            pids.add(pid)


@event.listens_for(Session, "after_commit")
def _publish_after_commit(session):
    for pid in session.info.pop("live_pids", set()):
        broker.publish(pid, {"type": "changed", "project_id": pid, "ts": time.time()})


@event.listens_for(Session, "after_soft_rollback")
def _discard_on_rollback(session, previous_transaction):
    session.info.pop("live_pids", None)


def _stream(project_id: int, q: queue.Queue):
    try:
        yield ": connected\n\n"
        while True:
            try:
                payload = q.get(timeout=15)
                yield f"data: {json.dumps(payload)}\n\n"
            except queue.Empty:
                yield ": keepalive\n\n"  # keeps proxies from closing an idle connection
    finally:
        broker.unsubscribe(project_id, q)


@bp.get("/projects/<int:project_id>/stream")
@jwt_required()
def stream(project_id):
    if not current_app.config["LIVE_UPDATES"]:
        return jsonify(error="Live updates are disabled on this deployment"), 501
    if not get_owned_project(project_id):
        return jsonify(error="Project not found"), 404
    q = broker.subscribe(project_id)  # subscribe now so no event is missed before first read
    return Response(
        _stream(project_id, q),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
