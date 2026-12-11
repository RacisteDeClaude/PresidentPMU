from flask import Blueprint, current_app, jsonify, request
from flask_login import current_user, login_required
from sqlalchemy import desc, text
from app.extensions import csrf, db, limiter
from app.models import utcnow
from app.models.economy import PointTransaction
from app.models.prediction import Prediction
from app.models.social import Notification
from app.services.admin_service import AdminError, create_report, get_admin_chart_metrics
from app.services.social_service import SocialError, toggle_like
from app.utils.security import staff_required

api_v1_bp = Blueprint("api_v1", __name__, url_prefix="/api/v1")
csrf.exempt(api_v1_bp)


@api_v1_bp.route("/health", methods=["GET"])
def health_check():
    db_ok = True
    try:
        db.session.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    redis_status = "skipped"
    if not current_app.config.get("TESTING"):
        redis_url = current_app.config.get("REDIS_URL", "")
        if redis_url.startswith("redis://"):
            try:
                import redis as redis_lib

                r = redis_lib.from_url(redis_url, socket_connect_timeout=1)
                r.ping()
                redis_status = "ok"
            except Exception:
                redis_status = "degraded"

    overall = "ok" if db_ok else "error"
    code = 200 if db_ok else 503
    return (
        jsonify(
            {
                "status": overall,
                "service": "KAIROS API v1",
                "version": "1.9.0",
                "checks": {"database": "ok" if db_ok else "error", "redis": redis_status},
                "timestamp": utcnow().isoformat() + "Z",
            }
        ),
        code,
    )


@api_v1_bp.route("/predictions", methods=["GET"])
@limiter.limit("120 per minute")
def list_predictions():
    q = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    query = Prediction.query.filter_by(status="open", deleted_at=None)
    if q:
        query = query.filter(Prediction.title.ilike(f"%{q}%"))
    if category:
        query = query.filter(Prediction.category.has(slug=category))

    items = query.order_by(desc(Prediction.participants_count)).limit(20).all()
    return jsonify(
        {
            "count": len(items),
            "predictions": [
                {
                    "id": p.id,
                    "slug": p.slug,
                    "title": p.title,
                    "category": p.category.name if p.category else None,
                    "is_ai_generated": p.is_ai_generated,
                    "total_pool": p.total_pool,
                    "participants_count": p.participants_count,
                    "closes_at": p.closes_at.isoformat(),
                    "options": [
                        {
                            "id": o.id,
                            "label": o.label,
                            "probability_pct": o.probability_pct,
                            "multiplier": o.implied_multiplier,
                        }
                        for o in p.options
                    ],
                }
                for p in items
            ],
        }
    )


@api_v1_bp.route("/predictions/<int:prediction_id>/chart", methods=["GET"])
def prediction_chart_data(prediction_id: int):
    pred = Prediction.query.filter_by(id=prediction_id, deleted_at=None).first_or_404()
    return jsonify(
        {
            "prediction_id": pred.id,
            "labels": [o.label for o in pred.options],
            "probabilities": [o.probability_pct for o in pred.options],
            "stakes": [int(o.total_staked) for o in pred.options],
            "votes": [int(o.votes_count) for o in pred.options],
            "total_pool": int(pred.total_pool),
        }
    )


@api_v1_bp.route("/dashboard/analytics", methods=["GET"])
@login_required
def dashboard_analytics():
    txs = (
        PointTransaction.query.filter_by(user_id=current_user.id)
        .order_by(PointTransaction.created_at.asc())
        .limit(25)
        .all()
    )
    labels = [t.created_at.strftime("%d/%m %H:%M") for t in txs]
    balances = [int(t.balance_after) for t in txs]
    deltas = [int(t.amount) for t in txs]

    return jsonify(
        {
            "labels": labels,
            "balances": balances,
            "deltas": deltas,
            "current_balance": int(current_user.profile.points_balance),
            "win_rate": current_user.profile.win_rate,
        }
    )


@api_v1_bp.route("/likes/toggle", methods=["POST"])
@login_required
@limiter.limit("60 per minute")
def api_toggle_like():
    data = request.get_json(silent=True) or {}
    target_type = data.get("target_type", "prediction")
    target_id = data.get("target_id")
    if not target_id:
        return jsonify({"error": "target_id requis"}), 400
    try:
        liked, count = toggle_like(current_user.id, target_type, int(target_id))
        return jsonify({"liked": liked, "likes_count": count})
    except SocialError as exc:
        return jsonify({"error": str(exc)}), 400


@api_v1_bp.route("/reports", methods=["POST"])
@login_required
@limiter.limit("10 per hour")
def api_create_report():
    data = request.get_json(silent=True) or {}
    target_type = data.get("target_type", "prediction")
    target_id = data.get("target_id")
    reason = data.get("reason", "")
    details = data.get("details", "")
    if not target_id:
        return jsonify({"error": "target_id requis"}), 400
    try:
        report = create_report(
            reporter_id=current_user.id,
            target_type=target_type,
            target_id=int(target_id),
            reason=reason,
            details=details,
        )
        return jsonify({"id": report.id, "status": report.status}), 201
    except AdminError as exc:
        return jsonify({"error": str(exc)}), 400


@api_v1_bp.route("/notifications/unread-count", methods=["GET"])
@login_required
def unread_notifications_count():
    count = Notification.query.filter_by(
        user_id=current_user.id, is_read=False
    ).count()
    return jsonify({"unread_count": count})


@api_v1_bp.route("/admin/metrics", methods=["GET"])
@login_required
@staff_required
def api_admin_metrics():
    return jsonify(get_admin_chart_metrics())
