from datetime import timedelta
from sqlalchemy import desc, func, or_
from app.extensions import db
from app.models import utcnow
from app.models.economy import PointTransaction
from app.models.prediction import Prediction, PredictionVote
from app.models.social import Comment, Like, Notification
from app.models.user import Friendship, User, UserFollow, UserProfile
from app.utils.security import sanitize_text


class SocialError(Exception):
    pass


def get_friend_ids(user_id: int) -> list[int]:
    rows = Friendship.query.filter(
        Friendship.status == "accepted",
        or_(Friendship.requester_id == user_id, Friendship.addressee_id == user_id),
    ).all()
    ids = []
    for f in rows:
        ids.append(f.addressee_id if f.requester_id == user_id else f.requester_id)
    return ids


def send_friend_request(requester_id: int, addressee_id: int) -> Friendship:
    if requester_id == addressee_id:
        raise SocialError("Action impossible sur votre propre compte.")

    target = db.session.get(User, addressee_id)
    if not target or target.is_deleted or target.is_banned:
        raise SocialError("Utilisateur introuvable.")

    existing = Friendship.query.filter(
        or_(
            db.and_(
                Friendship.requester_id == requester_id,
                Friendship.addressee_id == addressee_id,
            ),
            db.and_(
                Friendship.requester_id == addressee_id,
                Friendship.addressee_id == requester_id,
            ),
        )
    ).first()

    if existing:
        if existing.status == "accepted":
            raise SocialError("Vous êtes déjà amis.")
        if existing.status == "pending":
            raise SocialError("Une demande d'amitié est déjà en cours.")
        existing.requester_id = requester_id
        existing.addressee_id = addressee_id
        existing.status = "pending"
        db.session.commit()
        return existing

    friendship = Friendship(
        requester_id=requester_id,
        addressee_id=addressee_id,
        status="pending",
    )
    db.session.add(friendship)

    requester = db.session.get(User, requester_id)
    db.session.add(
        Notification(
            user_id=addressee_id,
            notif_type="friend_request",
            title="Nouvelle demande d'amitié",
            message=f"{requester.username} souhaite vous ajouter à sa liste d'amis.",
            link_url="/friends",
        )
    )
    db.session.commit()
    return friendship


def respond_friend_request(friendship_id: int, user_id: int, accept: bool) -> Friendship:
    friendship = db.session.get(Friendship, friendship_id)
    if not friendship or friendship.addressee_id != user_id or friendship.status != "pending":
        raise SocialError("Demande d'amitié introuvable.")

    if accept:
        friendship.status = "accepted"
        friendship.accepted_at = utcnow()
        user = db.session.get(User, user_id)
        db.session.add(
            Notification(
                user_id=friendship.requester_id,
                notif_type="friend_request",
                title="Demande d'amitié acceptée",
                message=f"{user.username} a accepté votre invitation.",
                link_url="/friends",
            )
        )
    else:
        friendship.status = "declined"

    db.session.commit()
    return friendship


def toggle_follow(follower_id: int, followed_id: int) -> bool:
    if follower_id == followed_id:
        raise SocialError("Vous ne pouvez pas vous abonner à vous-même.")

    existing = UserFollow.query.filter_by(
        follower_id=follower_id, followed_id=followed_id
    ).first()
    if existing:
        db.session.delete(existing)
        db.session.commit()
        return False

    db.session.add(UserFollow(follower_id=follower_id, followed_id=followed_id))
    db.session.commit()
    return True


def add_comment(
    user_id: int, prediction_id: int, content: str, parent_id: int | None = None
) -> Comment:
    clean_content = sanitize_text(content)
    if len(clean_content) < 2 or len(clean_content) > 1000:
        raise SocialError("Le commentaire doit contenir entre 2 et 1 000 caractères.")

    prediction = db.session.get(Prediction, prediction_id)
    if not prediction or prediction.is_deleted:
        raise SocialError("Pronostic introuvable.")

    comment = Comment(
        prediction_id=prediction.id,
        user_id=user_id,
        parent_id=parent_id,
        content=clean_content,
    )
    db.session.add(comment)
    db.session.commit()
    return comment


def toggle_like(user_id: int, target_type: str, target_id: int) -> tuple[bool, int]:
    if target_type not in ("prediction", "comment"):
        raise SocialError("Cible de like invalide.")

    existing = Like.query.filter_by(
        user_id=user_id, target_type=target_type, target_id=target_id
    ).first()
    if existing:
        db.session.delete(existing)
        liked = False
    else:
        db.session.add(
            Like(user_id=user_id, target_type=target_type, target_id=target_id)
        )
        liked = True

    if target_type == "comment":
        comment = db.session.get(Comment, target_id)
        if comment:
            comment.likes_count = max(0, comment.likes_count + (1 if liked else -1))

    db.session.commit()
    total_likes = Like.query.filter_by(
        target_type=target_type, target_id=target_id
    ).count()
    return liked, total_likes


def get_leaderboard(
    board_type: str = "general",
    user_id: int | None = None,
    category_slug: str | None = None,
    limit: int = 50,
) -> list[dict]:
    '''Calcule dynamiquement les classements à partir des données réelles MySQL.'''
    base_query = (
        db.session.query(User, UserProfile)
        .join(UserProfile, User.id == UserProfile.user_id)
        .filter(User.is_deleted.is_(False), User.is_banned.is_(False))
    )

    if board_type == "friends" and user_id:
        friend_ids = get_friend_ids(user_id) + [user_id]
        base_query = base_query.filter(User.id.in_(friend_ids))

    if board_type in ("weekly", "monthly"):
        days = 7 if board_type == "weekly" else 30
        since = utcnow() - timedelta(days=days)
        period_subq = (
            db.session.query(
                PointTransaction.user_id.label("uid"),
                func.coalesce(func.sum(PointTransaction.amount), 0).label("period_points"),
            )
            .filter(
                PointTransaction.created_at >= since,
                PointTransaction.transaction_type.in_(
                    ["prediction_win", "duel_win", "streak_bonus", "achievement_reward"]
                ),
            )
            .group_by(PointTransaction.user_id)
            .subquery()
        )
        rows = (
            base_query.outerjoin(period_subq, User.id == period_subq.c.uid)
            .add_columns(func.coalesce(period_subq.c.period_points, 0).label("score"))
            .order_by(desc("score"), desc(UserProfile.points_balance))
            .limit(limit)
            .all()
        )
        return _format_leaderboard_rows(rows, use_custom_score=True)

    if board_type == "accuracy":
        rows = (
            base_query.filter((UserProfile.won_predictions + UserProfile.lost_predictions) >= 1)
            .order_by(
                desc(
                    UserProfile.won_predictions
                    / (UserProfile.won_predictions + UserProfile.lost_predictions)
                ),
                desc(UserProfile.won_predictions),
            )
            .limit(limit)
            .all()
        )
        return _format_leaderboard_rows(rows, use_custom_score=False)

    if category_slug:
        cat_subq = (
            db.session.query(
                PredictionVote.user_id.label("uid"),
                func.coalesce(func.sum(PredictionVote.points_won), 0).label("cat_points"),
            )
            .join(Prediction, PredictionVote.prediction_id == Prediction.id)
            .filter(Prediction.category.has(slug=category_slug))
            .group_by(PredictionVote.user_id)
            .subquery()
        )
        rows = (
            base_query.outerjoin(cat_subq, User.id == cat_subq.c.uid)
            .add_columns(func.coalesce(cat_subq.c.cat_points, 0).label("score"))
            .order_by(desc("score"), desc(UserProfile.points_balance))
            .limit(limit)
            .all()
        )
        return _format_leaderboard_rows(rows, use_custom_score=True)

    rows = (
        base_query.order_by(desc(UserProfile.points_balance), desc(UserProfile.xp))
        .limit(limit)
        .all()
    )
    return _format_leaderboard_rows(rows, use_custom_score=False)


def _format_leaderboard_rows(rows, use_custom_score: bool) -> list[dict]:
    results = []
    for idx, row in enumerate(rows, start=1):
        if use_custom_score:
            user, profile, score = row
            points_val = int(score)
        else:
            user, profile = row
            points_val = int(profile.points_balance)

        results.append(
            {
                "rank": idx,
                "user_id": user.id,
                "username": user.username,
                "display_name": profile.display_name,
                "avatar_url": profile.avatar_url,
                "points": points_val,
                "balance": int(profile.points_balance),
                "level_name": profile.level.name if profile.level else "Débutant",
                "level_color": profile.level.badge_color if profile.level else "#3B82F6",
                "win_rate": profile.win_rate,
                "total_predictions": profile.total_predictions,
            }
        )
    return results
