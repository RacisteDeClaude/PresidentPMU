from app.extensions import db
from app.models import SoftDeleteMixin, TimestampMixin, utcnow


class Duel(TimestampMixin, db.Model):
    __tablename__ = "duels"

    id = db.Column(db.Integer, primary_key=True)
    prediction_id = db.Column(
        db.Integer, db.ForeignKey("predictions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    challenger_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    opponent_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stake_amount = db.Column(db.BigInteger, nullable=False)
    status = db.Column(
        db.Enum(
            "pending",
            "accepted",
            "declined",
            "expired",
            "resolved",
            "draw",
            "cancelled",
            name="duel_statuses",
        ),
        nullable=False,
        default="pending",
        index=True,
    )
    winner_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    expires_at = db.Column(db.DateTime, nullable=False)
    resolved_at = db.Column(db.DateTime, nullable=True)

    prediction = db.relationship("Prediction")
    challenger = db.relationship("User", foreign_keys=[challenger_id])
    opponent = db.relationship("User", foreign_keys=[opponent_id])
    winner = db.relationship("User", foreign_keys=[winner_id])
    participants = db.relationship(
        "DuelParticipant", back_populates="duel", cascade="all, delete-orphan"
    )

    __table_args__ = (
        db.CheckConstraint("challenger_id <> opponent_id", name="ck_no_self_duel"),
        db.CheckConstraint("stake_amount > 0", name="ck_positive_duel_stake"),
    )


class DuelParticipant(TimestampMixin, db.Model):
    __tablename__ = "duel_participants"

    id = db.Column(db.Integer, primary_key=True)
    duel_id = db.Column(
        db.Integer, db.ForeignKey("duels.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    option_id = db.Column(
        db.Integer, db.ForeignKey("prediction_options.id", ondelete="CASCADE"), nullable=True
    )
    is_challenger = db.Column(db.Boolean, nullable=False, default=False)
    has_accepted = db.Column(db.Boolean, nullable=False, default=False)
    points_staked = db.Column(db.BigInteger, nullable=False, default=0)
    points_won = db.Column(db.BigInteger, nullable=False, default=0)

    duel = db.relationship("Duel", back_populates="participants")
    user = db.relationship("User")
    option = db.relationship("PredictionOption")

    __table_args__ = (
        db.UniqueConstraint("duel_id", "user_id", name="uq_duel_participant"),
    )


class Comment(TimestampMixin, SoftDeleteMixin, db.Model):
    __tablename__ = "comments"

    id = db.Column(db.Integer, primary_key=True)
    prediction_id = db.Column(
        db.Integer, db.ForeignKey("predictions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parent_id = db.Column(
        db.Integer, db.ForeignKey("comments.id", ondelete="CASCADE"), nullable=True
    )
    content = db.Column(db.Text, nullable=False)
    likes_count = db.Column(db.Integer, nullable=False, default=0)
    is_flagged = db.Column(db.Boolean, nullable=False, default=False, index=True)

    prediction = db.relationship("Prediction", back_populates="comments")
    user = db.relationship("User")
    replies = db.relationship("Comment", backref=db.backref("parent", remote_side=[id]))


class Like(db.Model):
    __tablename__ = "likes"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_type = db.Column(
        db.Enum("prediction", "comment", name="like_target_types"), nullable=False
    )
    target_id = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    __table_args__ = (
        db.UniqueConstraint("user_id", "target_type", "target_id", name="uq_user_like"),
        db.Index("ix_like_target", "target_type", "target_id"),
    )


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    notif_type = db.Column(
        db.Enum(
            "duel_invite",
            "duel_result",
            "comment_reply",
            "prediction_resolved",
            "points_won",
            "level_up",
            "friend_request",
            "system",
            name="notification_types",
        ),
        nullable=False,
    )
    title = db.Column(db.String(140), nullable=False)
    message = db.Column(db.String(300), nullable=False)
    link_url = db.Column(db.String(255), nullable=True)
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    user = db.relationship("User", back_populates="notifications")
