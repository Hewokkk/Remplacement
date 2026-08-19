"""Tâches asynchrones : envoi des notifications par mail (cahier §3.6).

Le worker (Django-Q2) dépile la file `notification` et envoie les mails via le
relais SMTP interne (settings EMAIL_*). L'utilisateur n'est jamais bloqué sur
l'envoi : la file est alimentée pendant la transaction métier, l'envoi arrive
ensuite. Un échec est consigné (`statut_envoi=ECHEC`, `erreur`) sans lever.
"""

from __future__ import annotations

from django.core.mail import EmailMessage
from django.utils import timezone

from .models import Notification


def _adresses(champ: str) -> list[str]:
    """Découpe une liste d'adresses séparées par « ; »."""
    return [a.strip() for a in (champ or "").split(";") if a.strip()]


def envoyer_notification(notif: Notification) -> bool:
    """Envoie une notification et met à jour son statut. Renvoie True si envoyée."""
    destinataires = _adresses(notif.destinataires)
    if not destinataires:
        notif.statut_envoi = Notification.StatutEnvoi.ECHEC
        notif.erreur = "Aucun destinataire."
        notif.save(update_fields=["statut_envoi", "erreur"])
        return False

    try:
        EmailMessage(
            subject=notif.sujet,
            body=notif.corps,
            to=destinataires,
            cc=_adresses(notif.copie),
        ).send(fail_silently=False)
    except Exception as exc:  # noqa: BLE001 — on consigne toute erreur d'envoi, sans lever
        notif.statut_envoi = Notification.StatutEnvoi.ECHEC
        notif.erreur = str(exc)[:2000]
        notif.save(update_fields=["statut_envoi", "erreur"])
        return False

    notif.statut_envoi = Notification.StatutEnvoi.ENVOYE
    notif.envoye_le = timezone.now()
    notif.erreur = ""
    notif.save(update_fields=["statut_envoi", "envoye_le", "erreur"])
    return True


def traiter_file_notifications(limite: int = 50) -> dict[str, int]:
    """Dépile les notifications en attente et les envoie. Cible de la planification."""
    en_attente = Notification.objects.filter(
        statut_envoi=Notification.StatutEnvoi.EN_ATTENTE
    ).order_by("id")[:limite]

    envoyes = echecs = 0
    for notif in en_attente:
        if envoyer_notification(notif):
            envoyes += 1
        else:
            echecs += 1
    return {"envoyes": envoyes, "echecs": echecs}
