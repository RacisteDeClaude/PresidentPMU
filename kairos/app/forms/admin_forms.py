from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    DateTimeLocalField,
    FloatField,
    IntegerField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import DataRequired, Length, NumberRange, Optional, URL


class AdminEditPredictionForm(FlaskForm):
    title = StringField(
        "Titre du pronostic",
        validators=[DataRequired(), Length(min=10, max=220)],
    )
    description = TextAreaField(
        "Description",
        validators=[DataRequired(), Length(min=20, max=3000)],
    )
    closes_at = DateTimeLocalField(
        "Date limite de participation (UTC)",
        format="%Y-%m-%dT%H:%M",
        validators=[DataRequired()],
    )
    resolution_rule = TextAreaField(
        "Règle de résolution",
        validators=[DataRequired(), Length(min=10, max=2000)],
    )
    verification_source = StringField(
        "Source officielle de vérification",
        validators=[DataRequired(), Length(min=5, max=500)],
    )
    is_featured = BooleanField("Mettre en avant sur l'accueil")
    submit = SubmitField("Enregistrer les modifications")


class AIConfigForm(FlaskForm):
    is_enabled = BooleanField("Moteur IA autonome activé")
    analysis_interval_minutes = IntegerField(
        "Intervalle d'analyse (minutes)",
        validators=[DataRequired(), NumberRange(min=15, max=1440)],
    )
    max_publications_per_hour = IntegerField(
        "Max publications IA / heure",
        validators=[DataRequired(), NumberRange(min=1, max=30)],
    )
    min_quality_score = FloatField(
        "Score qualité minimum (/100)",
        validators=[DataRequired(), NumberRange(min=10.0, max=100.0)],
    )
    auto_publish_threshold = FloatField(
        "Seuil d'auto-publication (/100)",
        validators=[DataRequired(), NumberRange(min=50.0, max=100.0)],
    )
    gemini_model_name = StringField(
        "Modèle Gemini",
        validators=[DataRequired(), Length(min=3, max=80)],
    )
    daily_token_budget = IntegerField(
        "Budget tokens journalier",
        validators=[DataRequired(), NumberRange(min=10000, max=50000000)],
    )
    generation_system_prompt = TextAreaField(
        "Prompt système — Génération de pronostics",
        validators=[DataRequired(), Length(min=20, max=5000)],
    )
    resolution_system_prompt = TextAreaField(
        "Prompt système — Vérification & Résolution",
        validators=[DataRequired(), Length(min=20, max=3000)],
    )
    submit = SubmitField("Mettre à jour la configuration IA")


class NewsSourceForm(FlaskForm):
    name = StringField(
        "Nom de la source",
        validators=[DataRequired(), Length(min=2, max=120)],
    )
    source_type = SelectField(
        "Type de flux",
        choices=[("rss", "Flux RSS / Atom"), ("newsapi", "NewsAPI"), ("gnews", "GNews")],
        default="rss",
    )
    endpoint_url = StringField(
        "URL du flux / endpoint",
        validators=[DataRequired(), URL(message="URL invalide."), Length(max=500)],
    )
    category_id = SelectField("Catégorie par défaut", coerce=int, validators=[Optional()])
    reliability_score = FloatField(
        "Score de fiabilité (0.1 à 1.0)",
        default=0.85,
        validators=[DataRequired(), NumberRange(min=0.1, max=1.0)],
    )
    submit = SubmitField("Ajouter la source")


class CreateReportForm(FlaskForm):
    target_type = SelectField(
        "Type de contenu",
        choices=[
            ("prediction", "Pronostic"),
            ("comment", "Commentaire"),
            ("user", "Utilisateur"),
            ("dispute_resolution", "Contestation de résolution"),
        ],
        validators=[DataRequired()],
    )
    target_id = IntegerField("ID cible", validators=[DataRequired()])
    reason = StringField(
        "Motif du signalement",
        validators=[DataRequired(), Length(min=3, max=120)],
    )
    details = TextAreaField(
        "Précisions (optionnel)",
        validators=[Optional(), Length(max=1500)],
    )
    submit = SubmitField("Envoyer le signalement")
