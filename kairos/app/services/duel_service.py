from datetime import timedelta
from sqlalchemy import or_
from app.extensions import db
from app.models import utcnow
from app.models.prediction import Prediction, PredictionOption
from app.models.social import Duel, DuelParticipant, Notification
from app.models.user import User, UserProfile
from app.services.economy_service import (
    check_and_unlock_achievements,
    credit_points,
    debit_points,
)


class DuelError(Exception):
    pass


def create_duel_challenge(
    challenger_id: int,
    opponent_id: int,
    prediction_id: int,
    challenger_option_id: int,
    stake_amount: int,
) -> Duel:
    if challenger_id == opponent_id:
        raise DuelError("Vous ne pouvez pas vous défier vous-même.")
    if stake_amount < 10 or stake_amount > 50000:
        raise DuelError("La mise du duel doit être comprise entre 10 et 50 000 points.")

    opponent = db.session.get(User, opponent_id)
    if not opponent or opponent.is_deleted or opponent.is_banned:
        raise DuelError("Adversaire introuvable ou indisponible.")

    prediction = db.session.get(Prediction, prediction_id)
    if not prediction or not prediction.is_bettable:
        raise DuelError("Ce pronostic n'est plus ouvert aux duels.")

    option = PredictionOption.query.filter_by(
        id=challenger_option_id, prediction_id=prediction.id
    ).first()
    if not option:
        raise DuelError("Option choisie invalide pour ce pronostic.")

    debit_points(
        user_id=challenger_id,
        amount=stake_amount,
        transaction_type="duel_stake",
        description=f"Séquestre duel contre {opponent.username} ({stake_amount} pts)",
        reference_type="duel",
    )

    expires_at = min(prediction.closes_at, utcnow() + timedelta(hours=48))
    duel = Duel(
        prediction_id=prediction.id,
        challenger_id=challenger_id,
        opponent_id=opponent.id,
        stake_amount=stake_amount,
        status="pending",
        expires_at=expires_at,
    )
    db.session.add(duel)
    db.session.flush()

    db.session.add(
        DuelParticipant(
            duel_id=duel.id,
            user_id=challenger_id,
            option_id=option.id,
            is_challenger=True,
            has_accepted=True,
            points_staked=stake_amount,
        )
    )
    db.session.add(
        DuelParticipant(
            duel_id=duel.id,
            user_id=opponent.id,
            option_id=None,
            is_challenger=False,
            has_accepted=False,
            points_staked=0,
        )
    )

    challenger = db.session.get(User, challenger_id)
    db.session.add(
        Notification(
            user_id=opponent.id,
            notif_type="duel_invite",
            title=f"Défi reçu de {challenger.username} !",
            message=f"{challenger.username} vous défie pour {stake_amount} pts sur « {prediction.title[:60]} ».",
            link_url="/duels",
        )
    )

    db.session.commit()
    return duel


def accept_duel_challenge(duel_id: int, opponent_id: int, opponent_option_id: int) -> Duel:
    duel = (
        db.session.query(Duel)
        .filter(Duel.id == duel_id)
        .with_for_update()
        .first()
    )
    if not duel:
        raise DuelError("Duel introuvable.")
    if duel.opponent_id != opponent_id:
        raise DuelError("Vous n'êtes pas le destinataire de ce duel.")
    if duel.status != "pending":
        raise DuelError("Ce duel n'est plus en attente.")
    if duel.expires_at <= utcnow() or not duel.prediction.is_bettable:
        raise DuelError("Ce duel a expiré.")

    challenger_part = DuelParticipant.query.filter_by(
        duel_id=duel.id, user_id=duel.challenger_id
    ).first()
    opponent_part = DuelParticipant.query.filter_by(
        duel_id=duel.id, user_id=opponent_id
    ).first()

    option = PredictionOption.query.filter_by(
        id=opponent_option_id, prediction_id=duel.prediction_id
    ).first()
    if not option:
        raise DuelError("Option invalide.")
    if challenger_part and option.id == challenger_part.option_id:
        raise DuelError("Vous devez choisir une réponse différente de celle de votre adversaire.")

    debit_points(
        user_id=opponent_id,
        amount=duel.stake_amount,
        transaction_type="duel_stake",
        description=f"Acceptation duel #{duel.id} ({duel.stake_amount} pts)",
        reference_type="duel",
        reference_id=duel.id,
    )

    opponent_part.option_id = option.id
    opponent_part.has_accepted = True
    opponent_part.points_staked = duel.stake_amount
    duel.status = "accepted"

    opponent_user = db.session.get(User, opponent_id)
    db.session.add(
        Notification(
            user_id=duel.challenger_id,
            notif_type="duel_invite",
            title=f"{opponent_user.username} a accepté votre duel !",
            message=f"Le duel de {duel.stake_amount * 2} pts au total est officiellement lancé.",
            link_url="/duels",
        )
    )

    db.session.commit()
    return duel


def decline_duel_challenge(duel_id: int, user_id: int) -> Duel:
    duel = (
        db.session.query(Duel)
        .filter(Duel.id == duel_id)
        .with_for_update()
        .first()
    )
    if not duel or duel.status != "pending":
        raise DuelError("Duel introuvable ou non annulable.")
    if user_id not in (duel.challenger_id, duel.opponent_id):
        raise DuelError("Action non autorisée.")

    duel.status = "declined" if user_id == duel.opponent_id else "cancelled"

    credit_points(
        user_id=duel.challenger_id,
        amount=duel.stake_amount,
        transaction_type="duel_refund",
        description=f"Remboursement duel #{duel.id} ({duel.status})",
        reference_type="duel",
        reference_id=duel.id,
        count_as_earned=False,
    )

    db.session.commit()
    return duel


def expire_pending_duels() -> int:
    now = utcnow()
    expired_duels = Duel.query.filter(
        Duel.status == "pending", Duel.expires_at <= now
    ).all()

    for duel in expired_duels:
        duel.status = "expired"
        credit_points(
            user_id=duel.challenger_id,
            amount=duel.stake_amount,
            transaction_type="duel_refund",
            description=f"Remboursement duel expiré #{duel.id}",
            reference_type="duel",
            reference_id=duel.id,
            count_as_earned=False,
        )

    if expired_duels:
        db.session.commit()
    return len(expired_duels)


def settle_duels_for_prediction(prediction_id: int, winning_option_id: int) -> int:
    '''Règle automatiquement tous les duels acceptés liés à un pronostic résolu.'''
    pending_duels = Duel.query.filter_by(
        prediction_id=prediction_id, status="pending"
    ).all()
    for p_duel in pending_duels:
        p_duel.status = "expired"
        credit_points(
            user_id=p_duel.challenger_id,
            amount=p_duel.stake_amount,
            transaction_type="duel_refund",
            description=f"Remboursement duel #{p_duel.id} (pronostic résolu avant acceptation)",
            reference_type="duel",
            reference_id=p_duel.id,
            count_as_earned=False,
        )

    active_duels = Duel.query.filter_by(
        prediction_id=prediction_id, status="accepted"
    ).all()
    now = utcnow()
    settled_count = 0

    for duel in active_duels:
        parts = DuelParticipant.query.filter_by(duel_id=duel.id).all()
        winner_part = next((p for p in parts if p.option_id == winning_option_id), None)
        loser_part = next((p for p in parts if p.option_id != winning_option_id), None)

        total_pot = duel.stake_amount * 2
        duel.resolved_at = now

        if winner_part and loser_part:
            duel.status = "resolved"
            duel.winner_id = winner_part.user_id
            winner_part.points_won = total_pot

            credit_points(
                user_id=winner_part.user_id,
                amount=total_pot,
                transaction_type="duel_win",
                description=f"Victoire duel #{duel.id} (+{total_pot} pts)",
                reference_type="duel",
                reference_id=duel.id,
            )

            win_profile = UserProfile.query.filter_by(user_id=winner_part.user_id).first()
            lose_profile = UserProfile.query.filter_by(user_id=loser_part.user_id).first()
            if win_profile:
                win_profile.duels_won += 1
                win_profile.xp += 60
            if lose_profile:
                lose_profile.duels_lost += 1
                lose_profile.lifetime_points_lost += duel.stake_amount

            db.session.add(
                Notification(
                    user_id=winner_part.user_id,
                    notif_type="duel_result",
                    title="Victoire en Duel !",
                    message=f"Vous remportez le duel #{duel.id} et gagnez {total_pot} pts !",
                    link_url="/duels",
                )
            )
            db.session.add(
                Notification(
                    user_id=loser_part.user_id,
                    notif_type="duel_result",
                    title="Résultat d'un Duel",
                    message=f"Vous avez perdu le duel #{duel.id} (-{duel.stake_amount} pts).",
                    link_url="/duels",
                )
            )
            check_and_unlock_achievements(winner_part.user_id)
        else:
            duel.status = "draw"
            for part in parts:
                credit_points(
                    user_id=part.user_id,
                    amount=duel.stake_amount,
                    transaction_type="duel_refund",
                    description=f"Égalité duel #{duel.id} : mise remboursée",
                    reference_type="duel",
                    reference_id=duel.id,
                    count_as_earned=False,
                )

        settled_count += 1

    return settled_count


def get_user_duels_grouped(user_id: int) -> dict:
    duels = (
        Duel.query.filter(
            or_(Duel.challenger_id == user_id, Duel.opponent_id == user_id)
        )
        .order_by(Duel.created_at.desc())
        .all()
    )
    return {
        "pending_received": [
            d for d in duels if d.status == "pending" and d.opponent_id == user_id
        ],
        "pending_sent": [
            d for d in duels if d.status == "pending" and d.challenger_id == user_id
        ],
        "active": [d for d in duels if d.status == "accepted"],
        "completed": [
            d for d in duels if d.status in ("resolved", "draw", "declined", "expired", "cancelled")
        ],
    }
