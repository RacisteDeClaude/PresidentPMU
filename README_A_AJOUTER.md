## Fonctionnement global
ActuBet Auto est une API Flask de paris sur l'actualité. Chaque pari a une
règle d'oracle (RSS, cours du Bitcoin via CoinGecko, météo via Open-Meteo) et
une date limite. L'oracle classe le pari VRAI ou FAUX automatiquement.
Les mises utilisent des **points virtuels** (pas d'argent réel).

## Routes de l'API
| Méthode | Route | Rôle |
|---|---|---|
| POST | /paris | Créer un pari |
| GET | /paris | Lister les paris |
| GET | /paris/<id> | Détail d'un pari |
| PUT/PATCH | /paris/<id> | Modifier un pari |
| DELETE | /paris/<id> | Supprimer un pari |
(à adapter aux routes réelles)

## Lancement avec Docker
```
docker compose up --build
```
Puis ouvrir http://localhost:5000. Les données sont conservées dans le volume
`actubet_data`.

## Git et CI/CD
Branches `main` (stable) et `develop` (travail), fusion par pull request.
Le pipeline GitHub Actions lance : black, ruff, pytest (qualité), bandit,
pip-audit, gitleaks (sécurité), puis construit et pousse l'image sur Docker Hub
depuis `main`. Les identifiants sont dans les secrets GitHub.

## Sécurité
Validation des entrées, gestion des erreurs, délais d'attente (timeout) sur les
appels externes, aucun secret dans le code, conteneur sans droits root,
dépendances analysées.

## Monitoring (débutant)
Vérifier que ça fonctionne : route GET /health, logs `docker compose logs`.
En production on surveillerait : disponibilité, erreurs 5xx, temps de réponse,
échecs des sources externes (CoinGecko, RSS, Open-Meteo).

## Problèmes rencontrés / Solutions / Améliorations possibles
- Problème : ...
- Solution ou contournement : ...
- Améliorations : authentification JWT, base de données, historique des paris.
