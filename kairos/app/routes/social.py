from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import desc
from app.extensions import db
from app.forms.social_forms import UpdateProfileForm
from app.models.economy import PointTransaction, UserAchievement
from app.models.prediction import PredictionVote
from app.models.social import Notification
from app.models.user import Friendship, User, UserFollow
from app.services.social_service import (
    SocialError,
    get_friend_ids,
    respond_friend_request,
    send_friend_request,
    toggle_follow,
)
from app.utils.security import sanitize_text

social_bp = Blueprint("social", __name__)


@social_bp.route("/profile/<username>")
def public_profile(username: str):
    user = User.query.filter_by(username=username, is_deleted=False).first_or_404()
    profile = user.profile
    votes = (
        PredictionVote.query.filter_by(user_id=user.id)
        .order_by(desc(PredictionVote.created_at))
        .limit(15)
        .all()
    )
    achievements = UserAchievement.query.filter_by(user_id=user.id).all()
    followers_count = UserFollow.query.filter_by(followed_id=user.id).count()
    following_count = UserFollow.query.filter_by(follower_id=user.id).count()

    is_following = False
    is_friend = False
    if current_user.is_authenticated and current_user.id != user.id:
        is_following = (
            UserFollow.query.filter_by(
                follower_id=current_user.id, followed_id=user.id
            ).first()
            is not None
        )
        is_friend = user.id in get_friend_ids(current_user.id)

    return render_template(
        "social/profile.html",
        target_user=user,
        profile=profile,
        votes=votes,
        achievements=achievements,
        followers_count=followers_count,
        following_count=following_count,
        is_following=is_following,
        is_friend=is_friend,
    )


@social_bp.route("/friends", methods=["GET", "POST"])
@login_required
def friends():
    search_q = request.args.get("q", "").strip()
    search_results = []
    if search_q:
        search_results = (
            User.query.filter(
                User.id != current_user.id,
                User.is_deleted.is_(False),
                User.is_banned.is_(False),
                User.username.ilike(f"%{search_q}%"),
            )
            .limit(15)
            .all()
        )

    friend_ids = get_friend_ids(current_user.id)
    friends_list = User.query.filter(User.id.in_(friend_ids)).all() if friend_ids else []
    incoming_requests = Friendship.query.filter_by(
        addressee_id=current_user.id, status="pending"
    ).all()
    outgoing_requests = Friendship.query.filter_by(
        requester_id=current_user.id, status="pending"
    ).all()

    return render_template(
        "social/friends.html",
        friends_list=friends_list,
        incoming_requests=incoming_requests,
        outgoing_requests=outgoing_requests,
        search_results=search_results,
        search_q=search_q,
    )


@social_bp.route("/friends/request/<int:user_id>", methods=["POST"])
@login_required
def add_friend(user_id: int):
    try:
        send_friend_request(current_user.id, user_id)
        flash("Demande d'amitié envoyée !", "success")
    except SocialError as exc:
        flash(str(exc), "warning")
    return redirect(request.referrer or url_for("social.friends"))


@social_bp.route("/friends/respond/<int:friendship_id>/<action>", methods=["POST"])
@login_required
def respond_friend(friendship_id: int, action: str):
    try:
        respond_friend_request(friendship_id, current_user.id, accept=(action == "accept"))
        flash("Réponse enregistrée.", "success")
    except SocialError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("social.friends"))


@social_bp.route("/follow/<int:user_id>", methods=["POST"])
@login_required
def follow_user(user_id: int):
    try:
        following = toggle_follow(current_user.id, user_id)
        flash("Abonnement mis à jour." if following else "Désabonnement effectué.", "info")
    except SocialError as exc:
        flash(str(exc), "warning")
    return redirect(request.referrer or url_for("main.dashboard"))


@social_bp.route("/notifications")
@login_required
def notifications():
    items = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(desc(Notification.created_at))
        .limit(50)
        .all()
    )
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update(
        {"is_read": True}
    )
    db.session.commit()
    return render_template("social/notifications.html", notifications=items)


@social_bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    profile = current_user.profile
    form = UpdateProfileForm(obj=profile)
    if form.validate_on_submit():
        profile.display_name = sanitize_text(form.display_name.data)
        profile.bio = sanitize_text(form.bio.data)
        if form.avatar_url.data:
            profile.avatar_url = sanitize_text(form.avatar_url.data)
        profile.is_public = form.is_public.data
        db.session.commit()
        flash("Paramètres du profil mis à jour.", "success")
        return redirect(url_for("social.settings"))

    transactions = (
        PointTransaction.query.filter_by(user_id=current_user.id)
        .order_by(desc(PointTransaction.created_at))
        .limit(30)
        .all()
    )
    return render_template(
        "social/settings.html", form=form, profile=profile, transactions=transactions
    )
