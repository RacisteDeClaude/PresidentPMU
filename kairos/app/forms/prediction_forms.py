from flask_wtf import FlaskForm
from wtforms import (
    DateTimeLocalField,
    IntegerField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import DataRequired, Length, NumberRange, Optional


class CreatePredictionForm(FlaskForm):
    title = StringField(
        "Question du pronostic",
        validators=[
            DataRequired(message="La question est obligatoire."),
            Length(min=10, max=220, message="Entre 10 et 220 caractères."),
        ],
    )
    category_id = SelectField("Catégorie", coerce=int, validators=[DataRequired()])
    prediction_type = SelectField(
        "Type de pronostic",
        choices=[
            ("yes_no", "Oui / Non"),
            ("multiple_choice", "Choix multiples"),
            ("numeric_threshold", "Seuil numérique"),
            ("deadline", "Date limite"),
        ],
        default="yes_no",
    )
    description = TextAreaField(
        "Contexte & description détaillée",
        validators=[DataRequired(), Length(min=20, max=3000)],
    )
    option_1 = StringField("Réponse 1", validators=[DataRequired(), Length(max=140)], default="OUI")
    option_2 = StringField("Réponse 2", validators=[DataRequired(), Length(max=140)], default="NON")
    option_3 = StringField("Réponse 3 (optionnel)", validators=[Optional(), Length(max=140)])
    option_4 = StringField("Réponse 4 (optionnel)", validators=[Optional(), Length(max=140)])

    closes_at = DateTimeLocalField(
        "Date limite de participation",
        format="%Y-%m-%dT%H:%M",
        validators=[DataRequired()],
    )
    expected_resolution_at = DateTimeLocalField(
        "Date estimée de résolution",
        format="%Y-%m-%dT%H:%M",
        validators=[DataRequired()],
    )
    min_stake = IntegerField(
        "Mise minimale (points)",
        default=10,
        validators=[DataRequired(), NumberRange(min=5, max=5000)],
    )
    max_stake = IntegerField(
        "Mise maximale (points)",
        default=5000,
        validators=[DataRequired(), NumberRange(min=50, max=100000)],
    )
    resolution_rule = TextAreaField(
        "Règle précise de résolution",
        validators=[DataRequired(), Length(min=15, max=2000)],
    )
    verification_source = StringField(
        "Source officielle de vérification",
        validators=[DataRequired(), Length(min=5, max=500)],
    )
    image_url = StringField(
        "URL de l'illustration (optionnel)",
        validators=[Optional(), Length(max=500)],
    )
    submit = SubmitField("Publier le pronostic")


class PlaceVoteForm(FlaskForm):
    option_id = IntegerField("Option choisie", validators=[DataRequired()])
    stake = IntegerField(
        "Points engagés",
        validators=[DataRequired(), NumberRange(min=1, max=100000)],
    )
    submit = SubmitField("Valider mon pronostic")
