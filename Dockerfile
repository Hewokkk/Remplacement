# Image applicative (web + worker) — Python 3.12, dépendances gérées par uv.
FROM python:3.12-slim AS base

# L'environnement virtuel est placé HORS de /app : en développement, le montage
# `.:/app` ne doit pas écraser le venv Linux du conteneur par celui de l'hôte.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

# Binaire uv (installation rapide et reproductible via uv.lock).
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /uvx /bin/

WORKDIR /app

# Couche de dépendances (mise en cache tant que pyproject/uv.lock ne changent pas).
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

# Code applicatif.
COPY . .

RUN chmod +x docker/entrypoint.sh

EXPOSE 8000
# Invocation via `sh` : robuste même si le bit exécutable est perdu (montage bind, Windows).
ENTRYPOINT ["sh", "docker/entrypoint.sh"]
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3"]
