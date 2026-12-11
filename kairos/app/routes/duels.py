from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from app.forms.social_forms import CreateDuelForm
from app.models.prediction import Prediction
from app.models.user import User
from app.services.duel_service import (
    DuelError,
    accept_duel_challenge,
    create_duel_challenge,
    decline_duel_challenge,
    get_user_duels_grouped,
)
from app.services.economy_service import InsufficientPointsError
from app.services.social_service import get_friend_ids

duels_bp = Blueprint("duels", __name__, url_prefix="/duels")


@duels_bp.route("/", methods=["GET", "POST"])
@login_required
def hub():
    form = CreateDuelForm()
    friend_ids = get_friend_ids(current_user.id)
    friends = (
        User.query.filter(User.id.in_(friend_ids), User.is_deleted.is_(False)).all()
        if friend_ids
        else User.query.filter(
            User.id != current_user.id, User.is_deleted.is_(False), User.is_banned.is_(False)
        )
        .limit(20)
        .all()
    )
    open_predictions = (
        Prediction.query.filter_by(status="open", deleted_at=None)
        .order_by(Prediction.participants_count.desc())
        .limit(25)
        .all()
    )

    form.opponent_id.choices = [(u.id, f"@{u.username}") for u in friends]
    form.prediction_id.choices = [(p.id, p.title[:90]) for p in open_predictions]
    all_options = [opt for p in open_predictions for opt in p.options]
    form.option_id.choices = [(o.id, o.label) for o in all_options]

    if form.validate_on_submit():
        try:
            create_duel_challenge(
                challenger_id=current_user.id,
                opponent_id=form.opponent_id.data,
                prediction_id=form.prediction_id.data,
                challenger_option_id=form.option_id.data,
                stake_amount=form.stake_amount.data,
            )
            flash("Défi envoyé ! La mise est placée sous séquestre.", "success")
            return redirect(url_for("duels.hub"))
        except (DuelError, InsufficientPointsError) as exc:
            flash(str(exc), "danger")

    grouped = get_user_duels_grouped(current_user.id)
    return render_template(
        "duels/hub.html",
        form=form,
        grouped=grouped,
        open_predictions=open_predictions,
    )


@duels_bp.route("/<int:duel_id>/accept", methods=["POST"])
@login_required
def accept(duel_id: int):
    option_id = request.form.get("option_id", type=int)
    try:
        accept_duel_challenge(
            duel_id=duel_id,
            opponent_id=current_user.id,
            opponent_option_id=option_id,
        )
        flash("Duel accepté ! Que le meilleur analyste gagne.", "success")
    except (DuelError, InsufficientPointsError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("duels.hub"))


@duels_bp.route("/<int:duel_id>/decline", methods=["POST"])
@login_required
def decline(duel_id: int):
    try:
        decline_duel_challenge(duel_id=duel_id, user_id=current_user.id)
        flash("Duel annulé / refusé. La mise a été remboursée.", "info")
    except DuelError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("duels.hub"))
