FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY actubet_auto/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn

COPY actubet_auto/ .

# Utilisateur non-root + dossier instance (base de données Flask)
RUN useradd -m appuser && mkdir -p /app/instance && chown -R appuser /app
USER appuser

EXPOSE 5000

# "app:app" = fichier app.py, objet Flask nommé app
CMD ["gunicorn", "-b", "0.0.0.0:5000", "app:app"]
