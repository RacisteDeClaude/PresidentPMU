from app.extensions import db
from app.models import SoftDeleteMixin, TimestampMixin, utcnow


class PredictionCategory(TimestampMixin, db.Model):
    __tablename__ = "prediction_categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    slug = db.Column(db.String(80), unique=True, nullable=False, index=True)
    description = db.Column(db.String(255), nullable=True)
    icon = db.Column(db.String(50), nullable=False, default="globe")
    color = db.Column(db.String(20), nullable=False, default="#3B82F6")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    ai_enabled = db.Column(db.Boolean, nullable=False, default=True)
    display_order = db.Column(db.Integer, nullable=False, default=0)

    predictions = db.relationship("Prediction", back_populates="category", lazy="dynamic")


class Prediction(TimestampMixin, SoftDeleteMixin, db.Model):
    __tablename__ = "predictions"

    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(220), unique=True, nullable=False, index=True)
    title = db.Column(db.String(220), nullable=False)
    description = db.Column(db.Text, nullable=False)

    category_id = db.Column(
        db.Integer,
        db.ForeignKey("prediction_categories.id"),
        nullable=False,
        index=True,
    )
    creator_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    news_article_id = db.Column(
        db.Integer, db.ForeignKey("news.id", ondelete="SET NULL"), nullable=True, index=True
    )

    image_url = db.Column(
        db.String(500),
        nullable=False,
        default="/static/images/default-market.svg",
    )
    prediction_type = db.Column(
        db.Enum(
            "yes_no",
            "multiple_choice",
            "numeric_threshold",
            "ranked",
            "deadline",
            name="prediction_types",
        ),
        nullable=False,
        default="yes_no",
    )
    status = db.Column(
        db.Enum(
            "draft",
            "pending_review",
            "open",
            "closed",
            "resolved",
            "disputed",
            "cancelled",
            name="prediction_statuses",
        ),
        nullable=False,
        default="open",
        index=True,
    )

    closes_at = db.Column(db.DateTime, nullable=False, index=True)
    expected_resolution_at = db.Column(db.DateTime, nullable=False)
    resolved_at = db.Column(db.DateTime, nullable=True)

    min_stake = db.Column(db.Integer, nullable=False, default=10)
    max_stake = db.Column(db.Integer, nullable=False, default=10000)

    resolution_rule = db.Column(db.Text, nullable=False)
    verification_source = db.Column(db.String(500), nullable=False)
    resolution_evidence_url = db.Column(db.String(500), nullable=True)
    resolution_notes = db.Column(db.Text, nullable=True)
    resolved_by_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    winning_option_id = db.Column(
        db.Integer,
        db.ForeignKey("prediction_options.id", use_alter=True, name="fk_pred_winning_opt"),
        nullable=True,
    )

    is_ai_generated = db.Column(db.Boolean, nullable=False, default=False, index=True)
    ai_quality_score = db.Column(db.Float, nullable=True)
    total_pool = db.Column(db.BigInteger, nullable=False, default=0)
    participants_count = db.Column(db.Integer, nullable=False, default=0, index=True)
    is_featured = db.Column(db.Boolean, nullable=False, default=False, index=True)

    category = db.relationship("PredictionCategory", back_populates="predictions")
    creator = db.relationship("User", foreign_keys=[creator_id])
    resolver = db.relationship("User", foreign_keys=[resolved_by_id])
    news_article = db.relationship("NewsArticle", back_populates="predictions")
    options = db.relationship(
        "PredictionOption",
        back_populates="prediction",
        foreign_keys="PredictionOption.prediction_id",
        order_by="PredictionOption.display_order",
        cascade="all, delete-orphan",
    )
    votes = db.relationship(
        "PredictionVote", back_populates="prediction", lazy="dynamic"
    )
    comments = db.relationship("Comment", back_populates="prediction", lazy="dynamic")

    @property
    def is_bettable(self) -> bool:
        return (
            self.status == "open"
            and not self.is_deleted
            and self.closes_at > utcnow()
        )

    @property
    def is_editable(self) -> bool:
        return self.status in ("draft", "pending_review", "open") and self.closes_at > utcnow()


class PredictionOption(TimestampMixin, db.Model):
    __tablename__ = "prediction_options"

    id = db.Column(db.Integer, primary_key=True)
    prediction_id = db.Column(
        db.Integer,
        db.ForeignKey("predictions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    label = db.Column(db.String(140), nullable=False)
    display_order = db.Column(db.Integer, nullable=False, default=0)
    total_staked = db.Column(db.BigInteger, nullable=False, default=0)
    votes_count = db.Column(db.Integer, nullable=False, default=0)
    is_winner = db.Column(db.Boolean, nullable=False, default=False)

    prediction = db.relationship(
        "Prediction", back_populates="options", foreign_keys=[prediction_id]
    )

    @property
    def probability_pct(self) -> float:
        pool = self.prediction.total_pool if self.prediction else 0
        if pool <= 0:
            opts_len = len(self.prediction.options) if self.prediction and self.prediction.options else 2
            return round(100.0 / max(opts_len, 1), 1)
        return round((self.total_staked / pool) * 100, 1)

    @property
    def implied_multiplier(self) -> float:
        pct = self.probability_pct
        if pct <= 1.0:
            return 10.0
        raw = 100.0 / pct
        return round(min(max(raw, 1.15), 15.0), 2)


class PredictionVote(TimestampMixin, db.Model):
    __tablename__ = "prediction_votes"

    id = db.Column(db.Integer, primary_key=True)
    prediction_id = db.Column(
        db.Integer,
        db.ForeignKey("predictions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    option_id = db.Column(
        db.Integer,
        db.ForeignKey("prediction_options.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    points_staked = db.Column(db.BigInteger, nullable=False)
    potential_payout = db.Column(db.BigInteger, nullable=False)
    points_won = db.Column(db.BigInteger, nullable=False, default=0)
    status = db.Column(
        db.Enum("active", "won", "lost", "refunded", name="vote_statuses"),
        nullable=False,
        default="active",
        index=True,
    )
    settled_at = db.Column(db.DateTime, nullable=True)

    prediction = db.relationship("Prediction", back_populates="votes")
    option = db.relationship("PredictionOption")
    user = db.relationship("User", back_populates="votes")

    __table_args__ = (
        db.UniqueConstraint("prediction_id", "user_id", name="uq_user_single_vote_per_prediction"),
        db.CheckConstraint("points_staked > 0", name="ck_positive_stake"),
    )
