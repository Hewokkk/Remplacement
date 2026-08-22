# Gestion des Remplacements

Application web de gestion des demandes et affectations de remplacements de
personnel : saisie par période, workflow à statuts, pilotage mensuel filtrable,
notifications asynchrones et (à venir) export vers la paie. Réécriture d'une base
Microsoft Access vieillissante, en conservant l'apparence et le vocabulaire
d'origine.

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
- **Authentification locale** (login + mot de passe, sans annuaire AD/LDAP). En
  dev, un compte administrateur `admin` / `admin` est créé au démarrage.
- Toute l'administration (référentiels, mails, **comptes utilisateurs**) se fait
  dans l'écran **Paramètres** (accessible aux comptes de rôle Administrateur).

Le démarrage applique les migrations, charge les référentiels, enregistre la
tâche planifiée d'envoi des notifications et amorce le compte admin. Créer /
réinitialiser un compte administrateur ailleurs qu'en dev :

```bash
docker compose -f docker-compose.dev.yml exec web python manage.py creer_admin --username admin --password "…"
```

## Démarrage local (sans Docker, avec uv)

```bash
uv sync                       # crée .venv en Python 3.12 et installe tout
uv run pre-commit install     # active les hooks qualité
# PostgreSQL doit tourner ; sinon fournir DATABASE_URL vers votre instance :
uv run python manage.py migrate
uv run python manage.py charger_referentiels     # référentiels non personnels
uv run python manage.py runserver
```

## Commandes de qualité

```bash
uv run ruff check .
uv run black --check .
uv run mypy .
uv run pytest
```

## Commandes de gestion

```bash
# Charge/actualise les référentiels non personnels (services, horaires, motifs…)
uv run python manage.py charger_referentiels

# Enregistre la planification d'envoi des notifications (idempotent)
uv run python manage.py initialiser_taches

# Dépile et envoie la file de notifications (déclenchement manuel / cron de secours)
uv run python manage.py envoyer_notifications

# Traitement asynchrone en continu (worker) : dépile la file selon la planification
uv run python manage.py qcluster
```

## Configuration

Toute la configuration passe par l'environnement (voir [`.env.example`](.env.example)).
Copier en `.env` et adapter. Les points d'intégration (chemin d'export, paramètres
d'authentification, relais SMTP, etc.) y sont regroupés et **ne sont jamais codés
en dur**.

## Structure

```
config/             paquet Django (settings base/dev/prod, urls, wsgi/asgi)
apps/accounts/      modèle utilisateur personnalisé, rôles, auth locale + écran Utilisateurs
apps/core/          socle (accueil, healthcheck, gabarit de base)
apps/referentiel/   référentiels paramétrables + fenêtres de paramétrage (façon Access)
apps/remplacements/ cœur métier : demandes, workflow, saisie, pilotage, notifications
docker/             entrypoint des conteneurs
```

## Avancement

- [x] **Phase 1 — Socle** : squelette Django, Docker Compose dev, PostgreSQL,
      outillage qualité, CI.
- [x] **Phase 2 — Modèle + paramétrage** : modèles, migrations, seeds des
      référentiels, contraintes et machine à états ; console de paramétrage
      (fenêtres façon Access) + admin technique.
- [x] **Phase 3 — Saisie + workflow** : écran de saisie unique avec saisie par
      période, soumission transactionnelle, journal, mise en file des notifications.
- [x] **Phase 4 — Pilotage + traitement/affectation** : grille mensuelle dense,
      filtres/tri côté serveur (HTMX, `WHERE` indexés), navigation mois par mois
      et bornes de dates ajustables, code couleur. Écran de traitement : affecter
      un remplaçant, renseigner contrat/statut/paie, workflow
      `SOUMISE → TRANSMISE → AFFECTEE → CLÔTURÉE` (ou annulation avec motif),
      notifications de changement non bloquantes.
- [x] **Phase 5 — Notifications** : worker qui dépile la file et envoie les mails
      via le relais SMTP, de façon asynchrone (planifié) et non bloquante.
- [x] **Phase 6 — Export paie** : fichier `Export remplacements.xls` (BIFF8,
      feuille `RTRemplacementsExport`, 30 colonnes exactes) via `xlwt`. Bouton
      « Exporter » du pilotage (même sélection/plage de dates) + commande
      `exporter_paie` (dépôt dans `EXPORT_DIR`, jamais codé en dur) + script
      `scripts/comparer_export.py` de validation cellule à cellule (§5).
      *Formats de cellule à valider contre un export de référence de l'ancien.*
- [ ] Phase 7 — ETL (reprise de données)
- [x] **Authentification locale** : login + mot de passe gérés dans l'appli
      (page de connexion, comptes administrés dans Paramètres → Utilisateurs).
      Décision client : pas d'annuaire AD/LDAP. Remplace l'ancienne Phase 8 SSO.
- [ ] Phase 9 — Statistiques
