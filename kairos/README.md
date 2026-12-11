# KAIROS — Plateforme SaaS de Prédiction sur l'Actualité Mondiale (Étapes 1 à 4)

Plateforme web Full Stack développée avec **Python 3.12, Flask, SQLAlchemy, MySQL 8, Redis, Celery, Gemini API, Tailwind CSS et Docker Compose**.

## Contenu de l'archive (Étapes 1, 2, 3 & 4)

- **Étape 1 — Architecture & Base de données MySQL 8 (`app/models/`)** :
  - 23 tables relationnelles indexées avec contraintes d'intégrité, clés étrangères, soft-delete et audit :
    `users`, `user_profiles`, `user_levels`, `friendships`, `user_follows`, `prediction_categories`, `predictions`, `prediction_options`, `prediction_votes`, `point_transactions`, `achievements`, `user_achievements`, `duels`, `duel_participants`, `comments`, `likes`, `notifications`, `news_sources`, `news`, `ai_engine_configs`, `ai_generation_logs`, `reports`, `admin_logs`.
- **Étape 2 — Backend Flask, Sécurité & Authentification (`app/services/auth_service.py`, `app/routes/auth.py`, `app/utils/security.py`)** :
  - Hachage PBKDF2-SHA256 (600 000 itérations), protection CSRF, assainissement anti-XSS (`bleach`), verrouillage anti-bruteforce après 5 tentatives, rate limiting Redis, jetons signés de réinitialisation de mot de passe et crédit automatique de **1 000 points virtuels** à l'inscription.
- **Étape 3 — Système de Pronostics, Moteur Financier Atomique & Moteur IA Autonome (`app/services/economy_service.py`, `app/services/prediction_service.py`, `app/services/ai_engine_service.py`, `app/tasks/`)** :
  - Verrous SQL pessimistes (`SELECT ... FOR UPDATE`) pour éviter toute double dépense ou corruption de solde, grand livre immuable (`point_transactions`), cotes implicites dynamiques, progression par niveaux et trophées, clôture automatique, résolution officielle et pipeline horaire Celery + Gemini API.
- **Étape 4 — Système de Duels & Dimension Sociale (`app/services/duel_service.py`, `app/services/social_service.py`, `app/routes/duels.py`, `app/routes/social.py`)** :
  - Défis entre amis avec mise sous séquestre et règlement automatique lors de la résolution du pronostic, demandes d'amitié, abonnements, commentaires, likes, notifications et classements dynamiques (général, hebdomadaire, mensuel, taux de réussite, entre amis).

## Lancement rapide avec Docker

```bash
cp .env.example .env
docker compose up --build
```

L'application est accessible sur `http://localhost:5000`.

### Comptes de démonstration pré-chargés (`flask seed-db`)
- **Administrateur** : `admin@kairos-predict.io` / `AdminKairos2026!`
- **Utilisateurs** : `claire@kairos-predict.io` / `ClaireDemo2026!` et `lucas@kairos-predict.io` / `LucasDemo2026!`

## Exécution des tests unitaires & d'intégration

```bash
pytest -v
```
