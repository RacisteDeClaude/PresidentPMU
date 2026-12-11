from datetime import datetime, timezone
from sqlalchemy.ext.hybrid import hybrid_property
from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TimestampMixin:
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )


class SoftDeleteMixin:
    deleted_at = db.Column(db.DateTime, nullable=True, index=True)

    @hybrid_property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    @is_deleted.expression
    def is_deleted(cls):
        return cls.deleted_at.isnot(None)

    def soft_delete(self) -> None:
        self.deleted_at = utcnow()


from app.models.user import (  # noqa: E402, F401
    Friendship,
    User,
    UserFollow,
    UserLevel,
    UserProfile,
)
from app.models.prediction import (  # noqa: E402, F401
    Prediction,
    PredictionCategory,
    PredictionOption,
    PredictionVote,
)
from app.models.economy import (  # noqa: E402, F401
    Achievement,
    PointTransaction,
    UserAchievement,
)
from app.models.social import (  # noqa: E402, F401
    Comment,
    Duel,
    DuelParticipant,
    Like,
    Notification,
)
from app.models.news_ai import (  # noqa: E402, F401
    AIEngineConfig,
    AIGenerationLog,
    NewsArticle,
    NewsSource,
)
from app.models.admin import AdminLog, Report  # noqa: E402, F401
