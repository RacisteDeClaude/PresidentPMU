from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
    IntegerField,
)
from wtforms.validators import DataRequired, Length, NumberRange, Optional


class CreateDuelForm(FlaskForm):
    opponent_id = SelectField("Adversaire (Ami)", coerce=int, validators=[DataRequired()])
    prediction_id = SelectField("Pronostic support", coerce=int, validators=[DataRequired()])
    option_id = SelectField("Votre réponse", coerce=int, validators=[DataRequired()])
    stake_amount = IntegerField(
        "Mise du duel (points virtuels)",
        default=100,
        validators=[DataRequired(), NumberRange(min=10, max=50000)],
    )
    submit = SubmitField("Lancer le duel")


class CommentForm(FlaskForm):
    content = TextAreaField(
        "Votre analyse ou commentaire",
        validators=[DataRequired(), Length(min=2, max=1000)],
    )
    submit = SubmitField("Publier")


class UpdateProfileForm(FlaskForm):
    display_name = StringField(
        "Nom affiché", validators=[DataRequired(), Length(min=2, max=80)]
    )
    bio = TextAreaField("Biographie", validators=[Optional(), Length(max=300)])
    avatar_url = StringField("URL de l'avatar", validators=[Optional(), Length(max=255)])
    is_public = BooleanField("Profil public visible dans les classements")
    submit = SubmitField("Enregistrer les modifications")
