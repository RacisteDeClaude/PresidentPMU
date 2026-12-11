from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from app.extensions import db, limiter
from app.forms.auth_forms import (
    ForgotPasswordForm,
    LoginForm,
    RegisterForm,
    ResetPasswordForm,
)
from app.models.user import User
from app.services.auth_service import (
    AuthError,
    authenticate_user,
    generate_reset_token,
    register_user,
    verify_reset_token,
)

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


@auth_bp.route("/register", methods=["GET", "POST"])
@limiter.limit("10 per hour")
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))

    form = RegisterForm()
    if form.validate_on_submit():
        try:
            user = register_user(
                username=form.username.data,
                email=form.email.data,
                password=form.password.data,
            )
            login_user(user)
            flash(
                "Compte créé avec succès ! 1 000 points virtuels ont été crédités sur votre portefeuille.",
                "success",
            )
            return redirect(url_for("main.dashboard"))
        except AuthError as exc:
            flash(str(exc), "danger")

    return render_template("auth/register.html", form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("15 per 15 minutes")
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))

    form = LoginForm()
    if form.validate_on_submit():
        try:
            user = authenticate_user(
                identifier=form.identifier.data,
                password=form.password.data,
            )
            login_user(user, remember=form.remember_me.data)
            next_page = request.args.get("next")
            if next_page and next_page.startswith("/") and not next_page.startswith("//"):
                return redirect(next_page)
            return redirect(url_for("main.dashboard"))
        except AuthError as exc:
            flash(str(exc), "danger")

    return render_template("auth/login.html", form=form)


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("Vous avez été déconnecté en toute sécurité.", "info")
    return redirect(url_for("main.index"))


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
@limiter.limit("5 per hour")
def forgot_password():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))

    form = ForgotPasswordForm()
    reset_demo_link = None
    if form.validate_on_submit():
        user = User.query.filter_by(
            email=form.email.data.strip().lower(), is_deleted=False
        ).first()
        if user:
            token = generate_reset_token(user)
            reset_demo_link = url_for("auth.reset_password", token=token, _external=True)
        flash(
            "Si un compte correspond à cette adresse, un lien de réinitialisation a été généré.",
            "info",
        )

    return render_template(
        "auth/forgot_password.html", form=form, reset_demo_link=reset_demo_link
    )


@auth_bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token: str):
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))

    user = verify_reset_token(token)
    if not user:
        flash("Ce lien de réinitialisation est invalide ou a expiré.", "danger")
        return redirect(url_for("auth.forgot_password"))

    form = ResetPasswordForm()
    if form.validate_on_submit():
        user.set_password(form.password.data)
        user.failed_login_attempts = 0
        user.locked_until = None
        db.session.commit()
        flash("Votre mot de passe a été mis à jour. Vous pouvez vous connecter.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/reset_password.html", form=form)
