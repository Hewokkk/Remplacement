"""Tests de l'envoi asynchrone des notifications (Phase 5)."""

from typing import Any

import pytest
from django.core.management import call_command
from django_q.models import Schedule

from apps.remplacements.models import Notification
from apps.remplacements.taches import traiter_file_notifications


def _notif(**surcharge: Any) -> Notification:
    donnees: dict[str, Any] = {
        "type": Notification.Type.NOUVELLE_DEMANDE,
        "destinataires": "planning@exemple.interne;rh@exemple.interne",
        "copie": "cadre@exemple.interne",
        "sujet": "Nouvelle demande",
        "corps": "Une demande a été soumise.",
    }
    donnees.update(surcharge)
    return Notification.objects.create(**donnees)


@pytest.mark.django_db
def test_envoi_marque_envoye_et_part_aux_destinataires(mailoutbox: list[Any]) -> None:
    notif = _notif()

    resultat = traiter_file_notifications()

    assert resultat == {"envoyes": 1, "echecs": 0}
    assert len(mailoutbox) == 1
    message = mailoutbox[0]
    assert message.to == ["planning@exemple.interne", "rh@exemple.interne"]
    assert message.cc == ["cadre@exemple.interne"]
    assert message.subject == "Nouvelle demande"
    notif.refresh_from_db()
    assert notif.statut_envoi == Notification.StatutEnvoi.ENVOYE
    assert notif.envoye_le is not None


@pytest.mark.django_db
def test_notification_deja_envoyee_est_ignoree(mailoutbox: list[Any]) -> None:
    _notif(statut_envoi=Notification.StatutEnvoi.ENVOYE)

    resultat = traiter_file_notifications()

    assert resultat == {"envoyes": 0, "echecs": 0}
    assert len(mailoutbox) == 0


@pytest.mark.django_db
def test_sans_destinataire_est_en_echec(mailoutbox: list[Any]) -> None:
    notif = _notif(destinataires="")

    traiter_file_notifications()

    notif.refresh_from_db()
    assert notif.statut_envoi == Notification.StatutEnvoi.ECHEC
    assert "destinataire" in notif.erreur.lower()
    assert len(mailoutbox) == 0


@pytest.mark.django_db
def test_echec_denvoi_est_consigne(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(self: Any, *args: Any, **kwargs: Any) -> None:
        raise RuntimeError("SMTP indisponible")

    monkeypatch.setattr("apps.remplacements.taches.EmailMessage.send", _boom)
    notif = _notif()

    resultat = traiter_file_notifications()

    assert resultat == {"envoyes": 0, "echecs": 1}
    notif.refresh_from_db()
    assert notif.statut_envoi == Notification.StatutEnvoi.ECHEC
    assert "SMTP indisponible" in notif.erreur


@pytest.mark.django_db
def test_initialiser_taches_est_idempotent() -> None:
    call_command("initialiser_taches")
    call_command("initialiser_taches")

    fonction = "apps.remplacements.taches.traiter_file_notifications"
    assert Schedule.objects.filter(func=fonction).count() == 1
