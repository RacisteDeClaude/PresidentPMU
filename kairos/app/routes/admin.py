from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import desc
from app.extensions import db
from app.forms.admin_forms import (
    AIConfigForm,
    AdminEditPredictionForm,
    NewsSourceForm,
)
from app.models.admin import AdminLog, Report
from app.models.news_ai import AIGenerationLog, NewsArticle, NewsSource
from app.models.prediction import Prediction, PredictionCategory
from app.models.user import User
from app.services.admin_service import (
    AdminError,
    adjust_user_points,
    create_news_source,
    delete_news_source,
    get_admin_chart_metrics,
    get_platform_kpis,
    handle_report,
    toggle_news_source,
    toggle_user_ban,
    update_ai_engine_config,
    update_user_role,
)
from app.services.ai_engine_service import (
    get_or_create_ai_config,
    reset_daily_token_budget,
    run_hourly_ai_generation_cycle,
    suggest_resolution_with_ai,
)
from app.services.economy_service import EconomyError, InsufficientPointsError
from app.services.news_service import ingest_from_all_active_sources
from app.services.prediction_service import (
    PredictionError,
    approve_prediction,
    cancel_prediction,
    resolve_prediction,
    update_prediction_before_close,
)
from app.utils.security import admin_required, log_admin_action, staff_required

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/")
@login_required
@staff_required
def dashboard():
    kpis = get_platform_kpis()
    ai_cfg = get_or_create_ai_config()

    pending_predictions = (
        Prediction.query.filter_by(status="pending_review", deleted_at=None)
        .order_by(desc(Prediction.created_at))
        .limit(8)
        .all()
    )
    awaiting_resolution = (
        Prediction.query.filter(
            Prediction.status.in_(["closed", "disputed"]),
            Prediction.deleted_at.is_(None),
        )
        .order_by(Prediction.closes_at.asc())
        .limit(8)
        .all()
    )
    open_reports = (
        Report.query.filter(Report.status.in_(["open", "investigating"]))
        .order_by(desc(Report.created_at))
        .limit(8)
        .all()
    )
    recent_logs = AdminLog.query.order_by(desc(AdminLog.created_at)).limit(10).all()
    chart_metrics = get_admin_chart_metrics()

    return render_template(
        "admin/dashboard.html",
        kpis=kpis,
        ai_cfg=ai_cfg,
        pending_predictions=pending_predictions,
        awaiting_resolution=awaiting_resolution,
        open_reports=open_reports,
        recent_logs=recent_logs,
        chart_metrics=chart_metrics,
    )


@admin_bp.route("/users")
@login_required
@staff_required
def users():
    q = request.args.get("q", "").strip()
    role_filter = request.args.get("role", "").strip()
    banned_only = request.args.get("banned") == "1"
    page = request.args.get("page", 1, type=int)

    query = User.query.filter(User.deleted_at.is_(None))
    if q:
        query = query.filter(
            (User.username.ilike(f"%{q}%")) | (User.email.ilike(f"%{q}%"))
        )
    if role_filter in ("user", "moderator", "admin"):
        query = query.filter(User.role == role_filter)
    if banned_only:
        query = query.filter(User.is_banned.is_(True))

    pagination = query.order_by(desc(User.created_at)).paginate(
        page=page, per_page=20, error_out=False
    )
    return render_template(
        "admin/users.html",
        pagination=pagination,
        q=q,
        role_filter=role_filter,
        banned_only=banned_only,
    )


@admin_bp.route("/users/<int:user_id>/role", methods=["POST"])
@login_required
@admin_required
def change_role(user_id: int):
    new_role = request.form.get("role", "user")
    try:
        user = update_user_role(user_id, new_role, current_user.id)
        flash(f"Rôle de @{user.username} mis à jour : {user.role}.", "success")
    except AdminError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.users"))


@admin_bp.route("/users/<int:user_id>/ban", methods=["POST"])
@login_required
@staff_required
def ban_user(user_id: int):
    action = request.form.get("action", "ban")
    reason = request.form.get("reason", "")
    try:
        user = toggle_user_ban(
            target_user_id=user_id,
            admin_id=current_user.id,
            ban=(action == "ban"),
            reason=reason,
        )
        msg = (
            f"Compte @{user.username} suspendu."
            if user.is_banned
            else f"Compte @{user.username} réactivé."
        )
        flash(msg, "success")
    except AdminError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.users"))


@admin_bp.route("/users/<int:user_id>/adjust-points", methods=["POST"])
@login_required
@admin_required
def adjust_points(user_id: int):
    delta = request.form.get("delta", type=int) or 0
    reason = request.form.get("reason", "")
    try:
        adjust_user_points(user_id, delta, reason, current_user.id)
        flash(f"Solde ajusté de {'+' if delta > 0 else ''}{delta} pts.", "success")
    except (AdminError, EconomyError, InsufficientPointsError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.users"))


@admin_bp.route("/predictions")
@login_required
@staff_required
def predictions():
    status_filter = request.args.get("status", "all")
    ai_only = request.args.get("ai") == "1"
    q = request.args.get("q", "").strip()
    page = request.args.get("page", 1, type=int)

    query = Prediction.query.filter(Prediction.deleted_at.is_(None))
    if status_filter != "all":
        query = query.filter(Prediction.status == status_filter)
    if ai_only:
        query = query.filter(Prediction.is_ai_generated.is_(True))
    if q:
        query = query.filter(Prediction.title.ilike(f"%{q}%"))

    pagination = query.order_by(desc(Prediction.created_at)).paginate(
        page=page, per_page=15, error_out=False
    )
    return render_template(
        "admin/predictions.html",
        pagination=pagination,
        status_filter=status_filter,
        ai_only=ai_only,
        q=q,
    )


@admin_bp.route("/predictions/<int:prediction_id>/edit", methods=["GET", "POST"])
@login_required
@staff_required
def edit_prediction(prediction_id: int):
    prediction = Prediction.query.filter_by(
        id=prediction_id, deleted_at=None
    ).first_or_404()
    form = AdminEditPredictionForm(obj=prediction)

    if form.validate_on_submit():
        try:
            update_prediction_before_close(
                prediction=prediction,
                admin_id=current_user.id,
                title=form.title.data,
                description=form.description.data,
                closes_at=form.closes_at.data,
                resolution_rule=form.resolution_rule.data,
                verification_source=form.verification_source.data,
                is_featured=form.is_featured.data,
            )
            flash("Pronostic mis à jour avec succès.", "success")
            return redirect(url_for("admin.predictions"))
        except PredictionError as exc:
            flash(str(exc), "danger")

    return render_template(
        "admin/edit_prediction.html", prediction=prediction, form=form
    )


@admin_bp.route("/predictions/<int:prediction_id>/approve", methods=["POST"])
@login_required
@staff_required
def approve_pred(prediction_id: int):
    try:
        pred = approve_prediction(prediction_id, current_user.id)
        flash(f"Pronostic « {pred.title[:60]} » publié et ouvert !", "success")
    except PredictionError as exc:
        flash(str(exc), "danger")
    return redirect(request.referrer or url_for("admin.predictions"))


@admin_bp.route("/predictions/<int:prediction_id>/resolve", methods=["POST"])
@login_required
@staff_required
def resolve_pred(prediction_id: int):
    winning_option_id = request.form.get("winning_option_id", type=int)
    evidence_url = request.form.get("evidence_url", "")
    notes = request.form.get("notes", "")
    if not winning_option_id:
        flash("Veuillez sélectionner l'option gagnante.", "danger")
        return redirect(request.referrer or url_for("admin.predictions"))
    try:
        summary = resolve_prediction(
            prediction_id=prediction_id,
            winning_option_id=winning_option_id,
            resolver_id=current_user.id,
            evidence_url=evidence_url,
            notes=notes,
        )
        flash(
            f"Pronostic résolu ({summary['winning_option']}) : "
            f"{summary['winners_count']} gagnant(s), {summary['total_distributed']} pts distribués, "
            f"{summary['duels_settled']} duel(s) réglé(s).",
            "success",
        )
    except PredictionError as exc:
        flash(str(exc), "danger")
    return redirect(request.referrer or url_for("admin.predictions"))


@admin_bp.route("/predictions/<int:prediction_id>/cancel", methods=["POST"])
@login_required
@admin_required
def cancel_pred(prediction_id: int):
    reason = request.form.get("reason", "Annulé par la modération.")
    try:
        summary = cancel_prediction(
            prediction_id=prediction_id,
            admin_id=current_user.id,
            reason=reason,
        )
        flash(
            f"Pronostic annulé : {summary['refunded_votes']} vote(s) et "
            f"{summary['refunded_duels']} duel(s) remboursés ({summary['total_refunded']} pts).",
            "warning",
        )
    except PredictionError as exc:
        flash(str(exc), "danger")
    return redirect(request.referrer or url_for("admin.predictions"))


@admin_bp.route("/predictions/<int:prediction_id>/ai-suggest", methods=["POST"])
@login_required
@staff_required
def ai_suggest_resolution(prediction_id: int):
    try:
        suggestion = suggest_resolution_with_ai(prediction_id)
        flash(
            f"Suggestion IA : {suggestion.get('suggested_option_label') or 'Indéterminé'} "
            f"(confiance {suggestion.get('confidence', 0):.0f}%) — {suggestion.get('reasoning', '')[:220]}",
            "info",
        )
    except Exception as exc:
        flash(f"Erreur analyse IA : {exc}", "danger")
    return redirect(request.referrer or url_for("admin.predictions"))


@admin_bp.route("/ai", methods=["GET", "POST"])
@login_required
@admin_required
def ai_console():
    cfg = get_or_create_ai_config()
    form = AIConfigForm(obj=cfg)

    if form.validate_on_submit():
        try:
            update_ai_engine_config(
                admin_id=current_user.id,
                is_enabled=form.is_enabled.data,
                analysis_interval_minutes=form.analysis_interval_minutes.data,
                max_publications_per_hour=form.max_publications_per_hour.data,
                min_quality_score=form.min_quality_score.data,
                auto_publish_threshold=form.auto_publish_threshold.data,
                gemini_model_name=form.gemini_model_name.data,
                daily_token_budget=form.daily_token_budget.data,
                generation_system_prompt=form.generation_system_prompt.data,
                resolution_system_prompt=form.resolution_system_prompt.data,
            )
            flash("Configuration du moteur IA enregistrée.", "success")
            return redirect(url_for("admin.ai_console"))
        except AdminError as exc:
            flash(str(exc), "danger")

    recent_logs = (
        AIGenerationLog.query.order_by(desc(AIGenerationLog.created_at)).limit(30).all()
    )
    unprocessed_articles_count = NewsArticle.query.filter_by(
        is_processed_by_ai=False
    ).count()
    budget_pct = (
        round((cfg.tokens_used_today / cfg.daily_token_budget) * 100, 1)
        if cfg.daily_token_budget > 0
        else 0.0
    )

    return render_template(
        "admin/ai_console.html",
        cfg=cfg,
        form=form,
        recent_logs=recent_logs,
        unprocessed_articles_count=unprocessed_articles_count,
        budget_pct=min(budget_pct, 100.0),
    )


@admin_bp.route("/ai/run-now", methods=["POST"])
@login_required
@admin_required
def ai_run_now():
    include_ingest = request.form.get("include_ingest") == "1"
    news_stats = None
    if include_ingest:
        news_stats = ingest_from_all_active_sources()

    ai_stats = run_hourly_ai_generation_cycle(force=True)
    log_admin_action(
        admin_id=current_user.id,
        action="manual_ai_pipeline_run",
        target_type="ai_engine",
        metadata={"news": news_stats, "ai": ai_stats},
    )
    db.session.commit()
    flash(
        f"Cycle IA exécuté ({ai_stats.get('status')}) : "
        f"{ai_stats.get('published', 0)} publié(s), "
        f"{ai_stats.get('queued_review', 0)} en revue humaine, "
        f"{ai_stats.get('rejected', 0)} rejeté(s).",
        "success",
    )
    return redirect(url_for("admin.ai_console"))


@admin_bp.route("/ai/reset-budget", methods=["POST"])
@login_required
@admin_required
def ai_reset_budget():
    prev = reset_daily_token_budget()
    log_admin_action(
        admin_id=current_user.id,
        action="reset_ai_token_budget",
        target_type="ai_engine",
        metadata={"previous_tokens_used": prev},
    )
    db.session.commit()
    flash(f"Compteur tokens réinitialisé (précédent : {prev} tokens).", "info")
    return redirect(url_for("admin.ai_console"))


@admin_bp.route("/sources", methods=["GET", "POST"])
@login_required
@admin_required
def sources():
    form = NewsSourceForm()
    categories = PredictionCategory.query.filter_by(is_active=True).order_by(
        PredictionCategory.display_order
    ).all()
    form.category_id.choices = [(0, "Automatique / Général")] + [
        (c.id, c.name) for c in categories
    ]

    if form.validate_on_submit():
        try:
            create_news_source(
                admin_id=current_user.id,
                name=form.name.data,
                source_type=form.source_type.data,
                endpoint_url=form.endpoint_url.data,
                category_id=form.category_id.data or None,
                reliability_score=form.reliability_score.data,
            )
            flash("Nouvelle source d'actualités ajoutée.", "success")
            return redirect(url_for("admin.sources"))
        except AdminError as exc:
            flash(str(exc), "danger")

    sources_list = NewsSource.query.order_by(desc(NewsSource.is_active), NewsSource.name).all()
    return render_template("admin/sources.html", form=form, sources=sources_list)


@admin_bp.route("/sources/<int:source_id>/toggle", methods=["POST"])
@login_required
@admin_required
def toggle_source(source_id: int):
    try:
        src = toggle_news_source(source_id, current_user.id)
        state = "activée" if src.is_active else "désactivée"
        flash(f"Source « {src.name} » {state}.", "info")
    except AdminError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.sources"))


@admin_bp.route("/sources/<int:source_id>/delete", methods=["POST"])
@login_required
@admin_required
def delete_source(source_id: int):
    try:
        delete_news_source(source_id, current_user.id)
        flash("Source supprimée.", "warning")
    except AdminError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.sources"))


@admin_bp.route("/sources/ingest-now", methods=["POST"])
@login_required
@admin_required
def ingest_now():
    stats = ingest_from_all_active_sources()
    log_admin_action(
        admin_id=current_user.id,
        action="manual_news_ingestion",
        target_type="news_source",
        metadata=stats,
    )
    db.session.commit()
    flash(
        f"Collecte terminée : {stats['inserted']} nouvel(aux) article(s) sur {stats['sources_count']} source(s) "
        f"({stats['errors']} erreur(s)).",
        "success" if stats["errors"] == 0 else "warning",
    )
    return redirect(url_for("admin.sources"))


@admin_bp.route("/reports")
@login_required
@staff_required
def reports():
    status_filter = request.args.get("status", "open")
    page = request.args.get("page", 1, type=int)

    query = Report.query
    if status_filter != "all":
        query = query.filter(Report.status == status_filter)

    pagination = query.order_by(desc(Report.created_at)).paginate(
        page=page, per_page=20, error_out=False
    )
    return render_template(
        "admin/reports.html", pagination=pagination, status_filter=status_filter
    )


@admin_bp.route("/reports/<int:report_id>/handle", methods=["POST"])
@login_required
@staff_required
def handle_report_route(report_id: int):
    new_status = request.form.get("status", "resolved")
    resolution_note = request.form.get("resolution_note", "")
    soft_delete_target = request.form.get("soft_delete_target") == "1"
    try:
        handle_report(
            report_id=report_id,
            reviewer_id=current_user.id,
            new_status=new_status,
            resolution_note=resolution_note,
            soft_delete_target=soft_delete_target,
        )
        flash(f"Signalement #{report_id} mis à jour ({new_status}).", "success")
    except AdminError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.reports"))


@admin_bp.route("/logs")
@login_required
@staff_required
def audit_logs():
    action_filter = request.args.get("action", "").strip()
    page = request.args.get("page", 1, type=int)

    query = AdminLog.query
    if action_filter:
        query = query.filter(AdminLog.action.ilike(f"%{action_filter}%"))

    pagination = query.order_by(desc(AdminLog.created_at)).paginate(
        page=page, per_page=30, error_out=False
    )
    return render_template(
        "admin/logs.html", pagination=pagination, action_filter=action_filter
    )
