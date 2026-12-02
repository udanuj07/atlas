import pytest

from app import create_app
from app.config import TestConfig
from app.extensions import db


@pytest.fixture()
def client():
    app = create_app(TestConfig)
    with app.app_context():
        db.drop_all()
        db.create_all()
        yield app.test_client()
        db.session.remove()


def register(client, email="a@example.com", name="Ann", password="password123"):
    return client.post("/api/auth/register", json={"email": email, "name": name, "password": password})


def auth(client, **kw):
    token = register(client, **kw).get_json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.get_json()["database"] == "up"


def test_register_login_me(client):
    r = register(client)
    assert r.status_code == 201
    assert register(client).status_code == 409  # duplicate
    r = client.post("/api/auth/login", json={"email": "A@example.com", "password": "password123"})
    assert r.status_code == 200
    h = {"Authorization": f"Bearer {r.get_json()['access_token']}"}
    assert client.get("/api/auth/me", headers=h).get_json()["user"]["email"] == "a@example.com"


def test_register_validation_and_bad_login(client):
    assert register(client, email="nope").status_code == 400
    assert register(client, password="short").status_code == 400
    register(client)
    r = client.post("/api/auth/login", json={"email": "a@example.com", "password": "wrongpass1"})
    assert r.status_code == 401


def test_protected_routes_require_token(client):
    assert client.get("/api/projects").status_code == 401
    assert client.get("/api/projects", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_project_and_task_crud(client):
    h = auth(client)
    p = client.post("/api/projects", json={"name": "Launch", "description": "ship it"}, headers=h)
    assert p.status_code == 201
    pid = p.get_json()["project"]["id"]

    t = client.post(f"/api/projects/{pid}/tasks", json={"title": "Write docs", "priority": "high",
                                                         "due_date": "2000-01-01"}, headers=h)
    assert t.status_code == 201 and t.get_json()["task"]["overdue"] is True
    tid = t.get_json()["task"]["id"]

    r = client.put(f"/api/tasks/{tid}", json={"status": "done"}, headers=h)
    assert r.get_json()["task"]["status"] == "done"
    assert r.get_json()["task"]["overdue"] is False

    assert client.put(f"/api/tasks/{tid}", json={"status": "bogus"}, headers=h).status_code == 400
    assert client.put(f"/api/tasks/{tid}", json={"due_date": "13/13/13"}, headers=h).status_code == 400

    s = client.get("/api/stats", headers=h).get_json()
    assert s["projects"] == 1 and s["done"] == 1

    full = client.get(f"/api/projects/{pid}", headers=h).get_json()["project"]
    assert full["task_count"] == 1 and full["done_count"] == 1

    assert client.delete(f"/api/tasks/{tid}", headers=h).status_code == 204
    assert client.delete(f"/api/projects/{pid}", headers=h).status_code == 204
    assert client.get(f"/api/projects/{pid}", headers=h).status_code == 404


def test_users_cannot_access_each_others_data(client):
    h1 = auth(client, email="one@example.com")
    h2 = auth(client, email="two@example.com")
    pid = client.post("/api/projects", json={"name": "Private"}, headers=h1).get_json()["project"]["id"]
    tid = client.post(f"/api/projects/{pid}/tasks", json={"title": "secret"}, headers=h1).get_json()["task"]["id"]

    assert client.get(f"/api/projects/{pid}", headers=h2).status_code == 404
    assert client.put(f"/api/projects/{pid}", json={"name": "x"}, headers=h2).status_code == 404
    assert client.delete(f"/api/projects/{pid}", headers=h2).status_code == 404
    assert client.post(f"/api/projects/{pid}/tasks", json={"title": "x"}, headers=h2).status_code == 404
    assert client.put(f"/api/tasks/{tid}", json={"status": "done"}, headers=h2).status_code == 404
    assert client.post(f"/api/projects/{pid}/ai/breakdown", json={}, headers=h2).status_code == 404
    assert client.get("/api/projects", headers=h2).get_json()["projects"] == []


def test_ai_breakdown_fallback_preview_and_apply(client):
    h = auth(client)
    pid = client.post("/api/projects", json={"name": "Website redesign"}, headers=h).get_json()["project"]["id"]

    r = client.post(f"/api/projects/{pid}/ai/breakdown", json={}, headers=h)
    assert r.status_code == 200
    body = r.get_json()
    assert body["source"] == "fallback" and len(body["suggestions"]) >= 4
    assert client.get(f"/api/projects/{pid}", headers=h).get_json()["project"]["task_count"] == 0

    r = client.post(f"/api/projects/{pid}/ai/breakdown", json={"apply": True}, headers=h)
    assert r.status_code == 201 and len(r.get_json()["tasks"]) >= 4
    assert client.get(f"/api/projects/{pid}", headers=h).get_json()["project"]["task_count"] >= 4


def test_ai_breakdown_uses_model_output(client, monkeypatch):
    from app import ai

    monkeypatch.setattr(
        ai, "call_llm",
        lambda *a, **k: 'Sure!\n[{"title":"Design schema","description":"d","priority":"high"},'
                        '{"title":"Build API","priority":"nonsense"}]',
    )
    h = auth(client)
    pid = client.post("/api/projects", json={"name": "X"}, headers=h).get_json()["project"]["id"]
    body = client.post(f"/api/projects/{pid}/ai/breakdown", json={}, headers=h).get_json()
    assert body["source"] == "ai"
    assert [t["title"] for t in body["suggestions"]] == ["Design schema", "Build API"]
    assert body["suggestions"][1]["priority"] == "medium"  # invalid value normalised


def test_ai_breakdown_bad_model_output_falls_back(client, monkeypatch):
    from app import ai

    monkeypatch.setattr(ai, "call_llm", lambda *a, **k: "I cannot do that")
    h = auth(client)
    pid = client.post("/api/projects", json={"name": "X"}, headers=h).get_json()["project"]["id"]
    assert client.post(f"/api/projects/{pid}/ai/breakdown", json={}, headers=h).get_json()["source"] == "fallback"


def test_ai_summary(client):
    h = auth(client)
    pid = client.post("/api/projects", json={"name": "Alpha"}, headers=h).get_json()["project"]["id"]
    assert "no tasks" in client.post(f"/api/projects/{pid}/ai/summary", headers=h).get_json()["summary"]
    client.post(f"/api/projects/{pid}/tasks", json={"title": "One", "status": "done"}, headers=h)
    client.post(f"/api/projects/{pid}/tasks", json={"title": "Two", "due_date": "2000-01-01"}, headers=h)
    s = client.post(f"/api/projects/{pid}/ai/summary", headers=h).get_json()
    assert s["source"] == "fallback" and "50%" in s["summary"] and "overdue" in s["summary"]


def test_login_is_rate_limited():
    class RL(TestConfig):
        RATELIMIT_ENABLED = True

    app = create_app(RL)
    with app.app_context():
        c = app.test_client()
        codes = [c.post("/api/auth/login", json={"email": "x@y.io", "password": "nopenope1"}).status_code
                 for _ in range(12)]
    assert codes[0] == 401 and codes[-1] == 429


def test_security_headers_and_project_rename(client):
    r = client.get("/api/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    h = auth(client)
    pid = client.post("/api/projects", json={"name": "Old"}, headers=h).get_json()["project"]["id"]
    r = client.put(f"/api/projects/{pid}", json={"name": "New"}, headers=h)
    assert r.get_json()["project"]["name"] == "New"
    assert client.put(f"/api/projects/{pid}", json={"name": " "}, headers=h).status_code == 400


def _proj_task(client, h):
    pid = client.post("/api/projects", json={"name": "P"}, headers=h).get_json()["project"]["id"]
    tid = client.post(f"/api/projects/{pid}/tasks", json={"title": "T", "tags": "Backend, api,API, ,x1,x2,x3,x4"},
                      headers=h).get_json()["task"]["id"]
    return pid, tid


def test_tags_normalised(client):
    h = auth(client)
    pid, tid = _proj_task(client, h)
    t = client.get(f"/api/projects/{pid}", headers=h).get_json()["project"]["tasks"][0]
    assert t["tags"] == ["backend", "api", "x1", "x2", "x3"]  # lowercased, deduped, max 5


def test_comments_and_isolation(client):
    h1, h2 = auth(client, email="a1@example.com"), auth(client, email="b1@example.com")
    pid, tid = _proj_task(client, h1)
    assert client.post(f"/api/tasks/{tid}/comments", json={"body": " "}, headers=h1).status_code == 400
    c = client.post(f"/api/tasks/{tid}/comments", json={"body": "looks good"}, headers=h1)
    assert c.status_code == 201 and c.get_json()["comment"]["author"] == "Ann"
    assert client.get(f"/api/tasks/{tid}/comments", headers=h2).status_code == 404
    assert client.post(f"/api/tasks/{tid}/comments", json={"body": "hi"}, headers=h2).status_code == 404
    cid = c.get_json()["comment"]["id"]
    assert client.delete(f"/api/comments/{cid}", headers=h2).status_code == 404
    assert len(client.get(f"/api/tasks/{tid}/comments", headers=h1).get_json()["comments"]) == 1
    assert client.delete(f"/api/comments/{cid}", headers=h1).status_code == 204


def test_activity_feed(client):
    h = auth(client)
    pid, tid = _proj_task(client, h)
    client.put(f"/api/tasks/{tid}", json={"status": "done"}, headers=h)
    client.post(f"/api/tasks/{tid}/comments", json={"body": "x"}, headers=h)
    texts = [a["text"] for a in client.get(f"/api/projects/{pid}/activity", headers=h).get_json()["activity"]]
    assert texts[0] == "commented on 'T'"  # newest first
    assert "moved 'T' to done" in texts and "created project 'P'" in texts
    h2 = auth(client, email="z@example.com")
    assert client.get(f"/api/projects/{pid}/activity", headers=h2).status_code == 404


def test_export_csv_json_and_injection(client):
    h = auth(client)
    pid = client.post("/api/projects", json={"name": "My Proj"}, headers=h).get_json()["project"]["id"]
    client.post(f"/api/projects/{pid}/tasks", json={"title": "=HYPERLINK(\"evil\")"}, headers=h)
    r = client.get(f"/api/projects/{pid}/export?format=csv", headers=h)
    assert r.mimetype == "text/csv" and "my-proj.csv" in r.headers["Content-Disposition"]
    assert "'=HYPERLINK" in r.get_data(as_text=True)
    assert client.get(f"/api/projects/{pid}/export?format=json", headers=h).get_json()["project"]["task_count"] == 1
    assert client.get(f"/api/projects/{pid}/export?format=xml", headers=h).status_code == 400


def test_profile_and_password(client):
    h = auth(client)
    assert client.put("/api/auth/me", json={"name": "Bob"}, headers=h).get_json()["user"]["name"] == "Bob"
    assert client.post("/api/auth/password", json={"current_password": "bad", "new_password": "newpassword1"}, headers=h).status_code == 403
    assert client.post("/api/auth/password", json={"current_password": "password123", "new_password": "short"}, headers=h).status_code == 400
    assert client.post("/api/auth/password", json={"current_password": "password123", "new_password": "newpassword1"}, headers=h).status_code == 200
    assert client.post("/api/auth/login", json={"email": "a@example.com", "password": "password123"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "a@example.com", "password": "newpassword1"}).status_code == 200


def test_ai_ask(client, monkeypatch):
    from app import ai

    h = auth(client)
    pid, _ = _proj_task(client, h)
    assert client.post(f"/api/projects/{pid}/ai/ask", json={}, headers=h).status_code == 400
    r = client.post(f"/api/projects/{pid}/ai/ask", json={"question": "what is next?"}, headers=h).get_json()
    assert r["source"] == "fallback" and "Offline" in r["answer"]
    monkeypatch.setattr(ai, "call_llm", lambda *a, **k: "Do T next.")
    assert client.post(f"/api/projects/{pid}/ai/ask", json={"question": "next?"}, headers=h).get_json() == {"source": "ai", "answer": "Do T next."}
