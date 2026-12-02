from flask import Flask, jsonify
from sqlalchemy import text

from .config import Config
from .extensions import cors, db, jwt, limiter, migrate


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    limiter.init_app(app)
    cors.init_app(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}},
                  supports_credentials=True)

    from . import ai, auth, extras, live, projects, timetrack

    app.register_blueprint(auth.bp)
    app.register_blueprint(projects.bp)
    app.register_blueprint(ai.bp)
    app.register_blueprint(extras.bp)
    app.register_blueprint(timetrack.bp)
    app.register_blueprint(live.bp)

    @app.get("/api/health")
    def health():
        try:
            db.session.execute(text("SELECT 1"))
            return jsonify(status="ok", database="up")
        except Exception:  # noqa: BLE001
            return jsonify(status="degraded", database="down"), 503

    @app.errorhandler(429)
    def _429(e):
        return jsonify(error="Too many requests, slow down"), 429

    @app.after_request
    def _security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        return resp

    @jwt.unauthorized_loader
    def _missing(reason):
        return jsonify(error="Authentication required"), 401

    @jwt.invalid_token_loader
    def _invalid(reason):
        return jsonify(error="Invalid token"), 401

    @jwt.expired_token_loader
    def _expired(header, payload):
        return jsonify(error="Token expired"), 401

    @app.errorhandler(404)
    def _404(e):
        return jsonify(error="Not found"), 404

    @app.errorhandler(500)
    def _500(e):
        return jsonify(error="Internal server error"), 500

    with app.app_context():
        try:
            db.create_all()  # fine for this scope; Flask-Migrate is wired for real migrations
        except Exception:  # noqa: BLE001  two cold starts racing to create tables: the loser can ignore it
            db.session.rollback()

    return app
