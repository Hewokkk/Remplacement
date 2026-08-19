# Dossier — Migration de l'application Access « Gestion des Remplacements »

*Récapitulatif de la session d'analyse et de cadrage — 29 juillet 2026*

Ce document résume tout le travail réalisé : le diagnostic de l'application Access
existante, les mesures effectuées, les décisions prises, et les livrables produits.
Il ne contient **aucune donnée personnelle**.

---

## 1. Point de départ

Application Microsoft Access **scindée** en deux fichiers, utilisée par un
établissement de santé pour gérer les demandes et affectations de remplacements de
personnel soignant :

- `GestionRemplacements.accdb` — front-end (formulaires), ~2,6 Mo
- `Tables GestionRemplacements.accdb` — back-end (données), ~245 Mo, sur un partage
  serveur (`C:\ACCESS_remplacement`)

**Motivation initiale** : base jugée trop grosse, lente, et sujette à des plantages.
**Objectif** : réécrire l'application en web conteneurisé (Docker).

L'analyse a été menée **sans transmettre aucune donnée personnelle** : seules la
structure des tables (exportée vide) et la logique applicative (formulaires,
requêtes, code) ont été communiquées.

---

## 2. Ce que l'analyse a révélé

### Le vrai diagnostic sur la taille et la lenteur

- Le back-end contient **29 739 lignes** de remplacements — volume faible.
- Un simple **compacter/réparer a ramené le fichier de 245 756 Ko à 5 024 Ko**
  (98 % de vide, facteur 49). La taille n'était donc **pas** un problème de données
  mais de gonflement Jet faute de maintenance.
- **Conséquence pour l'argumentaire** : ne jamais justifier la réécriture par « la
  base est trop grosse » (réfutable d'un clic). La lenteur réelle vient de l'absence
  d'index, des `DLookUp` en cascade et de l'accès fichier réseau.

### Les défauts structurels (le vrai dossier de réécriture)

1. **Perte silencieuse de demandes** : le code copie vers la table cible puis vide la
   table source, sans transaction et en masquant les erreurs (`SetWarnings False`).
   Si la copie échoue, la suppression a lieu quand même — sans message.
2. **6 services sur 14 ne peuvent pas saisir** : le menu propose 14 services, seuls 8
   ont un formulaire ; les 6 autres (`3N/4N`, `P1`–`P4`, `RDC/RDJ`) ouvrent… rien.
3. **Aucune authentification, aucune traçabilité** : pas de comptes, pas de date de
   création, pas d'auteur, pas d'historique de modification.
4. **Aucune intégrité référentielle** : des valeurs orphelines existent dans les
   données (« POOL JOUR », « ANNULATION » comme types de contrat absents du
   référentiel).
5. **Aucun contrôle de saisie** : dates aberrantes (an 125, an 2030), lignes sans
   date, invisibles dans l'application et donc incorrigeables par les utilisateurs.
6. **RGPD inapplicable** : pas de référentiel des personnes, noms recopiés en texte
   libre sur chaque ligne, aucune purge possible.
7. **Code mort et boutons non fonctionnels** : reliquats d'une autre application
   (accidents du travail), boutons « Statistiques » et « Export Excel » sans aucun
   code derrière, boutons pointant vers des objets inexistants.

### Découvertes métier importantes

- **Le « code analytique » d'un service est une règle de répartition en pourcentages**
  sur plusieurs centres de coût, stockée en texte (ex. `45% 15329 - 32% 15328 - 23%
  15331`). La ventilation est refaite à la main en aval.
- **Le champ « type de contrat » mélange 4 concepts** : nature du contrat, mode de
  rémunération (HS/HC), canal de recrutement (5 agences d'intérim + Hublo), et issue
  de la demande (NON POURVU, EN INTERNE, ANNULATION).
- **REQIN** (« absence structurelle dans planning ») n'est pas une absence mais un
  poste durablement non pourvu : une partie des « remplacements » comble du
  sous-effectif permanent, pas des absences. Indicateur RH de premier plan,
  aujourd'hui noyé et non exploitable.
- **Une absence = une ligne par jour**, saisie manuellement (un arrêt de 3 semaines =
  ~15 saisies identiques). Principal irritant ergonomique.
- L'horaire **`NU` franchit minuit** (20h15 → 07h00) : le modèle cible doit gérer les
  vacations à cheval sur deux jours.

### Volumétrie et historique

- Historique depuis **fin 2023** (~2 ans et demi) : 2023 = 1 102 · 2024 = 9 814 ·
  2025 = 9 288 · 2026 = 9 507 au 29/07. Rythme ~9 500/an (~40/jour ouvré).
- **Signal à confirmer** : 2026 a déjà égalé une année complète fin juillet → forte
  hausse apparente de l'activité (argument potentiel pour le dossier).
- Reprise d'historique triviale en volume ; aucune donnée n'atteint une durée de
  conservation problématique → **on reprend tout**.

---

## 3. Décisions de cadrage

| Sujet | Décision |
|---|---|
| Stack | **Django + PostgreSQL + HTMX**, en Docker Compose |
| Console d'administration | **Admin Django personnalisé** (répond au besoin exprimé) |
| Authentification | **SSO Kerberos / AD intégré**, terminaison Apache `mod_auth_gssapi`, groupes AD lus en LDAP pour les rôles |
| Notifications | **Relais SMTP interne** (asynchrone via worker), fini l'Outlook piloté depuis le poste |
| Interface | **Conserver l'apparence et le vocabulaire actuels** (« il faut que ça ressemble à ça ») ; moderniser la plomberie |
| Export paie | **Reproduire à l'identique**, contrat d'interface intouchable (voir ci-dessous) |
| Saisie | **Un seul écran** (service déduit de l'utilisateur) + **saisie par période** |

### L'export paie : contrat d'interface intouchable

Fichier `Export remplacements.xls`, feuille `RTRemplacementsExport`, **30 colonnes**
dans un ordre précis (dont une paire redondante ×3, 6 colonnes de mails, un en-tête
vide). Format **`.xls` BIFF8**, pas `.xlsx`. Le fichier est peut-être réimporté par
un autre logiciel en aval : **on ne modifie rien**, on valide par comparaison
cellule à cellule avec l'ancien.

---

## 4. Actions immédiates recommandées (avant même la réécriture)

1. **Compacter le back-end de production** hors présence utilisateurs, puis
   **programmer un compactage mensuel**. Gain attendu immédiat sur la réactivité.
2. **Vérifier si le bouton d'export Excel fonctionne encore** : le chemin réseau
   codé en dur pointe vers un ancien serveur. S'il est cassé, comprendre comment la
   paie récupère ses données aujourd'hui.
3. **Lancer les démarches DSI/AD** (chemin critique) : enregistrement DNS de type A,
   compte de service, SPN Kerberos, keytab, paramètres LDAP, groupes AD des rôles,
   ajout de l'URL à la zone Intranet, montage SMB en écriture pour l'export.

---

## 5. Questions encore ouvertes

- Comment les **6 services sans formulaire** transmettent-ils leurs demandes
  aujourd'hui ?
- Sens exact de **`Statut`** (OK / KO / En cours) et de **`Paie`** (F / C / vide) ?
- Règle précise du **code couleur** du listing ?
- **Serveur d'hébergement** Docker et **validation PostgreSQL** par la DSI ?
- **Chemin réseau réel** de dépôt de l'export Excel ?
- « Contrat CDD » et « Heures Sup » (boutons morts) : fonctions attendues ou
  reliquats ?

---

## 6. Livrables produits

Quatre fichiers accompagnent ce dossier :

1. **`ExportAccess.bas`** — module VBA d'extraction (structure sans données + code
   applicatif en texte). Déjà utilisé pour l'analyse.
2. **`schema_cible.sql`** — schéma PostgreSQL cible commenté, avec correspondance
   ligne à ligne vers l'existant Access et tables de transit pour la reprise.
3. **`PROMPT_Claude_Code_GestionRemplacements.md`** — cahier des charges complet et
   autoporteur à fournir à Claude Code pour la réécriture, découpé en 10 phases, avec
   les données de référence à injecter en seed.
4. **`DOSSIER_GestionRemplacements.md`** — le présent récapitulatif.

---

## 7. Prochaines étapes

1. Réaliser les **actions immédiates** (§4).
2. Obtenir les réponses aux **questions ouvertes** (§5), notamment côté DSI et côté
   gestionnaire de planning.
3. Démarrer la réécriture avec **Claude Code** en lui fournissant le cahier des
   charges, en commençant par la Phase 0 (cadrage).
4. Préparer les **exports CSV de l'ancienne base** pour l'ETL de reprise (à exécuter
   en local, car ils contiennent des données personnelles).
