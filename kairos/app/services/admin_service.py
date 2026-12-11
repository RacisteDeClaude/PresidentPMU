from datetime import timedelta
from sqlalchemy import func
from app.extensions import db
from app.models import utcnow
from app.models.admin import AdminLog, Report
from app.models.economy import PointTransaction
from app.models.news_ai import AIEngineConfig, AIGenerationLog, NewsArticle, NewsSource
from app.models.prediction import Prediction, PredictionCategory, PredictionVote
from app.models.social import Comment, Duel, Notification
from app.models.user import User
from app.services.economy_service import credit_points, debit_points
from app.utils.security import log_admin_action, sanitize_text


class AdminError(Exception):
    pass


def get_platform_kpis() -> dict:
    now = utcnow()
    day_ago = now - timedelta(hours=24)

    total_users = User.query.filter(User.deleted_at.is_(None)).count()
    new_users_24h = User.query.filter(
        User.deleted_at.is_(None), User.created_at >= day_ago
    ).count()
    banned_users = User.query.filter(
        User.deleted_at.is_(None), User.is_banned.is_(True)
    ).count()

    open_predictions = Prediction.query.filter_by(status="open", deleted_at=None).count()
    pending_review_predictions = Prediction.query.filter_by(
        status="pending_review", deleted_at=None
    ).count()
    closed_awaiting_resolution = Prediction.query.filter_by(
        status="closed", deleted_at=None
    ).count()
    resolved_predictions = Prediction.query.filter_by(
        status="resolved", deleted_at=None
    ).count()
    ai_predictions_count = Prediction.query.filter_by(
        is_ai_generated=True, deleted_at=None
    ).count()

    total_votes = PredictionVote.query.count()
    total_volume = (
        db.session.query(func.coalesce(func.sum(Prediction.total_pool), 0))
        .filter(Prediction.deleted_at.is_(None))
        .scalar()
    )
    active_duels = Duel.query.filter(Duel.status.in_(["pending", "accepted"])).count()
    open_reports = Report.query.filter(
        Report.status.in_(["open", "investigating"])
    ).count()
    active_sources = NewsSource.query.filter_by(is_active=True).count()
    total_articles = NewsArticle.query.count()

    return {
        "total_users": total_users,
        "new_users_24h": new_users_24h,
        "banned_users": banned_users,
        "open_predictions": open_predictions,
        "pending_review_predictions": pending_review_predictions,
        "closed_awaiting_resolution": closed_awaiting_resolution,
        "resolved_predictions": resolved_predictions,
        "ai_predictions_count": ai_predictions_count,
        "total_votes": total_votes,
        "total_volume": int(total_volume or 0),
        "active_duels": active_duels,
        "open_reports": open_reports,
        "active_sources": active_sources,
        "total_articles": total_articles,
    }


def update_user_role(target_user_id: int, new_role: str, admin_id: int) -> User:
    if new_role not in ("user", "moderator", "admin"):
        raise AdminError("Rôle invalide.")
    if target_user_id == admin_id and new_role != "admin":
        raise AdminError("Vous ne pouvez pas rétrograder votre propre compte administrateur.")

    user = db.session.get(User, target_user_id)
    if not user or user.is_deleted:
        raise AdminError("Utilisateur introuvable.")

    old_role = user.role
    user.role = new_role
    log_admin_action(
        admin_id=admin_id,
        action="change_user_role",
        target_type="user",
        target_id=user.id,
        metadata={"username": user.username, "old_role": old_role, "new_role": new_role},
    )
    db.session.commit()
    return user


def toggle_user_ban(
    target_user_id: int,
    admin_id: int,
    ban: bool,
    reason: str = "",
) -> User:
    if target_user_id == admin_id:
        raise AdminError("Vous ne pouvez pas suspendre votre propre compte.")

    user = db.session.get(User, target_user_id)
    if not user or user.is_deleted:
        raise AdminError("Utilisateur introuvable.")
    if user.is_admin and ban:
        raise AdminError("Impossible de bannir un administrateur actif.")

    clean_reason = sanitize_text(reason)
    user.is_banned = bool(ban)
    user.ban_reason = clean_reason[:255] if ban else None
    if not ban:
        user.failed_login_attempts = 0
        user.locked_until = None

    log_admin_action(
        admin_id=admin_id,
        action="ban_user" if ban else "unban_user",
        target_type="user",
        target_id=user.id,
        metadata={"username": user.username, "reason": clean_reason},
    )
    db.session.commit()
    return user


def adjust_user_points(
    target_user_id: int,
    delta: int,
    reason: str,
    admin_id: int,
) -> PointTransaction:
    if delta == 0:
        raise AdminError("Le montant d'ajustement doit être différent de zéro.")
    if abs(delta) > 1_000_000:
        raise AdminError("Ajustement plafonné à 1 000 000 points par opération.")

    user = db.session.get(User, target_user_id)
    if not user or user.is_deleted:
        raise AdminError("Utilisateur introuvable.")

    clean_reason = sanitize_text(reason) or "Ajustement manuel par l'administration"
    if delta > 0:
        tx = credit_points(
            user_id=user.id,
            amount=delta,
            transaction_type="admin_adjustment",
            description=f"Ajustement admin (+{delta} pts) : {clean_reason[:150]}",
            reference_type="admin",
            reference_id=admin_id,
            count_as_earned=False,
        )
    else:
        tx = debit_points(
            user_id=user.id,
            amount=abs(delta),
            transaction_type="admin_adjustment",
            description=f"Ajustement admin ({delta} pts) : {clean_reason[:150]}",
            reference_type="admin",
            reference_id=admin_id,
        )

    db.session.add(
        Notification(
            user_id=user.id,
            notif_type="system",
            title="Ajustement de votre solde virtuel",
            message=f"Votre portefeuille a été ajusté de {'+' if delta > 0 else ''}{delta} pts ({clean_reason[:120]}).",
            link_url="/dashboard",
        )
    )
    log_admin_action(
        admin_id=admin_id,
        action="adjust_user_points",
        target_type="user",
        target_id=user.id,
        metadata={"username": user.username, "delta": delta, "reason": clean_reason},
    )
    db.session.commit()
    return tx


def create_report(
    reporter_id: int,
    target_type: str,
    target_id: int,
    reason: str,
    details: str = "",
) -> Report:
    valid_types = ("prediction", "comment", "user", "dispute_resolution")
    if target_type not in valid_types:
        raise AdminError("Type de signalement invalide.")

    clean_reason = sanitize_text(reason)
    clean_details = sanitize_text(details)
    if len(clean_reason) < 3:
        raise AdminError("Veuillez préciser un motif d'au moins 3 caractères.")

    existing = Report.query.filter_by(
        reporter_id=reporter_id,
        target_type=target_type,
        target_id=target_id,
        status="open",
    ).first()
    if existing:
        raise AdminError("Vous avez déjà signalé cet élément.")

    if target_type == "comment":
        comment = db.session.get(Comment, target_id)
        if comment:
            comment.is_flagged = True
    elif target_type == "dispute_resolution":
        pred = db.session.get(Prediction, target_id)
        if pred and pred.status == "resolved":
            pred.status = "disputed"

    report = Report(
        reporter_id=reporter_id,
        target_type=target_type,
        target_id=target_id,
        reason=clean_reason[:120],
        details=clean_details[:1500] if clean_details else None,
        status="open",
    )
    db.session.add(report)
    db.session.commit()
    return report


def handle_report(
    report_id: int,
    reviewer_id: int,
    new_status: str,
    resolution_note: str = "",
    soft_delete_target: bool = False,
) -> Report:
    if new_status not in ("investigating", "resolved", "dismissed"):
        raise AdminError("Statut de modération invalide.")

    report = db.session.get(Report, report_id)
    if not report:
        raise AdminError("Signalement introuvable.")

    report.status = new_status
    report.reviewed_by_id = reviewer_id
    report.resolution_note = sanitize_text(resolution_note)[:1000]
    if new_status in ("resolved", "dismissed"):
        report.resolved_at = utcnow()

    if soft_delete_target and new_status == "resolved":
        if report.target_type == "comment":
            comment = db.session.get(Comment, report.target_id)
            if comment:
                comment.soft_delete()
        elif report.target_type == "prediction":
            pred = db.session.get(Prediction, report.target_id)
            if pred and pred.participants_count == 0:
                pred.soft_delete()

    log_admin_action(
        admin_id=reviewer_id,
        action="handle_report",
        target_type="report",
        target_id=report.id,
        metadata={
            "status": new_status,
            "target_type": report.target_type,
            "target_id": report.target_id,
            "soft_delete_target": soft_delete_target,
        },
    )
    db.session.commit()
    return report


def update_ai_engine_config(
    admin_id: int,
    is_enabled: bool,
    analysis_interval_minutes: int,
    max_publications_per_hour: int,
    min_quality_score: float,
    auto_publish_threshold: float,
    gemini_model_name: str,
    daily_token_budget: int,
    generation_system_prompt: str,
    resolution_system_prompt: str,
) -> AIEngineConfig:
    from app.services.ai_engine_service import get_or_create_ai_config

    if auto_publish_threshold < min_quality_score:
        raise AdminError(
            "Le seuil d'auto-publication doit être supérieur ou égal au score qualité minimum."
        )

    cfg = get_or_create_ai_config()
    cfg.is_enabled = bool(is_enabled)
    cfg.analysis_interval_minutes = int(analysis_interval_minutes)
    cfg.max_publications_per_hour = int(max_publications_per_hour)
    cfg.min_quality_score = float(min_quality_score)
    cfg.auto_publish_threshold = float(auto_publish_threshold)
    cfg.gemini_model_name = sanitize_text(gemini_model_name)[:80]
    cfg.daily_token_budget = int(daily_token_budget)
    cfg.generation_system_prompt = generation_system_prompt.strip()
    cfg.resolution_system_prompt = resolution_system_prompt.strip()

    log_admin_action(
        admin_id=admin_id,
        action="update_ai_config",
        target_type="ai_engine_config",
        target_id=cfg.id,
        metadata={
            "is_enabled": cfg.is_enabled,
            "model": cfg.gemini_model_name,
            "max_per_hour": cfg.max_publications_per_hour,
            "auto_publish_threshold": cfg.auto_publish_threshold,
        },
    )
    db.session.commit()
    return cfg


def create_news_source(
    admin_id: int,
    name: str,
    source_type: str,
    endpoint_url: str,
    category_id: int | None = None,
    reliability_score: float = 0.85,
) -> NewsSource:
    clean_name = sanitize_text(name)
    clean_url = endpoint_url.strip()
    if source_type not in ("rss", "newsapi", "gnews"):
        raise AdminError("Type de source invalide.")
    if NewsSource.query.filter_by(name=clean_name).first():
        raise AdminError("Une source portant ce nom existe déjà.")

    cat_id = category_id if category_id and db.session.get(PredictionCategory, category_id) else None
    source = NewsSource(
        name=clean_name[:120],
        source_type=source_type,
        endpoint_url=clean_url[:500],
        category_id=cat_id,
        reliability_score=min(max(float(reliability_score), 0.1), 1.0),
        is_active=True,
    )
    db.session.add(source)
    db.session.flush()

    log_admin_action(
        admin_id=admin_id,
        action="create_news_source",
        target_type="news_source",
        target_id=source.id,
        metadata={"name": source.name, "type": source.source_type},
    )
    db.session.commit()
    return source


def toggle_news_source(source_id: int, admin_id: int) -> NewsSource:
    source = db.session.get(NewsSource, source_id)
    if not source:
        raise AdminError("Source introuvable.")
    source.is_active = not source.is_active
    log_admin_action(
        admin_id=admin_id,
        action="toggle_news_source",
        target_type="news_source",
        target_id=source.id,
        metadata={"name": source.name, "is_active": source.is_active},
    )
    db.session.commit()
    return source


def delete_news_source(source_id: int, admin_id: int) -> None:
    source = db.session.get(NewsSource, source_id)
    if not source:
        raise AdminError("Source introuvable.")
    name = source.name
    db.session.delete(source)
    log_admin_action(
        admin_id=admin_id,
        action="delete_news_source",
        target_type="news_source",
        target_id=source_id,
        metadata={"name": name},
    )
    db.session.commit()


def get_admin_chart_metrics() -> dict:
    categories = PredictionCategory.query.filter_by(is_active=True).order_by(
        PredictionCategory.display_order
    ).all()
    cat_labels = []
    cat_counts = []
    for cat in categories:
        cnt = Prediction.query.filter_by(category_id=cat.id, deleted_at=None).count()
        if cnt > 0:
            cat_labels.append(cat.name)
            cat_counts.append(cnt)

    ai_logs_summary = (
        db.session.query(AIGenerationLog.status, func.count(AIGenerationLog.id))
        .group_by(AIGenerationLog.status)
        .all()
    )
    ai_status_map = {status: int(cnt) for status, cnt in ai_logs_summary}

    return {
        "categories": {"labels": cat_labels, "counts": cat_counts},
        "ai_logs": ai_status_map,
        "kpis": get_platform_kpis(),
    }
