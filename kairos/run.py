import os
import click
from app import create_app
from app.extensions import db

app = create_app(os.environ.get("FLASK_ENV", "development"))


@app.cli.command("init-db")
def init_db_command():
    '''Crée toutes les tables MySQL/SQLAlchemy.'''
    db.create_all()
    click.echo("[KAIROS] Base de données initialisée avec succès.")


@app.cli.command("seed-db")
def seed_db_command():
    '''Injecte les niveaux, catégories, trophées, sources d'actualités et données de démonstration.'''
    from app.utils.seed import run_full_seed

    run_full_seed()
    click.echo("[KAIROS] Données initiales et de démonstration chargées.")


@app.cli.command("create-admin")
@click.option("--username", default=lambda: os.environ.get("ADMIN_USERNAME", "admin_kairos"))
@click.option("--email", default=lambda: os.environ.get("ADMIN_EMAIL", "admin@kairos-predict.io"))
@click.option("--password", default=lambda: os.environ.get("ADMIN_PASSWORD", "AdminKairos2026!"))
def create_admin_command(username: str, email: str, password: str):
    '''Crée ou met à jour un compte administrateur sécurisé.'''
    from app.models.user import User
    from app.services.auth_service import register_user

    existing = User.query.filter_by(email=email.lower()).first()
    if existing:
        existing.role = "admin"
        existing.is_active = True
        existing.is_banned = False
        existing.set_password(password)
        db.session.commit()
        click.echo(f"[KAIROS] Compte administrateur mis à jour : {email}")
        return

    register_user(username=username, email=email, password=password, role="admin")
    click.echo(f"[KAIROS] Compte administrateur créé : {username} ({email})")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
