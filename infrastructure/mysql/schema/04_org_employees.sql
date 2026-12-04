-- =============================================================================
-- 04 : Organisation et employés.
-- =============================================================================
CREATE TABLE department (
  id                   BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id           BIGINT UNSIGNED NOT NULL,
  establishment_id     BIGINT UNSIGNED NULL COMMENT 'NULL = département transversal',
  parent_department_id BIGINT UNSIGNED NULL COMMENT 'Hiérarchie',
  code                 VARCHAR(30)     NOT NULL COMMENT 'Code unique dans l''entreprise',
  name                 VARCHAR(150)    NOT NULL,
  is_active            TINYINT(1)      NOT NULL DEFAULT 1,
  created_at           DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at           DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  version              INT UNSIGNED    NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_department_tenant (company_id, id),
  UNIQUE KEY uq_department_code (company_id, code),
  CONSTRAINT fk_department_company FOREIGN KEY (company_id) REFERENCES company (id),
  CONSTRAINT fk_department_establishment FOREIGN KEY (company_id, establishment_id) REFERENCES establishment (company_id, id),
  CONSTRAINT fk_department_parent FOREIGN KEY (company_id, parent_department_id) REFERENCES department (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Départements (arbre)';

ALTER TABLE membership
  ADD CONSTRAINT fk_membership_department FOREIGN KEY (company_id, department_id) REFERENCES department (company_id, id);

CREATE TABLE job_position (
  id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id BIGINT UNSIGNED NOT NULL,
  code       VARCHAR(30)     NOT NULL COMMENT 'Code unique dans l''entreprise',
  title      VARCHAR(150)    NOT NULL COMMENT 'Intitulé du poste',
  is_active  TINYINT(1)      NOT NULL DEFAULT 1,
  created_at DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  version    INT UNSIGNED    NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_position_tenant (company_id, id),
  UNIQUE KEY uq_position_code (company_id, code),
  CONSTRAINT fk_position_company FOREIGN KEY (company_id) REFERENCES company (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Postes (catalogue)';

CREATE TABLE employee (
  id                       BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  public_id                CHAR(36)        NOT NULL DEFAULT (UUID()) COMMENT 'Identifiant exposé par l''API',
  company_id               BIGINT UNSIGNED NOT NULL,
  matricule                VARCHAR(30)     NOT NULL COMMENT 'Numéro interne, unique dans l''entreprise',
  first_name               VARCHAR(100)    NOT NULL,
  last_name                VARCHAR(100)    NOT NULL,
  birth_date               DATE            NULL,
  nationality_country_code CHAR(2)         NULL,
  work_email               VARCHAR(254)    NULL,
  phone                    VARCHAR(40)     NULL,
  address_line             VARCHAR(255)    NULL,
  postal_code              VARCHAR(20)     NULL,
  city                     VARCHAR(100)    NULL,
  country_code             CHAR(2)         NULL COMMENT 'Pays de résidence',
  status                   VARCHAR(20)     NOT NULL DEFAULT 'candidate' COMMENT 'candidate|hired|active|suspended|exited',
  hire_date                DATE            NULL COMMENT 'Date d''entrée (date calendaire locale)',
  exit_date                DATE            NULL COMMENT 'Date de sortie',
  exit_reason              VARCHAR(255)    NULL,
  user_id                  BIGINT UNSIGNED NULL COMMENT 'Compte d''accès self-service, si créé',
  created_at               DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at               DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  version                  INT UNSIGNED    NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_employee_tenant (company_id, id),
  UNIQUE KEY uq_employee_public_id (public_id),
  UNIQUE KEY uq_employee_matricule (company_id, matricule),
  UNIQUE KEY uq_employee_user (company_id, user_id),
  KEY ix_employee_name (company_id, last_name, first_name),
  KEY ix_employee_status (company_id, status),
  CONSTRAINT ck_employee_status CHECK (status IN ('candidate','hired','active','suspended','exited')),
  CONSTRAINT ck_employee_exit CHECK (exit_date IS NULL OR hire_date IS NULL OR exit_date >= hire_date),
  CONSTRAINT ck_employee_exited CHECK (status <> 'exited' OR exit_date IS NOT NULL),
  CONSTRAINT fk_employee_company FOREIGN KEY (company_id) REFERENCES company (id),
  CONSTRAINT fk_employee_user FOREIGN KEY (user_id) REFERENCES app_user (id),
  CONSTRAINT fk_employee_nationality FOREIGN KEY (nationality_country_code) REFERENCES country (code),
  CONSTRAINT fk_employee_country FOREIGN KEY (country_code) REFERENCES country (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Dossier employé (données non sensibles)';

CREATE TABLE employee_sensitive (
  employee_id      BIGINT UNSIGNED NOT NULL COMMENT '1-1 avec employee',
  company_id       BIGINT UNSIGNED NOT NULL,
  national_id_enc  VARBINARY(512)  NULL COMMENT 'Numéro d''identité chiffré (applicatif)',
  national_id_hash CHAR(64)        NULL COMMENT 'HMAC du numéro : recherche et unicité sans déchiffrer',
  iban_enc         VARBINARY(512)  NULL COMMENT 'Coordonnées bancaires chiffrées',
  enc_key_version  SMALLINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Version de clé de chiffrement (rotation)',
  updated_at       DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (employee_id),
  UNIQUE KEY uq_sensitive_national_id (company_id, national_id_hash),
  CONSTRAINT fk_sensitive_employee FOREIGN KEY (company_id, employee_id) REFERENCES employee (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Données sensibles chiffrées, accès séparé';

CREATE TABLE assignment (
  id                  BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id          BIGINT UNSIGNED NOT NULL,
  employee_id         BIGINT UNSIGNED NOT NULL,
  establishment_id    BIGINT UNSIGNED NOT NULL,
  department_id       BIGINT UNSIGNED NOT NULL,
  position_id         BIGINT UNSIGNED NOT NULL,
  manager_employee_id BIGINT UNSIGNED NULL COMMENT 'Responsable hiérarchique (N+1)',
  valid_from          DATE            NOT NULL COMMENT 'Début de l''affectation',
  valid_to            DATE            NULL COMMENT 'NULL = affectation en cours',
  open_flag           TINYINT(1) GENERATED ALWAYS AS (IF(valid_to IS NULL, 1, NULL)) STORED COMMENT 'Vaut 1 si en cours : garantit une seule affectation ouverte',
  created_at          DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_assignment_tenant (company_id, id),
  UNIQUE KEY uq_assignment_from (company_id, employee_id, valid_from),
  UNIQUE KEY uq_assignment_open (employee_id, open_flag),
  KEY ix_assignment_dept (company_id, department_id, valid_to),
  KEY ix_assignment_manager (company_id, manager_employee_id, valid_to),
  CONSTRAINT ck_assignment_dates CHECK (valid_to IS NULL OR valid_to >= valid_from),
  CONSTRAINT ck_assignment_not_self CHECK (manager_employee_id IS NULL OR manager_employee_id <> employee_id),
  CONSTRAINT fk_assignment_employee FOREIGN KEY (company_id, employee_id) REFERENCES employee (company_id, id),
  CONSTRAINT fk_assignment_establishment FOREIGN KEY (company_id, establishment_id) REFERENCES establishment (company_id, id),
  CONSTRAINT fk_assignment_department FOREIGN KEY (company_id, department_id) REFERENCES department (company_id, id),
  CONSTRAINT fk_assignment_position FOREIGN KEY (company_id, position_id) REFERENCES job_position (company_id, id),
  CONSTRAINT fk_assignment_manager FOREIGN KEY (company_id, manager_employee_id) REFERENCES employee (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Affectation datée (département, poste, manager)';
