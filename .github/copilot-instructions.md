# Application HSE : règles du projet

## Objectif
Maintenir un compteur et une liste 100 % exacts, en temps réel, de TOUS les humains
(personnel + visiteurs) présents sur le site, pour le bilan d'évacuation au Point de Rassemblement.

## Technique
- Application dans le dossier `hse-app/` : Python Flask + SQLite (`hse.db`) + Tailwind CSS (CDN).
- Réseau local d'usine. Code propre, modulaire, COMMENTÉ EN FRANÇAIS.
- L'utilisateur est débutant : expliquer chaque modification simplement.

## Interfaces (templates/)
1. `accueil.html` : hôtesse. Inscription visiteur, bouton « Activer » (Présent), QR code imprimé sur
   étiquette collée au dos d'un badge plastique vierge. Contient aussi la zone d'administration
   protégée par mot de passe pour téléverser le CSV du personnel.
2. `index.html` : poste de garde. Total des présents, liste dynamique Vert/Gris, barre de recherche.
3. `scan.html` : point de rassemblement. Douchette en émulation clavier, Fetch asynchrone en moins
   de 100 ms, passage en « Mis en Sécurité ». Gros compteur des restants.
4. `pointage.html` : simulateur de pointeuse biométrique Bodet/Kelio.

## Règles de pointage
- ARRIVÉE : badge + empreinte obligatoires -> « Présent ».
- PAUSE : empreinte seule -> événement IGNORÉ, le statut reste inchangé (« Présent »).
- FIN DE POSTE (soir ou sortie autorisée en milieu de shift) : badge + empreinte obligatoires -> « Absent ».

## Base de données
- `personnel` : matricule (texte libre, clé), nom, prenom, statut (Absent, Présent, Mis en Sécurité).
- `visiteurs` : id (VIS-XXX), nom, prenom, entreprise, hote, statut (Présent, Sorti, Mis en Sécurité),
  arrivee (timestamp).

## Sécurité
- Le bouton « Réinitialiser » de `/scan` et la route `/admin/import-csv` exigent un mot de passe admin.
- Le mot de passe est lu dans la variable d'environnement `HSE_ADMIN_PASSWORD`.
  Ne JAMAIS l'écrire dans le code, ni dans un fichier versionné.
  Si la variable est absente, les actions admin sont refusées.
- Ne jamais publier `hse.db` (données personnelles).

## Contraintes d'intégration et de sécurité (remontées par le responsable IT)
- Les pointeuses Bodet/Kelio sont reliées à la base de données d'une AUTRE filiale du groupe. L'accès aux données est soumis à autorisation, et notre RH ne voit que son propre effectif.
- Un même matricule (ex. 001) peut exister dans les deux filiales : le matricule seul n'est JAMAIS un identifiant unique. Prévoir une clé composée (société + matricule) ou un identifiant de badge unique.
- Minimisation des données : ne stocker que matricule, nom, prénom et statut de présence. Jamais de données biométriques. Les événements concernant des personnes absentes de notre effectif sont ignorés et non stockés.
- Le système doit réussir les tests de sécurité de la DSI avant toute mise en production.
- Les données réelles restent sur le serveur de l'usine, jamais dans Codespaces ni GitHub (données fictives pour développer et démontrer).
- Durcissement à prévoir : désactiver le mode debug, serveur de production (pas le serveur de développement Flask), HTTPS, authentification et rôles (gardien, hôtesse, administrateur), protection CSRF, limitation des tentatives de mot de passe, journal d'audit (imports, réinitialisations), en-têtes de sécurité, Tailwind hébergé localement (pas de CDN), clé secrète sur /api/pointage, sauvegardes, procédure papier de secours.