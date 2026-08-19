"""Formulaire de saisie d'une demande, avec saisie par période (cahier §4).

L'utilisateur choisit le service (« Choisir un service »), le besoin, et une
plage de dates + les jours de la semaine à couvrir. Le système génère une
demande par jour retenu — la principale amélioration ergonomique attendue.
"""

from __future__ import annotations

import datetime as dt

from django import forms

from apps.referentiel.models import Fonction, Horaire, MotifRemplacement, Service

from .models import plage_dates_prestation

JOURS = [
    (0, "Lun"),
    (1, "Mar"),
    (2, "Mer"),
    (3, "Jeu"),
    (4, "Ven"),
    (5, "Sam"),
    (6, "Dim"),
]

# Garde-fou : une saisie par période ne peut pas couvrir plus d'un an.
MAX_JOURS_PLAGE = 366


class SaisieDemandeForm(forms.Form):
    service = forms.ModelChoiceField(
        queryset=Service.objects.filter(actif=True),
        label="Service",
        empty_label="Choisir un service",
    )
    fonction = forms.ModelChoiceField(
        queryset=Fonction.objects.filter(actif=True), label="Fonction"
    )
    horaire = forms.ModelChoiceField(
        queryset=Horaire.objects.filter(actif=True), label="Code horaire"
    )
    motif = forms.ModelChoiceField(
        queryset=MotifRemplacement.objects.filter(actif=True), label="Motif"
    )
    nom_remplace = forms.CharField(label="Salarié remplacé", max_length=120, required=False)
    prenom_remplace = forms.CharField(label="Prénom", max_length=120, required=False)
    urgent = forms.BooleanField(label="Urgent", required=False)
    commentaires = forms.CharField(
        label="Commentaires", widget=forms.Textarea(attrs={"rows": 2}), required=False
    )

    date_debut = forms.DateField(label="Du", widget=forms.DateInput(attrs={"type": "date"}))
    date_fin = forms.DateField(label="Au", widget=forms.DateInput(attrs={"type": "date"}))
    jours = forms.MultipleChoiceField(
        label="Jours",
        choices=JOURS,
        widget=forms.CheckboxSelectMultiple,
        initial=[0, 1, 2, 3, 4],
    )

    def clean(self) -> dict:
        cleaned = super().clean() or {}
        debut = cleaned.get("date_debut")
        fin = cleaned.get("date_fin")
        if debut and fin:
            if fin < debut:
                self.add_error("date_fin", "La date de fin précède la date de début.")
            else:
                mini, maxi = plage_dates_prestation()
                if debut < mini or fin > maxi:
                    self.add_error(
                        "date_debut",
                        f"Les dates doivent être comprises entre le {mini:%d/%m/%Y} "
                        f"et le {maxi:%d/%m/%Y}.",
                    )
                elif (fin - debut).days > MAX_JOURS_PLAGE:
                    self.add_error("date_fin", "La période ne peut pas dépasser un an.")
        return cleaned

    def dates_a_generer(self) -> list[dt.date]:
        """Liste des dates de la plage dont le jour de semaine est coché."""
        jours = {int(j) for j in self.cleaned_data["jours"]}
        debut: dt.date = self.cleaned_data["date_debut"]
        fin: dt.date = self.cleaned_data["date_fin"]
        dates: list[dt.date] = []
        jour = debut
        while jour <= fin:
            if jour.weekday() in jours:
                dates.append(jour)
            jour += dt.timedelta(days=1)
        return dates
