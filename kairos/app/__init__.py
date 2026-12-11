import logging
import os
from flask import Flask, render_template
from flask_login import current_user
from app.extensions import csrf, db, limiter, login_manager, migrate
from config import config_by_name


def create_app(config_name: str | None = None) -> Flask:
    env_name = config_name or os.environ.get("FLASK_ENV", "development")
    app = Flask(__name__)
    app.config.from_object(config_by_name.get(env_name, config_by_name["development"]))

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)

    from app import models  # noqa: F401

    from app.api.v1 import api_v1_bp
    from app.routes.admin import admin_bp
    from app.routes.auth import auth_bp
    from app.routes.duels import duels_bp
    from app.routes.main import main_bp
    from app.routes.predictions import predictions_bp
    from app.routes.social import social_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(predictions_bp)
    app.register_blueprint(duels_bp)
    app.register_blueprint(social_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(api_v1_bp)

    @app.after_request
    def apply_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://cdn.tailwindcss.com https://unpkg.com https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com data:; "
            "img-src 'self' https: data:; "
            "connect-src 'self';"
        )
        if not app.config.get("DEBUG") and not app.config.get("TESTING"):
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains"
            )
        return response

    @app.context_processor
    def inject_global_context():
        unread_notifications = 0
        open_reports_count = 0
        pending_predictions_count = 0
        if current_user.is_authenticated:
            from app.models.social import Notification

            unread_notifications = Notification.query.filter_by(
                user_id=current_user.id, is_read=False
            ).count()
            if current_user.is_staff:
                from app.models.admin import Report
                from app.models.prediction import Prediction

                open_reports_count = Report.query.filter(
                    Report.status.in_(["open", "investigating"])
                ).count()
                pending_predictions_count = Prediction.query.filter_by(
                    status="pending_review", deleted_at=None
                ).count()
        return {
            "unread_notifications_count": unread_notifications,
            "admin_open_reports_count": open_reports_count,
            "admin_pending_predictions_count": pending_predictions_count,
        }

    @app.errorhandler(403)
    def forbidden_error(error):
        return render_template("errors/error.html", code=403, title="Accès refusé"), 403

    @app.errorhandler(404)
    def not_found_error(error):
        return render_template("errors/error.html", code=404, title="Page introuvable"), 404

    @app.errorhandler(429)
    def ratelimit_error(error):
        return render_template("errors/error.html", code=429, title="Trop de requêtes"), 429

    @app.errorhandler(500)
    def internal_error(error):
        db.session.rollback()
        return render_template("errors/error.html", code=500, title="Erreur serveur"), 500

    return app
