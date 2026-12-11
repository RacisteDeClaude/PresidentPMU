import logging
from celery import shared_task
from app.services.ai_engine_service import run_hourly_ai_generation_cycle
from app.services.duel_service import expire_pending_duels
from app.services.news_service import ingest_from_all_active_sources
from app.services.prediction_service import close_expired_predictions

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def task_hourly_news_and_ai_pipeline(self):
    '''Pipeline horaire autonome 24/7 : collecte actualités -> analyse IA -> publication pronostics.'''
    try:
        news_stats = ingest_from_all_active_sources()
        ai_stats = run_hourly_ai_generation_cycle(force=False)
        logger.info("Pipeline horaire terminé | News=%s | IA=%s", news_stats, ai_stats)
        return {"news": news_stats, "ai": ai_stats}
    except Exception as exc:
        logger.exception("Échec pipeline horaire IA: %s", exc)
        raise self.retry(exc=exc)


@shared_task
def task_close_expired_predictions():
    '''Clôture automatiquement les pronostics et duels arrivés à échéance.'''
    closed_preds = close_expired_predictions()
    expired_duels = expire_pending_duels()
    return {"closed_predictions": closed_preds, "expired_duels": expired_duels}
