from datetime import timedelta
import pytest
from app import create_app
from app.extensions import db
from app.models import utcnow
from app.models.prediction import PredictionCategory
from app.services.auth_service import AuthError, authenticate_user, register_user
from app.services.duel_service import accept_duel_challenge, create_duel_challenge
from app.services.economy_service import InsufficientPointsError
from app.services.prediction_service import (
    create_prediction,
    place_prediction_vote,
    resolve_prediction,
)
from app.utils.seed import seed_achievements, seed_categories, seed_levels


@pytest.fixture
def app_ctx():
    app = create_app("testing")
    with app.app_context():
        db.create_all()
        seed_levels()
        seed_categories()
        seed_achievements()
        yield app
        db.session.remove()
        db.drop_all()


def test_phase2_auth_and_welcome_bonus(app_ctx):
    user = register_user("alice_test", "alice@example.com", "StrongPass1!")
    assert user.profile.points_balance == 1000
    assert user.profile.level.name == "Débutant"

    logged = authenticate_user("alice_test", "StrongPass1!")
    assert logged.id == user.id

    with pytest.raises(AuthError):
        authenticate_user("alice_test", "WrongPass999")


def test_phase3_prediction_vote_and_atomic_resolution(app_ctx):
    alice = register_user("alice", "alice@test.io", "Pass1234!")
    bob = register_user("bob", "bob@test.io", "Pass1234!")
    cat = PredictionCategory.query.first()

    pred = create_prediction(
        title="La BCE va-t-elle baisser ses taux lors de la prochaine réunion ?",
        description="Test complet du cycle de vie d'un pronostic avec résolution.",
        category_id=cat.id,
        closes_at=utcnow() + timedelta(days=2),
        expected_resolution_at=utcnow() + timedelta(days=3),
        resolution_rule="Communiqué officiel BCE.",
        verification_source="https://www.ecb.europa.eu",
        options_labels=["OUI", "NON"],
        creator_id=alice.id,
    )
    opt_yes, opt_no = pred.options[0], pred.options[1]

    place_prediction_vote(alice.id, pred.id, opt_yes.id, 200)
    place_prediction_vote(bob.id, pred.id, opt_no.id, 300)

    assert alice.profile.points_balance == 800
    assert bob.profile.points_balance == 700

    with pytest.raises(InsufficientPointsError):
        place_prediction_vote(alice.id, pred.id, opt_yes.id, 5000)

    summary = resolve_prediction(pred.id, opt_yes.id, resolver_id=alice.id)
    assert summary["winners_count"] == 1
    assert summary["losers_count"] == 1
    assert alice.profile.points_balance > 1000
    assert bob.profile.points_balance == 700


def test_phase4_duel_escrow_and_settlement(app_ctx):
    u1 = register_user("challenger", "c@test.io", "Pass1234!")
    u2 = register_user("opponent", "o@test.io", "Pass1234!")
    cat = PredictionCategory.query.first()

    pred = create_prediction(
        title="Le Bitcoin dépassera-t-il 120 000 dollars avant fin décembre ?",
        description="Pronostic support pour duel entre amis.",
        category_id=cat.id,
        closes_at=utcnow() + timedelta(days=5),
        expected_resolution_at=utcnow() + timedelta(days=6),
        resolution_rule="CoinMarketCap",
        verification_source="https://coinmarketcap.com",
        options_labels=["OUI", "NON"],
    )
    opt_yes, opt_no = pred.options[0], pred.options[1]

    duel = create_duel_challenge(u1.id, u2.id, pred.id, opt_yes.id, 150)
    assert u1.profile.points_balance == 850

    accept_duel_challenge(duel.id, u2.id, opt_no.id)
    assert u2.profile.points_balance == 850

    resolve_prediction(pred.id, opt_yes.id, resolver_id=u1.id)
    assert u1.profile.points_balance == 1150
    assert u2.profile.points_balance == 850
    assert u1.profile.duels_won == 1
