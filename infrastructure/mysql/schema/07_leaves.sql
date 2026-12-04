-- =============================================================================
-- 07 : Congés et absences.
-- leave_balance est un cache de concurrence (verrou de ligne) recalculable
-- depuis leave_ledger_entry (journal immuable, source de vérité).
-- =============================================================================
CREATE TABLE leave_type (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id    BIGINT UNSIGNED NOT NULL,
  code          VARCHAR(30)     NOT NULL COMMENT 'Code unique dans l''entreprise',
  name          VARCHAR(100)    NOT NULL,
  is_paid       TINYINT(1)      NOT NULL DEFAULT 1,
  uses_balance  TINYINT(1)      NOT NULL DEFAULT 1 COMMENT '0 = absence sans décompte de solde',
  is_active     TINYINT(1)      NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_leave_type_tenant (company_id, id),
  UNIQUE KEY uq_leave_type_code (company_id, code),
  CONSTRAINT fk_leave_type_company FOREIGN KEY (company_id) REFERENCES company (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Types de congé/absence';

CREATE TABLE leave_policy (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id       BIGINT UNSIGNED NOT NULL,
  leave_type_id    BIGINT UNSIGNED NOT NULL,
  accrual_amount   DECIMAL(6,2)    NOT NULL COMMENT 'Jours acquis par période',
  accrual_unit     VARCHAR(10)     NOT NULL DEFAULT 'month' COMMENT 'month|year',
  max_carry_over   DECIMAL(6,2)    NULL COMMENT 'Report maximal ; NULL = illimité',
  min_legal_note   VARCHAR(255)    NULL COMMENT 'Référence au minimum légal du pack (information, non contraignant)',
  valid_from       DATE            NOT NULL,
  valid_to         DATE            NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_leave_policy_from (company_id, leave_type_id, valid_from),
  CONSTRAINT ck_leave_policy_amount CHECK (accrual_amount >= 0),
  CONSTRAINT ck_leave_policy_unit CHECK (accrual_unit IN ('month','year')),
  CONSTRAINT ck_leave_policy_dates CHECK (valid_to IS NULL OR valid_to >= valid_from),
  CONSTRAINT fk_leave_policy_type FOREIGN KEY (company_id, leave_type_id) REFERENCES leave_type (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Politique d''acquisition datée';

CREATE TABLE leave_balance (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id    BIGINT UNSIGNED NOT NULL,
  employee_id   BIGINT UNSIGNED NOT NULL,
  leave_type_id BIGINT UNSIGNED NOT NULL,
  available     DECIMAL(7,2)    NOT NULL DEFAULT 0 COMMENT 'Jours disponibles (peut être négatif si la politique l''autorise)',
  reserved      DECIMAL(7,2)    NOT NULL DEFAULT 0 COMMENT 'Jours réservés par des demandes en attente',
  updated_at    DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  version       INT UNSIGNED    NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_balance_tenant (company_id, id),
  UNIQUE KEY uq_balance_emp_type (employee_id, leave_type_id),
  CONSTRAINT ck_balance_reserved CHECK (reserved >= 0),
  CONSTRAINT fk_balance_employee FOREIGN KEY (company_id, employee_id) REFERENCES employee (company_id, id),
  CONSTRAINT fk_balance_type FOREIGN KEY (company_id, leave_type_id) REFERENCES leave_type (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Solde courant (cache recalculable depuis le journal)';

CREATE TABLE leave_request (
  id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  public_id          CHAR(36)        NOT NULL DEFAULT (UUID()) COMMENT 'Identifiant exposé par l''API',
  company_id         BIGINT UNSIGNED NOT NULL,
  employee_id        BIGINT UNSIGNED NOT NULL,
  leave_type_id      BIGINT UNSIGNED NOT NULL,
  start_date         DATE            NOT NULL COMMENT 'Premier jour (date locale)',
  end_date           DATE            NOT NULL COMMENT 'Dernier jour inclus',
  days               DECIMAL(6,2)    NOT NULL COMMENT 'Jours décomptés (calculés par le service selon calendrier et fériés)',
  status             VARCHAR(20)     NOT NULL DEFAULT 'pending' COMMENT 'pending|approved|rejected|cancelled|taken',
  reason             VARCHAR(500)    NULL,
  requested_by_user_id BIGINT UNSIGNED NULL COMMENT 'Demandeur (peut différer de l''employé si saisi par la RH)',
  created_at         DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at         DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  version            INT UNSIGNED    NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_leave_request_tenant (company_id, id),
  UNIQUE KEY uq_leave_request_public_id (public_id),
  KEY ix_leave_request_employee (company_id, employee_id, start_date),
  KEY ix_leave_request_period (company_id, status, start_date, end_date),
  CONSTRAINT ck_leave_request_status CHECK (status IN ('pending','approved','rejected','cancelled','taken')),
  CONSTRAINT ck_leave_request_dates CHECK (end_date >= start_date),
  CONSTRAINT ck_leave_request_days CHECK (days > 0),
  CONSTRAINT fk_leave_request_employee FOREIGN KEY (company_id, employee_id) REFERENCES employee (company_id, id),
  CONSTRAINT fk_leave_request_type FOREIGN KEY (company_id, leave_type_id) REFERENCES leave_type (company_id, id),
  CONSTRAINT fk_leave_request_user FOREIGN KEY (requested_by_user_id) REFERENCES app_user (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Demandes de congé';

CREATE TABLE leave_ledger_entry (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id       BIGINT UNSIGNED NOT NULL,
  balance_id       BIGINT UNSIGNED NOT NULL,
  leave_request_id BIGINT UNSIGNED NULL COMMENT 'Demande à l''origine du mouvement, le cas échéant',
  kind             VARCHAR(20)     NOT NULL COMMENT 'accrual|reservation|release|debit|credit|adjustment|carry_over|expiry',
  delta            DECIMAL(7,2)    NOT NULL COMMENT 'Variation signée en jours',
  reason           VARCHAR(255)    NULL,
  posted_by_user_id BIGINT UNSIGNED NULL COMMENT 'NULL = traitement automatique',
  posted_at        DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY ix_ledger_balance (company_id, balance_id, posted_at),
  KEY ix_ledger_request (company_id, leave_request_id),
  CONSTRAINT ck_ledger_kind CHECK (kind IN ('accrual','reservation','release','debit','credit','adjustment','carry_over','expiry')),
  CONSTRAINT fk_ledger_balance FOREIGN KEY (company_id, balance_id) REFERENCES leave_balance (company_id, id),
  CONSTRAINT fk_ledger_request FOREIGN KEY (company_id, leave_request_id) REFERENCES leave_request (company_id, id),
  CONSTRAINT fk_ledger_user FOREIGN KEY (posted_by_user_id) REFERENCES app_user (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Journal immuable des mouvements de solde (append-only)';

CREATE TABLE public_holiday (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id       BIGINT UNSIGNED NOT NULL,
  establishment_id BIGINT UNSIGNED NULL COMMENT 'NULL = toute l''entreprise',
  holiday_date     DATE            NOT NULL,
  label            VARCHAR(150)    NOT NULL,
  is_validated     TINYINT(1)      NOT NULL DEFAULT 0 COMMENT '0 = suggestion issue d''une bibliothèque, à valider par le client',
  origin           VARCHAR(40)     NULL COMMENT 'holidays_lib|manual|pack',
  est_key          BIGINT UNSIGNED GENERATED ALWAYS AS (COALESCE(establishment_id, 0)) STORED COMMENT 'Clé d''unicité (NULL traité comme 0)',
  PRIMARY KEY (id),
  UNIQUE KEY uq_holiday (company_id, est_key, holiday_date),
  CONSTRAINT fk_holiday_company FOREIGN KEY (company_id) REFERENCES company (id),
  CONSTRAINT fk_holiday_establishment FOREIGN KEY (company_id, establishment_id) REFERENCES establishment (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Jours fériés de l''entreprise ou d''un établissement';
