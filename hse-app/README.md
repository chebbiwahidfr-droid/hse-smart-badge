# Application HSE — Sécurité usine

Application Flask (Python) + SQLite + Tailwind CSS pour :
- le **poste de garde** (`/`) : total des personnes présentes, liste vert/gris, recherche ;
- l'**accueil** (`/accueil`) : inscription visiteur, activation, badge QR code imprimable ;
- le **point de rassemblement** (`/scan`) : douchette, mise en sécurité instantanée ;
- le **pointage** (`POST /api/pointage`) : matricule + empreinte à l'arrivée et en fin de poste, pause ignorée ;
- l'**administration** (`/accueil`) : import protégé du personnel depuis un fichier CSV.

## Installation (une seule fois)
    python -m venv venv
    venv\Scripts\activate          (Windows)   |   source venv/bin/activate   (Linux / Mac)
    pip install -r requirements.txt

## Lancement
    python app.py
Puis ouvrir http://localhost:5000

## Données de démonstration
    python app.py demo

## Import du personnel
Dans la zone « Administration » de `/accueil`, choisissez un fichier CSV et saisissez le mot de passe administrateur.
Le fichier doit contenir les colonnes `matricule`, `nom` et `prenom`, séparées par un point-virgule ou une virgule.
Les fichiers encodés en UTF-8 avec BOM (format courant d'Excel) sont acceptés. L'import ajoute les nouveaux
matricules et met à jour le nom et le prénom des matricules existants sans changer leur statut ; les résultats
et les numéros des lignes en erreur sont affichés après l'import.

Avant le lancement, configurez le mot de passe dans la variable d'environnement `HSE_ADMIN_PASSWORD`
sur le poste qui exécute l'application. Si cette variable est absente, l'import et la réinitialisation
du point de rassemblement sont refusés. Ne placez jamais ce mot de passe dans le code ou dans un fichier versionné.

## Structure
    app.py              Toute la logique (base de données, règles, routes)
    templates/          Pages HTML (base.html = gabarit commun)
    hse.db              Base SQLite (créée automatiquement, non publiée sur GitHub)

## Notes
- `personnel.matricule` est l'identifiant unique du personnel. Les visiteurs ont un identifiant `VIS-XXX`,
  une personne visitée (`hote`) et une date d'arrivée (`arrivee`).
- La base locale `hse.db` est créée automatiquement au démarrage et doit rester privée.
- Tailwind est chargé via Internet (CDN). Sans Internet sur les postes, télécharger la version autonome de Tailwind et la référencer dans templates/base.html.
- Avant la mise en production : définir la variable SECRET_KEY et passer debug=False à la fin de app.py.
