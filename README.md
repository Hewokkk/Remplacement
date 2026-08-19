# Gestion des Remplacements

Application web de gestion des demandes et affectations de remplacements de
personnel : saisie par période, workflow à statuts, pilotage mensuel filtrable,
notifications et export vers la paie.

## Stack

- Python 3.12 + Django 5.2 LTS
- PostgreSQL 16
- Templates Django + HTMX (front léger, pas de SPA)
- Django-Q2 (worker asynchrone, broker PostgreSQL — pas de Redis)
- Docker + Docker Compose
- Qualité : `ruff` + `black` + `mypy` + `pytest-django` + `pre-commit`

## Démarrage rapide (Docker, recommandé)

```bash
docker compose -f docker-compose.dev.yml up --build
```

- Application : http://localhost:8000
- Console d'administration : http://localhost:8000/admin
- Authentification simulée (`DEV_AUTH=1`) : connecté d'office en tant que
  `dev.admin` avec le rôle `ADMIN`. Aucun annuaire externe requis en dev.

Créer un compte de secours local (superuser Django) :

```bash
docker compose -f docker-compose.dev.yml exec web python manage.py createsuperuser
```

## Démarrage local (sans Docker, avec uv)

```bash
uv sync                       # crée .venv en Python 3.12 et installe tout
uv run pre-commit install     # active les hooks qualité
# PostgreSQL doit tourner ; sinon fournir DATABASE_URL vers votre instance :
uv run python manage.py migrate
uv run python manage.py runserver
```

## Commandes de qualité

```bash
uv run ruff check .
uv run black --check .
uv run mypy .
uv run pytest
```

## Configuration

Toute la configuration passe par l'environnement (voir [`.env.example`](.env.example)).
Copier en `.env` et adapter. Les points d'intégration (chemin d'export, paramètres
d'authentification, relais SMTP, etc.) y sont regroupés et **ne sont jamais codés
en dur**.

## Structure

```
config/            paquet Django (settings base/dev/prod, urls, wsgi/asgi)
apps/accounts/     modèle utilisateur personnalisé, rôles, auth REMOTE_USER (+ repli dev)
apps/core/         socle (accueil, healthcheck, gabarit de base)
apps/referentiel/  référentiels paramétrables (services, motifs, horaires, fonctions…)
apps/remplacements/ cœur métier : demandes, workflow, saisie et pilotage
docker/            entrypoint des conteneurs
```

## Avancement

- [x] **Phase 1 — Socle** : squelette Django, Docker Compose dev, PostgreSQL,
      outillage qualité, CI, mode `DEV_AUTH`.
- [x] **Phase 2 — Modèle + admin** : modèles, migrations, seeds des référentiels,
      admin Django personnalisé, contraintes et machine à états.
- [x] **Phase 3 — Saisie + workflow** : écran de saisie unique avec saisie par
      période, soumission transactionnelle, journal des modifications.
- [x] **Phase 4 — Pilotage** : grille mensuelle dense, filtres par colonne et tri
      côté serveur (HTMX, `WHERE` indexés), navigation mois par mois, code couleur.
- [ ] Phase 5 — Notifications (worker + envoi SMTP asynchrone)
- [ ] Phase 6 — Export paie
- [ ] Phase 7 — ETL (reprise de données)
- [ ] Phase 8 — SSO production (Kerberos/LDAP)
- [ ] Phase 9 — Statistiques
