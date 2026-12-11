from datetime import timedelta
from app.extensions import db
from app.models import utcnow
from app.models.economy import Achievement
from app.models.news_ai import NewsSource
from app.models.prediction import Prediction, PredictionCategory
from app.models.user import User, UserLevel
from app.services.ai_engine_service import get_or_create_ai_config
from app.services.auth_service import register_user
from app.services.prediction_service import create_prediction


def run_full_seed() -> None:
    seed_levels()
    seed_categories()
    seed_achievements()
    seed_news_sources()
    get_or_create_ai_config()
    seed_demo_users_and_markets()


def seed_levels() -> None:
    levels_data = [
        ("Débutant", "debutant", 1, 0, 0.0, 0, "#64748B", "compass", 1.0),
        ("Amateur", "amateur", 2, 100, 35.0, 3, "#3B82F6", "trending-up", 1.05),
        ("Analyste", "analyste", 3, 350, 45.0, 10, "#6366F1", "bar-chart-2", 1.10),
        ("Expert", "expert", 4, 800, 52.0, 25, "#8B5CF6", "zap", 1.15),
        ("Stratège", "stratege", 5, 1600, 58.0, 50, "#A855F7", "shield", 1.22),
        ("Légende", "legende", 6, 3000, 65.0, 100, "#10B981", "crown", 1.30),
    ]
    for name, slug, order, xp, acc, preds, color, icon, mult in levels_data:
        if not UserLevel.query.filter_by(slug=slug).first():
            db.session.add(
                UserLevel(
                    name=name,
                    slug=slug,
                    rank_order=order,
                    min_xp=xp,
                    min_accuracy=acc,
                    min_predictions=preds,
                    badge_color=color,
                    badge_icon=icon,
                    reward_multiplier=mult,
                )
            )
    db.session.commit()


def seed_categories() -> None:
    cats = [
        ("Politique", "politique", "landmark", "#3B82F6", 1),
        ("Économie", "economie", "trending-up", "#10B981", 2),
        ("Finance", "finance", "candlestick-chart", "#6366F1", 3),
        ("Cryptomonnaies", "cryptomonnaies", "bitcoin", "#F59E0B", 4),
        ("Géopolitique", "geopolitique", "globe", "#EF4444", 5),
        ("Technologie", "technologie", "cpu", "#8B5CF6", 6),
        ("Entreprises", "entreprises", "building-2", "#06B6D4", 7),
        ("Environnement", "environnement", "leaf", "#22C55E", 8),
        ("Société", "societe", "users", "#EC4899", 9),
        ("Sport", "sport", "trophy", "#F97316", 10),
        ("Science", "science", "atom", "#14B8A6", 11),
        ("International", "international", "earth", "#60A5FA", 12),
    ]
    for name, slug, icon, color, order in cats:
        if not PredictionCategory.query.filter_by(slug=slug).first():
            db.session.add(
                PredictionCategory(
                    name=name,
                    slug=slug,
                    icon=icon,
                    color=color,
                    display_order=order,
                )
            )
    db.session.commit()


def seed_achievements() -> None:
    items = [
        ("first_prediction", "Premier Pas", "Effectuer votre 1er pronostic.", "sparkles", "total_predictions", 1, 100, 30),
        ("five_wins", "Visionnaire", "Remporter 5 pronostics.", "eye", "won_predictions", 5, 250, 80),
        ("streak_3", "Série Chaude", "Enchaîner 3 bonnes prédictions consécutives.", "flame", "best_streak", 3, 300, 100),
        ("duelist_1", "Duelliste", "Remporter votre premier duel contre un ami.", "swords", "duels_won", 1, 200, 75),
        ("whale_5k", "Capital Stratégique", "Atteindre un solde de 5 000 points virtuels.", "wallet", "points_balance", 5000, 500, 150),
    ]
    for code, name, desc, icon, ctype, cval, pts, xp in items:
        if not Achievement.query.filter_by(code=code).first():
            db.session.add(
                Achievement(
                    code=code,
                    name=name,
                    description=desc,
                    icon=icon,
                    condition_type=ctype,
                    condition_value=cval,
                    points_reward=pts,
                    xp_reward=xp,
                )
            )
    db.session.commit()


def seed_news_sources() -> None:
    eco_cat = PredictionCategory.query.filter_by(slug="economie").first()
    tech_cat = PredictionCategory.query.filter_by(slug="technologie").first()
    intl_cat = PredictionCategory.query.filter_by(slug="international").first()

    sources = [
        ("France 24 - Monde", "rss", "https://www.france24.com/fr/rss", intl_cat.id if intl_cat else None, 0.90),
        ("Le Monde - Économie", "rss", "https://www.lemonde.fr/economie/rss_full.xml", eco_cat.id if eco_cat else None, 0.92),
        ("Numerama - Tech & IA", "rss", "https://www.numerama.com/feed/", tech_cat.id if tech_cat else None, 0.85),
    ]
    for name, stype, url, cat_id, rel in sources:
        if not NewsSource.query.filter_by(name=name).first():
            db.session.add(
                NewsSource(
                    name=name,
                    source_type=stype,
                    endpoint_url=url,
                    category_id=cat_id,
                    reliability_score=rel,
                )
            )
    db.session.commit()


def seed_demo_users_and_markets() -> None:
    if not User.query.filter_by(username="admin_kairos").first():
        register_user("admin_kairos", "admin@kairos-predict.io", "AdminKairos2026!", role="admin")
    if not User.query.filter_by(username="claire_macro").first():
        register_user("claire_macro", "claire@kairos-predict.io", "ClaireDemo2026!")
    if not User.query.filter_by(username="lucas_crypto").first():
        register_user("lucas_crypto", "lucas@kairos-predict.io", "LucasDemo2026!")

    if Prediction.query.count() == 0:
        now = utcnow()
        eco = PredictionCategory.query.filter_by(slug="economie").first()
        crypto = PredictionCategory.query.filter_by(slug="cryptomonnaies").first()
        tech = PredictionCategory.query.filter_by(slug="technologie").first()

        create_prediction(
            title="La BCE abaissera-t-elle ses taux directeurs de 25 points de base lors de sa prochaine réunion ?",
            description="Analyse de la politique monétaire de la zone euro face au ralentissement de l'inflation et aux indicateurs PMI.",
            category_id=eco.id,
            closes_at=now + timedelta(days=7),
            expected_resolution_at=now + timedelta(days=8),
            resolution_rule="Résolu OUI si le communiqué officiel du Conseil des gouverneurs de la BCE annonce une baisse >= 0,25%.",
            verification_source="https://www.ecb.europa.eu/press/govcdec/mopo/",
            options_labels=["OUI", "NON"],
            is_ai_generated=True,
            ai_quality_score=92.4,
            is_featured=True,
        )

        create_prediction(
            title="Le Bitcoin dépassera-t-il le seuil des 120 000 $ avant la fin du trimestre ?",
            description="Suivi du cours spot BTC/USD sur les principales plateformes internationales de référence.",
            category_id=crypto.id,
            closes_at=now + timedelta(days=14),
            expected_resolution_at=now + timedelta(days=15),
            resolution_rule="Résolu OUI si l'indice CoinMarketCap BTC/USD atteint ou dépasse 120 000,00 $ avant la clôture.",
            verification_source="https://coinmarketcap.com/currencies/bitcoin/",
            options_labels=["OUI", "NON"],
            is_ai_generated=True,
            ai_quality_score=89.0,
            is_featured=True,
        )

        create_prediction(
            title="Quel laboratoire annoncera en premier un modèle open-weights dépassant 90% sur GPQA Diamond ?",
            description="Course mondiale à l'intelligence artificielle ouverte entre les principaux acteurs de recherche.",
            category_id=tech.id,
            closes_at=now + timedelta(days=21),
            expected_resolution_at=now + timedelta(days=22),
            resolution_rule="Validation basée sur la publication officielle des poids et du rapport technique reproductible.",
            verification_source="https://huggingface.co/",
            options_labels=["Meta AI", "Mistral AI", "DeepSeek / Qwen", "Aucun avant la date limite"],
            prediction_type="multiple_choice",
            is_ai_generated=True,
            ai_quality_score=87.5,
            is_featured=True,
        )
