import hashlib
import logging
from datetime import datetime, timezone
import feedparser
import requests
from flask import current_app
from app.extensions import db
from app.models import utcnow
from app.models.news_ai import NewsArticle, NewsSource
from app.utils.security import sanitize_text

logger = logging.getLogger(__name__)


def compute_article_hash(title: str, url: str) -> str:
    normalized = f"{title.strip().lower()}|{url.strip().lower()}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def ingest_from_all_active_sources() -> dict:
    '''Collecte les actualités depuis les flux RSS et APIs configurés sans doublons.'''
    sources = NewsSource.query.filter_by(is_active=True).all()
    total_fetched = 0
    total_inserted = 0
    errors = 0

    for source in sources:
        try:
            if source.source_type == "rss":
                fetched, inserted = _ingest_rss_source(source)
            elif source.source_type == "newsapi":
                fetched, inserted = _ingest_newsapi_source(source)
            else:
                fetched, inserted = 0, 0

            source.last_fetched_at = utcnow()
            source.articles_collected_count += inserted
            source.last_error = None
            total_fetched += fetched
            total_inserted += inserted
        except Exception as exc:
            logger.exception("Erreur collecte source %s: %s", source.name, exc)
            source.error_count += 1
            source.last_error = str(exc)[:250]
            errors += 1

    db.session.commit()
    return {
        "sources_count": len(sources),
        "fetched": total_fetched,
        "inserted": total_inserted,
        "errors": errors,
    }


def _ingest_rss_source(source: NewsSource) -> tuple[int, int]:
    resp = requests.get(
        source.endpoint_url,
        timeout=15,
        headers={"User-Agent": "KAIROS-NewsBot/1.0 (+https://kairos-predict.io)"},
    )
    resp.raise_for_status()
    feed = feedparser.parse(resp.content)

    fetched = len(feed.entries)
    inserted = 0

    for entry in feed.entries[:25]:
        title = sanitize_text(getattr(entry, "title", ""))
        link = getattr(entry, "link", "").strip()
        if not title or not link:
            continue

        art_hash = compute_article_hash(title, link)
        if NewsArticle.query.filter_by(content_hash=art_hash).first():
            continue

        summary = sanitize_text(getattr(entry, "summary", ""))[:1500]
        published_at = utcnow()
        if getattr(entry, "published_parsed", None):
            try:
                published_at = datetime(*entry.published_parsed[:6], tzinfo=timezone.utc).replace(
                    tzinfo=None
                )
            except Exception:
                published_at = utcnow()

        article = NewsArticle(
            source_id=source.id,
            category_id=source.category_id,
            content_hash=art_hash,
            title=title[:300],
            summary=summary,
            url=link[:600],
            source_name=source.name,
            published_at=published_at,
        )
        db.session.add(article)
        inserted += 1

    return fetched, inserted


def _ingest_newsapi_source(source: NewsSource) -> tuple[int, int]:
    api_key = current_app.config.get("NEWS_API_KEY", "")
    if not api_key:
        return 0, 0

    resp = requests.get(
        source.endpoint_url,
        params={"apiKey": api_key, "pageSize": 20},
        timeout=15,
    )
    resp.raise_for_status()
    payload = resp.json()
    articles_data = payload.get("articles", [])

    inserted = 0
    for item in articles_data:
        title = sanitize_text(item.get("title", ""))
        link = (item.get("url") or "").strip()
        if not title or not link or title == "[Removed]":
            continue

        art_hash = compute_article_hash(title, link)
        if NewsArticle.query.filter_by(content_hash=art_hash).first():
            continue

        article = NewsArticle(
            source_id=source.id,
            category_id=source.category_id,
            content_hash=art_hash,
            title=title[:300],
            summary=sanitize_text(item.get("description", ""))[:1500],
            url=link[:600],
            image_url=(item.get("urlToImage") or "")[:600] or None,
            source_name=item.get("source", {}).get("name") or source.name,
            published_at=utcnow(),
        )
        db.session.add(article)
        inserted += 1

    return len(articles_data), inserted
