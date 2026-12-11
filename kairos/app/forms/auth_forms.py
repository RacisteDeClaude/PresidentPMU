from flask_wtf import FlaskForm
from wtforms import BooleanField, PasswordField, StringField, SubmitField
from wtforms.validators import DataRequired, Email, EqualTo, Length, Regexp


class RegisterForm(FlaskForm):
    username = StringField(
        "Pseudonyme",
        validators=[
            DataRequired(message="Le pseudonyme est obligatoire."),
            Length(min=3, max=30, message="Entre 3 et 30 caractères."),
            Regexp(
                r"^[a-zA-Z0-9_.-]+$",
                message="Lettres, chiffres, tirets et underscores uniquement.",
            ),
        ],
    )
    email = StringField(
        "Adresse e-mail",
        validators=[
            DataRequired(message="L'adresse e-mail est obligatoire."),
            Email(message="Format d'adresse e-mail invalide."),
            Length(max=180),
        ],
    )
    password = PasswordField(
        "Mot de passe",
        validators=[
            DataRequired(message="Le mot de passe est obligatoire."),
            Length(min=8, max=128, message="Minimum 8 caractères requis."),
            Regexp(
                r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).+$",
                message="Doit contenir au moins une majuscule, une minuscule et un chiffre.",
            ),
        ],
    )
    confirm_password = PasswordField(
        "Confirmer le mot de passe",
        validators=[
            DataRequired(message="Veuillez confirmer votre mot de passe."),
            EqualTo("password", message="Les mots de passe ne correspondent pas."),
        ],
    )
    accept_terms = BooleanField(
        "J'accepte les règles de la plateforme (points virtuels sans valeur monétaire).",
        validators=[DataRequired(message="Vous devez accepter les conditions d'utilisation.")],
    )
    submit = SubmitField("Créer mon compte (+1 000 pts)")


class LoginForm(FlaskForm):
    identifier = StringField(
        "E-mail ou pseudonyme",
        validators=[DataRequired(message="Identifiant requis."), Length(max=180)],
    )
    password = PasswordField(
        "Mot de passe",
        validators=[DataRequired(message="Mot de passe requis.")],
    )
    remember_me = BooleanField("Rester connecté")
    submit = SubmitField("Se connecter")


class ForgotPasswordForm(FlaskForm):
    email = StringField(
        "Adresse e-mail associée au compte",
        validators=[DataRequired(), Email(), Length(max=180)],
    )
    submit = SubmitField("Envoyer le lien de réinitialisation")


class ResetPasswordForm(FlaskForm):
    password = PasswordField(
        "Nouveau mot de passe",
        validators=[
            DataRequired(),
            Length(min=8, max=128),
            Regexp(
                r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).+$",
                message="Au moins une majuscule, une minuscule et un chiffre.",
            ),
        ],
    )
    confirm_password = PasswordField(
        "Confirmer le nouveau mot de passe",
        validators=[DataRequired(), EqualTo("password")],
    )
    submit = SubmitField("Mettre à jour le mot de passe")
