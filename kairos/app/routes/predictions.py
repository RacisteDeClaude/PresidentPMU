from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import desc
from app.forms.prediction_forms import CreatePredictionForm, PlaceVoteForm
from app.forms.social_forms import CommentForm
from app.models.prediction import Prediction, PredictionCategory, PredictionVote
from app.models.social import Comment
from app.services.economy_service import InsufficientPointsError
from app.services.prediction_service import (
    PredictionError,
    create_prediction,
    place_prediction_vote,
)
from app.services.social_service import SocialError, add_comment

predictions_bp = Blueprint("predictions", __name__, url_prefix="/predictions")


@predictions_bp.route("/")
def explore():
    category_slug = request.args.get("category")
    status_filter = request.args.get("status", "open")
    ai_only = request.args.get("ai") == "1"
    search_q = request.args.get("q", "").strip()
    page = request.args.get("page", 1, type=int)

    query = Prediction.query.filter(Prediction.deleted_at.is_(None))
    if status_filter and status_filter != "all":
        query = query.filter(Prediction.status == status_filter)
    if category_slug:
        query = query.filter(Prediction.category.has(slug=category_slug))
    if ai_only:
        query = query.filter(Prediction.is_ai_generated.is_(True))
    if search_q:
        query = query.filter(Prediction.title.ilike(f"%{search_q}%"))

    pagination = query.order_by(
        desc(Prediction.is_featured), desc(Prediction.created_at)
    ).paginate(page=page, per_page=12, error_out=False)

    categories = PredictionCategory.query.filter_by(is_active=True).order_by(
        PredictionCategory.display_order
    ).all()

    return render_template(
        "predictions/explore.html",
        pagination=pagination,
        categories=categories,
        category_slug=category_slug,
        status_filter=status_filter,
        ai_only=ai_only,
        search_q=search_q,
    )


@predictions_bp.route("/create", methods=["GET", "POST"])
@login_required
def create():
    form = CreatePredictionForm()
    categories = PredictionCategory.query.filter_by(is_active=True).order_by(
        PredictionCategory.display_order
    ).all()
    form.category_id.choices = [(c.id, c.name) for c in categories]

    if form.validate_on_submit():
        options = [
            form.option_1.data,
            form.option_2.data,
            form.option_3.data,
            form.option_4.data,
        ]
        try:
            pred = create_prediction(
                title=form.title.data,
                description=form.description.data,
                category_id=form.category_id.data,
                closes_at=form.closes_at.data,
                expected_resolution_at=form.expected_resolution_at.data,
                resolution_rule=form.resolution_rule.data,
                verification_source=form.verification_source.data,
                options_labels=options,
                creator_id=current_user.id,
                prediction_type=form.prediction_type.data,
                min_stake=form.min_stake.data,
                max_stake=form.max_stake.data,
                image_url=form.image_url.data or None,
                status="open",
            )
            flash("Votre pronostic a été publié avec succès !", "success")
            return redirect(url_for("predictions.detail", slug=pred.slug))
        except PredictionError as exc:
            flash(str(exc), "danger")

    return render_template("predictions/create.html", form=form)


@predictions_bp.route("/<slug>", methods=["GET", "POST"])
def detail(slug: str):
    prediction = Prediction.query.filter_by(slug=slug, deleted_at=None).first_or_404()
    vote_form = PlaceVoteForm()
    comment_form = CommentForm()

    user_vote = None
    if current_user.is_authenticated:
        user_vote = PredictionVote.query.filter_by(
            prediction_id=prediction.id, user_id=current_user.id
        ).first()

    if vote_form.validate_on_submit() and current_user.is_authenticated:
        try:
            place_prediction_vote(
                user_id=current_user.id,
                prediction_id=prediction.id,
                option_id=vote_form.option_id.data,
                stake=vote_form.stake.data,
            )
            flash("Pronostic enregistré ! Vos points ont été engagés.", "success")
            return redirect(url_for("predictions.detail", slug=prediction.slug))
        except (PredictionError, InsufficientPointsError) as exc:
            flash(str(exc), "danger")

    comments = (
        Comment.query.filter_by(
            prediction_id=prediction.id, parent_id=None, deleted_at=None
        )
        .order_by(desc(Comment.created_at))
        .all()
    )

    return render_template(
        "predictions/detail.html",
        prediction=prediction,
        vote_form=vote_form,
        comment_form=comment_form,
        user_vote=user_vote,
        comments=comments,
    )


@predictions_bp.route("/<slug>/comment", methods=["POST"])
@login_required
def post_comment(slug: str):
    prediction = Prediction.query.filter_by(slug=slug, deleted_at=None).first_or_404()
    form = CommentForm()
    if form.validate_on_submit():
        try:
            add_comment(
                user_id=current_user.id,
                prediction_id=prediction.id,
                content=form.content.data,
            )
            flash("Commentaire publié.", "success")
        except SocialError as exc:
            flash(str(exc), "danger")
    return redirect(url_for("predictions.detail", slug=prediction.slug))


@predictions_bp.route("/my")
@login_required
def my_predictions():
    votes = (
        PredictionVote.query.filter_by(user_id=current_user.id)
        .order_by(desc(PredictionVote.created_at))
        .all()
    )
    created = (
        Prediction.query.filter_by(creator_id=current_user.id, deleted_at=None)
        .order_by(desc(Prediction.created_at))
        .all()
    )
    return render_template(
        "predictions/my_predictions.html", votes=votes, created=created
    )
