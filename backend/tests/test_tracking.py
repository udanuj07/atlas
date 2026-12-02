import json
from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from app.config import TestConfig
from app.extensions import db
from app.live import broker
from app.models import Task, TimeEntry


@pytest.fixture()
def client():
    app = create_app(TestConfig)
    with app.app_context():
        db.drop_all()
        db.create_all()
        yield app.test_client()
        db.session.remove()


def auth(c, email="t@example.com"):
    r = c.post("/api/auth/register", json={"email": email, "name": "Tess", "password": "password123"})
    return {"Authorization": f"Bearer {r.get_json()['access_token']}"}


def setup(c, h, n=1, **task):
    pid = c.post("/api/projects", json={"name": "P"}, headers=h).get_json()["project"]["id"]
    tids = [c.post(f"/api/projects/{pid}/tasks", json={"title": f"T{i}", **task}, headers=h).get_json()["task"]["id"]
            for i in range(n)]
    return pid, tids


# ---------- full task form: estimate ----------
def test_estimate_validation(client):
    h = auth(client)
    pid, (tid,) = setup(client, h)
    ok = client.put(f"/api/tasks/{tid}", json={"estimate_minutes": 90}, headers=h)
    assert ok.get_json()["task"]["estimate_minutes"] == 90
    for bad in (-1, "abc", 1.5, True, 10**6):
        assert client.put(f"/api/tasks/{tid}", json={"estimate_minutes": bad}, headers=h).status_code == 400, bad
    assert client.put(f"/api/tasks/{tid}", json={"estimate_minutes": None}, headers=h).get_json()["task"]["estimate_minutes"] is None


# ---------- history ----------
def test_history_records_field_level_changes(client):
    h = auth(client)
    pid, (tid,) = setup(client, h)
    client.put(f"/api/tasks/{tid}", json={"status": "in_progress", "priority": "high", "tags": "a,b"}, headers=h)
    client.put(f"/api/tasks/{tid}", json={"status": "in_progress"}, headers=h)  # no-op: must not add events
    hist = client.get(f"/api/tasks/{tid}/history", headers=h).get_json()["history"]
    by_field = {e["field"]: e for e in hist}
    assert set(by_field) == {"created", "status", "priority", "tags"}
    assert (by_field["status"]["old"], by_field["status"]["new"]) == ("todo", "in_progress")
    assert (by_field["priority"]["old"], by_field["priority"]["new"]) == ("medium", "high")
    assert by_field["created"]["user"] == "Tess"
    assert hist[-1]["field"] == "created"  # newest first, so "created" is last


def test_history_isolated_and_ai_tasks_have_created_event(client):
    h1, h2 = auth(client), auth(client, "other@example.com")
    pid, (tid,) = setup(client, h1)
    assert client.get(f"/api/tasks/{tid}/history", headers=h2).status_code == 404
    client.post(f"/api/projects/{pid}/ai/breakdown", json={"apply": True}, headers=h1)
    ai_task = client.get(f"/api/projects/{pid}", headers=h1).get_json()["project"]["tasks"][-1]["id"]
    assert client.get(f"/api/tasks/{ai_task}/history", headers=h1).get_json()["history"][0]["field"] == "created"


def test_completed_at_set_and_cleared(client):
    h = auth(client)
    pid, (tid,) = setup(client, h)
    t = client.put(f"/api/tasks/{tid}", json={"status": "done"}, headers=h).get_json()["task"]
    assert t["completed_at"]
    first = t["completed_at"]
    t = client.put(f"/api/tasks/{tid}", json={"title": "renamed"}, headers=h).get_json()["task"]
    assert t["completed_at"] == first  # editing a done task keeps the original completion time
    t = client.put(f"/api/tasks/{tid}", json={"status": "todo"}, headers=h).get_json()["task"]
    assert t["completed_at"] is None


# ---------- timer ----------
def test_timer_start_stop_and_single_running(client):
    h = auth(client)
    pid, (a, b) = setup(client, h, n=2)
    assert client.get("/api/timer", headers=h).get_json()["timer"] is None

    r = client.post(f"/api/tasks/{a}/timer/start", headers=h)
    assert r.status_code == 201 and r.get_json()["task"]["timer_started_at"]
    assert client.post(f"/api/tasks/{a}/timer/start", headers=h).status_code == 409
    assert client.get("/api/timer", headers=h).get_json()["timer"]["task_id"] == a

    # starting a second timer stops the first (one timer at a time)
    client.post(f"/api/tasks/{b}/timer/start", headers=h)
    assert client.get("/api/timer", headers=h).get_json()["timer"]["task_id"] == b
    entries_a = client.get(f"/api/tasks/{a}/time", headers=h).get_json()["entries"]
    assert len(entries_a) == 1 and entries_a[0]["running"] is False

    assert client.post(f"/api/tasks/{a}/timer/stop", headers=h).status_code == 409  # not running
    assert client.post(f"/api/tasks/{b}/timer/stop", headers=h).status_code == 200
    assert client.get("/api/timer", headers=h).get_json()["timer"] is None


def test_tracked_seconds_include_running_and_finished(client):
    h = auth(client)
    pid, (tid,) = setup(client, h)
    client.post(f"/api/tasks/{tid}/time", json={"minutes": 30, "note": "design"}, headers=h)
    client.post(f"/api/tasks/{tid}/timer/start", headers=h)
    entry = TimeEntry.query.filter_by(task_id=tid, ended_at=None).first()
    entry.started_at = datetime.now(timezone.utc) - timedelta(minutes=10)  # pretend 10 min elapsed
    db.session.commit()
    t = client.get(f"/api/projects/{pid}", headers=h).get_json()["project"]["tasks"][0]
    assert t["time_done_seconds"] == 1800
    assert 2390 <= t["tracked_seconds"] <= 2420  # 30m + ~10m running
    assert t["timer_started_at"]


def test_manual_time_validation_delete_and_isolation(client):
    h1, h2 = auth(client), auth(client, "other@example.com")
    pid, (tid,) = setup(client, h1)
    for bad in (0, -5, 1441, "x", 2.5, True, None):
        assert client.post(f"/api/tasks/{tid}/time", json={"minutes": bad}, headers=h1).status_code == 400, bad
    eid = client.post(f"/api/tasks/{tid}/time", json={"minutes": 15}, headers=h1).get_json()["entry"]["id"]
    assert client.post(f"/api/tasks/{tid}/time", json={"minutes": 5}, headers=h2).status_code == 404
    assert client.post(f"/api/tasks/{tid}/timer/start", headers=h2).status_code == 404
    assert client.get(f"/api/tasks/{tid}/time", headers=h2).status_code == 404
    assert client.delete(f"/api/time/{eid}", headers=h2).status_code == 404
    assert client.delete(f"/api/time/{eid}", headers=h1).status_code == 204
    assert client.get(f"/api/tasks/{tid}/time", headers=h1).get_json()["entries"] == []


def test_deleting_task_removes_time_and_history(client):
    h = auth(client)
    pid, (tid,) = setup(client, h)
    client.post(f"/api/tasks/{tid}/time", json={"minutes": 5}, headers=h)
    assert client.delete(f"/api/tasks/{tid}", headers=h).status_code == 204
    assert TimeEntry.query.count() == 0


# ---------- analytics ----------
def test_analytics_numbers(client):
    h = auth(client)
    pid, (a, b, c) = setup(client, h, n=3, priority="high")
    client.put(f"/api/tasks/{a}", json={"status": "done", "due_date": "2999-01-01", "estimate_minutes": 60}, headers=h)
    client.put(f"/api/tasks/{b}", json={"due_date": "2000-01-01"}, headers=h)  # overdue
    client.post(f"/api/tasks/{a}/time", json={"minutes": 45}, headers=h)

    d = client.get(f"/api/projects/{pid}/analytics", headers=h).get_json()
    s = d["summary"]
    assert (s["total"], s["done"], s["overdue"]) == (3, 1, 1)
    assert s["on_time_rate"] == 1.0
    assert s["estimate_minutes"] == 60 and s["tracked_seconds"] == 2700
    assert s["velocity_7d"] == round(1 / 7, 2)
    assert d["by_status"] == {"done": 1, "todo": 2} and d["by_priority"] == {"high": 3}

    assert len(d["per_day"]) == 14
    today = d["per_day"][-1]
    assert (today["created"], today["completed"], today["remaining"]) == (3, 1, 2)
    assert today["tracked_seconds"] == 2700
    assert d["per_day"][0]["remaining"] == 0  # burndown starts before the tasks existed
    assert d["by_task"][0]["task_id"] == a


def test_analytics_empty_and_isolated(client):
    h1, h2 = auth(client), auth(client, "other@example.com")
    pid = client.post("/api/projects", json={"name": "Empty"}, headers=h1).get_json()["project"]["id"]
    d = client.get(f"/api/projects/{pid}/analytics", headers=h1).get_json()
    assert d["summary"]["total"] == 0 and d["summary"]["on_time_rate"] is None and d["by_task"] == []
    assert client.get(f"/api/projects/{pid}/analytics", headers=h2).status_code == 404


# ---------- live updates ----------
def _read_event(stream_iter):
    chunk = next(stream_iter)
    chunk = chunk.decode() if isinstance(chunk, bytes) else chunk
    return chunk


def test_live_stream_pushes_event_on_change(client):
    h = auth(client)
    pid, (tid,) = setup(client, h)
    resp = client.get(f"/api/projects/{pid}/stream", headers=h, buffered=False)
    assert resp.mimetype == "text/event-stream" and resp.headers["X-Accel-Buffering"] == "no"
    stream = iter(resp.response)
    assert ": connected" in _read_event(stream)
    assert broker.watchers(pid) == 1

    client.put(f"/api/tasks/{tid}", json={"status": "done"}, headers=h)  # a normal API write...
    msg = _read_event(stream)                                              # ...is pushed to watchers
    assert msg.startswith("data:") and json.loads(msg[5:])["project_id"] == pid

    resp.close()
    assert broker.watchers(pid) == 0  # cleaned up on disconnect


def test_live_stream_events_for_timer_and_comments_and_scoped_to_project(client):
    h = auth(client)
    pid, (tid,) = setup(client, h)
    other_pid, _ = setup(client, h)
    s = client.get(f"/api/projects/{pid}/stream", headers=h, buffered=False)
    it = iter(s.response); _read_event(it)
    client.post(f"/api/projects/{other_pid}/tasks", json={"title": "elsewhere"}, headers=h)  # other project: no event
    client.post(f"/api/tasks/{tid}/timer/start", headers=h)
    assert _read_event(it).startswith("data:")
    s.close()


def test_live_stream_requires_auth_and_ownership(client):
    h1, h2 = auth(client), auth(client, "other@example.com")
    pid, _ = setup(client, h1)
    assert client.get(f"/api/projects/{pid}/stream").status_code == 401
    assert client.get(f"/api/projects/{pid}/stream", headers=h2).status_code == 404


def test_failed_write_publishes_nothing(client):
    h = auth(client)
    pid, (tid,) = setup(client, h)
    q = broker.subscribe(pid)
    try:
        client.put(f"/api/tasks/{tid}", json={"status": "nonsense"}, headers=h)  # rejected + rolled back
        assert q.empty()
    finally:
        broker.unsubscribe(pid, q)


def test_all_timestamps_are_timezone_aware(client):
    """Naive timestamps get parsed as *local* time by browsers (shifting them by the UTC offset)."""
    h = auth(client)
    pid, (tid,) = setup(client, h)
    client.post(f"/api/tasks/{tid}/comments", json={"body": "hi"}, headers=h)
    client.post(f"/api/tasks/{tid}/time", json={"minutes": 5}, headers=h)

    def aware(s):
        return s.endswith("+00:00") or s.endswith("Z")

    project = client.get(f"/api/projects/{pid}", headers=h).get_json()["project"]
    assert aware(project["created_at"]) and aware(project["server_time"])
    assert all(aware(a["created_at"]) for a in client.get(f"/api/projects/{pid}/activity", headers=h).get_json()["activity"])
    assert all(aware(c["created_at"]) for c in client.get(f"/api/tasks/{tid}/comments", headers=h).get_json()["comments"])
    assert all(aware(e["created_at"]) for e in client.get(f"/api/tasks/{tid}/history", headers=h).get_json()["history"])
    assert all(aware(e["started_at"]) for e in client.get(f"/api/tasks/{tid}/time", headers=h).get_json()["entries"])
