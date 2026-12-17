# Mode d'emploi du kit (dans l'ordre)

1. Dans le dépôt : `git checkout develop` (ou `git checkout -b develop`).
2. Dézipper le kit **à la racine** du dépôt (à côté de `actubet_auto/`).
3. Vérifier que `actubet_auto/app.py` contient bien un objet nommé `app`.
4. En local :
   cd actubet_auto
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt -r requirements-dev.txt
   black .        # reformate le code
   ruff check .   # corrige les avertissements
   python -m pytest -q
   bandit -r . -x ./tests -ll
   pip-audit -r requirements.txt
5. Docker : `docker compose up --build` puis ouvrir http://localhost:5000
   (dans app.py : lancer sur host 0.0.0.0 ; les données restent dans
   le dossier `instance/`, conservé par le volume Docker).
6. Docker Hub : hub.docker.com > Account settings > Personal access tokens.
   GitHub : Settings > Secrets and variables > Actions > New repository secret :
   DOCKERHUB_USERNAME et DOCKERHUB_TOKEN.
7. Envoyer :
   git add . && git commit -m "ci: pipeline, docker, tests" && git push -u origin develop
8. Sur GitHub : ouvrir une pull request develop -> main, attendre les coches
   vertes, fusionner. L'image part sur Docker Hub.
9. Compléter le README avec README_A_AJOUTER.md (garder les problèmes réels).

## Ce que le kit ne fait pas à ta place (à coder)
- Routes CRUD complètes (GET, POST, PUT/PATCH, DELETE) sur les paris
- Règles : mise > 0, solde jamais négatif, pari clos non modifiable, un seul paiement
- Validation des entrées, timeouts sur CoinGecko/RSS/Open-Meteo
- Route GET /health, authentification (bonus sécurité)
- Un test par règle de gestion
