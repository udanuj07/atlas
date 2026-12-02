from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from app.config import TestConfig
from app.extensions import db
from app.models import RefreshToken, User

PW = "password123"


@pytest.fixture()
def client():
    app = create_app(TestConfig)
    with app.app_context():
        db.drop_all()
        db.create_all()
        yield app.test_client()
        db.session.remove()


def reg(c, email="u@example.com", pw=PW):
    return c.post("/api/auth/register", json={"email": email, "name": "U", "password": pw})


def login(c, email="u@example.com", pw=PW):
    return c.post("/api/auth/login", json={"email": email, "password": pw})


def test_password_policy(client):
    for bad in ["short1", "onlyletters", "12345678", "u@example.com"]:
        assert reg(client, pw=bad).status_code == 400, bad
    assert reg(client).status_code == 201


def test_refresh_cookie_flags_and_no_token_in_body(client):
    r = reg(client)
    cookie = r.headers["Set-Cookie"]
    assert "atlas_refresh=" in cookie and "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert "Path=/api/auth" in cookie
    assert "refresh_token" not in r.get_json()  # never exposed to JS


def test_refresh_issues_new_access_token_and_rotates(client):
    reg(client)
    first = client.get_cookie("atlas_refresh", path="/api/auth").value
    r = client.post("/api/auth/refresh")
    assert r.status_code == 200 and r.get_json()["user"]["email"] == "u@example.com"
    h = {"Authorization": f"Bearer {r.get_json()['access_token']}"}
    assert client.get("/api/auth/me", headers=h).status_code == 200
    assert client.get_cookie("atlas_refresh", path="/api/auth").value != first  # rotated


def test_refresh_without_cookie_is_401(client):
    assert client.post("/api/auth/refresh").status_code == 401


def test_replaying_rotated_token_revokes_all_sessions(client):
    reg(client)
    stolen = client.get_cookie("atlas_refresh", path="/api/auth").value
    client.post("/api/auth/refresh")  # legit rotation; `stolen` is now revoked
    legit = client.get_cookie("atlas_refresh", path="/api/auth").value
    # age the revocation past the race-tolerance window
    for t in RefreshToken.query.filter_by(revoked=True).all():
        t.revoked_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db.session.commit()
    client.set_cookie("atlas_refresh", stolen, path="/api/auth")
    assert client.post("/api/auth/refresh").status_code == 401  # attacker replay detected
    client.set_cookie("atlas_refresh", legit, path="/api/auth")
    assert client.post("/api/auth/refresh").status_code == 401  # ...and the real session is killed too


def test_immediate_double_refresh_does_not_nuke_session(client):
    reg(client)
    old = client.get_cookie("atlas_refresh", path="/api/auth").value
    client.post("/api/auth/refresh")
    good = client.get_cookie("atlas_refresh", path="/api/auth").value
    client.set_cookie("atlas_refresh", old, path="/api/auth")  # second tab, same instant
    assert client.post("/api/auth/refresh").status_code == 401
    client.set_cookie("atlas_refresh", good, path="/api/auth")
    assert client.post("/api/auth/refresh").status_code == 200  # grace window: no family wipe


def test_logout_revokes_refresh_token(client):
    reg(client)
    cookie = client.get_cookie("atlas_refresh", path="/api/auth").value
    assert client.post("/api/auth/logout").status_code == 200
    client.set_cookie("atlas_refresh", cookie, path="/api/auth")
    assert client.post("/api/auth/refresh").status_code == 401


def test_logout_all_signs_out_other_devices(client):
    reg(client)
    token = login(client).get_json()["access_token"]
    other = client.get_cookie("atlas_refresh", path="/api/auth").value
    r = client.post("/api/auth/logout-all", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    client.set_cookie("atlas_refresh", other, path="/api/auth")
    assert client.post("/api/auth/refresh").status_code == 401


def test_expired_refresh_token_rejected(client):
    reg(client)
    for t in RefreshToken.query.all():
        t.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.session.commit()
    assert client.post("/api/auth/refresh").status_code == 401


def test_account_lockout_after_repeated_failures(client):
    reg(client)
    for _ in range(5):
        assert login(client, pw="wrongpass1").status_code == 401
    assert login(client).status_code == 429  # even the correct password is refused while locked
    u = User.query.filter_by(email="u@example.com").first()
    u.locked_until = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.session.commit()
    assert login(client).status_code == 200  # lock expires


def test_successful_login_resets_failure_counter(client):
    reg(client)
    for _ in range(4):
        login(client, pw="wrongpass1")
    assert login(client).status_code == 200
    for _ in range(4):
        login(client, pw="wrongpass1")
    assert login(client).status_code == 200  # counter restarted, so still not locked


def test_unknown_email_login_is_generic_401(client):
    assert login(client, email="ghost@example.com").status_code == 401


def test_forgot_and_reset_flow(client):
    reg(client)
    body = client.post("/api/auth/forgot", json={"email": "u@example.com"}).get_json()
    token = body["dev_reset_token"]
    # unknown email: same message, no token, no error
    ghost = client.post("/api/auth/forgot", json={"email": "nobody@example.com"}).get_json()
    assert ghost["message"] == body["message"] and "dev_reset_token" not in ghost

    assert client.post("/api/auth/reset", json={"token": "bogus", "new_password": "newpass123"}).status_code == 400
    assert client.post("/api/auth/reset", json={"token": token, "new_password": "weak"}).status_code == 400
    assert client.post("/api/auth/reset", json={"token": token, "new_password": "newpass123"}).status_code == 200
    assert client.post("/api/auth/reset", json={"token": token, "new_password": "other1234"}).status_code == 400  # single use
    assert login(client).status_code == 401
    assert login(client, pw="newpass123").status_code == 200


def test_reset_token_expires_and_newer_request_supersedes_older(client):
    from app.models import PasswordReset

    reg(client)
    t1 = client.post("/api/auth/forgot", json={"email": "u@example.com"}).get_json()["dev_reset_token"]
    t2 = client.post("/api/auth/forgot", json={"email": "u@example.com"}).get_json()["dev_reset_token"]
    assert client.post("/api/auth/reset", json={"token": t1, "new_password": "newpass123"}).status_code == 400
    for r in PasswordReset.query.all():
        r.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.session.commit()
    assert client.post("/api/auth/reset", json={"token": t2, "new_password": "newpass123"}).status_code == 400


def test_reset_revokes_sessions_and_clears_lock(client):
    reg(client)
    old_cookie = client.get_cookie("atlas_refresh", path="/api/auth").value
    for _ in range(5):
        login(client, pw="wrongpass1")
    token = client.post("/api/auth/forgot", json={"email": "u@example.com"}).get_json()["dev_reset_token"]
    client.post("/api/auth/reset", json={"token": token, "new_password": "newpass123"})
    client.set_cookie("atlas_refresh", old_cookie, path="/api/auth")
    assert client.post("/api/auth/refresh").status_code == 401  # old session dead
    assert login(client, pw="newpass123").status_code == 200    # lock cleared


def test_password_change_revokes_other_sessions_but_keeps_this_one(client):
    reg(client)
    other = client.get_cookie("atlas_refresh", path="/api/auth").value
    token = login(client).get_json()["access_token"]
    r = client.post("/api/auth/password", headers={"Authorization": f"Bearer {token}"},
                    json={"current_password": PW, "new_password": "newpass123"})
    assert r.status_code == 200 and r.get_json()["access_token"]
    assert client.post("/api/auth/refresh").status_code == 200  # current device continues
    client.set_cookie("atlas_refresh", other, path="/api/auth")
    assert client.post("/api/auth/refresh").status_code == 401  # other device signed out
