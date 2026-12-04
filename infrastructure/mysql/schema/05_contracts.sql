-- =============================================================================
-- 05 : Contrats et rémunération (valeurs datées).
-- Chevauchement de contrats d'un même employé : contrôlé par le service
-- (transaction + SELECT ... FOR UPDATE), car MySQL n'a pas de contrainte
-- d'exclusion de plages. La règle dépend de company.allow_concurrent_contracts.
-- =============================================================================
CREATE TABLE contract (
  id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  public_id          CHAR(36)        NOT NULL DEFAULT (UUID()) COMMENT 'Identifiant exposé par l''API',
  company_id         BIGINT UNSIGNED NOT NULL,
  employee_id        BIGINT UNSIGNED NOT NULL,
  establishment_id   BIGINT UNSIGNED NOT NULL COMMENT 'Établissement de rattachement',
  position_id        BIGINT UNSIGNED NULL COMMENT 'Poste visé par le contrat',
  contract_type_code VARCHAR(40)     NOT NULL COMMENT 'Type défini par le pack pays (ex. CDI) ; pas de FK : le catalogue vit dans le pack',
  start_date         DATE            NOT NULL,
  end_date           DATE            NULL COMMENT 'NULL = durée indéterminée',
  trial_end_date     DATE            NULL COMMENT 'Fin de période d''essai',
  working_time_rate  DECIMAL(5,4)    NOT NULL DEFAULT 1.0000 COMMENT 'Taux d''activité (1 = temps plein)',
  currency_code      CHAR(3)         NOT NULL COMMENT 'Devise du contrat',
  status             VARCHAR(20)     NOT NULL DEFAULT 'draft' COMMENT 'draft|in_validation|validated|active|suspended|terminated',
  termination_reason VARCHAR(255)    NULL,
  created_by_user_id BIGINT UNSIGNED NULL,
  created_at         DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at         DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  version            INT UNSIGNED    NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_contract_tenant (company_id, id),
  UNIQUE KEY uq_contract_public_id (public_id),
  KEY ix_contract_employee (company_id, employee_id, start_date),
  KEY ix_contract_status (company_id, status, end_date),
  CONSTRAINT ck_contract_status CHECK (status IN ('draft','in_validation','validated','active','suspended','terminated')),
  CONSTRAINT ck_contract_dates CHECK (end_date IS NULL OR end_date >= start_date),
  CONSTRAINT ck_contract_trial CHECK (trial_end_date IS NULL OR trial_end_date >= start_date),
  CONSTRAINT ck_contract_rate CHECK (working_time_rate > 0 AND working_time_rate <= 1),
  CONSTRAINT fk_contract_employee FOREIGN KEY (company_id, employee_id) REFERENCES employee (company_id, id),
  CONSTRAINT fk_contract_establishment FOREIGN KEY (company_id, establishment_id) REFERENCES establishment (company_id, id),
  CONSTRAINT fk_contract_position FOREIGN KEY (company_id, position_id) REFERENCES job_position (company_id, id),
  CONSTRAINT fk_contract_currency FOREIGN KEY (currency_code) REFERENCES currency (code),
  CONSTRAINT fk_contract_creator FOREIGN KEY (created_by_user_id) REFERENCES app_user (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Contrats de travail';

CREATE TABLE contract_salary (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id    BIGINT UNSIGNED NOT NULL,
  contract_id   BIGINT UNSIGNED NOT NULL,
  base_amount   DECIMAL(18,4)   NOT NULL COMMENT 'Rémunération de base (devise du contrat)',
  period_unit   VARCHAR(10)     NOT NULL DEFAULT 'month' COMMENT 'hour|day|week|month|year',
  valid_from    DATE            NOT NULL COMMENT 'Début de validité de ce montant',
  valid_to      DATE            NULL COMMENT 'NULL = montant en vigueur',
  change_reason VARCHAR(255)    NULL COMMENT 'Motif de l''avenant',
  open_flag     TINYINT(1) GENERATED ALWAYS AS (IF(valid_to IS NULL, 1, NULL)) STORED COMMENT 'Vaut 1 si en vigueur : une seule ligne ouverte par contrat',
  created_at    DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_salary_tenant (company_id, id),
  UNIQUE KEY uq_salary_from (contract_id, valid_from),
  UNIQUE KEY uq_salary_open (contract_id, open_flag),
  CONSTRAINT ck_salary_amount CHECK (base_amount >= 0),
  CONSTRAINT ck_salary_unit CHECK (period_unit IN ('hour','day','week','month','year')),
  CONSTRAINT ck_salary_dates CHECK (valid_to IS NULL OR valid_to >= valid_from),
  CONSTRAINT fk_salary_contract FOREIGN KEY (company_id, contract_id) REFERENCES contract (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Rémunération datée : un avenant ajoute une ligne, jamais de modification';
