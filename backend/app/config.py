import hashlib
import os
from datetime import timedelta

ON_VERCEL = bool(os.getenv("VERCEL"))


def _db_url() -> str:
    # Vercel Postgres / Neon integrations set DATABASE_URL (and POSTGRES_URL variants).
    url = (
        os.getenv("DATABASE_URL")
        or os.getenv("POSTGRES_URL")
        or os.getenv("POSTGRES_URL_NON_POOLING")
        or "sqlite:///atlas.db"
    )
    # Heroku/RDS style URLs sometimes use the deprecated "postgres://" scheme
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url


def _secret(env_name: str, purpose: str, dev_default: str) -> str:
    """Explicit env var wins. Otherwise, with a real (non-SQLite) database configured, derive a stable
    per-deployment secret from the secret database URL so a one-click deploy is not left with a
    publicly-known default key. Set the env var yourself to rotate it independently."""
    explicit = os.getenv(env_name)
    if explicit:
        return explicit
    url = _db_url()
    if not url.startswith("sqlite"):
        return hashlib.sha256(f"atlas|{purpose}|{url}".encode()).hexdigest()
    return dev_default


class Config:
    SECRET_KEY = _secret("SECRET_KEY", "flask", "dev-secret-change-me")
    JWT_SECRET_KEY = _secret("JWT_SECRET_KEY", "jwt", "dev-jwt-secret-change-me-please-32b")
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 300}
    # Serverless functions cannot hold a long-lived connection open, so live push is disabled there
    # and the UI falls back to polling every 5 s.
    LIVE_UPDATES = not (ON_VERCEL or os.getenv("DISABLE_LIVE", "").lower() == "true")
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=float(os.getenv("JWT_EXPIRES_MINUTES", "15")))
    REFRESH_TOKEN_DAYS = int(os.getenv("REFRESH_TOKEN_DAYS", "7"))
    # Set COOKIE_SECURE=true once the site is served over HTTPS.
    COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true" if ON_VERCEL else "false").lower() == "true"
    MAX_FAILED_LOGINS = int(os.getenv("MAX_FAILED_LOGINS", "5"))
    LOCKOUT_MINUTES = int(os.getenv("LOCKOUT_MINUTES", "15"))
    RESET_TOKEN_MINUTES = 60
    # Password reset email. Without SMTP_HOST the link is written to the server log.
    APP_URL = os.getenv(
        "APP_URL",
        "https://" + (os.getenv("VERCEL_PROJECT_PRODUCTION_URL") or os.getenv("VERCEL_URL"))
        if ON_VERCEL and (os.getenv("VERCEL_PROJECT_PRODUCTION_URL") or os.getenv("VERCEL_URL"))
        else "http://localhost:5173",
    )
    SMTP_HOST = os.getenv("SMTP_HOST", "")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    MAIL_FROM = os.getenv("MAIL_FROM", "Atlas <no-reply@localhost>")
    # DEV ONLY: return the reset token in the API response so the flow can be demoed without email.
    DEV_RETURN_RESET_TOKEN = os.getenv("DEV_RETURN_RESET_TOKEN", "false").lower() == "true"
    SQLALCHEMY_DATABASE_URI = _db_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
    if ON_VERCEL and os.getenv("VERCEL_URL"):
        CORS_ORIGINS.append("https://" + os.getenv("VERCEL_URL"))

    # AI integration (Anthropic Messages API). Without a key, Atlas falls back
    # to a deterministic rule-based planner so the app still works offline.
    ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
    AI_MODEL = os.getenv("AI_MODEL", "claude-sonnet-5-5")
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")
    AI_TIMEOUT = int(os.getenv("AI_TIMEOUT", "30"))


class TestConfig(Config):
    TESTING = True
    LIVE_UPDATES = True
    RATELIMIT_ENABLED = False
    DEV_RETURN_RESET_TOKEN = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    ANTHROPIC_API_KEY = ""
