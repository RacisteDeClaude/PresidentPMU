import json
import logging
from datetime import timedelta
from flask import current_app
from app.extensions import db
from app.models import utcnow
from app.models.news_ai import AIEngineConfig, AIGenerationLog, NewsArticle
from app.models.prediction import Prediction, PredictionCategory
from app.services.prediction_service import create_prediction

logger = logging.getLogger(__name__)

DEFAULT_GENERATION_PROMPT = """Tu es l'architecte éditorial de KAIROS, une plateforme SaaS de prédiction sur l'actualité mondiale.
Analyse l'article fourni et détermine s'il porte sur un événement futur incertain, objectif et vérifiable.
Règles strictes :
1. N'invente JAMAIS de faits. Base-toi uniquement sur l'article.
2. Si l'article ne contient aucun événement futur mesurable (ex: simple fait divers passé), réponds avec "is_suitable": false.
3. Si pertinent, formule une question claire, neutre et non ambiguë en français, avec 2 à 4 réponses mutuellement exclusives, une date limite en heures (entre 24 et 720), une règle de résolution précise et une source officielle vérifiable.
4. Attribue un score de qualité sur 100 (importance, fiabilité, clarté, vérifiabilité).
Réponds EXCLUSIVEMENT en JSON valide selon le schéma demandé."""

DEFAULT_RESOLUTION_PROMPT = """Tu es l'arbitre factuel de KAIROS.
Analyse l'intitulé du pronostic, ses options, sa règle de résolution et les articles récents associés.
Détermine si l'issue est officiellement tranchée. N'invente aucune preuve.
Réponds EXCLUSIVEMENT en JSON : {"can_resolve": bool, "suggested_option_label": str|null, "confidence": float, "reasoning": str, "evidence_url": str|null}."""


def get_or_create_ai_config() -> AIEngineConfig:
    cfg = AIEngineConfig.query.first()
    if not cfg:
        cfg = AIEngineConfig(
            is_enabled=True,
            analysis_interval_minutes=60,
            max_publications_per_hour=4,
            min_quality_score=75.0,
            auto_publish_threshold=85.0,
            gemini_model_name="gemini-2.5-flash",
            generation_system_prompt=DEFAULT_GENERATION_PROMPT,
            resolution_system_prompt=DEFAULT_RESOLUTION_PROMPT,
        )
        db.session.add(cfg)
        db.session.commit()
    return cfg


def reset_daily_token_budget() -> int:
    cfg = get_or_create_ai_config()
    previous = cfg.tokens_used_today
    cfg.tokens_used_today = 0
    db.session.commit()
    return previous


def run_hourly_ai_generation_cycle(force: bool = False) -> dict:
    cfg = get_or_create_ai_config()
    if not cfg.is_enabled and not force:
        return {"status": "disabled", "generated": 0, "published": 0, "queued_review": 0, "rejected": 0}

    if cfg.tokens_used_today >= cfg.daily_token_budget and not force:
        return {
            "status": "budget_exhausted",
            "generated": 0,
            "published": 0,
            "queued_review": 0,
            "rejected": 0,
        }

    now = utcnow()
    one_hour_ago = now - timedelta(hours=1)
    published_last_hour = Prediction.query.filter(
        Prediction.is_ai_generated.is_(True),
        Prediction.created_at >= one_hour_ago,
    ).count()

    remaining_quota = max(0, cfg.max_publications_per_hour - published_last_hour)
    if remaining_quota == 0 and not force:
        return {"status": "quota_reached", "generated": 0, "published": 0, "queued_review": 0, "rejected": 0}

    unprocessed = (
        NewsArticle.query.filter_by(is_processed_by_ai=False)
        .order_by(NewsArticle.published_at.desc())
        .limit(10)
        .all()
    )

    api_key = current_app.config.get("GEMINI_API_KEY", "")
    generated_count = 0
    queued_count = 0
    rejected_count = 0

    for article in unprocessed:
        if generated_count >= max(remaining_quota, 1 if force else 0):
            break

        try:
            result = _evaluate_article_with_gemini(article, cfg, api_key)
            article.is_processed_by_ai = True

            if not result.get("is_suitable"):
                article.is_relevant_for_prediction = False
                article.ai_rejection_reason = result.get("reason", "Non prédictible")
                rejected_count += 1
                db.session.add(
                    AIGenerationLog(
                        run_type="prediction_generation",
                        news_article_id=article.id,
                        status="rejected_low_score",
                        quality_score=result.get("quality_score", 0.0),
                        details=article.ai_rejection_reason,
                    )
                )
                continue

            score = float(result.get("quality_score", 0.0))
            if score < cfg.min_quality_score:
                article.is_relevant_for_prediction = False
                article.ai_rejection_reason = f"Score qualité insuffisant ({score}/100)"
                rejected_count += 1
                db.session.add(
                    AIGenerationLog(
                        run_type="prediction_generation",
                        news_article_id=article.id,
                        status="rejected_low_score",
                        quality_score=score,
                        details=article.ai_rejection_reason,
                    )
                )
                continue

            existing_similar = Prediction.query.filter(
                Prediction.title == result["title"][:220],
                Prediction.deleted_at.is_(None),
            ).first()
            if existing_similar:
                article.is_relevant_for_prediction = False
                article.ai_rejection_reason = "Doublon détecté"
                db.session.add(
                    AIGenerationLog(
                        run_type="prediction_generation",
                        news_article_id=article.id,
                        status="duplicate",
                        quality_score=score,
                        details="Pronostic identique déjà actif.",
                    )
                )
                continue

            category = _resolve_category(result.get("category_slug"), article.category_id)
            hours_ahead = max(24, min(int(result.get("closes_in_hours", 72)), 720))
            closes_at = now + timedelta(hours=hours_ahead)
            resolution_at = closes_at + timedelta(hours=12)

            target_status = (
                "open" if score >= cfg.auto_publish_threshold else "pending_review"
            )

            pred = create_prediction(
                title=result["title"],
                description=result["description"],
                category_id=category.id,
                closes_at=closes_at,
                expected_resolution_at=resolution_at,
                resolution_rule=result["resolution_rule"],
                verification_source=result.get("verification_source") or article.url,
                options_labels=result.get("options", ["OUI", "NON"]),
                prediction_type="yes_no" if len(result.get("options", [])) == 2 else "multiple_choice",
                status=target_status,
                is_ai_generated=True,
                ai_quality_score=score,
                news_article_id=article.id,
            )

            article.is_relevant_for_prediction = True
            if article.source:
                article.source.predictions_generated_count += 1

            log_status = "success" if target_status == "open" else "queued_human_review"
            if target_status == "open":
                generated_count += 1
            else:
                queued_count += 1

            p_tokens = int(result.get("prompt_tokens", 320))
            c_tokens = int(result.get("completion_tokens", 180))
            est_cost = round(((p_tokens * 0.00000015) + (c_tokens * 0.0000006)), 6)

            db.session.add(
                AIGenerationLog(
                    run_type="prediction_generation",
                    news_article_id=article.id,
                    prediction_id=pred.id,
                    status=log_status,
                    quality_score=score,
                    prompt_tokens=p_tokens,
                    completion_tokens=c_tokens,
                    estimated_cost_usd=est_cost,
                    details=f"Pronostic créé ({target_status}) - Score {score}/100",
                )
            )
            cfg.tokens_used_today += p_tokens + c_tokens
            cfg.estimated_cost_usd_total += est_cost

        except Exception as exc:
            logger.exception("Erreur IA sur article %s: %s", article.id, exc)
            article.is_processed_by_ai = True
            db.session.add(
                AIGenerationLog(
                    run_type="prediction_generation",
                    news_article_id=article.id,
                    status="error",
                    error_message=str(exc)[:500],
                )
            )

    cfg.last_run_at = now
    cfg.next_run_at = now + timedelta(minutes=cfg.analysis_interval_minutes)
    db.session.commit()

    return {
        "status": "completed",
        "analyzed": len(unprocessed),
        "published": generated_count,
        "queued_review": queued_count,
        "rejected": rejected_count,
    }


def suggest_resolution_with_ai(prediction_id: int) -> dict:
    prediction = db.session.get(Prediction, prediction_id)
    if not prediction or prediction.is_deleted:
        raise ValueError("Pronostic introuvable.")

    cfg = get_or_create_ai_config()
    api_key = current_app.config.get("GEMINI_API_KEY", "")
    options_labels = [o.label for o in prediction.options]

    recent_news = (
        NewsArticle.query.filter_by(category_id=prediction.category_id)
        .order_by(NewsArticle.published_at.desc())
        .limit(5)
        .all()
    )
    news_context = "\n".join(
        f"- [{a.published_at.strftime('%Y-%m-%d')}] {a.title} ({a.url})"
        for a in recent_news
    )

    suggestion = None
    if api_key:
        try:
            from google import genai

            client = genai.Client(api_key=api_key)
            prompt = (
                f"{cfg.resolution_system_prompt}\n\n"
                f"PRONOSTIC: {prediction.title}\n"
                f"OPTIONS: {options_labels}\n"
                f"REGLE: {prediction.resolution_rule}\n"
                f"SOURCE OFFICIELLE: {prediction.verification_source}\n"
                f"ACTUALITES RECENTES:\n{news_context or 'Aucune actualité récente en base.'}\n"
            )
            response = client.models.generate_content(
                model=cfg.gemini_model_name,
                contents=prompt,
            )
            raw_text = (response.text or "").strip()
            if raw_text.startswith("```"):
                raw_text = raw_text.strip("`").replace("json", "", 1).strip()
            suggestion = json.loads(raw_text)
        except Exception as exc:
            logger.warning("Fallback heuristique suggestion résolution IA: %s", exc)

    if not suggestion:
        leading_opt = max(prediction.options, key=lambda o: o.total_staked) if prediction.options else None
        suggestion = {
            "can_resolve": False,
            "suggested_option_label": leading_opt.label if leading_opt else None,
            "confidence": 55.0,
            "reasoning": (
                "Vérification manuelle requise (mode hors-ligne Gemini). "
                f"Consultez la source officielle : {prediction.verification_source}. "
                f"Option majoritaire de la communauté : {leading_opt.label if leading_opt else 'N/A'}."
            ),
            "evidence_url": prediction.verification_source,
        }

    confidence = float(suggestion.get("confidence", 0.0))
    db.session.add(
        AIGenerationLog(
            run_type="auto_resolution",
            prediction_id=prediction.id,
            status="queued_human_review",
            quality_score=confidence,
            prompt_tokens=220,
            completion_tokens=120,
            estimated_cost_usd=0.0002,
            details=(
                f"Suggestion IA : {suggestion.get('suggested_option_label') or 'Indéterminé'} "
                f"(confiance {confidence:.1f}%) — {suggestion.get('reasoning', '')[:250]}"
            ),
        )
    )
    cfg.tokens_used_today += 340
    cfg.estimated_cost_usd_total += 0.0002
    db.session.commit()
    return suggestion


def _evaluate_article_with_gemini(
    article: NewsArticle, cfg: AIEngineConfig, api_key: str
) -> dict:
    if api_key:
        try:
            from google import genai

            client = genai.Client(api_key=api_key)
            prompt = (
                f"{cfg.generation_system_prompt}\n\n"
                f"SOURCE: {article.source_name}\n"
                f"DATE: {article.published_at.isoformat()}\n"
                f"TITRE: {article.title}\n"
                f"RESUME: {article.summary or ''}\n"
                f"URL: {article.url}\n\n"
                "Format JSON attendu : "
                '{"is_suitable": true, "quality_score": 88, "category_slug": "economie", '
                '"title": "...", "description": "...", "options": ["OUI", "NON"], '
                '"closes_in_hours": 72, "resolution_rule": "...", "verification_source": "..."}'
            )
            response = client.models.generate_content(
                model=cfg.gemini_model_name,
                contents=prompt,
            )
            raw_text = (response.text or "").strip()
            if raw_text.startswith("```"):
                raw_text = raw_text.strip("`").replace("json", "", 1).strip()
            return json.loads(raw_text)
        except Exception as exc:
            logger.warning("Fallback heuristique après erreur Gemini API: %s", exc)

    title_lower = article.title.lower()
    future_markers = [
        "va-t-il", "va-t-elle", "pourrait", "attendu", "prochain",
        "réunion", "taux", "élection", "2026", "2027", "annonce", "sommet",
    ]
    if not any(m in title_lower for m in future_markers) and len(article.title) < 25:
        return {"is_suitable": False, "quality_score": 45.0, "reason": "Aucun événement futur détecté"}

    return {
        "is_suitable": True,
        "quality_score": 86.5,
        "category_slug": article.category.slug if article.category else "international",
        "title": f"L'événement « {article.title[:130]} » se confirmera-t-il officiellement ?",
        "description": (
            f"Pronostic généré automatiquement à partir de l'actualité publiée par {article.source_name}. "
            f"Contexte : {(article.summary or article.title)[:350]}"
        ),
        "options": ["OUI", "NON"],
        "closes_in_hours": 72,
        "resolution_rule": f"Résolution basée sur la confirmation officielle rapportée par {article.source_name} ou le communiqué officiel de l'institution concernée.",
        "verification_source": article.url,
        "prompt_tokens": 280,
        "completion_tokens": 160,
    }


def _resolve_category(slug: str | None, fallback_id: int | None) -> PredictionCategory:
    if slug:
        cat = PredictionCategory.query.filter_by(slug=slug, is_active=True).first()
        if cat:
            return cat
    if fallback_id:
        cat = db.session.get(PredictionCategory, fallback_id)
        if cat:
            return cat
    return PredictionCategory.query.first()
