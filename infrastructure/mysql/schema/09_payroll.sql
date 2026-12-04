-- =============================================================================
-- 09 : Paie. Reproductible (rule_set + instantané des entrées) et immuable après
-- clôture (triggers en 11). Pas de table "regularization" : une régularisation est
-- une ligne de bulletin kind='regularization' de la période suivante qui pointe
-- la ligne corrigée (regularizes_line_id).
-- =============================================================================
CREATE TABLE payroll_period (
  id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id BIGINT UNSIGNED NOT NULL,
  start_date DATE            NOT NULL COMMENT 'Premier jour (date locale)',
  end_date   DATE            NOT NULL COMMENT 'Dernier jour inclus',
  status     VARCHAR(10)     NOT NULL DEFAULT 'open' COMMENT 'open|closed',
  PRIMARY KEY (id),
  UNIQUE KEY uq_period_tenant (company_id, id),
  UNIQUE KEY uq_period_dates (company_id, start_date, end_date),
  CONSTRAINT ck_period_status CHECK (status IN ('open','closed')),
  CONSTRAINT ck_period_dates CHECK (end_date >= start_date),
  CONSTRAINT fk_period_company FOREIGN KEY (company_id) REFERENCES company (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Périodes de paie';

CREATE TABLE payroll_run (
  id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  public_id          CHAR(36)        NOT NULL DEFAULT (UUID()) COMMENT 'Identifiant exposé par l''API',
  company_id         BIGINT UNSIGNED NOT NULL,
  payroll_period_id  BIGINT UNSIGNED NOT NULL,
  rule_set_id        BIGINT UNSIGNED NOT NULL COMMENT 'Version de règles figée pour ce calcul',
  is_simulation      TINYINT(1)      NOT NULL DEFAULT 0 COMMENT '1 = dry-run : ni écritures comptables ni verrouillage',
  status             VARCHAR(20)     NOT NULL DEFAULT 'draft' COMMENT 'draft|calculated|in_review|approved|closed',
  idempotency_key    VARCHAR(64)     NOT NULL COMMENT 'Évite le double lancement (double-clic, rejeu)',
  error_summary      JSON            NULL COMMENT 'Erreurs de calcul/contrôle',
  created_by_user_id BIGINT UNSIGNED NOT NULL COMMENT 'Gestionnaire de paie initiateur',
  approved_by_user_id BIGINT UNSIGNED NULL COMMENT 'Validateur (différent de l''initiateur)',
  calculated_at      DATETIME(6)     NULL,
  approved_at        DATETIME(6)     NULL,
  closed_at          DATETIME(6)     NULL,
  created_at         DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  version            INT UNSIGNED    NOT NULL DEFAULT 1,
  official_period_id BIGINT UNSIGNED GENERATED ALWAYS AS (IF(is_simulation = 0 AND status IN ('approved','closed'), payroll_period_id, NULL)) STORED COMMENT 'Garantit un seul run officiel approuvé/clos par période',
  PRIMARY KEY (id),
  UNIQUE KEY uq_run_tenant (company_id, id),
  UNIQUE KEY uq_run_public_id (public_id),
  UNIQUE KEY uq_run_idempotency (company_id, idempotency_key),
  UNIQUE KEY uq_run_official (company_id, official_period_id),
  KEY ix_run_period (company_id, payroll_period_id, status),
  CONSTRAINT ck_run_status CHECK (status IN ('draft','calculated','in_review','approved','closed')),
  CONSTRAINT ck_run_simulation CHECK (is_simulation = 0 OR status IN ('draft','calculated')),
  CONSTRAINT ck_run_separation CHECK (approved_by_user_id IS NULL OR approved_by_user_id <> created_by_user_id),
  CONSTRAINT ck_run_closed CHECK (status <> 'closed' OR (approved_by_user_id IS NOT NULL AND closed_at IS NOT NULL)),
  CONSTRAINT fk_run_period FOREIGN KEY (company_id, payroll_period_id) REFERENCES payroll_period (company_id, id),
  CONSTRAINT fk_run_rule_set FOREIGN KEY (rule_set_id) REFERENCES rule_set (id),
  CONSTRAINT fk_run_creator FOREIGN KEY (created_by_user_id) REFERENCES app_user (id),
  CONSTRAINT fk_run_approver FOREIGN KEY (approved_by_user_id) REFERENCES app_user (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Exécution de paie sur une période';

CREATE TABLE payroll_input_snapshot (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id  BIGINT UNSIGNED NOT NULL,
  run_id      BIGINT UNSIGNED NOT NULL,
  employee_id BIGINT UNSIGNED NOT NULL,
  inputs      JSON            NOT NULL COMMENT 'Entrées figées : contrat, salaire, présences, congés, éléments variables',
  checksum    CHAR(64)        NOT NULL COMMENT 'SHA-256 des entrées (détection d''altération)',
  PRIMARY KEY (id),
  UNIQUE KEY uq_snapshot (run_id, employee_id),
  KEY ix_snapshot_employee (company_id, employee_id),
  CONSTRAINT fk_snapshot_run FOREIGN KEY (company_id, run_id) REFERENCES payroll_run (company_id, id),
  CONSTRAINT fk_snapshot_employee FOREIGN KEY (company_id, employee_id) REFERENCES employee (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Instantané des entrées de calcul (reproductibilité)';

CREATE TABLE variable_pay_item (
  id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id         BIGINT UNSIGNED NOT NULL,
  employee_id        BIGINT UNSIGNED NOT NULL,
  payroll_period_id  BIGINT UNSIGNED NOT NULL,
  item_type          VARCHAR(40)     NOT NULL COMMENT 'Type limité : montant fixe, pourcentage, par heure... (pas de formule libre)',
  amount             DECIMAL(18,4)   NOT NULL,
  currency_code      CHAR(3)         NOT NULL,
  note               VARCHAR(255)    NULL,
  created_by_user_id BIGINT UNSIGNED NOT NULL,
  created_at         DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY ix_variable_period (company_id, payroll_period_id, employee_id),
  CONSTRAINT fk_variable_employee FOREIGN KEY (company_id, employee_id) REFERENCES employee (company_id, id),
  CONSTRAINT fk_variable_period FOREIGN KEY (company_id, payroll_period_id) REFERENCES payroll_period (company_id, id),
  CONSTRAINT fk_variable_currency FOREIGN KEY (currency_code) REFERENCES currency (code),
  CONSTRAINT fk_variable_user FOREIGN KEY (created_by_user_id) REFERENCES app_user (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Éléments variables de paie (primes, retenues ponctuelles)';

CREATE TABLE payslip (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  public_id     CHAR(36)        NOT NULL DEFAULT (UUID()) COMMENT 'Identifiant exposé par l''API',
  company_id    BIGINT UNSIGNED NOT NULL,
  run_id        BIGINT UNSIGNED NOT NULL,
  employee_id   BIGINT UNSIGNED NOT NULL,
  contract_id   BIGINT UNSIGNED NOT NULL,
  currency_code CHAR(3)         NOT NULL,
  gross_amount  DECIMAL(18,4)   NOT NULL COMMENT 'Brut',
  net_amount    DECIMAL(18,4)   NOT NULL COMMENT 'Net à payer',
  employer_cost DECIMAL(18,4)   NULL COMMENT 'Coût employeur',
  file_ref      VARCHAR(255)    NULL COMMENT 'Référence du PDF dans le stockage objets',
  file_sha256   CHAR(64)        NULL COMMENT 'Empreinte du PDF généré',
  created_at    DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_payslip_tenant (company_id, id),
  UNIQUE KEY uq_payslip_public_id (public_id),
  UNIQUE KEY uq_payslip_run_employee (run_id, employee_id),
  KEY ix_payslip_employee (company_id, employee_id),
  CONSTRAINT fk_payslip_run FOREIGN KEY (company_id, run_id) REFERENCES payroll_run (company_id, id),
  CONSTRAINT fk_payslip_employee FOREIGN KEY (company_id, employee_id) REFERENCES employee (company_id, id),
  CONSTRAINT fk_payslip_contract FOREIGN KEY (company_id, contract_id) REFERENCES contract (company_id, id),
  CONSTRAINT fk_payslip_currency FOREIGN KEY (currency_code) REFERENCES currency (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Bulletin de paie';

CREATE TABLE payslip_line (
  id                   BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id           BIGINT UNSIGNED NOT NULL,
  payslip_id           BIGINT UNSIGNED NOT NULL,
  line_no              SMALLINT UNSIGNED NOT NULL COMMENT 'Ordre d''affichage',
  code                 VARCHAR(40)     NOT NULL COMMENT 'Code de la ligne',
  label                VARCHAR(150)    NOT NULL,
  kind                 VARCHAR(25)     NOT NULL COMMENT 'earning|contribution_employee|contribution_employer|tax|deduction|regularization|info',
  base_amount          DECIMAL(18,4)   NULL COMMENT 'Assiette',
  rate                 DECIMAL(9,6)    NULL COMMENT 'Taux appliqué',
  amount               DECIMAL(18,4)   NOT NULL COMMENT 'Montant signé de la ligne',
  rule_ref             VARCHAR(100)    NULL COMMENT 'Règle source (ex. contribution:CODE@rule_set 12) : traçabilité',
  regularizes_line_id  BIGINT UNSIGNED NULL COMMENT 'Ligne corrigée (kind = regularization)',
  PRIMARY KEY (id),
  UNIQUE KEY uq_line_tenant (company_id, id),
  UNIQUE KEY uq_line_no (payslip_id, line_no),
  KEY ix_line_regularizes (company_id, regularizes_line_id),
  CONSTRAINT ck_line_kind CHECK (kind IN ('earning','contribution_employee','contribution_employer','tax','deduction','regularization','info')),
  CONSTRAINT ck_line_regularization CHECK ((kind = 'regularization') = (regularizes_line_id IS NOT NULL)),
  CONSTRAINT fk_line_payslip FOREIGN KEY (company_id, payslip_id) REFERENCES payslip (company_id, id),
  CONSTRAINT fk_line_regularizes FOREIGN KEY (company_id, regularizes_line_id) REFERENCES payslip_line (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Lignes de bulletin';

CREATE TABLE payroll_journal_entry (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id    BIGINT UNSIGNED NOT NULL,
  run_id        BIGINT UNSIGNED NOT NULL,
  account_code  VARCHAR(30)     NOT NULL COMMENT 'Compte comptable',
  label         VARCHAR(200)    NOT NULL,
  debit         DECIMAL(18,4)   NOT NULL DEFAULT 0,
  credit        DECIMAL(18,4)   NOT NULL DEFAULT 0,
  currency_code CHAR(3)         NOT NULL,
  PRIMARY KEY (id),
  KEY ix_journal_run (company_id, run_id),
  CONSTRAINT ck_journal_amounts CHECK (debit >= 0 AND credit >= 0 AND NOT (debit > 0 AND credit > 0)),
  CONSTRAINT fk_journal_run FOREIGN KEY (company_id, run_id) REFERENCES payroll_run (company_id, id),
  CONSTRAINT fk_journal_currency FOREIGN KEY (currency_code) REFERENCES currency (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Écritures comptables de paie (équilibre débit = crédit vérifié à la clôture)';

-- =============================================================================
-- ADDENDUM phase 5 (moteur de paie, voir docs/payroll-engine.md). Les modèles Django de apps/payroll font foi
-- tant que le module Employés (phase 2) n'existe pas : `employee_ref` y remplace la FK vers `employee`.
-- =============================================================================

-- Paiement = étape DISTINCTE (préparer ≠ approuver ≠ payer) : statut « paid » et payeur ajoutés.
ALTER TABLE payroll_run
  ADD COLUMN paid_by_user_id BIGINT UNSIGNED NULL COMMENT 'Payeur : ni le préparateur ni l''approbateur' AFTER approved_by_user_id,
  ADD COLUMN submitted_at DATETIME(6) NULL,
  ADD COLUMN paid_at DATETIME(6) NULL,
  ADD COLUMN reject_reason VARCHAR(500) NOT NULL DEFAULT '',
  DROP CONSTRAINT ck_run_status,
  DROP CONSTRAINT ck_run_closed,
  ADD CONSTRAINT ck_run_status CHECK (status IN ('draft','calculated','in_review','approved','paid','closed')),
  ADD CONSTRAINT ck_run_payer_distinct CHECK (paid_by_user_id IS NULL OR (paid_by_user_id <> created_by_user_id AND paid_by_user_id <> approved_by_user_id AND approved_by_user_id IS NOT NULL)),
  ADD CONSTRAINT ck_run_closed CHECK (status <> 'closed' OR (approved_by_user_id IS NOT NULL AND paid_by_user_id IS NOT NULL AND closed_at IS NOT NULL)),
  ADD CONSTRAINT fk_run_payer FOREIGN KEY (paid_by_user_id) REFERENCES app_user (id);
-- Colonne générée : un seul run officiel approuvé/payé/clos par période.
ALTER TABLE payroll_run DROP COLUMN official_period_id,
  ADD COLUMN official_period_id BIGINT UNSIGNED GENERATED ALWAYS AS (IF(is_simulation = 0 AND status IN ('approved','paid','closed'), payroll_period_id, NULL)) STORED;
ALTER TABLE payslip_line ADD COLUMN category VARCHAR(20) NULL COMMENT 'Catégorie (traitement cotisable/imposable)' AFTER kind;

-- Historique des calculs : append-only, une ligne par tentative. Contient de quoi rejouer et comprendre.
CREATE TABLE payroll_calculation (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id       BIGINT UNSIGNED NOT NULL,
  run_id           BIGINT UNSIGNED NOT NULL,
  employee_ref     BIGINT UNSIGNED NOT NULL,
  attempt          INT UNSIGNED    NOT NULL,
  period_start     DATE            NOT NULL,
  period_end       DATE            NOT NULL,
  inputs           JSON            NOT NULL COMMENT 'Entrées figées',
  inputs_checksum  CHAR(64)        NOT NULL,
  rule_set_id      BIGINT UNSIGNED NOT NULL COMMENT 'Version de règles utilisée',
  rules_checksum   CHAR(64)        NOT NULL COMMENT 'Empreinte des règles appliquées',
  engine_version   VARCHAR(20)     NOT NULL,
  parameters       JSON            NOT NULL COMMENT 'Arrondi, devise, période, jeu de règles',
  trace            JSON            NOT NULL COMMENT 'Résultats intermédiaires, dans l''ordre du calcul',
  `lines`          JSON            NOT NULL,
  totals           JSON            NOT NULL,
  controls         JSON            NOT NULL,
  has_errors       TINYINT(1)      NOT NULL DEFAULT 0,
  created_by_user_id BIGINT UNSIGNED NOT NULL,
  created_at       DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_calculation_attempt (run_id, employee_ref, attempt),
  KEY ix_calc_employee (company_id, employee_ref, created_at),
  CONSTRAINT fk_calc_run FOREIGN KEY (company_id, run_id) REFERENCES payroll_run (company_id, id),
  CONSTRAINT fk_calc_rule_set FOREIGN KEY (rule_set_id) REFERENCES rule_set (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Historique immuable des calculs de paie';
ALTER TABLE payslip ADD COLUMN calculation_id BIGINT UNSIGNED NULL COMMENT 'Calcul dont provient le bulletin',
  ADD CONSTRAINT fk_payslip_calc FOREIGN KEY (calculation_id) REFERENCES payroll_calculation (id);

CREATE TABLE payroll_payment (
  id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id      BIGINT UNSIGNED NOT NULL,
  run_id          BIGINT UNSIGNED NOT NULL,
  amount          DECIMAL(18,4)   NOT NULL COMMENT 'Somme des nets',
  currency_code   CHAR(3)         NOT NULL,
  reference       VARCHAR(100)    NOT NULL COMMENT 'Ordre de virement / fichier bancaire',
  idempotency_key VARCHAR(64)     NOT NULL,
  paid_by_user_id BIGINT UNSIGNED NOT NULL,
  paid_at         DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_payment_run (run_id),
  UNIQUE KEY uq_payment_idempotency (company_id, idempotency_key),
  CONSTRAINT fk_payment_run FOREIGN KEY (company_id, run_id) REFERENCES payroll_run (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Exécution du paiement d''un run (immuable)';

CREATE TABLE payroll_regularization (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id       BIGINT UNSIGNED NOT NULL,
  employee_ref     BIGINT UNSIGNED NOT NULL,
  original_line_id BIGINT UNSIGNED NOT NULL COMMENT 'Ligne corrigée (run clos) : jamais réécrite',
  target_period_id BIGINT UNSIGNED NOT NULL COMMENT 'Période ouverte qui porte la correction',
  kind             VARCHAR(10)     NOT NULL COMMENT 'earning|deduction',
  category         VARCHAR(20)     NOT NULL,
  amount           DECIMAL(18,4)   NOT NULL COMMENT 'Signé',
  reason           VARCHAR(500)    NOT NULL,
  created_by_user_id BIGINT UNSIGNED NOT NULL,
  created_at       DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  applied_run_id   BIGINT UNSIGNED NULL COMMENT 'Run approuvé qui l''a appliquée (une seule fois)',
  PRIMARY KEY (id),
  CONSTRAINT ck_reg_kind CHECK (kind IN ('earning','deduction')),
  CONSTRAINT ck_reg_reason CHECK (reason <> '')
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Régularisations en attente / appliquées';

-- Saisie TEMPORAIRE des éléments de paie, en attendant Contrats/Congés/Présences (phases 2 à 4).
CREATE TABLE payroll_employee_input (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id   BIGINT UNSIGNED NOT NULL,
  period_id    BIGINT UNSIGNED NOT NULL,
  employee_ref BIGINT UNSIGNED NOT NULL,
  data         JSON            NOT NULL,
  created_by_user_id BIGINT UNSIGNED NOT NULL,
  updated_at   DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_input_period_employee (period_id, employee_ref)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Éléments de paie saisis (remplacé par un fournisseur d''entrées en phases 2-4)';
