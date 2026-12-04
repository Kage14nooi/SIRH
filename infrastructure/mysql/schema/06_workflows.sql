-- =============================================================================
-- 06 : Workflows configurables.
-- La version de définition est portée par la ligne workflow_definition : une
-- instance pointe vers UNE version, donc elle est figée sans colonne en double.
-- La cible (target_type, target_id) est polymorphe : pas de FK possible,
-- l'intégrité est assurée par le service (moteur générique, choix assumé).
-- =============================================================================
CREATE TABLE workflow_definition (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id   BIGINT UNSIGNED NOT NULL,
  request_type VARCHAR(40)     NOT NULL COMMENT 'leave|contract|attendance_correction|payroll_run...',
  version      INT UNSIGNED    NOT NULL COMMENT 'Version de la définition',
  name         VARCHAR(150)    NOT NULL,
  is_active    TINYINT(1)      NOT NULL DEFAULT 0 COMMENT 'Version utilisée pour les nouvelles demandes',
  active_key   VARCHAR(41) GENERATED ALWAYS AS (IF(is_active = 1, request_type, NULL)) STORED COMMENT 'Garantit une seule version active par type',
  created_at   DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_wfdef_tenant (company_id, id),
  UNIQUE KEY uq_wfdef_version (company_id, request_type, version),
  UNIQUE KEY uq_wfdef_active (company_id, active_key),
  CONSTRAINT fk_wfdef_company FOREIGN KEY (company_id) REFERENCES company (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Définition versionnée d''un workflow';

CREATE TABLE workflow_step (
  id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id         BIGINT UNSIGNED NOT NULL,
  definition_id      BIGINT UNSIGNED NOT NULL,
  step_order         SMALLINT UNSIGNED NOT NULL COMMENT 'Ordre d''exécution (1, 2, ...)',
  name               VARCHAR(100)    NOT NULL,
  approver_rule      VARCHAR(20)     NOT NULL COMMENT 'role|manager_n1|manager_n2|department_head|user',
  approver_role_id   BIGINT UNSIGNED NULL COMMENT 'Si approver_rule = role',
  approver_user_id   BIGINT UNSIGNED NULL COMMENT 'Si approver_rule = user',
  condition_json     JSON            NULL COMMENT 'Condition déclarative d''exécution (ex. jours > 5) ; jamais de code',
  timeout_hours      INT UNSIGNED    NULL COMMENT 'Délai avant escalade',
  exclude_initiator  TINYINT(1)      NOT NULL DEFAULT 1 COMMENT 'L''initiateur ne peut pas approuver (séparation des tâches)',
  PRIMARY KEY (id),
  UNIQUE KEY uq_wfstep_tenant (company_id, id),
  UNIQUE KEY uq_wfstep_order (definition_id, step_order),
  CONSTRAINT ck_wfstep_rule CHECK (approver_rule IN ('role','manager_n1','manager_n2','department_head','user')),
  CONSTRAINT ck_wfstep_target CHECK (
    (approver_rule = 'role' AND approver_role_id IS NOT NULL) OR
    (approver_rule = 'user' AND approver_user_id IS NOT NULL) OR
    (approver_rule NOT IN ('role','user'))),
  CONSTRAINT fk_wfstep_definition FOREIGN KEY (company_id, definition_id) REFERENCES workflow_definition (company_id, id),
  CONSTRAINT fk_wfstep_role FOREIGN KEY (company_id, approver_role_id) REFERENCES access_role (company_id, id),
  CONSTRAINT fk_wfstep_user FOREIGN KEY (approver_user_id) REFERENCES app_user (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Étapes d''une définition';

CREATE TABLE workflow_instance (
  id                   BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id           BIGINT UNSIGNED NOT NULL,
  definition_id        BIGINT UNSIGNED NOT NULL COMMENT 'Version figée de la définition',
  target_type          VARCHAR(40)     NOT NULL COMMENT 'Type d''objet visé (polymorphe)',
  target_id            BIGINT UNSIGNED NOT NULL COMMENT 'Identifiant de l''objet visé (polymorphe, sans FK)',
  status               VARCHAR(20)     NOT NULL DEFAULT 'in_progress' COMMENT 'in_progress|approved|rejected|cancelled',
  initiated_by_user_id BIGINT UNSIGNED NOT NULL,
  started_at           DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  ended_at             DATETIME(6)     NULL,
  active_flag          TINYINT(1) GENERATED ALWAYS AS (IF(status = 'in_progress', 1, NULL)) STORED COMMENT 'Une seule instance en cours par objet',
  PRIMARY KEY (id),
  UNIQUE KEY uq_wfinst_tenant (company_id, id),
  UNIQUE KEY uq_wfinst_active (company_id, target_type, target_id, active_flag),
  KEY ix_wfinst_target (company_id, target_type, target_id),
  CONSTRAINT ck_wfinst_status CHECK (status IN ('in_progress','approved','rejected','cancelled')),
  CONSTRAINT fk_wfinst_definition FOREIGN KEY (company_id, definition_id) REFERENCES workflow_definition (company_id, id),
  CONSTRAINT fk_wfinst_initiator FOREIGN KEY (initiated_by_user_id) REFERENCES app_user (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Demande en cours de validation';

CREATE TABLE workflow_task (
  id                  BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id          BIGINT UNSIGNED NOT NULL,
  instance_id         BIGINT UNSIGNED NOT NULL,
  step_id             BIGINT UNSIGNED NOT NULL,
  assignee_user_id    BIGINT UNSIGNED NOT NULL COMMENT 'Approbateur résolu (ou délégué)',
  status              VARCHAR(20)     NOT NULL DEFAULT 'open' COMMENT 'open|approved|rejected|escalated|delegated',
  due_at              DATETIME(6)     NULL COMMENT 'Échéance avant escalade (UTC)',
  decided_by_user_id  BIGINT UNSIGNED NULL,
  decided_at          DATETIME(6)     NULL,
  decision_note       VARCHAR(500)    NULL,
  replaced_by_task_id BIGINT UNSIGNED NULL COMMENT 'Tâche de remplacement après escalade/délégation',
  created_at          DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_wftask_tenant (company_id, id),
  KEY ix_wftask_inbox (company_id, assignee_user_id, status),
  KEY ix_wftask_due (status, due_at),
  KEY ix_wftask_instance (company_id, instance_id),
  CONSTRAINT ck_wftask_status CHECK (status IN ('open','approved','rejected','escalated','delegated')),
  CONSTRAINT ck_wftask_decision CHECK (status NOT IN ('approved','rejected') OR (decided_by_user_id IS NOT NULL AND decided_at IS NOT NULL)),
  CONSTRAINT fk_wftask_instance FOREIGN KEY (company_id, instance_id) REFERENCES workflow_instance (company_id, id),
  CONSTRAINT fk_wftask_step FOREIGN KEY (company_id, step_id) REFERENCES workflow_step (company_id, id),
  CONSTRAINT fk_wftask_assignee FOREIGN KEY (assignee_user_id) REFERENCES app_user (id),
  CONSTRAINT fk_wftask_decider FOREIGN KEY (decided_by_user_id) REFERENCES app_user (id),
  CONSTRAINT fk_wftask_replaced FOREIGN KEY (company_id, replaced_by_task_id) REFERENCES workflow_task (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Tâche d''approbation';

CREATE TABLE delegation (
  id                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id        BIGINT UNSIGNED NOT NULL,
  delegator_user_id BIGINT UNSIGNED NOT NULL,
  delegate_user_id  BIGINT UNSIGNED NOT NULL,
  request_type      VARCHAR(40)     NULL COMMENT 'NULL = tous les types',
  from_date         DATE            NOT NULL,
  to_date           DATE            NOT NULL,
  PRIMARY KEY (id),
  KEY ix_delegation_active (company_id, delegator_user_id, from_date, to_date),
  CONSTRAINT ck_delegation_dates CHECK (to_date >= from_date),
  CONSTRAINT ck_delegation_distinct CHECK (delegator_user_id <> delegate_user_id),
  CONSTRAINT fk_delegation_company FOREIGN KEY (company_id) REFERENCES company (id),
  CONSTRAINT fk_delegation_delegator FOREIGN KEY (delegator_user_id) REFERENCES app_user (id),
  CONSTRAINT fk_delegation_delegate FOREIGN KEY (delegate_user_id) REFERENCES app_user (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Délégation d''approbation pendant une absence';
