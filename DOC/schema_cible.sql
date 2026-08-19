-- =====================================================================
--  GestionRemplacements — schéma cible PostgreSQL
--  Reprise du modèle Access (15 tables) en 11 tables normalisées.
--
--  Principe directeur : les 8 tables tampon (TD1NORD…TDHDJ),
--  TDemandes et TRemplacements fusionnent en UNE table `demande`
--  portant un statut. Le ballet copie/suppression disparaît.
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS gr;
SET search_path TO gr, public;

CREATE EXTENSION IF NOT EXISTS unaccent;


-- ---------------------------------------------------------------------
--  1. RÉFÉRENTIELS
--     Tous éditables par l'application (écrans FListe* de l'existant).
--     `actif` remplace la suppression : on ne supprime jamais une
--     valeur référencée par de l'historique.
-- ---------------------------------------------------------------------

CREATE TABLE service (
    id               integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code             text NOT NULL UNIQUE,          -- '1NORD', '2EST', 'HDJ'…
    libelle          text NOT NULL,                 -- ex TServices.LibelleService
    code_analytique  text,
    mail_responsable text,                          -- ex MailR
    mail_backup_1    text,                          -- ex MailBR
    mail_backup_2    text,                          -- ex MailBR2
    actif            boolean NOT NULL DEFAULT true
);

CREATE TABLE horaire (
    code          text PRIMARY KEY,                 -- ex THoraires.CodeHoraire ('NU'…)
    libelle       text,                             -- ex Horaires ('21h00-06h00')
    duree_heures  numeric(5,2),                     -- ex Duree
    de_nuit       boolean NOT NULL DEFAULT false,   -- remplace IIf([CodeHoraire]="NU",…)
    actif         boolean NOT NULL DEFAULT true
);

CREATE TABLE motif_remplacement (
    code     text PRIMARY KEY,                      -- ex TMotifsR.MotifR
    libelle  text NOT NULL,                         -- ex LibelleR
    actif    boolean NOT NULL DEFAULT true
);

CREATE TABLE type_contrat (
    code     text PRIMARY KEY,                      -- ex TTypeContrat.TypeContrat
    libelle  text,
    actif    boolean NOT NULL DEFAULT true
);

CREATE TABLE fonction (
    code     text PRIMARY KEY,                      -- champ Fonction, texte libre aujourd'hui
    libelle  text,
    actif    boolean NOT NULL DEFAULT true
);

CREATE TABLE motif_annulation (
    code     text PRIMARY KEY,                      -- 'ANNUL_CADRE', 'ABSENCE_PRISE_POSTE',
    libelle  text NOT NULL,                         --   'POURVU_INTERNE', 'ANNUL_AGENT', 'INTERIM'
    -- pilote la règle de notification, aujourd'hui codée en dur dans le VBA :
    notifie_planning_rh   boolean NOT NULL DEFAULT false,
    notifie_service       boolean NOT NULL DEFAULT false,
    actif    boolean NOT NULL DEFAULT true
);

-- ex TParaGestionPlann&RH : destinataires fonctionnels
CREATE TABLE destinataire_fonctionnel (
    role     text PRIMARY KEY,                      -- 'GESTIONNAIRE_PLANNING', 'RH', 'PAIE'
    libelle  text NOT NULL,
    email    text NOT NULL,
    nom      text,
    prenom   text
);


-- ---------------------------------------------------------------------
--  2. PERSONNES ET UTILISATEURS
--     N'existe pas dans l'Access : les noms y sont du texte libre
--     répété sur chaque ligne. C'est le point dur de la reprise.
-- ---------------------------------------------------------------------

CREATE TABLE personne (
    id         integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nom        text NOT NULL,
    prenom     text,
    matricule  text UNIQUE,                         -- si disponible côté SIRH
    -- clé de dédoublonnage : sans accent, sans casse, espaces normalisés
    cle_norm   text GENERATED ALWAYS AS (
                   lower(unaccent(regexp_replace(
                       coalesce(nom,'') || ' ' || coalesce(prenom,''),
                       '\s+', ' ', 'g')))
               ) STORED,
    actif      boolean NOT NULL DEFAULT true
);
CREATE INDEX ix_personne_cle_norm ON personne (cle_norm);

CREATE TABLE utilisateur (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    login       text NOT NULL UNIQUE,               -- compte AD
    personne_id integer REFERENCES personne(id),
    service_id  integer REFERENCES service(id),     -- NULL pour les rôles transverses
    role_appli  text NOT NULL
                CHECK (role_appli IN ('SAISIE_SERVICE','GESTIONNAIRE_PLANNING',
                                      'RH','PAIE','ADMIN','LECTURE')),
    actif       boolean NOT NULL DEFAULT true
);


-- ---------------------------------------------------------------------
--  3. TABLE CENTRALE
-- ---------------------------------------------------------------------

CREATE TABLE demande (
    id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    -- traçabilité de la reprise : NumDemande ou NumRemplacement d'origine
    origine_table         text,                     -- 'TREMPLACEMENTS' | 'TDEMANDES' | 'TAMPON'
    origine_numero        integer,

    -- le besoin
    service_id            integer NOT NULL REFERENCES service(id),
    date_prestation       date    NOT NULL,         -- ex DateDemande — voir NOTE ci-dessous
    fonction_code         text    REFERENCES fonction(code),
    horaire_code          text    REFERENCES horaire(code),
    motif_code            text    REFERENCES motif_remplacement(code),
    personne_remplacee_id integer REFERENCES personne(id),
    urgent                boolean NOT NULL DEFAULT false,

    -- le cycle de vie — remplace les copies entre tables
    statut                text NOT NULL DEFAULT 'BROUILLON'
                          CHECK (statut IN ('BROUILLON',   -- ex tables tampon TD*
                                            'SOUMISE',     -- ex TDemandes
                                            'TRANSMISE',   -- ex TDemandes.Export = Oui
                                            'AFFECTEE',    -- ex TRemplacements
                                            'ANNULEE',
                                            'CLOTUREE')),

    -- l'affectation
    remplacant_id         integer REFERENCES personne(id),
    type_contrat_code     text    REFERENCES type_contrat(code),
    saisie_planning       boolean NOT NULL DEFAULT false,

    -- suivi administratif (texte libre dans l'Access → contraint ici)
    etat_contrat          text CHECK (etat_contrat IN ('OK','KO')),
    statut_dossier        text,                     -- ex TRemplacements.Statut
    statut_paie           text,                     -- ex TRemplacements.Paie

    -- annulation
    motif_annulation_code text    REFERENCES motif_annulation(code),
    date_annulation       date,
    annule_par_id         integer REFERENCES utilisateur(id),
    -- ex AuteurAnnulation : texte libre. Conservé tel quel pour les lignes
    -- reprises dont l'auteur ne peut pas être rattaché à un compte.
    annule_par_libelle    text,

    commentaires          text,

    -- horodatage : ABSENT de l'Access, à créer
    cree_le               timestamptz NOT NULL DEFAULT now(),
    cree_par_id           integer REFERENCES utilisateur(id),
    modifie_le            timestamptz NOT NULL DEFAULT now(),
    modifie_par_id        integer REFERENCES utilisateur(id),
    supprime_le           timestamptz,              -- suppression logique

    CONSTRAINT ck_annulation_coherente CHECK (
        (statut = 'ANNULEE') = (motif_annulation_code IS NOT NULL)
    )
);

-- NOTE sur date_prestation : dans l'Access le champ s'appelle DateDemande,
-- mais le VBA l'emploie comme la date de la vacation à couvrir
-- (« la mission de X du <DateDemande> à <CodeHoraire> »). À confirmer
-- avec les utilisateurs avant la reprise. Il n'existe AUCUN champ
-- enregistrant la date de création réelle — d'où `cree_le`.

-- Les index qui manquent aujourd'hui et expliquent la lenteur :
CREATE INDEX ix_demande_service_date ON demande (service_id, date_prestation);
CREATE INDEX ix_demande_date         ON demande (date_prestation);
CREATE INDEX ix_demande_statut       ON demande (statut) WHERE supprime_le IS NULL;
CREATE INDEX ix_demande_remplacant   ON demande (remplacant_id);
CREATE INDEX ix_demande_remplacee    ON demande (personne_remplacee_id);


-- ---------------------------------------------------------------------
--  4. TRAÇABILITÉ ET NOTIFICATIONS
--     Aucun équivalent dans l'Access.
-- ---------------------------------------------------------------------

CREATE TABLE journal_demande (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    demande_id     bigint NOT NULL REFERENCES demande(id),
    horodatage     timestamptz NOT NULL DEFAULT now(),
    utilisateur_id integer REFERENCES utilisateur(id),
    champ          text,
    ancienne_valeur text,
    nouvelle_valeur text
);
CREATE INDEX ix_journal_demande ON journal_demande (demande_id, horodatage);

CREATE TABLE notification (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    demande_id    bigint REFERENCES demande(id),
    type          text NOT NULL,                    -- 'NOUVELLE_DEMANDE', 'CHANGEMENT_HORAIRE',
                                                    -- 'CHANGEMENT_CONTRAT', 'ANNULATION', 'CONTRAT_KO'
    destinataires text NOT NULL,
    copie         text,
    sujet         text NOT NULL,
    corps         text,
    statut_envoi  text NOT NULL DEFAULT 'EN_ATTENTE'
                  CHECK (statut_envoi IN ('EN_ATTENTE','ENVOYE','ECHEC')),
    envoye_le     timestamptz,
    erreur        text
);
CREATE INDEX ix_notification_a_envoyer
    ON notification (statut_envoi) WHERE statut_envoi = 'EN_ATTENTE';


-- ---------------------------------------------------------------------
--  5. VUE DE REPRISE — équivalent de RTRemplacementsListe
--     Les 6 DLookUp par ligne deviennent des jointures.
-- ---------------------------------------------------------------------

CREATE VIEW v_remplacement_liste AS
SELECT  d.id,
        d.origine_numero,
        s.libelle                AS service,
        d.date_prestation,
        d.fonction_code          AS fonction,
        d.horaire_code           AS code_horaire,
        h.libelle                AS horaires,
        h.duree_heures           AS duree,
        h.de_nuit,
        m.libelle                AS motif,
        pr.nom || ' ' || coalesce(pr.prenom,'') AS salarie_remplace,
        d.urgent,
        rp.nom || ' ' || coalesce(rp.prenom,'') AS salarie_remplacant,
        d.type_contrat_code,
        d.saisie_planning,
        d.motif_annulation_code,
        d.date_annulation,
        d.etat_contrat,
        d.statut_dossier,
        d.statut_paie,
        d.statut,
        s.code_analytique,
        s.mail_responsable,
        s.mail_backup_1,
        s.mail_backup_2,
        d.commentaires
FROM        demande d
JOIN        service            s  ON s.id  = d.service_id
LEFT JOIN   horaire            h  ON h.code = d.horaire_code
LEFT JOIN   motif_remplacement m  ON m.code = d.motif_code
LEFT JOIN   personne           pr ON pr.id = d.personne_remplacee_id
LEFT JOIN   personne           rp ON rp.id = d.remplacant_id
WHERE       d.supprime_le IS NULL;


-- ---------------------------------------------------------------------
--  6. TABLES DE TRANSIT POUR LA REPRISE
--     Chargées telles quelles depuis les CSV Access, puis transformées.
--     À supprimer une fois la reprise validée.
-- ---------------------------------------------------------------------

CREATE SCHEMA IF NOT EXISTS reprise;

CREATE TABLE reprise.brut_remplacements (
    num_remplacement    integer,
    date_demande        text,
    service             text,
    fonction            text,
    code_horaire        text,
    motif_remplacement  text,
    salarie_remplace    text,
    urgent              text,
    salarie_remplacant  text,
    type_contrat        text,
    saisie_planning     text,
    annulation          text,
    date_annulation     text,
    auteur_annulation   text,
    contrat             text,
    statut              text,
    paie                text,
    commentaires        text
);

-- Correspondance nom libre → personne, à VALIDER À LA MAIN
-- avant le chargement définitif.
CREATE TABLE reprise.corresp_personne (
    nom_brut     text PRIMARY KEY,
    cle_norm     text,
    personne_id  integer REFERENCES gr.personne(id),
    occurrences  integer,
    valide       boolean NOT NULL DEFAULT false,
    commentaire  text
);

-- Correspondance des valeurs libres (Statut, Paie, Contrat, Annulation)
-- vers les codes cibles.
CREATE TABLE reprise.corresp_valeur (
    domaine      text NOT NULL,      -- 'STATUT' | 'PAIE' | 'CONTRAT' | 'ANNULATION'
    valeur_brute text NOT NULL,
    code_cible   text,
    occurrences  integer,
    valide       boolean NOT NULL DEFAULT false,
    PRIMARY KEY (domaine, valeur_brute)
);
