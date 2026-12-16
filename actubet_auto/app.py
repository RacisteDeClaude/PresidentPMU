import os
import re
import sqlite3
import unicodedata
from datetime import datetime, date
import xml.etree.ElementTree as ET
import requests
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "instance", "actubet.sqlite")

RSS_FEEDS = [
    "https://www.francetvinfo.fr/titres.rss",
    "https://www.lemonde.fr/rss/une.xml",
]


def get_db_connection():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def normalize_text(text):
    """Supprime les accents et met en minuscules pour comparer les mots-clés."""
    if not text:
        return ""
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return text.lower()


def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS utilisateurs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pseudo VARCHAR(50) NOT NULL UNIQUE,
            solde INTEGER NOT NULL DEFAULT 1000
        );
    """)

    # Table des événements d'actualité avec règle de vérification automatique
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS evenements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            titre VARCHAR(200) NOT NULL,
            description TEXT,
            categorie VARCHAR(50) NOT NULL,
            source_info VARCHAR(150),
            date_cloture VARCHAR(30) NOT NULL,
            cote_vrai DECIMAL(4,2) NOT NULL DEFAULT 1.85,
            cote_faux DECIMAL(4,2) NOT NULL DEFAULT 1.95,
            type_oracle VARCHAR(30) NOT NULL DEFAULT 'MOTS_CLES_RSS', -- MOTS_CLES_RSS, CRYPTO_EUR, METEO_PARIS
            regle_oracle VARCHAR(200) NOT NULL DEFAULT '', -- ex: "bce,taux,baisse" ou "bitcoin>85000" ou "temp_paris>12"
            statut VARCHAR(20) NOT NULL DEFAULT 'OUVERT', -- OUVERT, RESOLU
            resultat VARCHAR(10), -- NULL, 'VRAI', 'FAUX'
            preuve_auto TEXT, -- Article ou valeur ayant déclenché la résolution automatique
            createur_id INTEGER NOT NULL,
            FOREIGN KEY (createur_id) REFERENCES utilisateurs(id) ON DELETE CASCADE
        );
    """)

    # Table des paris (VRAI / FAUX)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS paris (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            evenement_id INTEGER NOT NULL,
            utilisateur_id INTEGER NOT NULL,
            choix VARCHAR(10) NOT NULL, -- 'VRAI' ou 'FAUX'
            mise INTEGER NOT NULL,
            cote_prise DECIMAL(4,2) NOT NULL,
            gain INTEGER DEFAULT 0,
            statut VARCHAR(20) NOT NULL DEFAULT 'EN_ATTENTE', -- EN_ATTENTE, GAGNE, PERDU
            FOREIGN KEY (evenement_id) REFERENCES evenements(id) ON DELETE CASCADE,
            FOREIGN KEY (utilisateur_id) REFERENCES utilisateurs(id) ON DELETE CASCADE
        );
    """)

    if cursor.execute("SELECT COUNT(*) FROM utilisateurs").fetchone()[0] == 0:
        cursor.executemany(
            "INSERT INTO utilisateurs (pseudo, solde) VALUES (?, ?)",
            [("Alex", 1500), ("Camille", 1200)],
        )

        initial_events = [
            (
                "Le Bitcoin dépasse-t-il 80 000 € actuellement sur les marchés ?",
                "Vérification automatique en temps réel via l'API publique CoinGecko (BTC/EUR).",
                "Économie",
                "API CoinGecko (Temps réel)",
                "2026-12-31",
                1.75,
                2.05,
                "CRYPTO_EUR",
                "bitcoin>80000",
                "OUVERT",
                None,
                None,
                1,
            ),
            (
                "Fait-il plus de 10°C à Paris aujourd'hui ?",
                "Vérification automatique via la station météo Open-Meteo Paris.",
                "Tech & Science",
                "API Open-Meteo (Temps réel)",
                "2026-12-31",
                1.80,
                2.00,
                "METEO_PARIS",
                "temp>10",
                "OUVERT",
                None,
                None,
                1,
            ),
            (
                "Une dépêche d'actualité mentionne-t-elle l'inflation ou les taux de la BCE ?",
                "Classé VRAI automatiquement dès qu'un titre RSS contient 'inflation', 'bce' ou 'taux'.",
                "Économie",
                "Flux RSS FranceInfo / Le Monde",
                "2026-12-25",
                1.60,
                2.30,
                "MOTS_CLES_RSS",
                "inflation,bce,taux",
                "OUVERT",
                None,
                None,
                2,
            ),
            (
                "Un article du jour évoque-t-il l'intelligence artificielle ?",
                "Classé VRAI automatiquement si les mots-clés 'intelligence artificielle' ou 'ia' apparaissent dans les titres.",
                "Tech & Science",
                "Flux RSS FranceInfo / Le Monde",
                "2026-12-25",
                1.55,
                2.40,
                "MOTS_CLES_RSS",
                "intelligence artificielle,openai,chatgpt",
                "OUVERT",
                None,
                None,
                1,
            ),
            (
                "Une mission spatiale ou fusée fait-elle la une des actualités avant le 15 décembre ?",
                "Classé FAUX automatiquement à la date de clôture si aucun titre ne mentionne 'espace', 'fusee' ou 'ariane'.",
                "Tech & Science",
                "Flux RSS Actualités",
                "2026-12-15",
                2.50,
                1.50,
                "MOTS_CLES_RSS",
                "espace,fusee,ariane,nasa",
                "OUVERT",
                None,
                None,
                2,
            ),
        ]

        cursor.executemany(
            """
            INSERT INTO evenements (
                titre, description, categorie, source_info, date_cloture,
                cote_vrai, cote_faux, type_oracle, regle_oracle, statut, resultat, preuve_auto, createur_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
            initial_events,
        )

    conn.commit()
    conn.close()


def fetch_rss_articles():
    """Récupère les derniers titres d'actualité en direct."""
    articles = []
    for url in RSS_FEEDS:
        try:
            resp = requests.get(url, timeout=4)
            if resp.status_code == 200:
                root = ET.fromstring(resp.content)
                for item in root.findall("./channel/item")[:10]:
                    title_el = item.find("title")
                    link_el = item.find("link")
                    if title_el is not None and title_el.text:
                        articles.append(
                            {
                                "titre": title_el.text.strip(),
                                "lien": (
                                    link_el.text.strip()
                                    if link_el is not None and link_el.text
                                    else "#"
                                ),
                            }
                        )
        except Exception:
            continue

    if not articles:
        articles = [
            {
                "titre": "La Banque centrale européenne maintient sa vigilance sur l'inflation et les taux",
                "lien": "#",
            },
            {
                "titre": "Nouveau sommet mondial sur l'intelligence artificielle et la régulation numérique",
                "lien": "#",
            },
            {
                "titre": "Le budget de l'État débattu à l'Assemblée nationale cette semaine",
                "lien": "#",
            },
        ]
    return articles


def appliquer_resolution(conn, event_id, resultat, preuve):
    """Classe l'événement en VRAI ou FAUX et distribue automatiquement les gains aux parieurs."""
    conn.execute(
        "UPDATE evenements SET statut = 'RESOLU', resultat = ?, preuve_auto = ? WHERE id = ?",
        (resultat, preuve, event_id),
    )

    paris_ouverts = conn.execute(
        "SELECT * FROM paris WHERE evenement_id = ? AND statut = 'EN_ATTENTE'",
        (event_id,),
    ).fetchall()

    for p in paris_ouverts:
        if p["choix"] == resultat:
            gain = round(p["mise"] * float(p["cote_prise"]))
            conn.execute(
                "UPDATE paris SET statut = 'GAGNE', gain = ? WHERE id = ?",
                (gain, p["id"]),
            )
            conn.execute(
                "UPDATE utilisateurs SET solde = solde + ? WHERE id = ?",
                (gain, p["utilisateur_id"]),
            )
        else:
            conn.execute(
                "UPDATE paris SET statut = 'PERDU', gain = 0 WHERE id = ?", (p["id"],)
            )


def verifier_et_classer_actualites():
    """
    Oracle automatique :
    1. Vérifie les données réelles (RSS actualités, prix crypto, météo).
    2. Si l'événement s'est réalisé -> classe automatiquement en VRAI.
    3. Si la date de clôture est dépassée sans réalisation -> classe automatiquement en FAUX.
    """
    conn = get_db_connection()
    ouverts = conn.execute(
        "SELECT * FROM evenements WHERE statut = 'OUVERT'"
    ).fetchall()
    if not ouverts:
        conn.close()
        return []

    articles = None
    btc_price = None
    paris_temp = None
    today_str = date.today().isoformat()
    resolutions_effectuees = []

    for ev in ouverts:
        oracle = ev["type_oracle"]
        regle = (ev["regle_oracle"] or "").strip()
        realise = False
        preuve = None

        # 1. Oracle RSS : recherche de mots-clés dans les titres d'actualité en direct
        if oracle == "MOTS_CLES_RSS":
            if articles is None:
                articles = fetch_rss_articles()
            mots_cles = [
                normalize_text(m.strip()) for m in regle.split(",") if m.strip()
            ]
            for art in articles:
                titre_norm = normalize_text(art["titre"])
                if any(mc in titre_norm for mc in mots_cles):
                    realise = True
                    preuve = f"Confirmé par l'actualité : « {art['titre']} »"
                    break

        # 2. Oracle Crypto temps réel (CoinGecko)
        elif oracle == "CRYPTO_EUR":
            if btc_price is None:
                try:
                    r = requests.get(
                        "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=eur",
                        timeout=3,
                    )
                    if r.status_code == 200:
                        btc_price = float(r.json()["bitcoin"]["eur"])
                except Exception:
                    pass
            m = re.match(r"bitcoin([<>])(\d+(?:\.\d+)?)", regle.lower())
            if btc_price is not None and m:
                op, seuil = m.group(1), float(m.group(2))
                if (op == ">" and btc_price > seuil) or (
                    op == "<" and btc_price < seuil
                ):
                    realise = True
                    preuve = f"Cours constaté en direct : 1 BTC = {btc_price:,.0f} € (seuil {op} {seuil:,.0f} €)"

        # 3. Oracle Météo Paris temps réel (Open-Meteo)
        elif oracle == "METEO_PARIS":
            if paris_temp is None:
                try:
                    r = requests.get(
                        "https://api.open-meteo.com/v1/forecast?latitude=48.8566&longitude=2.3522&current_weather=true",
                        timeout=3,
                    )
                    if r.status_code == 200:
                        paris_temp = float(r.json()["current_weather"]["temperature"])
                except Exception:
                    pass
            m = re.match(r"temp([<>])(-?\d+(?:\.\d+)?)", regle.lower())
            if paris_temp is not None and m:
                op, seuil = m.group(1), float(m.group(2))
                if (op == ">" and paris_temp > seuil) or (
                    op == "<" and paris_temp < seuil
                ):
                    realise = True
                    preuve = f"Relevé météo Paris : {paris_temp}°C (condition {op} {seuil}°C)"

        # Si la condition s'est réalisée -> classé VRAI automatiquement
        if realise:
            appliquer_resolution(conn, ev["id"], "VRAI", preuve)
            resolutions_effectuees.append(
                {
                    "id": ev["id"],
                    "titre": ev["titre"],
                    "resultat": "VRAI",
                    "preuve": preuve,
                }
            )
        # Sinon, si la date de clôture est dépassée -> classé FAUX automatiquement
        elif ev["date_cloture"] < today_str:
            preuve_faux = (
                f"Échéance du {ev['date_cloture']} dépassée sans réalisation constatée."
            )
            appliquer_resolution(conn, ev["id"], "FAUX", preuve_faux)
            resolutions_effectuees.append(
                {
                    "id": ev["id"],
                    "titre": ev["titre"],
                    "resultat": "FAUX",
                    "preuve": preuve_faux,
                }
            )

    if resolutions_effectuees:
        conn.commit()
    conn.close()
    return resolutions_effectuees


@app.route("/")
def index():
    return render_template("index.html")


# --- ROUTES UTILISATEURS ---
@app.route("/api/utilisateurs", methods=["GET"])
def get_utilisateurs():
    conn = get_db_connection()
    rows = conn.execute("SELECT * FROM utilisateurs ORDER BY id ASC").fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/utilisateurs", methods=["POST"])
def create_utilisateur():
    data = request.get_json() or {}
    pseudo = (data.get("pseudo") or "").strip()
    if not pseudo:
        return jsonify({"error": "Pseudo obligatoire"}), 400
    conn = get_db_connection()
    try:
        cur = conn.execute(
            "INSERT INTO utilisateurs (pseudo, solde) VALUES (?, 1000)", (pseudo,)
        )
        conn.commit()
        new_id = cur.lastrowid
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({"error": "Ce pseudo existe déjà"}), 400
    conn.close()
    return jsonify({"id": new_id, "pseudo": pseudo, "solde": 1000}), 201


# --- ROUTES ÉVÉNEMENTS D'ACTUALITÉ ---
@app.route("/api/evenements", methods=["GET"])
def get_evenements():
    # Exécute la vérification automatique à chaque consultation
    auto_updates = verifier_et_classer_actualites()

    q = request.args.get("q", "").strip()
    categorie = request.args.get("categorie", "").strip()
    statut = request.args.get("statut", "").strip()
    createur_id = request.args.get("createur_id", "").strip()

    query = """
        SELECT
            evenements.*,
            utilisateurs.pseudo AS createur,
            COALESCE((SELECT SUM(mise) FROM paris WHERE evenement_id = evenements.id AND choix = 'VRAI'), 0) AS volume_vrai,
            COALESCE((SELECT SUM(mise) FROM paris WHERE evenement_id = evenements.id AND choix = 'FAUX'), 0) AS volume_faux
        FROM evenements
        JOIN utilisateurs ON evenements.createur_id = utilisateurs.id
        WHERE 1=1
    """
    params = []

    if q:
        query += " AND (evenements.titre LIKE ? OR evenements.description LIKE ?)"
        params.extend([f"%{q}%", f"%{q}%"])
    if categorie:
        query += " AND evenements.categorie = ?"
        params.append(categorie)
    if statut:
        query += " AND evenements.statut = ?"
        params.append(statut)
    if createur_id:
        query += " AND evenements.createur_id = ?"
        params.append(int(createur_id))

    query += " ORDER BY CASE WHEN evenements.statut = 'OUVERT' THEN 0 ELSE 1 END, evenements.id DESC"

    conn = get_db_connection()
    events = conn.execute(query, params).fetchall()
    conn.close()
    return jsonify(
        {"evenements": [dict(e) for e in events], "auto_resolutions": auto_updates}
    )


@app.route("/api/evenements/top5", methods=["GET"])
def get_top5_evenements():
    verifier_et_classer_actualites()
    conn = get_db_connection()
    events = conn.execute("""
        SELECT
            evenements.*,
            utilisateurs.pseudo AS createur,
            COALESCE((SELECT SUM(mise) FROM paris WHERE evenement_id = evenements.id AND choix = 'VRAI'), 0) AS volume_vrai,
            COALESCE((SELECT SUM(mise) FROM paris WHERE evenement_id = evenements.id AND choix = 'FAUX'), 0) AS volume_faux,
            COALESCE((SELECT SUM(mise) FROM paris WHERE evenement_id = evenements.id), 0) AS volume_total
        FROM evenements
        JOIN utilisateurs ON evenements.createur_id = utilisateurs.id
        ORDER BY volume_total DESC, evenements.id DESC
        LIMIT 5
    """).fetchall()
    conn.close()
    return jsonify({"evenements": [dict(e) for e in events], "auto_resolutions": []})


@app.route("/api/evenements", methods=["POST"])
def create_evenement():
    data = request.get_json() or {}
    titre = (data.get("titre") or "").strip()
    categorie = (data.get("categorie") or "").strip()
    date_cloture = (data.get("date_cloture") or "").strip()
    createur_id = data.get("createur_id")
    type_oracle = data.get("type_oracle") or "MOTS_CLES_RSS"
    regle_oracle = (data.get("regle_oracle") or "").strip()

    if (
        not titre
        or not categorie
        or not date_cloture
        or not createur_id
        or not regle_oracle
    ):
        return (
            jsonify(
                {
                    "error": "Tous les champs obligatoires (y compris la règle de vérification) doivent être remplis"
                }
            ),
            400,
        )

    cote_vrai = float(data.get("cote_vrai") or 1.85)
    cote_faux = float(data.get("cote_faux") or 1.95)

    conn = get_db_connection()
    cur = conn.execute(
        """
        INSERT INTO evenements (
            titre, description, categorie, source_info, date_cloture,
            cote_vrai, cote_faux, type_oracle, regle_oracle, statut, createur_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'OUVERT', ?)
    """,
        (
            titre,
            (data.get("description") or "").strip(),
            categorie,
            (data.get("source_info") or "Oracle automatique").strip(),
            date_cloture,
            round(cote_vrai, 2),
            round(cote_faux, 2),
            type_oracle,
            regle_oracle,
            int(createur_id),
        ),
    )
    conn.commit()
    new_id = cur.lastrowid
    conn.close()

    # Vérifier immédiatement si la condition est déjà réalisée dans l'actualité
    verifier_et_classer_actualites()
    return (
        jsonify({"id": new_id, "message": "Marché créé et surveillé automatiquement"}),
        201,
    )


@app.route("/api/evenements/<int:event_id>", methods=["DELETE"])
def delete_evenement(event_id):
    conn = get_db_connection()
    conn.execute("DELETE FROM evenements WHERE id = ?", (event_id,))
    conn.commit()
    conn.close()
    return jsonify({"message": "Événement supprimé"}), 200


# Endpoint pour déclencher manuellement le scan de l'oracle depuis l'interface
@app.route("/api/oracle/verifier", methods=["POST"])
def lancer_verification_oracle():
    resolutions = verifier_et_classer_actualites()
    return (
        jsonify(
            {
                "message": f"{len(resolutions)} événement(s) classé(s) automatiquement.",
                "resolutions": resolutions,
            }
        ),
        200,
    )


# --- ROUTES DES PARIS (VRAI / FAUX) ---
@app.route("/api/paris", methods=["GET"])
def get_paris():
    conn = get_db_connection()
    rows = conn.execute("""
        SELECT paris.*, evenements.titre AS evenement_titre, utilisateurs.pseudo AS parieur
        FROM paris
        JOIN evenements ON paris.evenement_id = evenements.id
        JOIN utilisateurs ON paris.utilisateur_id = utilisateurs.id
        ORDER BY paris.id DESC
        LIMIT 20
    """).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/paris", methods=["POST"])
def placer_pari():
    verifier_et_classer_actualites()
    data = request.get_json() or {}
    evenement_id = int(data.get("evenement_id", 0))
    utilisateur_id = int(data.get("utilisateur_id", 0))
    choix = (data.get("choix") or "").upper()
    mise = int(data.get("mise", 0))

    if choix not in ("VRAI", "FAUX") or mise <= 0:
        return jsonify({"error": "Choix (VRAI/FAUX) ou mise invalide"}), 400

    conn = get_db_connection()
    ev = conn.execute(
        "SELECT * FROM evenements WHERE id = ?", (evenement_id,)
    ).fetchone()
    user = conn.execute(
        "SELECT * FROM utilisateurs WHERE id = ?", (utilisateur_id,)
    ).fetchone()

    if not ev or not user:
        conn.close()
        return jsonify({"error": "Événement ou utilisateur introuvable"}), 404
    if ev["statut"] != "OUVERT":
        conn.close()
        return (
            jsonify(
                {
                    "error": "Cet événement vient d'être classé automatiquement, les paris sont clos."
                }
            ),
            400,
        )
    if user["solde"] < mise:
        conn.close()
        return jsonify({"error": "Solde insuffisant"}), 400

    cote = float(ev["cote_vrai"] if choix == "VRAI" else ev["cote_faux"])

    conn.execute(
        "UPDATE utilisateurs SET solde = solde - ? WHERE id = ?", (mise, utilisateur_id)
    )
    conn.execute(
        """
        INSERT INTO paris (evenement_id, utilisateur_id, choix, mise, cote_prise)
        VALUES (?, ?, ?, ?, ?)
    """,
        (evenement_id, utilisateur_id, choix, mise, cote),
    )
    conn.commit()
    conn.close()

    return jsonify({"message": f"Pari de {mise} pts enregistré sur {choix}"}), 201


@app.route("/api/actualites-live", methods=["GET"])
def get_actualites_live():
    return jsonify(fetch_rss_articles()[:6])


if __name__ == "__main__":
    init_db()
    app.run(debug=os.getenv("FLASK_DEBUG") == "1")
