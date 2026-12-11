from app.extensions import db
from app.models import TimestampMixin, utcnow


class PointTransaction(db.Model):
    __tablename__ = "point_transactions"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    transaction_type = db.Column(
        db.Enum(
            "welcome_bonus",
            "daily_bonus",
            "prediction_stake",
            "prediction_win",
            "prediction_refund",
            "duel_stake",
            "duel_win",
            "duel_refund",
            "streak_bonus",
            "achievement_reward",
            "admin_adjustment",
            name="transaction_types",
        ),
        nullable=False,
        index=True,
    )
    amount = db.Column(db.BigInteger, nullable=False)
    balance_before = db.Column(db.BigInteger, nullable=False)
    balance_after = db.Column(db.BigInteger, nullable=False)
    reference_type = db.Column(db.String(50), nullable=True)
    reference_id = db.Column(db.Integer, nullable=True)
    description = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    user = db.relationship("User", back_populates="transactions")

    __table_args__ = (
        db.Index("ix_tx_user_created", "user_id", "created_at"),
    )


class Achievement(TimestampMixin, db.Model):
    __tablename__ = "achievements"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(60), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(255), nullable=False)
    icon = db.Column(db.String(50), nullable=False, default="trophy")
    category = db.Column(db.String(40), nullable=False, default="general")
    condition_type = db.Column(db.String(50), nullable=False)
    condition_value = db.Column(db.Integer, nullable=False, default=1)
    points_reward = db.Column(db.Integer, nullable=False, default=100)
    xp_reward = db.Column(db.Integer, nullable=False, default=50)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class UserAchievement(db.Model):
    __tablename__ = "user_achievements"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    achievement_id = db.Column(
        db.Integer, db.ForeignKey("achievements.id", ondelete="CASCADE"), nullable=False
    )
    unlocked_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User")
    achievement = db.relationship("Achievement")

    __table_args__ = (
        db.UniqueConstraint("user_id", "achievement_id", name="uq_user_achievement"),
    )
