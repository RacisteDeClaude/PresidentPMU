from celery import Celery
from celery.schedules import crontab


def init_celery(app) -> Celery:
    celery = Celery(
        app.import_name,
        broker=app.config["CELERY_BROKER_URL"],
        backend=app.config["CELERY_RESULT_BACKEND"],
        include=["app.tasks.ai_tasks"],
    )
    celery.conf.update(
        timezone="Europe/Paris",
        enable_utc=True,
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        beat_schedule={
            "hourly-news-ingestion-and-ai-generation": {
                "task": "app.tasks.ai_tasks.task_hourly_news_and_ai_pipeline",
                "schedule": crontab(minute=0),
            },
            "every-10m-close-expired-markets": {
                "task": "app.tasks.ai_tasks.task_close_expired_predictions",
                "schedule": crontab(minute="*/10"),
            },
        },
    )

    class ContextTask(celery.Task):
        def __call__(self, *args, **kwargs):
            with app.app_context():
                return self.run(*args, **kwargs)

    celery.Task = ContextTask
    return celery
