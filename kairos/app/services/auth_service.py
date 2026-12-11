from datetime import timedelta
from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import or_
from app.extensions import db
from app.models import utcnow
from app.models.economy import PointTransaction
from app.models.social import Notification
from app.models.user import User, UserLevel, UserProfile
from app.utils.security import get_client_ip, sanitize_text


class AuthError(Exception):
    pass


def register_user(
    username: str,
    email: str,
    password: str,
    role: str = "user",
) -> User:
    clean_username = sanitize_text(username)
    clean_email = sanitize_text(email).lower()

    existing = User.query.filter(
        or_(
            db.func.lower(User.username) == clean_username.lower(),
            db.func.lower(User.email) == clean_email,
        )
    ).first()
    if existing:
        if existing.email.lower() == clean_email:
            raise AuthError("Cette adresse e-mail est déjà utilisée.")
        raise AuthError("Ce pseudonyme est déjà pris.")

    starter_level = UserLevel.query.order_by(UserLevel.rank_order.asc()).first()
    if not starter_level:
        starter_level = UserLevel(
            name="Débutant",
            slug="debutant",
            rank_order=1,
            min_xp=0,
            min_accuracy=0.0,
            min_predictions=0,
            badge_color="#64748B",
            badge_icon="compass",
            reward_multiplier=1.0,
        )
        db.session.add(starter_level)
        db.session.flush()

    welcome_points = current_app.config.get("WELCOME_BONUS_POINTS", 1000)

    user = User(
        username=clean_username,
        email=clean_email,
        role=role,
        is_active=True,
    )
    user.set_password(password)
    db.session.add(user)
    db.session.flush()

    profile = UserProfile(
        user_id=user.id,
        display_name=clean_username,
        points_balance=welcome_points,
        lifetime_points_earned=welcome_points,
        level_id=starter_level.id,
    )
    db.session.add(profile)

    ledger = PointTransaction(
        user_id=user.id,
        transaction_type="welcome_bonus",
        amount=welcome_points,
        balance_before=0,
        balance_after=welcome_points,
        reference_type="registration",
        reference_id=user.id,
        description=f"Bonus de bienvenue : +{welcome_points} points virtuels offerts",
    )
    db.session.add(ledger)

    notif = Notification(
        user_id=user.id,
        notif_type="points_won",
        title="Bienvenue sur KAIROS !",
        message=f"Vous avez reçu {welcome_points} points virtuels pour démarrer vos pronostics.",
        link_url="/dashboard",
    )
    db.session.add(notif)

    db.session.commit()
    return user


def authenticate_user(identifier: str, password: str) -> User:
    clean_id = sanitize_text(identifier).lower()
    user = User.query.filter(
        or_(
            db.func.lower(User.email) == clean_id,
            db.func.lower(User.username) == clean_id,
        )
    ).first()

    if not user or user.is_deleted:
        raise AuthError("Identifiants incorrects.")

    if user.is_banned:
        reason = user.ban_reason or "Violation des conditions d'utilisation."
        raise AuthError(f"Compte suspendu : {reason}")

    if user.is_locked:
        remaining = int((user.locked_until - utcnow()).total_seconds() // 60) + 1
        raise AuthError(
            f"Trop de tentatives échouées. Réessayez dans {remaining} minute(s)."
        )

    if not user.check_password(password):
        user.failed_login_attempts += 1
        max_attempts = current_app.config.get("MAX_LOGIN_ATTEMPTS", 5)
        if user.failed_login_attempts >= max_attempts:
            lock_minutes = current_app.config.get("LOGIN_LOCKOUT_MINUTES", 15)
            user.locked_until = utcnow() + timedelta(minutes=lock_minutes)
        db.session.commit()
        raise AuthError("Identifiants incorrects.")

    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = utcnow()
    user.last_login_ip = get_client_ip()
    db.session.commit()
    return user


def generate_reset_token(user: User) -> str:
    serializer = URLSafeTimedSerializer(current_app.config["SECRET_KEY"])
    return serializer.dumps(user.email, salt="kairos-password-reset")


def verify_reset_token(token: str, max_age: int = 1800) -> User | None:
    serializer = URLSafeTimedSerializer(current_app.config["SECRET_KEY"])
    try:
        email = serializer.loads(token, salt="kairos-password-reset", max_age=max_age)
    except (SignatureExpired, BadSignature):
        return None
    return User.query.filter_by(email=email, is_deleted=False, is_banned=False).first()
