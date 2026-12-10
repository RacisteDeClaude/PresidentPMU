# ActuBet Auto — Paris sur l'actualité classés automatiquement VRAI ou FAUX

## Fonctionnement de l'Oracle automatique (`verifier_et_classer_actualites`)
Chaque événement possède une règle de vérification (`type_oracle` + `regle_oracle`) et une date limite :
- **Si la condition se réalise** (détection de mots-clés dans les flux RSS d'actualités, seuil atteint sur le cours du Bitcoin via CoinGecko, ou température relevée via Open-Meteo) : le pari est **automatiquement classé VRAI** avec affichage de la preuve et paiement immédiat des gagnants.
- **Si la date de clôture est dépassée sans réalisation** : le pari est **automatiquement classé FAUX**.

## Lancement
```bash
pip install -r requirements.txt
python app.py
```
Ouvrir `http://127.0.0.1:5000`.
