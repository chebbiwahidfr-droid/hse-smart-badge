"""
app.py — Application HSE : pointage, accueil visiteurs, poste de garde
et point de rassemblement.

Organisation du fichier (de haut en bas) :
    1. Configuration et constantes
    2. Base de données SQLite (connexion, création des tables, données de démo)
    3. Fonctions métier (pointage, QR code, compteurs)
    4. Routes : Poste de garde        (index.html)
    5. Routes : Accueil visiteurs     (accueil.html)
    6. Routes : Point de rassemblement (scan.html)
    7. Routes : Pointage              (appelées par les pointeuses)
    8. Lancement de l'application

Lancement :  python app.py
Données de démo :  python app.py demo
"""

import csv
import hmac
import io
import os
import sqlite3
import sys
from datetime import datetime

import segno
from flask import (Flask, flash, g, jsonify, redirect, render_template,
                   request, url_for)

# ---------------------------------------------------------------------------
# 1. CONFIGURATION ET CONSTANTES
# ---------------------------------------------------------------------------

app = Flask(__name__)

# Clé secrète nécessaire pour les messages "flash". À changer en production
# (définir la variable d'environnement SECRET_KEY sur le serveur).
app.secret_key = os.environ.get("SECRET_KEY", "changer-cette-cle-en-production")

# Le fichier de base de données est créé à côté de app.py.
CHEMIN_BASE = os.environ.get("HSE_DB_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "hse.db"))

# Statuts possibles. On les centralise ici : si un nom change, on le modifie
# à un seul endroit.
PRESENT = "Présent"
ABSENT = "Absent"
SORTI = "Sorti"
EN_SECURITE = "Mis en Sécurité"

# Types d'événements acceptés par la route de pointage.
EVENEMENT_ARRIVEE = "arrivee"
EVENEMENT_PAUSE = "pause"
EVENEMENT_FIN_POSTE = "fin_poste"


# ---------------------------------------------------------------------------
# 2. BASE DE DONNÉES SQLITE
# ---------------------------------------------------------------------------

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS personnel (
    matricule TEXT PRIMARY KEY,
    nom       TEXT NOT NULL,
    prenom    TEXT NOT NULL,
    statut    TEXT NOT NULL DEFAULT 'Absent'
            CHECK (statut IN ('Absent', 'Présent', 'Mis en Sécurité'))
);

CREATE TABLE IF NOT EXISTS visiteurs (
    id         TEXT PRIMARY KEY,
    nom        TEXT NOT NULL,
    prenom     TEXT NOT NULL,
    entreprise TEXT,
    hote       TEXT,
    statut     TEXT NOT NULL DEFAULT 'Sorti'
                   CHECK (statut IN ('Présent', 'Sorti', 'Mis en Sécurité')),
    arrivee    TEXT
);
"""


def ouvrir_connexion():
    """Ouvre une connexion SQLite configurée (accès aux colonnes par nom)."""
    connexion = sqlite3.connect(CHEMIN_BASE, timeout=10)
    connexion.row_factory = sqlite3.Row
    return connexion


def get_db():
    """Retourne la connexion de la requête en cours (une seule par requête)."""
    if "db" not in g:
        g.db = ouvrir_connexion()
    return g.db


@app.teardown_appcontext
def fermer_db(erreur=None):
    """Ferme automatiquement la connexion à la fin de chaque requête."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Crée les tables si elles n'existent pas encore."""
    connexion = ouvrir_connexion()
    # Le mode WAL permet de lire et d'écrire en même temps : indispensable
    # quand le poste de garde, l'accueil et le rassemblement sont utilisés
    # simultanément.
    connexion.execute("PRAGMA journal_mode=WAL")
    connexion.executescript(SCHEMA_SQL)
    connexion.commit()
    connexion.close()


def inserer_donnees_demo():
    """Ajoute quelques employés fictifs pour tester (python app.py demo)."""
    employes = [
        ("EMP-001", "Ben Salah", "Karim"),
        ("EMP-002", "Trabelsi", "Sonia"),
        ("EMP-003", "Gharbi", "Mehdi"),
        ("EMP-004", "Jlassi", "Amel"),
        ("EMP-005", "Mansouri", "Walid"),
        ("EMP-006", "Chaouch", "Ines"),
    ]
    connexion = ouvrir_connexion()
    connexion.executemany(
        "INSERT OR IGNORE INTO personnel (matricule, nom, prenom) VALUES (?, ?, ?)",
        employes,
    )
    connexion.commit()
    connexion.close()


# ---------------------------------------------------------------------------
# 3. FONCTIONS MÉTIER
# ---------------------------------------------------------------------------

def prochain_id_visiteur(db):
    """Génère le prochain identifiant visiteur : VIS-001, VIS-002, ..."""
    ligne = db.execute(
        "SELECT id FROM visiteurs "
        "ORDER BY CAST(SUBSTR(id, 5) AS INTEGER) DESC LIMIT 1"
    ).fetchone()
    numero = int(ligne["id"][4:]) + 1 if ligne else 1
    return f"VIS-{numero:03d}"


def generer_qr_svg(contenu):
    """
    Génère un QR code au format SVG (image vectorielle, nette à l'impression).
    Le QR contient simplement l'ID du visiteur : la douchette le lit comme
    si on tapait "VIS-001" au clavier.
    """
    return segno.make(contenu, error="m").svg_inline(scale=6, border=1)


def appliquer_pointage(db, id_personne, evenement, badge_ok, empreinte_ok):
    """
    Applique les règles de pointage et retourne (réponse_json, code_http).

    Règles :
      - Pause       : empreinte seule -> l'événement est ignoré.
      - Arrivée     : badge + empreinte obligatoires -> statut "Présent".
      - Fin de poste: badge + empreinte obligatoires -> statut "Absent".
    """
    # Pauses : on ne touche à rien.
    if evenement == EVENEMENT_PAUSE:
        return {"ok": True, "action": "ignore",
                "message": "Pause ignorée : aucun changement de statut."}, 200

    if evenement not in (EVENEMENT_ARRIVEE, EVENEMENT_FIN_POSTE):
        return {"ok": False, "message": "Type d'événement inconnu."}, 400

    # Arrivée / fin de poste : la double validation est obligatoire.
    if not (badge_ok and empreinte_ok):
        return {"ok": False, "action": "refuse",
                "message": "Double validation requise (badge + empreinte)."}, 403

    employe = db.execute(
        "SELECT nom, prenom FROM personnel WHERE matricule = ?", (id_personne,)
    ).fetchone()
    if employe is None:
        return {"ok": False, "message": "Employé inconnu."}, 404

    nouveau_statut = PRESENT if evenement == EVENEMENT_ARRIVEE else ABSENT
    db.execute("UPDATE personnel SET statut = ? WHERE matricule = ?",
               (nouveau_statut, id_personne))
    db.commit()
    return {"ok": True, "action": "mis_a_jour", "statut": nouveau_statut,
            "message": f"{employe['prenom']} {employe['nom']} : {nouveau_statut}."}, 200


def compter_restants(db):
    """Retourne (restants, en_securite) sur l'ensemble employés + visiteurs."""
    restants = 0
    en_securite = 0
    for table in ("personnel", "visiteurs"):
        restants += db.execute(
            f"SELECT COUNT(*) FROM {table} WHERE statut = ?", (PRESENT,)
        ).fetchone()[0]
        en_securite += db.execute(
            f"SELECT COUNT(*) FROM {table} WHERE statut = ?", (EN_SECURITE,)
        ).fetchone()[0]
    return restants, en_securite


# ---------------------------------------------------------------------------
# 4. POSTE DE GARDE  (index.html)
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    """Page du poste de garde. Les données arrivent via /api/presence."""
    return render_template("index.html")


@app.route("/api/presence")
def api_presence():
    """
    Retourne en JSON la liste de toutes les personnes à afficher
    et les compteurs. La page du poste de garde l'interroge toutes les 3 s.
    """
    db = get_db()
    personnes = []

    # Tous les employés (les absents apparaissent en gris).
    for ligne in db.execute("SELECT matricule, nom, prenom, statut FROM personnel"):
        personnes.append({
            "id": ligne["matricule"], "nom": ligne["nom"], "prenom": ligne["prenom"],
            "type": "Employé", "detail": "", "statut": ligne["statut"],
        })

    # Seulement les visiteurs actuellement sur le site.
    for ligne in db.execute(
        "SELECT id, nom, prenom, entreprise, statut, arrivee "
        "FROM visiteurs WHERE statut IN (?, ?)", (PRESENT, EN_SECURITE)
    ):
        heure = (ligne["arrivee"] or "")[11:16]
        detail = ligne["entreprise"] or ""
        if heure:
            detail = f"{detail} · arrivé à {heure}" if detail else f"arrivé à {heure}"
        personnes.append({
            "id": ligne["id"], "nom": ligne["nom"], "prenom": ligne["prenom"],
            "type": "Visiteur", "detail": detail, "statut": ligne["statut"],
        })

    # Tri : présents d'abord, puis mis en sécurité, puis absents ; ensuite A-Z.
    ordre = {PRESENT: 0, EN_SECURITE: 1}
    personnes.sort(key=lambda p: (ordre.get(p["statut"], 2),
                                  p["nom"].lower(), p["prenom"].lower()))

    # "Sur site" = présent OU déjà mis en sécurité (physiquement dans l'usine).
    sur_site = [p for p in personnes if p["statut"] in (PRESENT, EN_SECURITE)]
    return jsonify({
        "total": len(sur_site),
        "employes": sum(1 for p in sur_site if p["type"] == "Employé"),
        "visiteurs": sum(1 for p in sur_site if p["type"] == "Visiteur"),
        "en_securite": sum(1 for p in sur_site if p["statut"] == EN_SECURITE),
        "personnes": personnes,
    })


# ---------------------------------------------------------------------------
# 5. ACCUEIL VISITEURS  (accueil.html)
# ---------------------------------------------------------------------------

@app.route("/accueil")
def accueil(import_result=None):
    """
    Page de l'accueil. Paramètres d'URL possibles :
      ?pret=VIS-001      -> affiche le visiteur inscrit, prêt à être activé
      ?badge=VIS-001     -> affiche le badge (QR code) du visiteur
      &imprimer=1        -> ouvre automatiquement la fenêtre d'impression
    """
    db = get_db()
    pret = badge = qr_svg = None

    id_pret = request.args.get("pret")
    if id_pret:
        pret = db.execute("SELECT * FROM visiteurs WHERE id = ? AND statut = ?",
                          (id_pret, SORTI)).fetchone()

    id_badge = request.args.get("badge")
    if id_badge:
        badge = db.execute("SELECT * FROM visiteurs WHERE id = ?",
                           (id_badge,)).fetchone()
        if badge:
            qr_svg = generer_qr_svg(badge["id"])

    presents = db.execute(
        "SELECT * FROM visiteurs WHERE statut IN (?, ?) "
        "ORDER BY arrivee DESC", (PRESENT, EN_SECURITE)
    ).fetchall()

    return render_template(
        "accueil.html", pret=pret, badge=badge, qr_svg=qr_svg,
        presents=presents, imprimer=request.args.get("imprimer") == "1",
        maintenant=datetime.now().strftime("%d/%m/%Y %H:%M"),
        import_result=import_result,
    )


@app.route("/accueil/inscrire", methods=["POST"])
def accueil_inscrire():
    """Enregistre un visiteur (statut 'Sorti' tant qu'il n'est pas activé)."""
    nom = request.form.get("nom", "").strip()[:60]
    prenom = request.form.get("prenom", "").strip()[:60]
    entreprise = request.form.get("entreprise", "").strip()[:80]
    hote = request.form.get("hote", "").strip()[:120]

    if not nom or not prenom:
        flash("Le nom et le prénom sont obligatoires.", "erreur")
        return redirect(url_for("accueil"))

    db = get_db()
    id_visiteur = prochain_id_visiteur(db)
    db.execute(
        "INSERT INTO visiteurs (id, nom, prenom, entreprise, hote, statut) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (id_visiteur, nom, prenom, entreprise, hote, SORTI),
    )
    db.commit()
    return redirect(url_for("accueil", pret=id_visiteur))


@app.route("/accueil/activer/<id_visiteur>", methods=["POST"])
def accueil_activer(id_visiteur):
    """Bouton « Activer » : le visiteur devient 'Présent' puis on imprime."""
    db = get_db()
    db.execute(
        "UPDATE visiteurs SET statut = ?, arrivee = ? "
        "WHERE id = ? AND statut = ?",
        (PRESENT, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
         id_visiteur, SORTI),
    )
    db.commit()
    return redirect(url_for("accueil", badge=id_visiteur, imprimer=1))


@app.route("/accueil/sortie/<id_visiteur>", methods=["POST"])
def accueil_sortie(id_visiteur):
    """Enregistre la sortie d'un visiteur (il repasse à 'Sorti')."""
    db = get_db()
    db.execute("UPDATE visiteurs SET statut = ? WHERE id = ?",
               (SORTI, id_visiteur))
    db.commit()
    flash(f"Sortie enregistrée pour {id_visiteur}.", "ok")
    return redirect(url_for("accueil"))


def mot_de_passe_admin_valide(mot_de_passe):
    """Vérifie le mot de passe sans le conserver dans le code ou la base."""
    mot_de_passe_configure = os.environ.get("HSE_ADMIN_PASSWORD")
    return bool(mot_de_passe_configure) and hmac.compare_digest(
        (mot_de_passe or "").encode("utf-8"),
        mot_de_passe_configure.encode("utf-8"),
    )


@app.route("/admin/import-csv", methods=["POST"])
def admin_import_csv():
    """Importe ou met à jour les employés depuis un CSV séparé par ; ou ,."""
    if not os.environ.get("HSE_ADMIN_PASSWORD"):
        flash("Import refusé : HSE_ADMIN_PASSWORD n'est pas configuré.", "erreur")
        return redirect(url_for("accueil"))
    if not mot_de_passe_admin_valide(request.form.get("mot_de_passe", "")):
        flash("Import refusé : mot de passe administrateur incorrect.", "erreur")
        return redirect(url_for("accueil"))

    fichier = request.files.get("fichier_csv")
    if fichier is None or not fichier.filename:
        flash("Import impossible : choisissez un fichier CSV.", "erreur")
        return redirect(url_for("accueil"))

    try:
        contenu = fichier.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        flash(
            "Import impossible : le fichier doit être encodé en UTF-8 "
            "(Excel UTF-8 accepté).",
            "erreur",
        )
        return redirect(url_for("accueil"))

    premiere_ligne = contenu.splitlines()[0] if contenu.splitlines() else ""
    separateur = "," if premiere_ligne.count(",") > premiere_ligne.count(";") else ";"
    lecteur = csv.reader(
        io.StringIO(contenu, newline=""), delimiter=separateur, strict=True
    )
    try:
        entetes = next(lecteur, [])
        entetes = [entete.strip().lower() for entete in entetes]
        colonnes = ("matricule", "nom", "prenom")
        if len(entetes) != len(colonnes) or set(entetes) != set(colonnes):
            flash(
                "Import impossible : les colonnes attendues sont "
                "matricule, nom et prenom.",
                "erreur",
            )
            return redirect(url_for("accueil"))

        indices = [entetes.index(colonne) for colonne in colonnes]
        ajoutes = mis_a_jour = 0
        erreurs = []
        db = get_db()
        for numero, ligne in enumerate(lecteur, start=2):
            if len(ligne) != len(colonnes):
                erreurs.append(f"Ligne {numero} : 3 colonnes attendues.")
                continue
            matricule, nom, prenom = (ligne[index].strip() for index in indices)
            if not matricule or not nom or not prenom:
                erreurs.append(f"Ligne {numero} : matricule, nom et prenom sont obligatoires.")
                continue
            existant = db.execute(
                "SELECT 1 FROM personnel WHERE matricule = ?", (matricule,)
            ).fetchone()
            if existant:
                db.execute(
                    "UPDATE personnel SET nom = ?, prenom = ? WHERE matricule = ?",
                    (nom, prenom, matricule),
                )
                mis_a_jour += 1
            else:
                db.execute(
                    "INSERT INTO personnel (matricule, nom, prenom) VALUES (?, ?, ?)",
                    (matricule, nom, prenom),
                )
                ajoutes += 1
        db.commit()
    except csv.Error as erreur_csv:
        flash(f"Import interrompu : CSV invalide ({erreur_csv}).", "erreur")
        return redirect(url_for("accueil"))

    return accueil({
        "ajoutes": ajoutes,
        "mis_a_jour": mis_a_jour,
        "erreurs": erreurs,
    })


# ---------------------------------------------------------------------------
# 6. POINT DE RASSEMBLEMENT  (scan.html)
# ---------------------------------------------------------------------------

@app.route("/scan")
def scan():
    """Écran de crise. Le compteur initial est calculé côté serveur."""
    restants, en_securite = compter_restants(get_db())
    return render_template("scan.html", restants=restants,
                           en_securite=en_securite)


@app.route("/api/securite", methods=["POST"])
def api_securite():
    """
    Reçoit un code scanné par la douchette (matricule employé ou VIS-XXX) et passe
    la personne en 'Mis en Sécurité'. Volontairement minimaliste (1 mise à
    jour + 1 comptage) pour répondre en quelques millisecondes.
    """
    donnees = request.get_json(silent=True) or {}
    code = str(donnees.get("code", "")).strip().upper()
    if not code:
        return jsonify({"resultat": "vide"}), 400

    db = get_db()
    table = "visiteurs" if code.startswith("VIS-") else "personnel"
    identifiant = "id" if table == "visiteurs" else "matricule"
    personne = db.execute(
        f"SELECT nom, prenom, statut FROM {table} WHERE {identifiant} = ?", (code,)
    ).fetchone()

    if personne is None:
        return jsonify({"resultat": "inconnu", "code": code}), 404

    nom_complet = f"{personne['prenom']} {personne['nom']}"

    if personne["statut"] == EN_SECURITE:
        resultat = "deja"
    else:
        # "hors_liste" = la personne était notée absente/sortie mais se
        # présente quand même au rassemblement : on la compte en sécurité
        # et on prévient l'opérateur.
        resultat = "ok" if personne["statut"] == PRESENT else "hors_liste"
        db.execute(f"UPDATE {table} SET statut = ? WHERE {identifiant} = ?",
                   (EN_SECURITE, code))
        db.commit()

    restants, en_securite = compter_restants(db)
    return jsonify({"resultat": resultat, "code": code, "nom": nom_complet,
                    "restants": restants, "en_securite": en_securite})


@app.route("/api/restants")
def api_restants():
    """Compteurs seuls : permet de synchroniser plusieurs postes de scan."""
    restants, en_securite = compter_restants(get_db())
    return jsonify({"restants": restants, "en_securite": en_securite})


@app.route("/api/securite/reinitialiser", methods=["POST"])
def api_securite_reinitialiser():
    """Fin d'exercice : remet tous les 'Mis en Sécurité' à 'Présent'."""
    if not os.environ.get("HSE_ADMIN_PASSWORD"):
        return jsonify({"message": "Action refusée : HSE_ADMIN_PASSWORD n'est pas configuré."}), 403
    donnees = request.get_json(silent=True) or {}
    if not mot_de_passe_admin_valide(str(donnees.get("mot_de_passe", ""))):
        return jsonify({"message": "Mot de passe administrateur incorrect."}), 403

    db = get_db()
    for table in ("personnel", "visiteurs"):
        db.execute(f"UPDATE {table} SET statut = ? WHERE statut = ?",
                   (PRESENT, EN_SECURITE))
    db.commit()
    restants, en_securite = compter_restants(db)
    return jsonify({"restants": restants, "en_securite": en_securite})


# ---------------------------------------------------------------------------
# 7. POINTAGE  (appelé par les pointeuses badge + empreinte)
# ---------------------------------------------------------------------------

@app.route("/pointage")
def pointage_page():
    """Petite page de test pour simuler une pointeuse."""
    return render_template("pointage.html")


@app.route("/api/pointage", methods=["POST"])
def api_pointage():
    """
    Reçoit un événement de pointage au format JSON :
        {"id": "EMP-001", "evenement": "arrivee",
         "badge": true, "empreinte": true}
    "evenement" vaut : arrivee, pause ou fin_poste.
    """
    donnees = request.get_json(silent=True) or {}
    reponse, code_http = appliquer_pointage(
        get_db(),
        str(donnees.get("id", "")).strip().upper(),
        donnees.get("evenement", ""),
        bool(donnees.get("badge")),
        bool(donnees.get("empreinte")),
    )
    return jsonify(reponse), code_http


# ---------------------------------------------------------------------------
# 8. LANCEMENT
# ---------------------------------------------------------------------------

# Création des tables au démarrage (sans effet si elles existent déjà).
init_db()

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "demo":
        inserer_donnees_demo()
        print("Données de démonstration ajoutées (6 employés).")
        sys.exit(0)

    # host="0.0.0.0" : accessible depuis les autres PC du réseau de l'usine.
    # debug=True : à passer à False en production.
    app.run(host="0.0.0.0", port=5000, debug=True)
