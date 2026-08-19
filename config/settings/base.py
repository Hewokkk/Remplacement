"""Réglages communs à tous les environnements.

Les valeurs sensibles ou spécifiques à un déploiement sont lues depuis
l'environnement (cahier des charges §10 : « à traiter comme configuration »).
"""

from pathlib import Path

import environ

# Racine du projet : .../ACCESS
BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env(
    DJANGO_DEBUG=(bool, False),
    DJANGO_ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
    DEV_AUTH=(bool, False),
    DEV_AUTH_USER=(str, "dev.admin"),
    DEV_AUTH_ROLE=(str, "ADMIN"),
    EMAIL_PORT=(int, 25),
    EMAIL_USE_TLS=(bool, False),
    DEMANDE_DATE_MIN=(str, "2023-01-01"),
    DEMANDE_DATE_MAX_OFFSET_MOIS=(int, 18),
)

# Charge le fichier .env s'il existe (développement local hors Docker).
environ.Env.read_env(BASE_DIR / ".env")

# --- Sécurité ---------------------------------------------------------------
SECRET_KEY = env("DJANGO_SECRET_KEY", default="dev-non-securise-a-remplacer")
DEBUG = env("DJANGO_DEBUG")
ALLOWED_HOSTS = env("DJANGO_ALLOWED_HOSTS")

# --- Applications -----------------------------------------------------------
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Tierces
    "django_q",
    # Applications métier
    "apps.accounts",
    "apps.referentiel",
    "apps.remplacements",
    "apps.core",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Injecte REMOTE_USER en dev ; sans effet en production (Apache/Kerberos le fournit).
    "apps.accounts.middleware.DevAuthMiddleware",
    # Variante « persistante » : ne déconnecte PAS quand l'en-tête est absent, ce qui
    # permet au compte de secours local (superuser) de rester connecté si le KDC
    # est injoignable (cahier des charges §6).
    "django.contrib.auth.middleware.PersistentRemoteUserMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# Kerberos donne l'identité (REMOTE_USER), le backend crée/rattache l'utilisateur ;
# le ModelBackend reste le compte de secours local (superuser) si le KDC est injoignable (§6).
AUTHENTICATION_BACKENDS = [
    "apps.accounts.backends.RoleRemoteUserBackend",
    "django.contrib.auth.backends.ModelBackend",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# --- Base de données (PostgreSQL 16) ---------------------------------------
DATABASES = {
    "default": env.db(
        "DATABASE_URL",
        default="postgres://remplacements:remplacements@db:5432/remplacements",
    ),
}
DATABASES["default"].setdefault("CONN_MAX_AGE", 60)

# --- Modèle utilisateur personnalisé (§3.5) --------------------------------
AUTH_USER_MODEL = "accounts.Utilisateur"

# --- Worker asynchrone : Django-Q2, broker PostgreSQL via l'ORM (§2) --------
Q_CLUSTER = {
    "name": "remplacements",
    "orm": "default",  # pas de Redis : la file vit dans PostgreSQL
    "workers": 2,
    "timeout": 300,
    "retry": 600,  # doit rester > timeout
    "queue_limit": 50,
    "bulk": 5,
    "catch_up": False,
    "label": "Tâches asynchrones",
}

# --- Validation des mots de passe (utile pour le compte de secours local) ---
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Internationalisation ---------------------------------------------------
LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Europe/Paris"
USE_I18N = True
USE_TZ = True

# --- Fichiers statiques -----------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]  # HTMX vendorisé + feuilles de style
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Authentification : simulation de développement (§6) --------------------
DEV_AUTH = env("DEV_AUTH")
DEV_AUTH_USER = env("DEV_AUTH_USER")
DEV_AUTH_ROLE = env("DEV_AUTH_ROLE")

# --- Courriel : relais SMTP interne (§2) ------------------------------------
EMAIL_HOST = env("EMAIL_HOST", default="localhost")
EMAIL_PORT = env("EMAIL_PORT")
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env("EMAIL_USE_TLS")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="remplacements@exemple.interne")

# --- Règles métier configurables (§3.4, §10) --------------------------------
# Fenêtre d'acceptation d'une date de prestation (rejette an 125, 2030, etc.).
DEMANDE_DATE_MIN = env("DEMANDE_DATE_MIN")
DEMANDE_DATE_MAX_OFFSET_MOIS = env("DEMANDE_DATE_MAX_OFFSET_MOIS")

# --- Export paie (§5) : dossier de dépôt, jamais codé en dur ----------------
EXPORT_DIR = env("EXPORT_DIR", default=str(BASE_DIR / "exports"))
