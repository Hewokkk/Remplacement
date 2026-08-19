# Réécriture de l'application « Gestion des Remplacements »

Tu vas m'aider à réécrire, de zéro, une application web qui remplace une base
Microsoft Access vieillissante utilisée par un établissement de santé pour
gérer les demandes et les affectations de remplacements de personnel soignant.

Ce document est le cahier des charges complet. Lis-le en entier avant d'écrire la
moindre ligne. Nous travaillerons **par étapes** : à la fin de ce document, une
feuille de route découpe le projet en phases. Ne commence pas à tout coder d'un
coup — propose-moi un plan, puis avançons phase par phase.

---

## 0. Règles de travail (à respecter en permanence)

- **Aucune donnée personnelle dans le code ni dans les seeds.** Les noms de
  salariés, les adresses mail nominatives et les matricules ne sont JAMAIS écrits
  en dur. Les seuls jeux de données que tu intègres sont les référentiels
  fournis plus bas (services, horaires, motifs, types de contrat), qui ne
  contiennent pas de données personnelles.
- **Fais-moi valider chaque décision de modèle avant de l'implémenter.** Ce projet
  est truffé de subtilités métier : demande-moi confirmation quand un choix a des
  conséquences.
- **Distingue toujours « à reproduire à l'identique » de « à corriger ».** Certaines
  choses sont des contrats d'interface intouchables (l'export Excel), d'autres sont
  des défauts qu'on répare (perte de données, absence d'index). Le document le
  précise à chaque fois. En cas de doute, demande.
- Code, commentaires et libellés d'interface **en français**. Messages de commit
  en français.
- Tout le code doit être **testable en local sans Active Directory ni serveur SMB**
  (voir la section Authentification et la section Export pour les modes de repli
  de développement).

---

## 1. Contexte et objectif

L'application actuelle est une base Access **scindée** (un front-end de formulaires,
un back-end de tables) posée sur un partage réseau. Elle souffre de défauts
structurels graves :

1. **Perte silencieuse de demandes** : le code enchaîne « copier vers la table
   destination » puis « vider la table source » sans transaction et en masquant les
   erreurs. Si la copie échoue, la suppression a lieu quand même. **La cible doit
   rendre cette perte impossible (transactions).**
2. **6 services sur 14 ne peuvent pas saisir** : le menu propose 14 services mais
   seuls 8 ont un formulaire ; choisir l'un des 6 autres ne fait rien. **La cible
   doit traiter les 14 services de façon uniforme.**
3. **Aucune authentification, aucune traçabilité** : n'importe qui ouvre le fichier,
   voit et modifie tout ; aucune date de création, aucun auteur, aucun historique.
4. **Aucune intégrité référentielle** : des valeurs orphelines existent dans les
   données (ex. « POOL JOUR », « ANNULATION » comme types de contrat qui ne sont
   pas dans le référentiel).
5. **Aucun contrôle de saisie** : on trouve des dates en l'an 125 et en 2030, des
   lignes sans date du tout.
6. **RGPD inapplicable** : les noms sont recopiés en texte libre sur chaque ligne,
   sans référentiel des personnes, sans possibilité de purge.

L'objectif est une application web conteneurisée qui **conserve l'apparence et le
vocabulaire actuels** (pour que les utilisateurs ne soient pas dépaysés) tout en
corrigeant ces défauts en profondeur.

Volumétrie : ~30 000 lignes d'historique depuis fin 2023, ~9 500 nouveaux
remplacements par an (~40 par jour ouvré). Volumétrie faible : ne sur-optimise pas,
mais mets les bons index.

---

## 2. Stack technique imposée

- **Backend** : Python 3.12 + Django (dernière LTS).
- **Base de données** : PostgreSQL 16.
- **Frontend** : templates Django + **HTMX** (+ Alpine.js si un besoin d'interactivité
  locale l'exige). Pas de SPA, pas de framework JS lourd — l'application sera reprise
  par une petite équipe infra, la simplicité de maintenance prime.
- **Console d'administration** : l'**admin Django**, personnalisée, sert de console
  d'administration des employés et des référentiels. C'est un objectif explicite,
  pas un accessoire.
- **Conteneurisation** : Docker + Docker Compose. Services : `web` (Django/gunicorn),
  `db` (PostgreSQL), `proxy` (Apache, terminaison Kerberos — voir §6), `worker`
  (envoi asynchrone des mails et génération des exports ; Django-Q2 ou Celery+Redis,
  ton choix, justifie-le).
- **Envoi de mail** : via un **relais SMTP interne** (host/port en variables
  d'environnement). Pas d'authentification SMTP supposée, mais prévois-la en option.
- **Qualité** : `ruff` + `black` + `mypy` ; tests avec `pytest-django` ; `pre-commit`.
  Configure tout ça dès la phase 1.

---

## 3. Modèle métier cible

Le modèle Access compte 15 tables dont 8 sont des copies conformes (tables tampon,
une par service). **Tout cela fusionne en une seule table centrale `demande`**
portant un statut. Voici le modèle cible attendu ; tu peux l'affiner mais garde
l'esprit.

### 3.1 Référentiels

- **`service`** : `code` (unique, ex. `1NORD`), `libelle`, `actif`. Un service
  possède des adresses mail fonctionnelles (demandeur + 2 backups) et une **règle
  de répartition analytique** (voir 3.2).
- **`horaire`** : `code` (PK, ex. `NU`), `libelle` (plage, ex. `20h15-7h00`),
  `duree_heures` (décimal, net de pause), `franchit_minuit` (booléen — voir plus
  bas), `actif`.
- **`motif`** : `code` (PK, ex. `Mal`), `libelle`, `est_structurel` (booléen —
  voir REQIN plus bas), `actif`.
- **`fonction`** : `code` (PK, ex. `IDE`, `ASD`), `libelle`, `actif`.
- **Le champ « type de contrat » de l'Access mélange 4 notions distinctes.** Éclate-le
  en cible (voir 3.3).

### 3.2 Répartition analytique — subtilité importante

Dans l'Access, le « code analytique » d'un service est une **chaîne de texte**
encodant une ventilation en pourcentages sur plusieurs centres de coût. Exemples
réels :

- `100% 15321`
- `90% 15323 - 10% 15322`
- `45% 15329 - 32% 15328 - 23% 15331`

Modélise-le proprement :

- **`repartition_analytique`** : `service` (FK), `centre_cout` (texte), `pourcentage`
  (entier ou décimal). Contrainte : **la somme des pourcentages d'un service = 100**.

Cela permettra à terme de produire les lignes déjà ventilées. **Mais attention** :
l'export Excel actuel sort la chaîne brute telle quelle (voir §5) — on reproduit
d'abord l'existant, la ventilation automatique viendra après.

### 3.3 Éclatement du « type de contrat »

Le champ unique `TypeContrat` de l'Access empile quatre concepts. En cible, sépare :

- **`nature_contrat`** : CDD LONG, VACATION CDD… (référentiel)
- **`mode_remuneration`** : HS (heures sup), HC (heures complémentaires)… (référentiel,
  nullable)
- **`canal_recrutement`** : les agences d'intérim (Intérim APPEL, DOMINO RH, ADECCO,
  INTERACTION, IPOKRAT) **et Hublo** — cette plateforme est aujourd'hui saisie
  frauduleusement dans le champ « nom du remplaçant ». (référentiel, nullable)
- L'**issue** de la demande (NON POURVU, EN INTERNE, ANNULATION) n'est PAS un type de
  contrat : c'est le `statut` de la demande (voir 3.4).

⚠ Cet éclatement est structurant. **Propose-moi une table de correspondance** entre
les 11 valeurs Access actuelles et ces nouvelles dimensions, et fais-la-moi valider
avant de figer.

### 3.4 Table centrale `demande`

Une ligne = un besoin de remplacement pour **une vacation d'un jour** (voir la note
sur la saisie par période en §4). Champs :

- Identité : `id` (PK auto), `origine_numero` (int, nullable — conserve le
  `NumRemplacement`/`NumDemande` d'origine pour la traçabilité de la reprise).
- Le besoin : `service` (FK), `date_prestation` (date, **obligatoire, avec contrôle
  de plage** — refuser hors d'un intervalle raisonnable configurable),
  `fonction` (FK), `horaire` (FK), `motif` (FK), `personne_remplacee` (FK vers
  `personne`), `urgent` (booléen).
- Cycle de vie : `statut` — machine à états explicite :
  `BROUILLON → SOUMISE → TRANSMISE → AFFECTEE → CLOTUREE`, avec `ANNULEE` possible
  depuis plusieurs états. (BROUILLON = ex-table tampon ; SOUMISE = ex-TDemandes ;
  TRANSMISE = ex-Export=Oui ; AFFECTEE = ex-TRemplacements ; NON POURVU et EN INTERNE
  sont des sous-états d'issue à modéliser proprement.)
- L'affectation : `remplacant` (FK vers `personne`, nullable),
  `nature_contrat` (FK), `mode_remuneration` (FK, nullable),
  `canal_recrutement` (FK, nullable), `saisie_planning` (booléen).
- Suivi admin : `etat_contrat` (OK / KO), `statut_dossier`, `statut_paie`
  (F / C / vide — fais-moi préciser leur sens).
- Annulation : `motif_annulation` (FK vers un référentiel `motif_annulation`),
  `date_annulation`, `annule_par` (FK utilisateur, nullable),
  `annule_par_libelle` (texte, pour les données reprises non rattachables).
- Commentaires : `commentaires` (texte long).
- Audit : `cree_le`, `cree_par`, `modifie_le`, `modifie_par`, `supprime_le`
  (**suppression logique** — on ne supprime jamais physiquement une demande).

**Index obligatoires** (ils manquent tous dans l'Access, c'est la cause n°1 de
lenteur) : `(service, date_prestation)`, `date_prestation`,
`statut WHERE supprime_le IS NULL`, `remplacant`, `personne_remplacee`.

### 3.5 Personnes et utilisateurs

Le point le plus délicat : **l'Access n'a aucune table des salariés**. Les noms sont
du texte libre. Crée :

- **`personne`** : `nom`, `prenom` (nullable), `matricule` (unique, nullable),
  `cle_normalisee` (générée : minuscules, sans accents, espaces réduits — pour le
  dédoublonnage), `actif`. C'est le référentiel unique des remplacés et remplaçants.
- **`utilisateur`** : étends le modèle Django. Rattache un `login` (compte AD), une
  `personne`, un `service` (nullable pour les rôles transverses) et un `role_appli`
  parmi : `SAISIE_SERVICE`, `GESTIONNAIRE_PLANNING`, `RH`, `PAIE`, `ADMIN`, `LECTURE`.

### 3.6 Traçabilité et notifications

- **`journal_demande`** : historique des modifications champ par champ
  (`demande`, `horodatage`, `utilisateur`, `champ`, `ancienne_valeur`,
  `nouvelle_valeur`). Alimenté automatiquement.
- **`notification`** : file d'attente des mails à envoyer
  (`demande`, `type`, `destinataires`, `sujet`, `corps`, `statut_envoi`,
  `envoye_le`, `erreur`). Le worker la dépile. **Ne jamais bloquer l'utilisateur
  sur l'envoi d'un mail** (l'Access le faisait via Outlook, c'était fragile).

---

## 4. Workflow métier à reproduire

Reproduis ce circuit, en corrigeant les défauts signalés :

1. **Saisie par un service.** Un agent du service connecté saisit des demandes. Le
   service est déduit de l'utilisateur, **pas choisi dans un menu** (on supprime le
   `FMenuPrincipal` et ses 8 formulaires jumeaux : un seul écran de saisie, filtré
   par le service de l'utilisateur). Les 14 services sont traités identiquement —
   plus de service bloqué.
   - **Amélioration attendue** : aujourd'hui, une absence de 3 semaines = ~15 lignes
     saisies une par une. Ajoute une **saisie par période** : l'utilisateur saisit
     une date de début, une date de fin, coche/décoche les jours, et le système
     génère une demande par jour. C'est l'amélioration ergonomique la plus rentable.
2. **Soumission.** L'agent soumet ses demandes → passage `BROUILLON → SOUMISE`,
   **dans une transaction** ; une notification part vers le gestionnaire de planning
   et les RH (via la file, pas via Outlook).
3. **Traitement par la gestionnaire de planning.** Elle voit les demandes soumises,
   les traite, affecte un remplaçant, renseigne contrat/statut/paie. Passage
   `SOUMISE → TRANSMISE → AFFECTEE`. Chaque changement significatif (horaire,
   contrat, annulation, contrat KO) peut déclencher une notification — **paramétrable,
   pas un MsgBox bloquant à chaque fois**.
4. **Pilotage** (`FRemplacementsBis` dans l'Access) : l'écran principal, une grille
   dense avec navigation mois par mois et filtres par colonne. Voir §7.
5. **Export paie** : voir §5. Contrat d'interface intouchable.

### Cas particuliers à gérer explicitement

- **REQIN** (« absence structurelle dans planning ») n'est **pas une absence** :
  c'est un poste durablement non pourvu. Marque-le `est_structurel = True` dans le
  référentiel des motifs, et prévois de pouvoir isoler ces lignes dans les
  statistiques (indicateur RH majeur : distinguer remplacement d'absence réelle vs
  comblement de sous-effectif permanent).
- **`NU` franchit minuit** (20h15 → 07h00). Le modèle doit gérer une vacation à
  cheval sur deux jours (soit un booléen `franchit_minuit`, soit un vrai calcul
  début/fin datetime). Fais-moi choisir.
- Les **notes fourrées dans le champ nom** (« DOUBLON… », « MANQUE S/… ») et
  **Hublo** en nom de remplaçant : ce sont des données reprises à assainir dans
  l'ETL, pas des cas à reproduire dans la saisie neuve.

---

## 5. Export Excel vers la paie — CONTRAT D'INTERFACE INTOUCHABLE

⚠ **On reproduit ce fichier à l'octet près. On ne « corrige » RIEN.** Il est
probablement réimporté automatiquement par un autre logiciel en aval ; on ignore
lequel, donc on ne prend aucun risque.

- **Format** : `.xls` **BIFF8 / Excel 97-2003** — surtout pas `.xlsx`. Côté Python :
  `xlwt`, ou génération puis conversion via LibreOffice headless. Choisis et
  justifie.
- **Nom du fichier** : `Export remplacements.xls` (avec l'espace).
- **Nom de la feuille** : `RTRemplacementsExport`.
- **30 colonnes, dans cet ordre exact** (respecte les intitulés, y compris l'en-tête
  vide de la colonne 9 et la casse/cédille) :

  1. NumRemplacement 2. Service 3. DateDemande 4. Fonction 5. CodeHoraire
  6. Duree 7. Horaires 8. MotifRemplacement 9. *(en-tête VIDE — c'est le salarié
  remplacé)* 10. Urgent 11. MonUrgent 12. SalarieRemplaçant 13. TypeContrat
  14. SaisiePlanning 15. MaSaisiePlanning 16. Annulation 17. MonAnnulation
  18. DateAnnulation 19. AuteurAnnulation 20. Contrat 21. Statut 22. Paie
  23. ComptaAnalytique 24. MailR 25. MailBR 26. MailBR2 27. Commentaires
  28. MailGP 29. MailRH 30. MailPaie

- Les paires `Urgent`/`MonUrgent`, `SaisiePlanning`/`MaSaisiePlanning`,
  `Annulation`/`MonAnnulation` sont **redondantes à dessein** (brut + version
  affichable) : on les garde. La colonne `ComptaAnalytique` sort la **chaîne brute**
  de répartition (`45% 15329 - 32% …`). Les 6 colonnes de mails sont conservées.
- **Destination** : un partage SMB. Le chemin sera fourni en variable d'environnement
  (⚠ le chemin `\\<serveur-fichiers>\<partage>\EXPORTS\` présent dans l'ancien code
  est celui d'un serveur qui n'existe peut-être plus — **NE PAS le coder en dur**,
  le rendre configurable). Le conteneur devra monter ce partage en écriture.
- **En développement**, écris simplement le fichier dans un dossier local monté en
  volume ; le montage SMB est un détail de déploiement.
- **Validation** : écris un script qui compare, sur une même plage de dates, le
  fichier produit par la nouvelle appli et un export de référence de l'ancienne,
  cellule par cellule. L'objectif est l'identité parfaite.

---

## 6. Authentification — SSO Kerberos / AD intégré

L'authentification cible est **Kerberos / Active Directory intégré** (aucune saisie
de mot de passe pour l'utilisateur). Architecture :

- Terminaison Kerberos au niveau du **reverse proxy Apache** avec
  **`mod_auth_gssapi`** (SPNEGO). Apache valide le ticket et transmet l'identité à
  Django via l'en-tête `REMOTE_USER`.
- Django exploite `REMOTE_USER` avec `RemoteUserMiddleware` +
  `RemoteUserBackend` (personnalisé pour créer/mettre à jour l'utilisateur).
- **Kerberos donne l'identité, pas les groupes.** Ajoute une **interrogation LDAP**
  à la connexion pour lire les groupes AD de l'utilisateur et en déduire son
  `role_appli`. Table de correspondance groupe AD → rôle, configurable.
- **Compte de secours local** obligatoire (superuser Django) utilisable si le KDC
  est injoignable — sinon une panne d'auth ferme l'accès à la console d'admin.

**Mode développement** : prévois un backend d'authentification de repli activé par
variable d'environnement (`DEV_AUTH=1`) qui simule un `REMOTE_USER` et un rôle, pour
pouvoir développer et tester **sans AD ni Apache**. Le `docker-compose.dev.yml` ne
lance pas le proxy Kerberos ; le `docker-compose.prod.yml` si.

Paramètres à externaliser (variables d'environnement, non commités) : realm
Kerberos, chemin du keytab, DN de base LDAP, compte de service LDAP, mapping
groupes→rôles.

---

## 7. Interface utilisateur

Contrainte du client : **« il faut que ça ressemble à l'existant »**. On garde
l'apparence et le vocabulaire, on modernise la plomberie.

- **Charte** : reprendre les couleurs de la charte d'origine (bandeaux bleu foncé, fond bleu clair),
  le logo, le vocabulaire exact (Demande, Remplacement, Code Horaire, Motif, Salarié
  Remplacé, Remplaçant, Saisie Planning, Contrat, Paie).
- **Écran de pilotage** (équivalent `FRemplacementsBis`) : grille dense, une **barre
  de filtres par colonne** au-dessus du tableau, navigation **mois par mois**
  (← Juillet 2026 →), bornes de dates ajustables, bouton Exporter, bouton Actualiser.
  Filtrage et tri **côté serveur** (via HTMX), avec de vrais `WHERE` indexés — pas
  le `LIKE "*…*"` de l'Access qui interdit tout index.
- **Code couleur conditionnel** à reproduire : lignes urgentes en rouge, mise en
  évidence jaune/orange sur le listing des remplacements (fais-moi préciser la règle
  exacte des couleurs).
- **Écran de saisie** : un seul écran, service déduit de l'utilisateur, avec la
  saisie par période décrite en §4.
- **Console d'administration** (admin Django personnalisé) : gestion des personnes,
  des utilisateurs et de leurs rôles, et de tous les référentiels (services + mails
  + répartition analytique, horaires, motifs, fonctions, natures de contrat, canaux
  de recrutement, motifs d'annulation).
- Prévois un vrai **module Statistiques** (absent de l'Access alors qu'un bouton
  l'annonçait) : taux de couverture, part de l'intérim par agence, volume par motif,
  **part du structurel (REQIN) vs absences réelles**, évolution mensuelle. À faire en
  dernière phase.

---

## 8. Reprise de données (ETL)

L'historique fait ~30 000 lignes, reprise triviale en volume. Prépare un script de
reprise **idempotent et rejouable** :

- Entrée : des **exports CSV/Excel** de l'ancienne base (je te les fournirai ; ils
  contiendront des données personnelles, donc ce script tournera chez moi, pas ici).
- Étapes : charger en tables de transit → dédoublonner les **personnes** par clé
  normalisée (avec une table de correspondance `nom_brut → personne` que **je valide
  à la main**) → mapper les **valeurs libres** (Statut, Paie, Contrat, Annulation, y
  compris la faute de frappe « Annulation Agnet » présente dans les données) vers les
  codes cibles → dériver le `statut` de chaque demande → charger.
- **Isoler dans un rapport** les ~26 lignes inexploitables (dates aberrantes, lignes
  sans date) au lieu de les charger.
- Conserver `origine_numero` sur chaque ligne pour pouvoir retrouver n'importe quel
  enregistrement dans l'ancienne base pendant des mois.
- **Réconciliation** : après reprise, compter les lignes par mois et par service et
  comparer à l'ancienne base ; sommer les durées ; échantillonner 30 lignes au
  hasard. Fournis ces contrôles comme commandes de management Django.

---

## 9. Données de référence à intégrer en seed

Ces données ne sont pas personnelles : intègre-les comme migration de seed (ou
fixtures + commande d'import). Les adresses mail réelles seront saisies ensuite dans
la console d'admin.

### Services (14) — codes
`1NORD`, `2EST`, `2NORD`, `3EST`, `3N/4N`, `3NORD`, `4EST`, `4NORD`, `HDJ`,
`P1`, `P2`, `P3`, `P4`, `RDC/RDJ`.
(Note : les 6 derniers — `3N/4N`, `P1`–`P4`, `RDC/RDJ` — étaient non opérationnels
dans l'Access. En cible ils sont des services **actifs et fonctionnels** comme les
autres. Répartition analytique et mails à saisir en admin.)

### Horaires (15) — code | durée (h décimales) | plage
- `J HDJ` | 7,4 | 8h30-16h54
- `J RENF` | 7,75 | 8h45-17h00
- `JA` | 7,1 | 8h30-16h06
- `JM` | 11,5 | 6h30-18h30
- `JM1` | 11,5 | 7h30-19h30
- `JM2` | 11,5 | 8h00-20h00
- `JM3` | 11,5 | 8h15-20h15
- `JRDJ` | 7,1 | 11h00-18h06
- `JS` | 11,5 | 8h45-20h45
- `JS1` | 11,5 | 8h30-20h30
- `M` | 7,37 | 6h30-14h22
- `MA` | 7,1 | 6h30-14h06
- `NU` | 10,75 | 20h15-7h00  ← **franchit minuit**
- `S` | 7,37 | 13h23-20h45
- `SRDJ` | 7,1 | 11h30-19h06

### Motifs de remplacement (17) — code | libellé
- `AT` | Accident de travail
- `CP` | Congés payés
- `Enf` | Enfant malade
- `Evt` | Évènement exceptionnel
- `For` | Formation
- `Inj` | Absence injustifiée
- `INV` | Invalidité
- `IRP` | délégation
- `JCF` | Récupération férié
- `Mal` | Arrêt maladie
- `Mat` | Maternité
- `PAR` | Congé parental
- `Rec` | Heures de récupération
- `REQIN` | absence structurelle dans planning  ← **est_structurel = True**
- `RR` | Repos temps partiel
- `RTT` | JRTT
- `SS` | Congé sans solde

### Fonctions (au moins) — code
`IDE`, `ASD`. (Liste possiblement plus longue ; rends-la éditable en admin.)

### Valeurs de l'ancien champ « type de contrat » (11) à ÉCLATER (voir §3.3)
`CDD LONG`, `HS`, `HC`, `Intérim APPEL`, `Intérim DOMINO RH`, `Intérim ADECCO`,
`Intérim INTERACTION`, `Intérim IPOKRAT`, `NON POURVU`, `VACATION CDD`, `EN INTERNE`.
(+ `POOL JOUR` et `ANNULATION`, présents dans les données mais absents du référentiel
— à intégrer au mapping.)

---

## 10. Paramètres encore inconnus (à traiter comme configuration)

Ces points ne sont pas encore tranchés côté client ; **ne bloque pas dessus**,
rends-les configurables (variables d'environnement, settings) avec des valeurs de
dev par défaut :

- Le **serveur d'hébergement** Docker et la **validation PostgreSQL** par la DSI.
- Le **chemin réseau réel** de dépôt de l'export Excel.
- Les **paramètres Kerberos/LDAP** (realm, keytab, DN, mapping groupes→rôles).
- Le **relais SMTP** (host, port, expéditeur).
- La règle exacte du **code couleur** du listing, le sens de `Statut`/`Paie`, et ce
  que font aujourd'hui les 6 services jadis orphelins.

---

## 11. Feuille de route (procède phase par phase, en me faisant valider chaque fin de phase)

- **Phase 0 — Cadrage.** Reformule ta compréhension du modèle et pose-moi tes
  questions ouvertes (notamment §3.3 et les cas particuliers §4). Ne code pas encore.
- **Phase 1 — Socle.** Squelette Django, Docker Compose dev, PostgreSQL, outillage
  qualité (ruff/black/mypy/pytest/pre-commit), CI minimale, mode `DEV_AUTH`.
- **Phase 2 — Modèle + admin.** Modèles, migrations, seeds des référentiels, admin
  Django personnalisé (= console d'administration). Tests du modèle et des contraintes
  (somme analytique = 100, plages de dates, machine à états).
- **Phase 3 — Saisie + workflow.** Écran de saisie unique avec saisie par période,
  soumission transactionnelle, machine à états, journal des modifications.
- **Phase 4 — Pilotage.** Écran type `FRemplacementsBis` : grille filtrable HTMX,
  navigation mensuelle, code couleur, tri/filtre serveur indexés.
- **Phase 5 — Notifications.** File de notifications, worker, envoi SMTP asynchrone,
  templates de mail.
- **Phase 6 — Export paie.** Générateur `.xls` conforme au §5 + script de comparaison
  cellule à cellule.
- **Phase 7 — ETL.** Script de reprise idempotent + commandes de réconciliation.
- **Phase 8 — SSO production.** Proxy Apache + `mod_auth_gssapi`, LDAP groupes→rôles,
  compte de secours, `docker-compose.prod.yml`.
- **Phase 9 — Statistiques.** Le module d'indicateurs (dont structurel vs absences).

Commence par la **Phase 0** : lis tout, puis présente-moi ta compréhension et tes
questions. N'écris pas de code tant qu'on n'a pas calé le cadrage.
