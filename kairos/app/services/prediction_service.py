import uuid
from datetime import datetime
from app.extensions import db
from app.models import utcnow
from app.models.prediction import (
    Prediction,
    PredictionCategory,
    PredictionOption,
    PredictionVote,
)
from app.models.social import Duel, DuelParticipant, Notification
from app.models.user import UserProfile
from app.services.economy_service import (
    check_and_unlock_achievements,
    credit_points,
    debit_points,
    recalculate_user_level,
)
from app.utils.security import log_admin_action, sanitize_text, slugify


class PredictionError(Exception):
    pass


def create_prediction(
    title: str,
    description: str,
    category_id: int,
    closes_at: datetime,
    expected_resolution_at: datetime,
    resolution_rule: str,
    verification_source: str,
    options_labels: list[str],
    creator_id: int | None = None,
    prediction_type: str = "yes_no",
    min_stake: int = 10,
    max_stake: int = 10000,
    image_url: str | None = None,
    status: str = "open",
    is_ai_generated: bool = False,
    ai_quality_score: float | None = None,
    news_article_id: int | None = None,
    is_featured: bool = False,
) -> Prediction:
    clean_title = sanitize_text(title)
    clean_desc = sanitize_text(description)
    clean_rule = sanitize_text(resolution_rule)
    clean_source = sanitize_text(verification_source)

    if len(clean_title) < 10:
        raise PredictionError("Le titre du pronostic doit contenir au moins 10 caractères.")
    if closes_at <= utcnow():
        raise PredictionError("La date limite de participation doit être dans le futur.")
    if expected_resolution_at < closes_at:
        raise PredictionError(
            "La date estimée de résolution doit être postérieure ou égale à la date limite."
        )

    cleaned_options = [sanitize_text(opt) for opt in options_labels if sanitize_text(opt)]
    unique_options = list(dict.fromkeys(cleaned_options))
    if len(unique_options) < 2:
        raise PredictionError("Un pronostic doit comporter au moins 2 réponses distinctes.")

    category = db.session.get(PredictionCategory, category_id)
    if not category:
        raise PredictionError("Catégorie invalide.")

    base_slug = slugify(clean_title, max_length=150)
    unique_slug = f"{base_slug}-{uuid.uuid4().hex[:6]}"

    prediction = Prediction(
        slug=unique_slug,
        title=clean_title,
        description=clean_desc,
        category_id=category.id,
        creator_id=creator_id,
        news_article_id=news_article_id,
        image_url=image_url or "/static/images/default-market.svg",
        prediction_type=prediction_type,
        status=status,
        closes_at=closes_at,
        expected_resolution_at=expected_resolution_at,
        min_stake=max(1, int(min_stake)),
        max_stake=max(10, int(max_stake)),
        resolution_rule=clean_rule,
        verification_source=clean_source,
        is_ai_generated=is_ai_generated,
        ai_quality_score=ai_quality_score,
        is_featured=is_featured,
    )
    db.session.add(prediction)
    db.session.flush()

    for idx, label in enumerate(unique_options):
        db.session.add(
            PredictionOption(
                prediction_id=prediction.id,
                label=label[:140],
                display_order=idx,
            )
        )

    db.session.commit()
    return prediction


def approve_prediction(prediction_id: int, admin_id: int) -> Prediction:
    """Valide un pronostic en attente de revue humaine et l'ouvre aux participations."""
    prediction = db.session.get(Prediction, prediction_id)
    if not prediction or prediction.is_deleted:
        raise PredictionError("Pronostic introuvable.")
    if prediction.status not in ("draft", "pending_review"):
        raise PredictionError("Seuls les pronostics en brouillon ou en attente peuvent être approuvés.")
    if prediction.closes_at <= utcnow():
        raise PredictionError("Impossible d'approuver : la date limite est déjà dépassée.")

    prediction.status = "open"
    log_admin_action(
        admin_id=admin_id,
        action="approve_prediction",
        target_type="prediction",
        target_id=prediction.id,
        metadata={"title": prediction.title},
    )
    db.session.commit()
    return prediction


def update_prediction_before_close(
    prediction: Prediction,
    admin_id: int,
    title: str | None = None,
    description: str | None = None,
    closes_at: datetime | None = None,
    resolution_rule: str | None = None,
    verification_source: str | None = None,
    is_featured: bool | None = None,
) -> Prediction:
    if not prediction.is_editable:
        raise PredictionError(
            "Modification interdite : ce pronostic est déjà clôturé ou résolu."
        )

    if title:
        prediction.title = sanitize_text(title)
    if description:
        prediction.description = sanitize_text(description)
    if closes_at:
        if closes_at <= utcnow():
            raise PredictionError("La nouvelle date limite doit être dans le futur.")
        prediction.closes_at = closes_at
    if resolution_rule:
        prediction.resolution_rule = sanitize_text(resolution_rule)
    if verification_source:
        prediction.verification_source = sanitize_text(verification_source)
    if is_featured is not None:
        prediction.is_featured = bool(is_featured)

    log_admin_action(
        admin_id=admin_id,
        action="update_prediction",
        target_type="prediction",
        target_id=prediction.id,
        metadata={"title": prediction.title},
    )
    db.session.commit()
    return prediction


def place_prediction_vote(
    user_id: int,
    prediction_id: int,
    option_id: int,
    stake: int,
) -> PredictionVote:
    prediction = (
        db.session.query(Prediction)
        .filter(Prediction.id == prediction_id)
        .with_for_update()
        .first()
    )
    if not prediction or prediction.is_deleted:
        raise PredictionError("Pronostic introuvable.")

    if not prediction.is_bettable:
        if prediction.status == "open" and prediction.closes_at <= utcnow():
            prediction.status = "closed"
            db.session.commit()
        raise PredictionError("Les participations pour ce pronostic sont clôturées.")

    if stake < prediction.min_stake or stake > prediction.max_stake:
        raise PredictionError(
            f"La mise doit être comprise entre {prediction.min_stake} et {prediction.max_stake} points."
        )

    existing_vote = PredictionVote.query.filter_by(
        prediction_id=prediction.id, user_id=user_id
    ).first()
    if existing_vote:
        raise PredictionError("Vous avez déjà validé votre pronostic sur cet événement.")

    option = PredictionOption.query.filter_by(
        id=option_id, prediction_id=prediction.id
    ).first()
    if not option:
        raise PredictionError("Option de réponse invalide.")

    multiplier = option.implied_multiplier
    potential_payout = max(stake + 1, int(round(stake * multiplier)))

    debit_points(
        user_id=user_id,
        amount=stake,
        transaction_type="prediction_stake",
        description=f"Mise sur « {prediction.title[:60]} » ({option.label})",
        reference_type="prediction",
        reference_id=prediction.id,
    )

    vote = PredictionVote(
        prediction_id=prediction.id,
        option_id=option.id,
        user_id=user_id,
        points_staked=stake,
        potential_payout=potential_payout,
        status="active",
    )
    db.session.add(vote)

    option.total_staked += stake
    option.votes_count += 1
    prediction.total_pool += stake
    prediction.participants_count += 1

    profile = UserProfile.query.filter_by(user_id=user_id).first()
    if profile:
        profile.total_predictions += 1
        profile.xp += 15
        recalculate_user_level(profile)

    check_and_unlock_achievements(user_id)
    db.session.commit()
    return vote


def close_expired_predictions() -> int:
    now = utcnow()
    expired = Prediction.query.filter(
        Prediction.status == "open",
        Prediction.closes_at <= now,
        Prediction.deleted_at.is_(None),
    ).all()
    for pred in expired:
        pred.status = "closed"
    if expired:
        db.session.commit()
    return len(expired)


def resolve_prediction(
    prediction_id: int,
    winning_option_id: int,
    resolver_id: int | None,
    evidence_url: str = "",
    notes: str = "",
) -> dict:
    """Résout officiellement un pronostic, distribue les gains atomiquement et règle les duels associés."""
    from app.services.duel_service import settle_duels_for_prediction

    prediction = (
        db.session.query(Prediction)
        .filter(Prediction.id == prediction_id)
        .with_for_update()
        .first()
    )
    if not prediction or prediction.is_deleted:
        raise PredictionError("Pronostic introuvable.")
    if prediction.status == "resolved":
        raise PredictionError("Ce pronostic a déjà été résolu.")
    if prediction.status == "cancelled":
        raise PredictionError("Un pronostic annulé ne peut plus être résolu.")

    winning_option = PredictionOption.query.filter_by(
        id=winning_option_id, prediction_id=prediction.id
    ).first()
    if not winning_option:
        raise PredictionError("L'option gagnante sélectionnée n'appartient pas à ce pronostic.")

    now = utcnow()
    prediction.status = "resolved"
    prediction.winning_option_id = winning_option.id
    prediction.resolved_at = now
    prediction.resolved_by_id = resolver_id
    prediction.resolution_evidence_url = sanitize_text(evidence_url)
    prediction.resolution_notes = sanitize_text(notes)

    for opt in prediction.options:
        opt.is_winner = opt.id == winning_option.id

    votes = PredictionVote.query.filter_by(
        prediction_id=prediction.id, status="active"
    ).all()

    winners_count = 0
    losers_count = 0
    total_distributed = 0

    for vote in votes:
        profile = UserProfile.query.filter_by(user_id=vote.user_id).first()
        if vote.option_id == winning_option.id:
            winners_count += 1
            vote.status = "won"
            vote.settled_at = now

            level_mult = profile.level.reward_multiplier if (profile and profile.level) else 1.0
            streak_bonus_pct = min((profile.current_streak if profile else 0) * 0.05, 0.25)
            payout = int(round(vote.potential_payout * level_mult * (1.0 + streak_bonus_pct)))
            vote.points_won = payout
            total_distributed += payout

            credit_points(
                user_id=vote.user_id,
                amount=payout,
                transaction_type="prediction_win",
                description=f"Victoire pronostic : « {prediction.title[:55]} » (+{payout} pts)",
                reference_type="prediction",
                reference_id=prediction.id,
            )

            if profile:
                profile.won_predictions += 1
                profile.current_streak += 1
                profile.best_streak = max(profile.best_streak, profile.current_streak)
                profile.xp += 50
                recalculate_user_level(profile)

            db.session.add(
                Notification(
                    user_id=vote.user_id,
                    notif_type="prediction_resolved",
                    title="Pronostic gagné !",
                    message=f"Votre prédiction « {prediction.title[:60]} » est gagnante : +{payout} pts !",
                    link_url=f"/predictions/{prediction.slug}",
                )
            )
            check_and_unlock_achievements(vote.user_id)
        else:
            losers_count += 1
            vote.status = "lost"
            vote.points_won = 0
            vote.settled_at = now

            if profile:
                profile.lost_predictions += 1
                profile.lifetime_points_lost += vote.points_staked
                profile.current_streak = 0
                profile.xp += 10
                recalculate_user_level(profile)

            db.session.add(
                Notification(
                    user_id=vote.user_id,
                    notif_type="prediction_resolved",
                    title="Résultat d'un pronostic",
                    message=f"Le pronostic « {prediction.title[:60]} » a été résolu ({winning_option.label}).",
                    link_url=f"/predictions/{prediction.slug}",
                )
            )

    duels_settled = settle_duels_for_prediction(prediction.id, winning_option.id)

    log_admin_action(
        admin_id=resolver_id,
        action="resolve_prediction",
        target_type="prediction",
        target_id=prediction.id,
        metadata={
            "winning_option": winning_option.label,
            "winners": winners_count,
            "losers": losers_count,
            "distributed_points": total_distributed,
            "duels_settled": duels_settled,
        },
    )

    db.session.commit()
    return {
        "prediction_id": prediction.id,
        "winning_option": winning_option.label,
        "winners_count": winners_count,
        "losers_count": losers_count,
        "total_distributed": total_distributed,
        "duels_settled": duels_settled,
    }


def cancel_prediction(
    prediction_id: int,
    admin_id: int,
    reason: str = "Événement annulé par la modération.",
) -> dict:
    """Annule un pronostic et rembourse atomiquement toutes les mises et duels associés."""
    prediction = (
        db.session.query(Prediction)
        .filter(Prediction.id == prediction_id)
        .with_for_update()
        .first()
    )
    if not prediction or prediction.is_deleted:
        raise PredictionError("Pronostic introuvable.")
    if prediction.status in ("resolved", "cancelled"):
        raise PredictionError("Ce pronostic est déjà résolu ou annulé.")

    clean_reason = sanitize_text(reason) or "Annulé par l'administration."
    now = utcnow()
    prediction.status = "cancelled"
    prediction.resolved_at = now
    prediction.resolved_by_id = admin_id
    prediction.resolution_notes = clean_reason

    votes = PredictionVote.query.filter_by(
        prediction_id=prediction.id, status="active"
    ).all()
    refunded_votes = 0
    total_refunded = 0

    for vote in votes:
        vote.status = "refunded"
        vote.settled_at = now
        credit_points(
            user_id=vote.user_id,
            amount=vote.points_staked,
            transaction_type="prediction_refund",
            description=f"Remboursement pronostic annulé : « {prediction.title[:50]} »",
            reference_type="prediction",
            reference_id=prediction.id,
            count_as_earned=False,
        )
        db.session.add(
            Notification(
                user_id=vote.user_id,
                notif_type="system",
                title="Pronostic annulé — Mise remboursée",
                message=f"« {prediction.title[:60]} » a été annulé ({clean_reason}). +{vote.points_staked} pts remboursés.",
                link_url=f"/predictions/{prediction.slug}",
            )
        )
        refunded_votes += 1
        total_refunded += vote.points_staked

    duels = Duel.query.filter(
        Duel.prediction_id == prediction.id,
        Duel.status.in_(["pending", "accepted"]),
    ).all()
    refunded_duels = 0

    for duel in duels:
        duel.status = "cancelled"
        duel.resolved_at = now
        parts = DuelParticipant.query.filter_by(duel_id=duel.id).all()
        for part in parts:
            if part.points_staked > 0:
                credit_points(
                    user_id=part.user_id,
                    amount=part.points_staked,
                    transaction_type="duel_refund",
                    description=f"Remboursement duel #{duel.id} (pronostic annulé)",
                    reference_type="duel",
                    reference_id=duel.id,
                    count_as_earned=False,
                )
                total_refunded += part.points_staked
        refunded_duels += 1

    log_admin_action(
        admin_id=admin_id,
        action="cancel_prediction",
        target_type="prediction",
        target_id=prediction.id,
        metadata={
            "reason": clean_reason,
            "refunded_votes": refunded_votes,
            "refunded_duels": refunded_duels,
            "total_refunded_points": total_refunded,
        },
    )
    db.session.commit()
    return {
        "prediction_id": prediction.id,
        "refunded_votes": refunded_votes,
        "refunded_duels": refunded_duels,
        "total_refunded": total_refunded,
    }
