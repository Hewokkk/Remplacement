"""Réglages de production.

L'authentification réelle (Kerberos/LDAP) et le proxy Apache arrivent en Phase 8 ;
ce module fixe déjà le durcissement de sécurité et les valeurs obligatoires.
"""

from .base import *  # noqa: F403

DEBUG = False

# En production, aucune simulation d'authentification.
DEV_AUTH = False

# Valeurs obligatoires : lèvent une erreur explicite si absentes de l'environnement.
SECRET_KEY = env("DJANGO_SECRET_KEY")  # noqa: F405
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS")  # noqa: F405
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])  # noqa: F405

# Fichiers statiques compilés + manifeste (collectstatic obligatoire au déploiement).
STORAGES["staticfiles"][
    "BACKEND"
] = "whitenoise.storage.CompressedManifestStaticFilesStorage"  # noqa: F405

# Le proxy Apache termine TLS et transmet le protocole d'origine.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Durcissement.
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# Relais SMTP interne réel.
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
