"""Tests de base pour ActuBet Auto (à compléter avec les vraies routes)."""

import pytest

import app as app_module


@pytest.fixture()
def client():
    app_module.app.config["TESTING"] = True
    with app_module.app.test_client() as test_client:
        yield test_client


def test_application_demarre(client):
    reponse = client.get("/")
    assert reponse.status_code in (200, 302, 404)


def test_route_inconnue_renvoie_404(client):
    reponse = client.get("/cette-route-n-existe-pas")
    assert reponse.status_code == 404


# A ajouter : un test par règle de gestion, par exemple
# - une mise <= 0 est refusée
# - un pari clos ne peut plus être modifié
# - l'oracle classe VRAI si la condition est remplie
# - l'oracle classe FAUX si la date limite est dépassée
