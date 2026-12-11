from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash
from app.extensions import db, login_manager
from app.models import SoftDeleteMixin, TimestampMixin, utcnow


class User(UserMixin, TimestampMixin, SoftDeleteMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(40), unique=True, nullable=False, index=True)
    email = db.Column(db.String(180), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(
        db.Enum("user", "moderator", "admin", name="user_roles"),
        nullable=False,
        default="user",
        index=True,
    )
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    is_banned = db.Column(db.Boolean, nullable=False, default=False, index=True)
    ban_reason = db.Column(db.String(255), nullable=True)

    failed_login_attempts = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime, nullable=True)
    last_login_at = db.Column(db.DateTime, nullable=True)
    last_login_ip = db.Column(db.String(45), nullable=True)

    profile = db.relationship(
        "UserProfile",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    transactions = db.relationship(
        "PointTransaction", back_populates="user", lazy="dynamic"
    )
    votes = db.relationship("PredictionVote", back_populates="user", lazy="dynamic")
    notifications = db.relationship(
        "Notification", back_populates="user", lazy="dynamic"
    )

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(
            raw_password, method="pbkdf2:sha256:600000"
        )

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def is_staff(self) -> bool:
        return self.role in ("admin", "moderator")

    @property
    def is_locked(self) -> bool:
        return bool(self.locked_until and self.locked_until > utcnow())

    def get_id(self):
        return str(self.id)

    def __repr__(self) -> str:
        return f"<User {self.username} ({self.role})>"


@login_manager.user_loader
def load_user(user_id: str):
    user = db.session.get(User, int(user_id))
    if user and not user.is_banned and user.is_active and not user.is_deleted:
        return user
    return None


class UserLevel(db.Model):
    __tablename__ = "user_levels"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False)
    slug = db.Column(db.String(50), unique=True, nullable=False)
    rank_order = db.Column(db.Integer, unique=True, nullable=False)
    min_xp = db.Column(db.Integer, nullable=False, default=0)
    min_accuracy = db.Column(db.Float, nullable=False, default=0.0)
    min_predictions = db.Column(db.Integer, nullable=False, default=0)
    badge_color = db.Column(db.String(20), nullable=False, default="#3B82F6")
    badge_icon = db.Column(db.String(50), nullable=False, default="award")
    reward_multiplier = db.Column(db.Float, nullable=False, default=1.0)

    profiles = db.relationship("UserProfile", back_populates="level")


class UserProfile(TimestampMixin, db.Model):
    __tablename__ = "user_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    display_name = db.Column(db.String(80), nullable=False)
    avatar_url = db.Column(
        db.String(255),
        nullable=False,
        default="/static/images/default-avatar.svg",
    )
    bio = db.Column(db.String(300), nullable=True, default="")

    points_balance = db.Column(db.BigInteger, nullable=False, default=0, index=True)
    lifetime_points_earned = db.Column(db.BigInteger, nullable=False, default=0)
    lifetime_points_lost = db.Column(db.BigInteger, nullable=False, default=0)

    xp = db.Column(db.Integer, nullable=False, default=0, index=True)
    level_id = db.Column(
        db.Integer, db.ForeignKey("user_levels.id"), nullable=False, index=True
    )
    total_predictions = db.Column(db.Integer, nullable=False, default=0)
    won_predictions = db.Column(db.Integer, nullable=False, default=0)
    lost_predictions = db.Column(db.Integer, nullable=False, default=0)
    current_streak = db.Column(db.Integer, nullable=False, default=0)
    best_streak = db.Column(db.Integer, nullable=False, default=0)
    duels_won = db.Column(db.Integer, nullable=False, default=0)
    duels_lost = db.Column(db.Integer, nullable=False, default=0)

    last_daily_bonus_at = db.Column(db.DateTime, nullable=True)
    is_public = db.Column(db.Boolean, nullable=False, default=True)

    user = db.relationship("User", back_populates="profile")
    level = db.relationship("UserLevel", back_populates="profiles")

    @property
    def resolved_predictions_count(self) -> int:
        return self.won_predictions + self.lost_predictions

    @property
    def win_rate(self) -> float:
        resolved = self.resolved_predictions_count
        if resolved == 0:
            return 0.0
        return round((self.won_predictions / resolved) * 100, 1)


class Friendship(TimestampMixin, db.Model):
    __tablename__ = "friendships"

    id = db.Column(db.Integer, primary_key=True)
    requester_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    addressee_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status = db.Column(
        db.Enum("pending", "accepted", "declined", "blocked", name="friendship_status"),
        nullable=False,
        default="pending",
        index=True,
    )
    accepted_at = db.Column(db.DateTime, nullable=True)

    requester = db.relationship("User", foreign_keys=[requester_id])
    addressee = db.relationship("User", foreign_keys=[addressee_id])

    __table_args__ = (
        db.UniqueConstraint("requester_id", "addressee_id", name="uq_friendship_pair"),
        db.CheckConstraint("requester_id <> addressee_id", name="ck_no_self_friendship"),
    )


class UserFollow(TimestampMixin, db.Model):
    __tablename__ = "user_follows"

    id = db.Column(db.Integer, primary_key=True)
    follower_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    followed_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    follower = db.relationship("User", foreign_keys=[follower_id])
    followed = db.relationship("User", foreign_keys=[followed_id])

    __table_args__ = (
        db.UniqueConstraint("follower_id", "followed_id", name="uq_user_follow_pair"),
        db.CheckConstraint("follower_id <> followed_id", name="ck_no_self_follow"),
    )
