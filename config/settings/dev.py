"""Réglages de développement : sans AD, sans Apache, sans SMB (cahier des charges §0)."""

from .base import *  # noqa: F403

DEBUG = True

INTERNAL_IPS = ["127.0.0.1"]

# Les mails partent dans la console, pas vers un vrai relais.
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
