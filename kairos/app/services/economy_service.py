from datetime import timedelta
from flask import current_app
from app.extensions import db
from app.models import utcnow
from app.models.economy import Achievement, PointTransaction, UserAchievement
from app.models.social import Notification
from app.models.user import UserLevel, UserProfile


class InsufficientPointsError(Exception):
    pass


class EconomyError(Exception):
    pass


def _lock_profile(user_id: int) -> UserProfile:
    '''Verrouille la ligne UserProfile (SELECT ... FOR UPDATE) pour garantir l'atomicité.'''
    profile = (
        db.session.query(UserProfile)
        .filter(UserProfile.user_id == user_id)
        .with_for_update()
        .first()
    )
    if not profile:
        raise EconomyError("Profil utilisateur introuvable.")
    return profile


def debit_points(
    user_id: int,
    amount: int,
    transaction_type: str,
    description: str,
    reference_type: str | None = None,
    reference_id: int | None = None,
) -> PointTransaction:
    if amount <= 0:
        raise EconomyError("Le montant débité doit être strictement positif.")

    profile = _lock_profile(user_id)
    if profile.points_balance < amount:
        raise InsufficientPointsError(
            f"Solde insuffisant ({profile.points_balance} pts disponibles, {amount} pts requis)."
        )

    before = profile.points_balance
    after = before - amount
    profile.points_balance = after

    tx = PointTransaction(
        user_id=user_id,
        transaction_type=transaction_type,
        amount=-amount,
        balance_before=before,
        balance_after=after,
        reference_type=reference_type,
        reference_id=reference_id,
        description=description[:255],
    )
    db.session.add(tx)
    return tx


def credit_points(
    user_id: int,
    amount: int,
    transaction_type: str,
    description: str,
    reference_type: str | None = None,
    reference_id: int | None = None,
    count_as_earned: bool = True,
) -> PointTransaction:
    if amount <= 0:
        raise EconomyError("Le montant crédité doit être strictement positif.")

    profile = _lock_profile(user_id)
    before = profile.points_balance
    after = before + amount
    profile.points_balance = after
    if count_as_earned:
        profile.lifetime_points_earned += amount

    tx = PointTransaction(
        user_id=user_id,
        transaction_type=transaction_type,
        amount=amount,
        balance_before=before,
        balance_after=after,
        reference_type=reference_type,
        reference_id=reference_id,
        description=description[:255],
    )
    db.session.add(tx)
    return tx


def claim_daily_bonus(user_id: int) -> int:
    profile = _lock_profile(user_id)
    now = utcnow()
    if profile.last_daily_bonus_at and (now - profile.last_daily_bonus_at) < timedelta(hours=20):
        raise EconomyError("Bonus quotidien déjà réclamé aujourd'hui. Revenez demain !")

    base_bonus = current_app.config.get("DAILY_BONUS_POINTS", 150)
    streak_extra = min(profile.current_streak * 15, 150)
    total_bonus = base_bonus + streak_extra

    profile.last_daily_bonus_at = now
    profile.xp += 25

    credit_points(
        user_id=user_id,
        amount=total_bonus,
        transaction_type="daily_bonus",
        description=f"Bonus quotidien (+{base_bonus} pts + {streak_extra} pts bonus série)",
        reference_type="daily_bonus",
        reference_id=user_id,
    )
    recalculate_user_level(profile)
    db.session.commit()
    return total_bonus


def recalculate_user_level(profile: UserProfile) -> UserLevel:
    levels = UserLevel.query.order_by(UserLevel.rank_order.desc()).all()
    accuracy = profile.win_rate
    total_preds = profile.total_predictions

    target_level = None
    for lvl in levels:
        if (
            profile.xp >= lvl.min_xp
            and accuracy >= lvl.min_accuracy
            and total_preds >= lvl.min_predictions
        ):
            target_level = lvl
            break

    if target_level and target_level.id != profile.level_id:
        old_rank = profile.level.rank_order if profile.level else 0
        profile.level_id = target_level.id
        if target_level.rank_order > old_rank:
            db.session.add(
                Notification(
                    user_id=profile.user_id,
                    notif_type="level_up",
                    title=f"Nouveau rang atteint : {target_level.name} !",
                    message=f"Félicitations ! Vous passez au niveau {target_level.name} (multiplicateur x{target_level.reward_multiplier}).",
                    link_url="/dashboard",
                )
            )
    return target_level or profile.level


def check_and_unlock_achievements(user_id: int) -> list[Achievement]:
    profile = db.session.query(UserProfile).filter_by(user_id=user_id).first()
    if not profile:
        return []

    unlocked_ids = {
        ua.achievement_id
        for ua in UserAchievement.query.filter_by(user_id=user_id).all()
    }
    achievements = Achievement.query.filter_by(is_active=True).all()
    newly_unlocked = []

    metrics = {
        "total_predictions": profile.total_predictions,
        "won_predictions": profile.won_predictions,
        "best_streak": profile.best_streak,
        "duels_won": profile.duels_won,
        "points_balance": profile.points_balance,
    }

    for ach in achievements:
        if ach.id in unlocked_ids:
            continue
        current_val = metrics.get(ach.condition_type, 0)
        if current_val >= ach.condition_value:
            db.session.add(UserAchievement(user_id=user_id, achievement_id=ach.id))
            profile.xp += ach.xp_reward
            if ach.points_reward > 0:
                credit_points(
                    user_id=user_id,
                    amount=ach.points_reward,
                    transaction_type="achievement_reward",
                    description=f"Trophée débloqué : {ach.name} (+{ach.points_reward} pts)",
                    reference_type="achievement",
                    reference_id=ach.id,
                )
            db.session.add(
                Notification(
                    user_id=user_id,
                    notif_type="points_won",
                    title=f"Trophée débloqué : {ach.name}",
                    message=f"{ach.description} (+{ach.points_reward} pts, +{ach.xp_reward} XP)",
                    link_url=f"/profile/{profile.user.username}",
                )
            )
            newly_unlocked.append(ach)

    if newly_unlocked:
        recalculate_user_level(profile)
    return newly_unlocked
