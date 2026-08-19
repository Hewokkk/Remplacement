"""Référentiels — l'écran « Paramétrages » de l'Access (cahier des charges §3.1-3.3, §9).

Tous éditables dans la console d'administration par les seuls administrateurs.
Aucune valeur n'est jamais supprimée si elle est référencée par de l'historique :
on la désactive via `actif`.
"""

from collections.abc import Iterable
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models


class Service(models.Model):
    """Service demandeur (§3.1). Les 14 services sont traités uniformément."""

    code = models.CharField("code", max_length=20, unique=True)  # '1NORD', 'HDJ'…
    libelle = models.CharField("libellé", max_length=120)
    # Chaîne brute de répartition analytique, ressortie telle quelle dans l'export
    # paie (§5). La ventilation normalisée vit dans RepartitionAnalytique (§3.2).
    code_analytique = models.CharField("compta analytique (brut)", max_length=255, blank=True)
    mail_responsable = models.EmailField("mail demandeur", blank=True)  # ex MailR
    mail_backup_1 = models.EmailField("mail backup 1", blank=True)  # ex MailBR
    mail_backup_2 = models.EmailField("mail backup 2", blank=True)  # ex MailBR2
    actif = models.BooleanField("actif", default=True)

    class Meta:
        verbose_name = "service"
        verbose_name_plural = "services"
        ordering = ["code"]

    def __str__(self) -> str:
        return f"{self.code} — {self.libelle}"


class RepartitionAnalytique(models.Model):
    """Ventilation en pourcentages d'un service sur des centres de coût (§3.2).

    Contrainte métier : la somme des pourcentages d'un service = 100
    (vérifiée à l'enregistrement dans l'admin, cf. admin.py, et par
    `somme_pourcentages`).
    """

    service = models.ForeignKey(
        Service,
        on_delete=models.CASCADE,
        related_name="repartitions",
        verbose_name="service",
    )
    centre_cout = models.CharField("centre de coût", max_length=20)  # ex '15321'
    pourcentage = models.DecimalField("pourcentage", max_digits=5, decimal_places=2)

    class Meta:
        verbose_name = "répartition analytique"
        verbose_name_plural = "répartitions analytiques"
        constraints = [
            models.UniqueConstraint(
                fields=["service", "centre_cout"],
                name="uq_repartition_service_centre",
            ),
        ]
        ordering = ["service", "centre_cout"]

    def __str__(self) -> str:
        return f"{self.service.code} : {self.pourcentage}% {self.centre_cout}"


class Horaire(models.Model):
    """Code horaire (§3.1, §9). `franchit_minuit` gère les vacations à cheval sur
    deux jours (ex. NU 20h15→07h00) — décision de cadrage validée."""

    code = models.CharField("code horaire", max_length=10, primary_key=True)  # 'NU'…
    libelle = models.CharField("horaires", max_length=40, blank=True)  # '20h15-7h00'
    duree_heures = models.DecimalField("durée (h)", max_digits=5, decimal_places=2)
    franchit_minuit = models.BooleanField("franchit minuit", default=False)
    actif = models.BooleanField("actif", default=True)

    class Meta:
        verbose_name = "code horaire"
        verbose_name_plural = "codes horaires"
        ordering = ["code"]

    def __str__(self) -> str:
        return f"{self.code} ({self.libelle})" if self.libelle else self.code


class MotifRemplacement(models.Model):
    """Motif de remplacement (§3.1, §9). `est_structurel` marque REQIN
    (poste durablement non pourvu, à distinguer des absences réelles en stats)."""

    code = models.CharField("code", max_length=10, primary_key=True)  # 'Mal', 'REQIN'…
    libelle = models.CharField("libellé", max_length=120)
    est_structurel = models.BooleanField("structurel (type REQIN)", default=False)
    actif = models.BooleanField("actif", default=True)

    class Meta:
        verbose_name = "motif de remplacement"
        verbose_name_plural = "motifs de remplacement"
        ordering = ["code"]

    def __str__(self) -> str:
        return f"{self.code} — {self.libelle}"


class Fonction(models.Model):
    """Fonction du poste (§3.1). Éditable, liste extensible."""

    code = models.CharField("code", max_length=20, primary_key=True)  # 'IDE', 'ASD'…
    libelle = models.CharField("libellé", max_length=120, blank=True)
    actif = models.BooleanField("actif", default=True)

    class Meta:
        verbose_name = "fonction"
        verbose_name_plural = "fonctions"
        ordering = ["code"]

    def __str__(self) -> str:
        return f"{self.code} — {self.libelle}" if self.libelle else self.code


# ---------------------------------------------------------------------------
#  Type de contrat — UNE seule liste, comme l'Access (décision client 2026-08-18)
#  L'éclatement §3.3 (nature / mode de rémunération / canal / issue) est un
#  MAPPING appliqué en coulisses (export §5, stats §9), pas un référentiel saisi.
# ---------------------------------------------------------------------------


class TypeContrat(models.Model):
    """Type de contrat, liste unique reproduisant l'Access (11 valeurs)."""

    libelle = models.CharField("libellé", max_length=60, unique=True)
    actif = models.BooleanField("actif", default=True)

    class Meta:
        verbose_name = "type de contrat"
        verbose_name_plural = "types de contrat"
        ordering = ["libelle"]

    def __str__(self) -> str:
        return self.libelle


class MotifAnnulation(models.Model):
    """Motif d'annulation (§3.4). Les booléens pilotent la règle de notification,
    aujourd'hui codée en dur dans le VBA (cf. schema_cible.sql)."""

    code = models.CharField("code", max_length=30, primary_key=True)
    libelle = models.CharField("libellé", max_length=120)
    notifie_planning_rh = models.BooleanField("notifie planning + RH", default=False)
    notifie_service = models.BooleanField("notifie le service", default=False)
    actif = models.BooleanField("actif", default=True)

    class Meta:
        verbose_name = "motif d'annulation"
        verbose_name_plural = "motifs d'annulation"
        ordering = ["code"]

    def __str__(self) -> str:
        return f"{self.code} — {self.libelle}"


class DestinataireFonctionnel(models.Model):
    """Boîtes fonctionnelles destinataires des notifications (§3.6, écran « Mails »).

    Gestionnaire de planning / RH / Paie sont des ADRESSES paramétrables,
    pas des rôles d'utilisateur (décision de cadrage validée)."""

    class Role(models.TextChoices):
        GESTIONNAIRE_PLANNING = "GESTIONNAIRE_PLANNING", "Gestionnaire de planning"
        RH = "RH", "RH"
        PAIE = "PAIE", "Paie"

    role = models.CharField("rôle", max_length=30, choices=Role.choices, primary_key=True)
    libelle = models.CharField("libellé", max_length=120)
    email = models.EmailField("email", blank=True)  # saisi en admin (§9)
    nom = models.CharField("nom", max_length=120, blank=True)
    prenom = models.CharField("prénom", max_length=120, blank=True)

    class Meta:
        verbose_name = "destinataire fonctionnel (mail)"
        verbose_name_plural = "destinataires fonctionnels (mails)"
        ordering = ["role"]

    def __str__(self) -> str:
        return f"{self.get_role_display()} : {self.email or '(mail non renseigné)'}"


def somme_pourcentages(service: Service) -> Decimal:
    """Somme des pourcentages de répartition analytique d'un service."""
    total = service.repartitions.aggregate(total=models.Sum("pourcentage"))["total"]
    return total if total is not None else Decimal("0")


def valider_somme_repartition(pourcentages: Iterable[Decimal | None]) -> None:
    """Règle métier (§3.2) : dès qu'un service a des lignes, elles somment à 100.

    L'absence de répartition est tolérée (service pas encore paramétré).
    """
    valeurs = [p for p in pourcentages if p is not None]
    total = sum(valeurs, Decimal("0"))
    if valeurs and total != Decimal("100"):
        raise ValidationError(f"La somme des pourcentages doit valoir 100 (actuellement {total}).")
