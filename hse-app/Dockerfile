# ---------------------------------------------------------------
# Image Docker de l'application HSE
# Base : image officielle Python allégée (à figer par "digest" si la DSI l'exige)
# ---------------------------------------------------------------
FROM python:3.12-slim

# Pas de fichiers .pyc, journaux affichés immédiatement,
# base de données stockée dans le volume /data
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HSE_DB_PATH=/data/hse.db

# Utilisateur système SANS droits administrateur + dossier de données
RUN useradd --system --uid 10001 --no-create-home hse \
    && mkdir /data \
    && chown hse /data

WORKDIR /app

# 1) Les dépendances d'abord (meilleur cache, versions épinglées)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2) Uniquement le code nécessaire (jamais hse.db ni .env : voir .dockerignore)
COPY app.py .
COPY templates ./templates

# Exécution sans droits administrateur
USER hse

EXPOSE 5000

# Vérification de santé : le serveur répond-il ?
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/api/restants', timeout=3)"

# Serveur de production (gunicorn) à la place du serveur de développement Flask
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "--access-logfile", "-", "app:app"]
