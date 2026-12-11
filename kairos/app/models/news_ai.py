from app.extensions import db
from app.models import TimestampMixin, utcnow


class NewsSource(TimestampMixin, db.Model):
    __tablename__ = "news_sources"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    source_type = db.Column(
        db.Enum("rss", "newsapi", "gnews", name="news_source_types"),
        nullable=False,
        default="rss",
    )
    endpoint_url = db.Column(db.String(500), nullable=False)
    category_id = db.Column(
        db.Integer, db.ForeignKey("prediction_categories.id"), nullable=True
    )
    reliability_score = db.Column(db.Float, nullable=False, default=0.85)
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    last_fetched_at = db.Column(db.DateTime, nullable=True)
    articles_collected_count = db.Column(db.Integer, nullable=False, default=0)
    predictions_generated_count = db.Column(db.Integer, nullable=False, default=0)
    error_count = db.Column(db.Integer, nullable=False, default=0)
    last_error = db.Column(db.String(255), nullable=True)

    category = db.relationship("PredictionCategory")
    articles = db.relationship("NewsArticle", back_populates="source", lazy="dynamic")


class NewsArticle(TimestampMixin, db.Model):
    __tablename__ = "news"

    id = db.Column(db.Integer, primary_key=True)
    source_id = db.Column(
        db.Integer, db.ForeignKey("news_sources.id", ondelete="SET NULL"), nullable=True, index=True
    )
    category_id = db.Column(
        db.Integer, db.ForeignKey("prediction_categories.id"), nullable=True, index=True
    )
    content_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    title = db.Column(db.String(300), nullable=False)
    summary = db.Column(db.Text, nullable=True)
    url = db.Column(db.String(600), nullable=False)
    image_url = db.Column(db.String(600), nullable=True)
    source_name = db.Column(db.String(120), nullable=False)
    published_at = db.Column(db.DateTime, nullable=False, index=True)

    is_processed_by_ai = db.Column(db.Boolean, nullable=False, default=False, index=True)
    is_relevant_for_prediction = db.Column(db.Boolean, nullable=True)
    ai_rejection_reason = db.Column(db.String(255), nullable=True)

    source = db.relationship("NewsSource", back_populates="articles")
    category = db.relationship("PredictionCategory")
    predictions = db.relationship("Prediction", back_populates="news_article")


class AIEngineConfig(TimestampMixin, db.Model):
    __tablename__ = "ai_engine_configs"

    id = db.Column(db.Integer, primary_key=True)
    is_enabled = db.Column(db.Boolean, nullable=False, default=True)
    analysis_interval_minutes = db.Column(db.Integer, nullable=False, default=60)
    max_publications_per_hour = db.Column(db.Integer, nullable=False, default=4)
    min_quality_score = db.Column(db.Float, nullable=False, default=75.0)
    auto_publish_threshold = db.Column(db.Float, nullable=False, default=85.0)
    gemini_model_name = db.Column(db.String(80), nullable=False, default="gemini-2.5-flash")
    generation_system_prompt = db.Column(db.Text, nullable=False)
    resolution_system_prompt = db.Column(db.Text, nullable=False)
    daily_token_budget = db.Column(db.Integer, nullable=False, default=500000)
    tokens_used_today = db.Column(db.Integer, nullable=False, default=0)
    estimated_cost_usd_total = db.Column(db.Float, nullable=False, default=0.0)
    last_run_at = db.Column(db.DateTime, nullable=True)
    next_run_at = db.Column(db.DateTime, nullable=True)


class AIGenerationLog(db.Model):
    __tablename__ = "ai_generation_logs"

    id = db.Column(db.Integer, primary_key=True)
    run_type = db.Column(
        db.Enum(
            "news_ingestion",
            "prediction_generation",
            "auto_resolution",
            name="ai_run_types",
        ),
        nullable=False,
        index=True,
    )
    news_article_id = db.Column(
        db.Integer, db.ForeignKey("news.id", ondelete="SET NULL"), nullable=True
    )
    prediction_id = db.Column(
        db.Integer, db.ForeignKey("predictions.id", ondelete="SET NULL"), nullable=True
    )
    status = db.Column(
        db.Enum(
            "success",
            "rejected_low_score",
            "duplicate",
            "queued_human_review",
            "error",
            name="ai_log_statuses",
        ),
        nullable=False,
        index=True,
    )
    quality_score = db.Column(db.Float, nullable=True)
    prompt_tokens = db.Column(db.Integer, nullable=False, default=0)
    completion_tokens = db.Column(db.Integer, nullable=False, default=0)
    estimated_cost_usd = db.Column(db.Float, nullable=False, default=0.0)
    details = db.Column(db.Text, nullable=True)
    error_message = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    news_article = db.relationship("NewsArticle")
    prediction = db.relationship("Prediction")
