"""Authentication.

Short-lived JWT access tokens (kept in memory by the client) plus opaque, rotating refresh
tokens stored hashed server-side and delivered in an httpOnly, SameSite=Strict cookie.
Logout really revokes the session; replaying a rotated refresh token revokes them all.
"""
import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import create_access_token, get_jwt_identity, jwt_required

from .extensions import db, limiter
from .mail import send_reset_email
from .models import PasswordReset, RefreshToken, User

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
COOKIE = "atlas_refresh"
REUSE_GRACE = timedelta(seconds=10)  # tolerate two tabs refreshing at the same instant


# ---------- helpers ----------
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)  # SQLite drops tzinfo


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def current_user() -> User | None:
    return db.session.get(User, int(get_jwt_identity()))


def validate_password(password: str, email: str = "") -> str | None:
    if len(password) < 8:
        return "Password must be at least 8 characters"
    if len(password) > 128:
        return "Password must be at most 128 characters"
    if not (re.search(r"[A-Za-z]", password) and re.search(r"\d", password)):
        return "Password must contain at least one letter and one number"
    if email and password.lower() == email.lower():
        return "Password must not be the same as your email"
    return None


def _revoke_all(user_id: int) -> None:
    now = _now()
    for t in RefreshToken.query.filter_by(user_id=user_id, revoked=False).all():
        t.revoked, t.revoked_at = True, now


def _clear_cookie(resp):
    resp.delete_cookie(COOKIE, path="/api/auth")
    return resp


def _session_response(user: User, status: int = 200, **extra):
    """Create a refresh token row, set its cookie, and return a fresh access token."""
    cfg = current_app.config
    raw = secrets.token_urlsafe(48)
    db.session.add(
        RefreshToken(
            user_id=user.id,
            token_hash=_hash(raw),
            expires_at=_now() + timedelta(days=cfg["REFRESH_TOKEN_DAYS"]),
            user_agent=(request.headers.get("User-Agent") or "")[:200],
        )
    )
    db.session.commit()
    resp = jsonify(
        access_token=create_access_token(identity=str(user.id)), user=user.to_dict(), **extra
    )
    resp.status_code = status
    resp.set_cookie(
        COOKIE, raw, max_age=cfg["REFRESH_TOKEN_DAYS"] * 86400, httponly=True,
        samesite="Strict", secure=cfg["COOKIE_SECURE"], path="/api/auth",
    )
    return resp


# ---------- register / login ----------
@bp.post("/register")
@limiter.limit("20/hour")
def register():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    name = (data.get("name") or "").strip()
    password = data.get("password") or ""

    if not EMAIL_RE.match(email):
        return jsonify(error="A valid email is required"), 400
    if not name:
        return jsonify(error="Name is required"), 400
    if err := validate_password(password, email):
        return jsonify(error=err), 400
    if User.query.filter_by(email=email).first():
        return jsonify(error="Email already registered"), 409

    user = User(email=email, name=name[:120])
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return _session_response(user, 201)


@bp.post("/login")
@limiter.limit("10/minute")
def login():
    cfg = current_app.config
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    user = User.query.filter_by(email=email).first()

    if user and user.locked_until and _aware(user.locked_until) > _now():
        return jsonify(error="Too many failed attempts. Try again in a few minutes."), 429

    if not user or not user.check_password(data.get("password") or ""):
        if user:
            user.failed_attempts += 1
            if user.failed_attempts >= cfg["MAX_FAILED_LOGINS"]:
                user.locked_until = _now() + timedelta(minutes=cfg["LOCKOUT_MINUTES"])
                user.failed_attempts = 0
            db.session.commit()
        return jsonify(error="Invalid email or password"), 401

    user.failed_attempts, user.locked_until = 0, None
    return _session_response(user)


# ---------- session lifecycle ----------
@bp.post("/refresh")
@limiter.limit("60/minute")
def refresh():
    raw = request.cookies.get(COOKIE)
    row = RefreshToken.query.filter_by(token_hash=_hash(raw)).first() if raw else None
    if not row:
        return _clear_cookie(jsonify(error="Not signed in")), 401

    if row.revoked:
        # A rotated/revoked token came back: treat as theft and kill every session,
        # unless it was revoked a moment ago (two tabs racing).
        if not row.revoked_at or _now() - _aware(row.revoked_at) > REUSE_GRACE:
            _revoke_all(row.user_id)
            db.session.commit()
        return _clear_cookie(jsonify(error="Session expired")), 401

    if _aware(row.expires_at) <= _now():
        return _clear_cookie(jsonify(error="Session expired")), 401

    user = db.session.get(User, row.user_id)
    row.revoked, row.revoked_at = True, _now()  # rotation: each refresh token works once
    return _session_response(user)


@bp.post("/logout")
def logout():
    raw = request.cookies.get(COOKIE)
    row = RefreshToken.query.filter_by(token_hash=_hash(raw)).first() if raw else None
    if row and not row.revoked:
        row.revoked, row.revoked_at = True, _now()
        db.session.commit()
    return _clear_cookie(jsonify(message="Logged out"))


@bp.post("/logout-all")
@jwt_required()
def logout_all():
    _revoke_all(int(get_jwt_identity()))
    db.session.commit()
    return _clear_cookie(jsonify(message="Logged out everywhere"))


# ---------- profile ----------
@bp.get("/me")
@jwt_required()
def me():
    user = current_user()
    if not user:
        return jsonify(error="User not found"), 404
    return jsonify(user=user.to_dict())


@bp.put("/me")
@jwt_required()
def update_me():
    user = current_user()
    name = ((request.get_json(silent=True) or {}).get("name") or "").strip()
    if not name:
        return jsonify(error="Name is required"), 400
    user.name = name[:120]
    db.session.commit()
    return jsonify(user=user.to_dict())


@bp.post("/password")
@jwt_required()
@limiter.limit("10/hour")
def change_password():
    user = current_user()
    data = request.get_json(silent=True) or {}
    if not user.check_password(data.get("current_password") or ""):
        return jsonify(error="Current password is incorrect"), 403
    if err := validate_password(data.get("new_password") or "", user.email):
        return jsonify(error=err), 400
    user.set_password(data["new_password"])
    _revoke_all(user.id)  # sign out every other device; this one gets a fresh session
    return _session_response(user, message="Password updated")


# ---------- forgot / reset ----------
@bp.post("/forgot")
@limiter.limit("5/hour")
def forgot():
    cfg = current_app.config
    email = ((request.get_json(silent=True) or {}).get("email") or "").strip().lower()
    user = User.query.filter_by(email=email).first()
    body = {"message": "If that account exists, a reset link has been sent."}
    if user:
        PasswordReset.query.filter_by(user_id=user.id, used=False).update({"used": True})
        raw = secrets.token_urlsafe(32)
        db.session.add(
            PasswordReset(
                user_id=user.id, token_hash=_hash(raw),
                expires_at=_now() + timedelta(minutes=cfg["RESET_TOKEN_MINUTES"]),
            )
        )
        db.session.commit()
        send_reset_email(user.email, f"{cfg['APP_URL'].rstrip('/')}/reset?token={raw}")
        if cfg["DEV_RETURN_RESET_TOKEN"]:
            body["dev_reset_token"] = raw
    return jsonify(body)  # identical response whether or not the account exists


@bp.post("/reset")
@limiter.limit("10/hour")
def reset():
    data = request.get_json(silent=True) or {}
    token = data.get("token") or ""
    row = PasswordReset.query.filter_by(token_hash=_hash(token)).first() if token else None
    if not row or row.used or _aware(row.expires_at) <= _now():
        return jsonify(error="This reset link is invalid or has expired"), 400
    user = db.session.get(User, row.user_id)
    if err := validate_password(data.get("new_password") or "", user.email):
        return jsonify(error=err), 400
    user.set_password(data["new_password"])
    user.failed_attempts, user.locked_until = 0, None
    row.used = True
    _revoke_all(user.id)
    db.session.commit()
    return jsonify(message="Password reset. You can now log in.")
