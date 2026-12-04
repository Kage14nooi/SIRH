-- =============================================================================
-- 02 : Règles fiscales et sociales par pays (hors tenant). Un "pack pays" est
-- l'ensemble des rule_set d'un pays : la table country_pack du modèle UML est
-- supprimée car elle ne contenait que country_code (voir docs/database.md).
-- Le statut est PORTÉ PAR LA VERSION (rule_set) : valider une nouvelle version
-- ne valide pas l'ancienne et inversement. Source = fichiers pack.yml importés.
-- =============================================================================
CREATE TABLE rule_set (
  id                  BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  country_code        CHAR(2)         NOT NULL COMMENT 'Pays du pack',
  version             INT UNSIGNED    NOT NULL COMMENT 'Numéro de version du jeu de règles, par pays',
  valid_from          DATE            NOT NULL COMMENT 'Date d''effet (calendrier légal, sans fuseau)',
  valid_to            DATE            NULL COMMENT 'NULL = sans fin connue',
  currency_code       CHAR(3)         NOT NULL COMMENT 'Devise des montants du jeu (plafonds, barèmes)',
  status              VARCHAR(20)     NOT NULL DEFAULT 'draft' COMMENT 'draft|sourced|validated|deprecated',
  payroll_status      VARCHAR(20)     NOT NULL DEFAULT 'unavailable' COMMENT 'unavailable|draft|validated',
  source_url          VARCHAR(500)    NULL COMMENT 'Texte officiel de référence',
  rounding_mode       VARCHAR(10)     NOT NULL DEFAULT 'half_up' COMMENT 'half_up|half_even|down|up',
  rounding_scope      VARCHAR(10)     NOT NULL DEFAULT 'line' COMMENT 'Arrondi par ligne (line) ou sur le total (total)',
  reviewed_by_user_id BIGINT UNSIGNED NULL COMMENT 'Expert ayant validé',
  reviewed_at         DATETIME(6)     NULL COMMENT 'Date de validation (UTC)',
  notes               TEXT            NULL COMMENT 'Remarques libres',
  created_at          DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at          DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_rule_set_version (country_code, version),
  UNIQUE KEY uq_rule_set_from (country_code, valid_from),
  KEY ix_rule_set_lookup (country_code, status, valid_from, valid_to),
  CONSTRAINT ck_rule_set_status CHECK (status IN ('draft','sourced','validated','deprecated')),
  CONSTRAINT ck_rule_set_payroll CHECK (payroll_status IN ('unavailable','draft','validated')),
  CONSTRAINT ck_rule_set_dates CHECK (valid_to IS NULL OR valid_to >= valid_from),
  CONSTRAINT ck_rule_set_round CHECK (rounding_mode IN ('half_up','half_even','down','up') AND rounding_scope IN ('line','total')),
  -- Règle "ne jamais inventer" : pas de validation sans source ni relecteur.
  CONSTRAINT ck_rule_set_validated CHECK (status <> 'validated' OR (source_url IS NOT NULL AND reviewed_by_user_id IS NOT NULL AND reviewed_at IS NOT NULL)),
  CONSTRAINT ck_rule_set_payroll_valid CHECK (payroll_status <> 'validated' OR status = 'validated'),
  CONSTRAINT fk_rule_set_country FOREIGN KEY (country_code) REFERENCES country (code),
  CONSTRAINT fk_rule_set_currency FOREIGN KEY (currency_code) REFERENCES currency (code),
  CONSTRAINT fk_rule_set_reviewer FOREIGN KEY (reviewed_by_user_id) REFERENCES app_user (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Version datée du pack de règles d''un pays';

CREATE TABLE pay_ceiling (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  rule_set_id BIGINT UNSIGNED NOT NULL COMMENT 'Jeu de règles',
  code        VARCHAR(40)     NOT NULL COMMENT 'Code du plafond',
  amount      DECIMAL(18,4)   NOT NULL COMMENT 'Montant du plafond',
  period_unit VARCHAR(10)     NOT NULL DEFAULT 'month' COMMENT 'hour|day|week|month|year',
  source_ref  VARCHAR(255)    NULL COMMENT 'Article/référence précise',
  PRIMARY KEY (id),
  UNIQUE KEY uq_ceiling_code (rule_set_id, code),
  CONSTRAINT ck_ceiling_amount CHECK (amount >= 0),
  CONSTRAINT ck_ceiling_unit CHECK (period_unit IN ('hour','day','week','month','year')),
  CONSTRAINT fk_ceiling_rule_set FOREIGN KEY (rule_set_id) REFERENCES rule_set (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Plafonds (sécurité sociale, etc.)';

CREATE TABLE contribution (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  rule_set_id  BIGINT UNSIGNED NOT NULL COMMENT 'Jeu de règles',
  code         VARCHAR(40)     NOT NULL COMMENT 'Code de la cotisation',
  label        VARCHAR(150)    NOT NULL COMMENT 'Libellé',
  payer        VARCHAR(10)     NOT NULL COMMENT 'employee|employer',
  rate         DECIMAL(9,6)    NOT NULL COMMENT 'Taux en fraction (0.010000 = 1 %)',
  base_code    VARCHAR(40)     NOT NULL COMMENT 'Assiette (code défini par le calculateur du pays)',
  ceiling_code VARCHAR(40)     NULL COMMENT 'Plafond appliqué, si applicable',
  source_ref   VARCHAR(255)    NULL COMMENT 'Référence précise',
  PRIMARY KEY (id),
  UNIQUE KEY uq_contribution (rule_set_id, code, payer),
  KEY ix_contribution_ceiling (rule_set_id, ceiling_code),
  CONSTRAINT ck_contribution_payer CHECK (payer IN ('employee','employer')),
  CONSTRAINT ck_contribution_rate CHECK (rate >= 0 AND rate <= 1),
  CONSTRAINT fk_contribution_rule_set FOREIGN KEY (rule_set_id) REFERENCES rule_set (id),
  CONSTRAINT fk_contribution_ceiling FOREIGN KEY (rule_set_id, ceiling_code) REFERENCES pay_ceiling (rule_set_id, code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Cotisations sociales d''un jeu de règles';

CREATE TABLE tax_bracket (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  rule_set_id  BIGINT UNSIGNED NOT NULL COMMENT 'Jeu de règles',
  tax_code     VARCHAR(40)     NOT NULL COMMENT 'Impôt concerné',
  lower_bound  DECIMAL(18,4)   NOT NULL COMMENT 'Borne basse incluse',
  upper_bound  DECIMAL(18,4)   NULL COMMENT 'Borne haute ; NULL = sans plafond',
  rate         DECIMAL(9,6)    NOT NULL COMMENT 'Taux de la tranche',
  fixed_amount DECIMAL(18,4)   NOT NULL DEFAULT 0 COMMENT 'Montant fixe éventuel de la tranche',
  period_unit  VARCHAR(10)     NOT NULL DEFAULT 'month' COMMENT 'Unité de période des bornes',
  source_ref   VARCHAR(255)    NULL COMMENT 'Référence précise',
  PRIMARY KEY (id),
  UNIQUE KEY uq_bracket (rule_set_id, tax_code, lower_bound),
  CONSTRAINT ck_bracket_bounds CHECK (upper_bound IS NULL OR upper_bound > lower_bound),
  CONSTRAINT ck_bracket_rate CHECK (rate >= 0 AND rate <= 1),
  CONSTRAINT ck_bracket_unit CHECK (period_unit IN ('hour','day','week','month','year')),
  CONSTRAINT fk_bracket_rule_set FOREIGN KEY (rule_set_id) REFERENCES rule_set (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Tranches de barème d''impôt';

CREATE TABLE labor_rule (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  rule_set_id   BIGINT UNSIGNED NOT NULL COMMENT 'Jeu de règles',
  code          VARCHAR(60)     NOT NULL COMMENT 'Ex. durée légale, essai, préavis, congés minimaux',
  value_decimal DECIMAL(18,6)   NULL COMMENT 'Valeur numérique',
  value_text    VARCHAR(255)    NULL COMMENT 'Valeur textuelle',
  unit          VARCHAR(20)     NULL COMMENT 'Unité de la valeur',
  source_ref    VARCHAR(255)    NULL COMMENT 'Référence précise',
  PRIMARY KEY (id),
  UNIQUE KEY uq_labor_rule (rule_set_id, code),
  CONSTRAINT ck_labor_rule_value CHECK (value_decimal IS NOT NULL OR value_text IS NOT NULL),
  CONSTRAINT fk_labor_rule_rule_set FOREIGN KEY (rule_set_id) REFERENCES rule_set (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Règles du droit du travail (valeurs sourcées)';

-- =============================================================================
-- ADDENDUM phase 5 (moteur de paie, voir docs/payroll-engine.md)
-- =============================================================================
ALTER TABLE rule_set
  ADD COLUMN is_fictional TINYINT(1) NOT NULL DEFAULT 0 COMMENT '1 = EXEMPLE FICTIF : simulation uniquement, jamais validé',
  ADD COLUMN payroll_parameters JSON NOT NULL DEFAULT (JSON_OBJECT()) COMMENT 'Paramètres du moteur sourcés : décimales de la devise, traitement des catégories, paliers d''heures sup., plafond de retenues',
  ADD COLUMN rules_checksum CHAR(64) NOT NULL DEFAULT '' COMMENT 'Empreinte des règles figée à la validation : toute altération ultérieure est détectée',
  ADD CONSTRAINT ck_rule_set_fictional_never_validated CHECK (is_fictional = 0 OR (status <> 'validated' AND payroll_status <> 'validated'));
ALTER TABLE contribution ADD COLUMN deductible_from_tax TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Cotisation salariale déductible de l''assiette imposable';
