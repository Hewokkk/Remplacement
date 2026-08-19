"""Cœur métier : personnes, table centrale `demande`, journal, notifications.

Fusionne les 15 tables Access (dont 8 tampons) en une seule `demande` portant
un statut (cahier des charges §3.4). Corrige les défauts de l'Access :
transactions, intégrité référentielle, contrôle des dates, suppression logique,
traçabilité.
"""

from __future__ import annotations

import datetime as dt
import unicodedata

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

# ---------------------------------------------------------------------------
#  Personnes (référentiel unique des remplacés et remplaçants, §3.5)
# ---------------------------------------------------------------------------


def normaliser_cle(nom: str, prenom: str | None) -> str:
    """Clé de dédoublonnage : minuscules, sans accents, espaces réduits."""
    brut = f"{nom or ''} {prenom or ''}"
    sans_accents = "".join(
        c for c in unicodedata.normalize("NFKD", brut) if not unicodedata.combining(c)
    )
    return " ".join(sans_accents.lower().split())


class Personne(models.Model):
    """Salarié remplacé ou remplaçant. N'existait pas dans l'Access (texte libre)."""

    nom = models.CharField("nom", max_length=120)
    prenom = models.CharField("prénom", max_length=120, blank=True)
    matricule = models.CharField("matricule", max_length=30, unique=True, null=True, blank=True)
    # Renseignée automatiquement (save) pour le dédoublonnage et la reprise (§8).
    cle_normalisee = models.CharField(
        "clé normalisée", max_length=255, editable=False, db_index=True
    )
    actif = models.BooleanField("actif", default=True)

    class Meta:
        verbose_name = "personne"
        verbose_name_plural = "personnes"
        ordering = ["nom", "prenom"]

    def __str__(self) -> str:
        return f"{self.nom} {self.prenom}".strip()

    def save(self, *args: object, **kwargs: object) -> None:
        self.cle_normalisee = normaliser_cle(self.nom, self.prenom)
        super().save(*args, **kwargs)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
#  Table centrale `demande`
# ---------------------------------------------------------------------------


class StatutDemande(models.TextChoices):
    BROUILLON = "BROUILLON", "Brouillon"  # ex-tables tampon
    SOUMISE = "SOUMISE", "Soumise"  # ex-TDemandes
    TRANSMISE = "TRANSMISE", "Transmise"  # ex-Export = Oui
    AFFECTEE = "AFFECTEE", "Affectée"  # ex-TRemplacements
    CLOTUREE = "CLOTUREE", "Clôturée"
    ANNULEE = "ANNULEE", "Annulée"


class EtatContrat(models.TextChoices):
    OK = "OK", "OK"
    KO = "KO", "KO"


# Machine à états explicite. ANNULEE est atteignable depuis plusieurs états.
TRANSITIONS: dict[str, set[str]] = {
    StatutDemande.BROUILLON: {StatutDemande.SOUMISE, StatutDemande.ANNULEE},
    StatutDemande.SOUMISE: {StatutDemande.TRANSMISE, StatutDemande.ANNULEE},
    StatutDemande.TRANSMISE: {StatutDemande.AFFECTEE, StatutDemande.ANNULEE},
    StatutDemande.AFFECTEE: {StatutDemande.CLOTUREE, StatutDemande.ANNULEE},
    StatutDemande.CLOTUREE: set(),
    StatutDemande.ANNULEE: set(),
}


def _ajouter_mois(d: dt.date, mois: int) -> dt.date:
    """Ajoute `mois` mois à une date, en bornant le jour au dernier jour du mois cible."""
    total = d.month - 1 + mois
    annee = d.year + total // 12
    mois_cible = total % 12 + 1
    # dernier jour du mois cible
    if mois_cible == 12:
        dernier = 31
    else:
        dernier = (dt.date(annee, mois_cible + 1, 1) - dt.timedelta(days=1)).day
    return dt.date(annee, mois_cible, min(d.day, dernier))


def plage_dates_prestation() -> tuple[dt.date, dt.date]:
    """Fenêtre configurable d'acceptation d'une date de prestation (§3.4, §10)."""
    mini = dt.date.fromisoformat(settings.DEMANDE_DATE_MIN)
    maxi = _ajouter_mois(dt.date.today(), int(settings.DEMANDE_DATE_MAX_OFFSET_MOIS))
    return mini, maxi


class Demande(models.Model):
    """Un besoin de remplacement pour une vacation d'un jour (§3.4)."""

    # Traçabilité de la reprise (§8)
    origine_table = models.CharField("table d'origine", max_length=20, blank=True)
    origine_numero = models.IntegerField("n° d'origine", null=True, blank=True)

    # Le besoin
    service = models.ForeignKey(
        "referentiel.Service",
        on_delete=models.PROTECT,
        related_name="demandes",
        verbose_name="service",
    )
    date_prestation = models.DateField("date de prestation")
    fonction = models.ForeignKey(
        "referentiel.Fonction",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        verbose_name="fonction",
    )
    horaire = models.ForeignKey(
        "referentiel.Horaire",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        verbose_name="code horaire",
    )
    motif = models.ForeignKey(
        "referentiel.MotifRemplacement",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        verbose_name="motif",
    )
    personne_remplacee = models.ForeignKey(
        Personne,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="demandes_remplacee",
        verbose_name="salarié remplacé",
    )
    urgent = models.BooleanField("urgent", default=False)

    # Cycle de vie
    statut = models.CharField(
        "statut",
        max_length=15,
        choices=StatutDemande.choices,
        default=StatutDemande.BROUILLON,
    )

    # L'affectation. `type_contrat` est la liste unique (comme l'Access) ; son
    # éclatement nature/mode/canal/issue est un mapping appliqué en aval (§3.3).
    remplacant = models.ForeignKey(
        Personne,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="demandes_remplacant",
        verbose_name="remplaçant",
    )
    type_contrat = models.ForeignKey(
        "referentiel.TypeContrat",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        verbose_name="type de contrat",
    )
    saisie_planning = models.BooleanField("saisie planning", default=False)

    # Suivi administratif (sens de statut_dossier/statut_paie à confirmer, §10)
    etat_contrat = models.CharField(
        "contrat",
        max_length=2,
        choices=EtatContrat.choices,
        blank=True,
        default="",
    )
    statut_dossier = models.CharField("statut dossier", max_length=20, blank=True)
    statut_paie = models.CharField("paie", max_length=20, blank=True)

    # Annulation
    motif_annulation = models.ForeignKey(
        "referentiel.MotifAnnulation",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        verbose_name="motif d'annulation",
    )
    date_annulation = models.DateField("date d'annulation", null=True, blank=True)
    annule_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="demandes_annulees",
        verbose_name="annulé par",
    )
    # Pour les lignes reprises dont l'auteur ne peut être rattaché à un compte (§3.4)
    annule_par_libelle = models.CharField("annulé par (libellé)", max_length=120, blank=True)

    commentaires = models.TextField("commentaires", blank=True)

    # Audit (absent de l'Access)
    cree_le = models.DateTimeField("créé le", auto_now_add=True)
    cree_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="demandes_creees",
        verbose_name="créé par",
    )
    modifie_le = models.DateTimeField("modifié le", auto_now=True)
    modifie_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="demandes_modifiees",
        verbose_name="modifié par",
    )
    supprime_le = models.DateTimeField("supprimé le", null=True, blank=True)  # suppression logique

    class Meta:
        verbose_name = "demande"
        verbose_name_plural = "demandes"
        ordering = ["-date_prestation", "service"]
        indexes = [
            models.Index(fields=["service", "date_prestation"], name="ix_demande_service_date"),
            models.Index(fields=["date_prestation"], name="ix_demande_date"),
            models.Index(
                fields=["statut"],
                condition=Q(supprime_le__isnull=True),
                name="ix_demande_statut_actives",
            ),
            models.Index(fields=["remplacant"], name="ix_demande_remplacant"),
            models.Index(fields=["personne_remplacee"], name="ix_demande_remplacee"),
        ]
        constraints = [
            # statut ANNULEE ⟺ motif d'annulation renseigné (cf. schema_cible.sql)
            models.CheckConstraint(
                name="ck_annulation_coherente",
                condition=(
                    Q(statut=StatutDemande.ANNULEE, motif_annulation__isnull=False)
                    | (~Q(statut=StatutDemande.ANNULEE) & Q(motif_annulation__isnull=True))
                ),
            ),
        ]

    def __str__(self) -> str:
        return f"Demande #{self.pk} — {self.service_id} le {self.date_prestation}"

    # -- Validation métier ---------------------------------------------------

    def clean(self) -> None:
        super().clean()
        if self.date_prestation:
            mini, maxi = plage_dates_prestation()
            if not (mini <= self.date_prestation <= maxi):
                raise ValidationError(
                    {
                        "date_prestation": (
                            f"La date doit être comprise entre le {mini:%d/%m/%Y} "
                            f"et le {maxi:%d/%m/%Y}."
                        )
                    }
                )

    # -- Machine à états -----------------------------------------------------

    def transitions_possibles(self) -> set[str]:
        return TRANSITIONS.get(self.statut, set())

    def peut_passer_a(self, nouveau_statut: str) -> bool:
        return nouveau_statut in self.transitions_possibles()

    def changer_statut(self, nouveau_statut: str) -> None:
        """Change le statut si la transition est autorisée, sinon lève une erreur."""
        if not self.peut_passer_a(nouveau_statut):
            raise ValidationError(f"Transition interdite : {self.statut} → {nouveau_statut}.")
        self.statut = nouveau_statut

    def supprimer_logiquement(self) -> None:
        """Suppression logique : on ne supprime jamais physiquement une demande (§3.4)."""
        self.supprime_le = timezone.now()
        self.save(update_fields=["supprime_le", "modifie_le"])


# ---------------------------------------------------------------------------
#  Traçabilité et notifications (§3.6) — aucun équivalent Access
# ---------------------------------------------------------------------------


class JournalDemande(models.Model):
    """Historique des modifications champ par champ, alimenté automatiquement."""

    demande = models.ForeignKey(
        Demande,
        on_delete=models.CASCADE,
        related_name="journal",
        verbose_name="demande",
    )
    horodatage = models.DateTimeField("horodatage", auto_now_add=True)
    utilisateur = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="utilisateur",
    )
    champ = models.CharField("champ", max_length=60)
    ancienne_valeur = models.TextField("ancienne valeur", blank=True)
    nouvelle_valeur = models.TextField("nouvelle valeur", blank=True)

    class Meta:
        verbose_name = "entrée de journal"
        verbose_name_plural = "journal des demandes"
        ordering = ["-horodatage"]
        indexes = [models.Index(fields=["demande", "horodatage"], name="ix_journal_demande")]

    def __str__(self) -> str:
        return f"{self.demande_id} · {self.champ} @ {self.horodatage:%d/%m/%Y %H:%M}"


class Notification(models.Model):
    """File des mails à envoyer. Le worker la dépile ; jamais bloquant (§3.6)."""

    class Type(models.TextChoices):
        NOUVELLE_DEMANDE = "NOUVELLE_DEMANDE", "Nouvelle demande"
        CHANGEMENT_HORAIRE = "CHANGEMENT_HORAIRE", "Changement d'horaire"
        CHANGEMENT_CONTRAT = "CHANGEMENT_CONTRAT", "Changement de contrat"
        ANNULATION = "ANNULATION", "Annulation"
        CONTRAT_KO = "CONTRAT_KO", "Contrat KO"

    class StatutEnvoi(models.TextChoices):
        EN_ATTENTE = "EN_ATTENTE", "En attente"
        ENVOYE = "ENVOYE", "Envoyé"
        ECHEC = "ECHEC", "Échec"

    demande = models.ForeignKey(
        Demande,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notifications",
        verbose_name="demande",
    )
    type = models.CharField("type", max_length=30, choices=Type.choices)
    destinataires = models.TextField("destinataires")
    copie = models.TextField("copie (Cc)", blank=True)
    sujet = models.CharField("sujet", max_length=255)
    corps = models.TextField("corps", blank=True)
    statut_envoi = models.CharField(
        "statut d'envoi",
        max_length=12,
        choices=StatutEnvoi.choices,
        default=StatutEnvoi.EN_ATTENTE,
    )
    envoye_le = models.DateTimeField("envoyé le", null=True, blank=True)
    erreur = models.TextField("erreur", blank=True)

    class Meta:
        verbose_name = "notification"
        verbose_name_plural = "notifications"
        ordering = ["-id"]
        indexes = [
            models.Index(
                fields=["statut_envoi"],
                condition=Q(statut_envoi="EN_ATTENTE"),
                name="ix_notification_a_envoyer",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_type_display()} → {self.destinataires} [{self.statut_envoi}]"
