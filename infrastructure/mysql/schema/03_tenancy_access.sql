-- =============================================================================
-- 03 : Tenant (entreprise), établissements, rôles, appartenances.
-- =============================================================================
CREATE TABLE company (
  id                         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  public_id                  CHAR(36)        NOT NULL DEFAULT (UUID()) COMMENT 'Identifiant exposé par l''API',
  name                       VARCHAR(150)    NOT NULL COMMENT 'Nom commercial',
  legal_name                 VARCHAR(200)    NULL COMMENT 'Raison sociale',
  registration_number        VARCHAR(60)     NULL COMMENT 'Immatriculation (RCS, NIF, etc.)',
  country_code               CHAR(2)         NOT NULL COMMENT 'Juridiction : détermine le pack de règles applicable',
  payroll_currency_code      CHAR(3)         NOT NULL COMMENT 'Devise de paie',
  default_language_code      VARCHAR(10)     NOT NULL COMMENT 'Langue par défaut',
  timezone                   VARCHAR(64)     NOT NULL COMMENT 'Fuseau IANA par défaut (ex. Indian/Antananarivo)',
  status                     VARCHAR(20)     NOT NULL DEFAULT 'active' COMMENT 'active|suspended|archived',
  allow_concurrent_contracts TINYINT(1)      NOT NULL DEFAULT 0 COMMENT 'Autorise plusieurs contrats simultanés pour un employé',
  created_at                 DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at                 DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  version                    INT UNSIGNED    NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_company_public_id (public_id),
  KEY ix_company_country (country_code),
  CONSTRAINT ck_company_status CHECK (status IN ('active','suspended','archived')),
  CONSTRAINT fk_company_country FOREIGN KEY (country_code) REFERENCES country (code),
  CONSTRAINT fk_company_currency FOREIGN KEY (payroll_currency_code) REFERENCES currency (code),
  CONSTRAINT fk_company_language FOREIGN KEY (default_language_code) REFERENCES language (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Tenant : une entreprise cliente';

CREATE TABLE establishment (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  public_id    CHAR(36)        NOT NULL DEFAULT (UUID()) COMMENT 'Identifiant exposé par l''API',
  company_id   BIGINT UNSIGNED NOT NULL,
  code         VARCHAR(30)     NOT NULL COMMENT 'Code unique dans l''entreprise',
  name         VARCHAR(150)    NOT NULL,
  country_code CHAR(2)         NULL COMMENT 'NULL = pays de l''entreprise',
  timezone     VARCHAR(64)     NULL COMMENT 'NULL = fuseau de l''entreprise ; sert au calcul des présences',
  address      VARCHAR(255)    NULL,
  city         VARCHAR(100)    NULL,
  status       VARCHAR(20)     NOT NULL DEFAULT 'active' COMMENT 'active|closed',
  created_at   DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at   DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  version      INT UNSIGNED    NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_establishment_tenant (company_id, id),
  UNIQUE KEY uq_establishment_public_id (public_id),
  UNIQUE KEY uq_establishment_code (company_id, code),
  CONSTRAINT ck_establishment_status CHECK (status IN ('active','closed')),
  CONSTRAINT fk_establishment_company FOREIGN KEY (company_id) REFERENCES company (id),
  CONSTRAINT fk_establishment_country FOREIGN KEY (country_code) REFERENCES country (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Établissement (site) d''une entreprise';

CREATE TABLE access_role (
  id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id BIGINT UNSIGNED NOT NULL,
  name       VARCHAR(80)     NOT NULL COMMENT 'Nom du rôle',
  is_system  TINYINT(1)      NOT NULL DEFAULT 0 COMMENT '1 = rôle livré par défaut (non supprimable) ; copié par entreprise',
  created_at DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_role_tenant (company_id, id),
  UNIQUE KEY uq_role_name (company_id, name),
  CONSTRAINT fk_role_company FOREIGN KEY (company_id) REFERENCES company (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Rôles propres à une entreprise (RBAC)';

CREATE TABLE role_permission (
  company_id    BIGINT UNSIGNED NOT NULL,
  role_id       BIGINT UNSIGNED NOT NULL,
  permission_id BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (role_id, permission_id),
  KEY ix_role_permission_perm (permission_id),
  CONSTRAINT fk_rp_role FOREIGN KEY (company_id, role_id) REFERENCES access_role (company_id, id),
  CONSTRAINT fk_rp_permission FOREIGN KEY (permission_id) REFERENCES permission (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Permissions accordées à un rôle';

CREATE TABLE membership (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id       BIGINT UNSIGNED NOT NULL,
  user_id          BIGINT UNSIGNED NOT NULL COMMENT 'Utilisateur (global)',
  role_id          BIGINT UNSIGNED NOT NULL COMMENT 'Rôle dans cette entreprise',
  scope_type       VARCHAR(20)     NOT NULL DEFAULT 'company' COMMENT 'company|establishment|department|subordinates|self',
  establishment_id BIGINT UNSIGNED NULL COMMENT 'Renseigné si scope_type = establishment',
  department_id    BIGINT UNSIGNED NULL COMMENT 'Renseigné si scope_type = department (FK ajoutée en 04)',
  scope_key        BIGINT UNSIGNED GENERATED ALWAYS AS (COALESCE(establishment_id, department_id, 0)) STORED COMMENT 'Clé d''unicité dérivée du périmètre',
  status           VARCHAR(20)     NOT NULL DEFAULT 'invited' COMMENT 'invited|active|suspended|revoked',
  created_at       DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at       DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_membership_tenant (company_id, id),
  UNIQUE KEY uq_membership_scope (company_id, user_id, role_id, scope_type, scope_key),
  KEY ix_membership_user (user_id, status),
  CONSTRAINT ck_membership_status CHECK (status IN ('invited','active','suspended','revoked')),
  CONSTRAINT ck_membership_scope CHECK (
    (scope_type = 'establishment' AND establishment_id IS NOT NULL AND department_id IS NULL) OR
    (scope_type = 'department'    AND department_id    IS NOT NULL AND establishment_id IS NULL) OR
    (scope_type IN ('company','subordinates','self') AND establishment_id IS NULL AND department_id IS NULL)),
  CONSTRAINT fk_membership_company FOREIGN KEY (company_id) REFERENCES company (id),
  CONSTRAINT fk_membership_user FOREIGN KEY (user_id) REFERENCES app_user (id),
  CONSTRAINT fk_membership_role FOREIGN KEY (company_id, role_id) REFERENCES access_role (company_id, id),
  CONSTRAINT fk_membership_establishment FOREIGN KEY (company_id, establishment_id) REFERENCES establishment (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Accès d''un utilisateur à une entreprise : rôle + périmètre';
