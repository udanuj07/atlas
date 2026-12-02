import importlib
import os
import sys

import pytest

from app import create_app
from app.config import TestConfig
from app.extensions import db


def reload_config(monkeypatch, **env):
    for k in ("DATABASE_URL", "POSTGRES_URL", "POSTGRES_URL_NON_POOLING", "SECRET_KEY", "JWT_SECRET_KEY", "VERCEL",
              "VERCEL_URL", "COOKIE_SECURE", "DISABLE_LIVE", "VERCEL_PROJECT_PRODUCTION_URL", "APP_URL"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    import app.config as cfg
    return importlib.reload(cfg)


def test_local_dev_defaults(monkeypatch):
    cfg = reload_config(monkeypatch)
    assert cfg.Config.SQLALCHEMY_DATABASE_URI.startswith("sqlite")
    assert cfg.Config.COOKIE_SECURE is False and cfg.Config.LIVE_UPDATES is True


def test_postgres_url_variants_and_scheme_fix(monkeypatch):
    cfg = reload_config(monkeypatch, POSTGRES_URL="postgres://u:p@host/db")
    assert cfg.Config.SQLALCHEMY_DATABASE_URI == "postgresql://u:p@host/db"
    cfg = reload_config(monkeypatch, DATABASE_URL="postgresql://a:b@h/d", POSTGRES_URL="postgresql://x:y@z/w")
    assert cfg.Config.SQLALCHEMY_DATABASE_URI == "postgresql://a:b@h/d"  # DATABASE_URL wins


def test_secrets_derived_from_database_url_when_unset(monkeypatch):
    cfg = reload_config(monkeypatch, DATABASE_URL="postgresql://a:b@h/d")
    c = cfg.Config
    assert len(c.JWT_SECRET_KEY) == 64 and c.JWT_SECRET_KEY != c.SECRET_KEY
    assert "dev" not in c.JWT_SECRET_KEY
    other = reload_config(monkeypatch, DATABASE_URL="postgresql://a:b@h/other").Config
    assert other.JWT_SECRET_KEY != c.JWT_SECRET_KEY  # differs per deployment
    stable = reload_config(monkeypatch, DATABASE_URL="postgresql://a:b@h/d").Config
    assert stable.JWT_SECRET_KEY == c.JWT_SECRET_KEY  # stable across cold starts


def test_explicit_secret_wins(monkeypatch):
    cfg = reload_config(monkeypatch, DATABASE_URL="postgresql://a:b@h/d", JWT_SECRET_KEY="my-own-secret-value-123456789012")
    assert cfg.Config.JWT_SECRET_KEY == "my-own-secret-value-123456789012"


def test_vercel_environment(monkeypatch):
    cfg = reload_config(monkeypatch, VERCEL="1", VERCEL_URL="atlas-abc.vercel.app",
                        VERCEL_PROJECT_PRODUCTION_URL="atlas.vercel.app")
    c = cfg.Config
    assert c.COOKIE_SECURE is True and c.LIVE_UPDATES is False
    assert c.APP_URL == "https://atlas.vercel.app"
    assert "https://atlas-abc.vercel.app" in c.CORS_ORIGINS


@pytest.fixture()
def client():
    reload_config(__import__("pytest").MonkeyPatch())  # restore normal config module state
    app = create_app(TestConfig)
    with app.app_context():
        db.drop_all()
        db.create_all()
        yield app.test_client()
        db.session.remove()


def test_stream_returns_501_when_live_disabled(client):
    class NoLive(TestConfig):
        LIVE_UPDATES = False

    app = create_app(NoLive)
    with app.app_context():
        db.create_all()
        c = app.test_client()
        tok = c.post("/api/auth/register", json={"email": "s@example.com", "name": "S", "password": "password123"}).get_json()["access_token"]
        h = {"Authorization": f"Bearer {tok}"}
        pid = c.post("/api/projects", json={"name": "P"}, headers=h).get_json()["project"]["id"]
        assert c.get(f"/api/projects/{pid}/stream", headers=h).status_code == 501


def test_vercel_entrypoint_serves_api(monkeypatch, tmp_path):
    """api/index.py is what Vercel imports: it must expose a working WSGI `app`."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/v.db")
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    monkeypatch.syspath_prepend(root)
    for m in [m for m in sys.modules if m == "api" or m.startswith("api.")]:
        del sys.modules[m]
    spec = importlib.util.spec_from_file_location("vercel_entry", os.path.join(root, "api", "index.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    r = mod.app.test_client().get("/api/health")
    assert r.status_code == 200 and r.get_json()["status"] == "ok"
