from datetime import timedelta
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import desc, func
from app.extensions import db
from app.models import utcnow
from app.models.economy import PointTransaction
from app.models.news_ai import NewsArticle
from app.models.prediction import Prediction, PredictionCategory, PredictionVote
from app.models.social import Duel
from app.services.economy_service import EconomyError, claim_daily_bonus
from app.services.social_service import get_friend_ids, get_leaderboard

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    featured_predictions = (
        Prediction.query.filter_by(status="open", deleted_at=None)
        .order_by(desc(Prediction.is_featured), desc(Prediction.participants_count))
        .limit(6)
        .all()
    )
    ai_predictions = (
        Prediction.query.filter_by(
            status="open", is_ai_generated=True, deleted_at=None
        )
        .order_by(desc(Prediction.created_at))
        .limit(4)
        .all()
    )
    categories = PredictionCategory.query.filter_by(is_active=True).order_by(
        PredictionCategory.display_order
    ).all()
    return render_template(
        "main/index.html",
        featured_predictions=featured_predictions,
        ai_predictions=ai_predictions,
        categories=categories,
    )


@main_bp.route("/dashboard")
@login_required
def dashboard():
    profile = current_user.profile
    seven_days_ago = utcnow() - timedelta(days=7)

    weekly_points = (
        db.session.query(func.coalesce(func.sum(PointTransaction.amount), 0))
        .filter(
            PointTransaction.user_id == current_user.id,
            PointTransaction.created_at >= seven_days_ago,
            PointTransaction.amount > 0,
            PointTransaction.transaction_type != "welcome_bonus",
        )
        .scalar()
    )

    general_board = get_leaderboard(board_type="general", limit=200)
    personal_rank = next(
        (item["rank"] for item in general_board if item["user_id"] == current_user.id),
        None,
    )

    recent_votes = (
        PredictionVote.query.filter_by(user_id=current_user.id)
        .order_by(desc(PredictionVote.created_at))
        .limit(5)
        .all()
    )

    active_duels = (
        Duel.query.filter(
            Duel.status.in_(["pending", "accepted"]),
            (Duel.challenger_id == current_user.id) | (Duel.opponent_id == current_user.id),
        )
        .order_by(desc(Duel.created_at))
        .limit(4)
        .all()
    )

    friend_ids = get_friend_ids(current_user.id)
    friends_activity = []
    if friend_ids:
        friends_activity = (
            PredictionVote.query.filter(PredictionVote.user_id.in_(friend_ids))
            .order_by(desc(PredictionVote.created_at))
            .limit(6)
            .all()
        )

    trending_predictions = (
        Prediction.query.filter_by(status="open", deleted_at=None)
        .order_by(desc(Prediction.participants_count), desc(Prediction.total_pool))
        .limit(6)
        .all()
    )

    ai_latest_predictions = (
        Prediction.query.filter_by(
            status="open", is_ai_generated=True, deleted_at=None
        )
        .order_by(desc(Prediction.created_at))
        .limit(4)
        .all()
    )

    transactions = (
        PointTransaction.query.filter_by(user_id=current_user.id)
        .order_by(desc(PointTransaction.created_at))
        .limit(8)
        .all()
    )

    return render_template(
        "main/dashboard.html",
        profile=profile,
        weekly_points=int(weekly_points or 0),
        personal_rank=personal_rank,
        recent_votes=recent_votes,
        active_duels=active_duels,
        friends_activity=friends_activity,
        trending_predictions=trending_predictions,
        ai_latest_predictions=ai_latest_predictions,
        transactions=transactions,
    )


@main_bp.route("/daily-bonus", methods=["POST"])
@login_required
def claim_daily():
    try:
        bonus = claim_daily_bonus(current_user.id)
        flash(f"Bonus quotidien réclamé : +{bonus} points virtuels ajoutés !", "success")
    except EconomyError as exc:
        flash(str(exc), "warning")
    return redirect(url_for("main.dashboard"))


@main_bp.route("/leaderboards")
def leaderboards():
    board_type = request.args.get("type", "general")
    category_slug = request.args.get("category")
    uid = current_user.id if current_user.is_authenticated else None

    entries = get_leaderboard(
        board_type=board_type,
        user_id=uid,
        category_slug=category_slug,
        limit=50,
    )
    categories = PredictionCategory.query.filter_by(is_active=True).all()
    return render_template(
        "main/leaderboards.html",
        entries=entries,
        board_type=board_type,
        category_slug=category_slug,
        categories=categories,
    )


@main_bp.route("/news")
def news_hub():
    category_slug = request.args.get("category")
    search_q = request.args.get("q", "").strip()
    page = request.args.get("page", 1, type=int)

    query = NewsArticle.query
    if category_slug:
        query = query.filter(NewsArticle.category.has(slug=category_slug))
    if search_q:
        query = query.filter(NewsArticle.title.ilike(f"%{search_q}%"))

    pagination = query.order_by(desc(NewsArticle.published_at)).paginate(
        page=page, per_page=12, error_out=False
    )
    categories = PredictionCategory.query.filter_by(is_active=True).all()
    return render_template(
        "main/news.html",
        pagination=pagination,
        categories=categories,
        category_slug=category_slug,
        search_q=search_q,
    )
