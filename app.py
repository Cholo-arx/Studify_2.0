"""
Studify – Backend API Server Entry Point (Python / Flask + SQLite)

Application factory that wires together configuration, database setup, CORS,
health/frontend routes, and modular Blueprints from the backend/ package.

Setup:
    pip install flask flask-cors
    python app.py

Production (Render / Gunicorn):
    gunicorn app:app

Serves API on http://localhost:3000/api
Also serves studify.html from the project root directory when present.
"""

from datetime import datetime, timezone
import os
from flask import Flask, jsonify, request, send_from_directory

from backend.backend_configuration_defaults import BASE_DIR, FRONTEND_FILE, MAX_CONTENT_LENGTH, PORT
from backend.database_connection_schema import init_app as init_db_app, init_db
from backend.security_validation import apply_security_headers, api_limiter, auth_limiter
from backend.auth_routes_blueprint import auth_bp
from backend.chats_routes_blueprint import chats_bp
from backend.courses_routes_blueprint import courses_bp, terms_bp
from backend.data_structures_routes_blueprint import ds_bp
from backend.materials_routes_blueprint import materials_bp
from backend.multiplayer_chat_routes_blueprint import social_bp
from backend.state_profile_routes_blueprint import state_bp
from backend.study_group_routes_blueprint import study_bp
from backend.tasks_routes_blueprint import activity_bp, tasks_bp


def _frontend_exists() -> bool:
    """Return True when the local studify.html file is present next to app.py."""
    return os.path.isfile(os.path.join(BASE_DIR, FRONTEND_FILE))


def configure_cors(flask_app: Flask) -> None:
    """Restrict CORS to ALLOWED_ORIGINS env var (defaulting to local dev origins)."""
    raw_origins = os.environ.get(
        "ALLOWED_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173",
    )
    allowed_origins = [o.strip() for o in raw_origins.split(",") if o.strip()]

    try:
        from flask_cors import CORS
        CORS(flask_app, origins=allowed_origins, supports_credentials=True)
    except ImportError:
        @flask_app.after_request
        def add_cors_headers(response):
            origin = request.headers.get("Origin", "")
            if origin in allowed_origins:
                response.headers["Access-Control-Allow-Origin"] = origin
                response.headers["Vary"] = "Origin"
            response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
            return response


def configure_security(flask_app: Flask) -> None:
    """Attach rate limiting, security headers, and clean JSON error handlers."""
    @flask_app.before_request
    def enforce_rate_limit():
        if not request.path.startswith("/api/"):
            return None
        if request.method == "OPTIONS":
            return None
        client_ip = request.headers.get("X-Forwarded-For", request.remote_addr or "unknown").split(",")[0].strip()
        is_auth = request.path.startswith("/api/auth/")
        limiter = auth_limiter if is_auth else api_limiter
        bucket = f"{'auth' if is_auth else 'api'}:{client_ip}"
        allowed, retry_after = limiter.allow(bucket)
        if not allowed:
            resp = jsonify({"error": "Too many requests. Please slow down.", "retryAfter": retry_after})
            resp.status_code = 429
            resp.headers["Retry-After"] = str(retry_after)
            return resp
        return None

    @flask_app.after_request
    def set_headers(response):
        return apply_security_headers(response)

    @flask_app.errorhandler(404)
    def not_found(_err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Endpoint not found."}), 404
        if request.path == "/favicon.ico":
            return "", 204
        if _frontend_exists():
            return send_from_directory(BASE_DIR, FRONTEND_FILE), 200
        return jsonify({"error": "Not found."}), 404

    @flask_app.errorhandler(413)
    def payload_too_large(_err):
        return jsonify({"error": "Payload exceeds the 5 MB limit."}), 413

    @flask_app.errorhandler(500)
    def internal_error(_err):
        return jsonify({"error": "An unexpected server error occurred."}), 500


def create_app() -> Flask:
    """Create and configure the Flask application instance."""
    flask_app = Flask(__name__, static_folder=BASE_DIR, static_url_path="")
    flask_app.config["MAX_CONTENT_LENGTH"] = MAX_CONTENT_LENGTH
    flask_app.url_map.strict_slashes = False

    configure_cors(flask_app)
    configure_security(flask_app)
    init_db_app(flask_app)
    init_db()  # Ensures tables exist under both `python app.py` and `gunicorn app:app`

    # Register modular Blueprints
    flask_app.register_blueprint(auth_bp)
    flask_app.register_blueprint(state_bp)
    flask_app.register_blueprint(terms_bp)
    flask_app.register_blueprint(courses_bp)
    flask_app.register_blueprint(tasks_bp)
    flask_app.register_blueprint(activity_bp)
    flask_app.register_blueprint(chats_bp)
    flask_app.register_blueprint(ds_bp)
    flask_app.register_blueprint(materials_bp)
    flask_app.register_blueprint(social_bp)
    flask_app.register_blueprint(study_bp)

    @flask_app.get("/")
    def serve_index():
        """Serve the Studify frontend if present, otherwise return API status."""
        if _frontend_exists():
            return send_from_directory(BASE_DIR, FRONTEND_FILE)
        return jsonify(
            {
                "status": "ok",
                "service": "studify-backend-python",
                "message": "Studify API is running. Use /api/health to check health.",
            }
        )

    @flask_app.get("/api/health")
    def health():
        """Return backend health status."""
        return jsonify(
            {
                "status": "ok",
                "service": "studify-backend-python",
                "time": datetime.now(timezone.utc).isoformat(),
            }
        )

    return flask_app


# Exposed module-level app instance for Gunicorn (`gunicorn app:app`)
app = create_app()


if __name__ == "__main__":
    print(f"Studify Python backend running at http://localhost:{PORT}")
    print(f"Health check: http://localhost:{PORT}/api/health")
    app.run(host="0.0.0.0", port=PORT, debug=True)