-- =============================================================================
-- 10 : Notifications, outbox, audit, jobs asynchrones, demandes RGPD.
-- audit_log et outbox_event n'ont volontairement PAS de clés étrangères :
-- l'audit doit survivre à tout et l'écriture doit rester rapide.
-- =============================================================================
CREATE TABLE notification_template (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id    BIGINT UNSIGNED NOT NULL,
  event_type    VARCHAR(60)     NOT NULL COMMENT 'Ex. leave.requested (les modèles par défaut vivent dans le code)',
  channel       VARCHAR(10)     NOT NULL COMMENT 'in_app|email',
  language_code VARCHAR(10)     NOT NULL,
  subject       VARCHAR(200)    NULL,
  body          TEXT            NOT NULL COMMENT 'Texte avec variables',
  PRIMARY KEY (id),
  UNIQUE KEY uq_template (company_id, event_type, channel, language_code),
  CONSTRAINT ck_template_channel CHECK (channel IN ('in_app','email')),
  CONSTRAINT fk_template_company FOREIGN KEY (company_id) REFERENCES company (id),
  CONSTRAINT fk_template_language FOREIGN KEY (language_code) REFERENCES language (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Surcharges de modèles de notification par entreprise';

CREATE TABLE notification (
  id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id BIGINT UNSIGNED NOT NULL,
  user_id    BIGINT UNSIGNED NOT NULL COMMENT 'Destinataire',
  event_type VARCHAR(60)     NOT NULL,
  channel    VARCHAR(10)     NOT NULL COMMENT 'in_app|email',
  payload    JSON            NULL COMMENT 'Variables du message',
  status     VARCHAR(10)     NOT NULL DEFAULT 'pending' COMMENT 'pending|sent|failed|read',
  created_at DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  sent_at    DATETIME(6)     NULL,
  read_at    DATETIME(6)     NULL,
  PRIMARY KEY (id),
  KEY ix_notification_user (company_id, user_id, status, created_at),
  KEY ix_notification_queue (status, created_at),
  CONSTRAINT ck_notification_channel CHECK (channel IN ('in_app','email')),
  CONSTRAINT ck_notification_status CHECK (status IN ('pending','sent','failed','read')),
  CONSTRAINT fk_notification_company FOREIGN KEY (company_id) REFERENCES company (id),
  CONSTRAINT fk_notification_user FOREIGN KEY (user_id) REFERENCES app_user (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Notifications envoyées aux utilisateurs';

CREATE TABLE outbox_event (
  id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id     BIGINT UNSIGNED NULL COMMENT 'NULL = événement plateforme (ex. connexion)',
  event_type     VARCHAR(60)     NOT NULL COMMENT 'Ex. employee.created',
  aggregate_type VARCHAR(40)     NOT NULL,
  aggregate_id   BIGINT UNSIGNED NOT NULL,
  payload        JSON            NOT NULL,
  status         VARCHAR(10)     NOT NULL DEFAULT 'pending' COMMENT 'pending|published|failed',
  attempts       SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  created_at     DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  published_at   DATETIME(6)     NULL,
  PRIMARY KEY (id),
  KEY ix_outbox_pending (status, id),
  CONSTRAINT ck_outbox_status CHECK (status IN ('pending','published','failed'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Outbox transactionnelle : événements écrits avec la donnée métier';

CREATE TABLE audit_log (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id  BIGINT UNSIGNED NULL COMMENT 'NULL = action plateforme',
  occurred_at DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT 'UTC',
  user_id     BIGINT UNSIGNED NULL COMMENT 'NULL = système/terminal',
  action      VARCHAR(60)     NOT NULL COMMENT 'Ex. employee.update, payroll.run.approve',
  object_type VARCHAR(40)     NOT NULL,
  object_id   BIGINT UNSIGNED NULL,
  changes     JSON            NULL COMMENT 'Avant/après ; pour les champs sensibles, seulement le nom du champ modifié',
  ip_address  VARCHAR(45)     NULL,
  request_id  CHAR(36)        NULL COMMENT 'Corrélation avec les logs applicatifs',
  PRIMARY KEY (id),
  KEY ix_audit_object (company_id, object_type, object_id, occurred_at),
  KEY ix_audit_user (company_id, user_id, occurred_at),
  KEY ix_audit_time (company_id, occurred_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Journal d''audit immuable (append-only) ; remplace l''historique par entité';

CREATE TABLE async_job (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  public_id   CHAR(36)        NOT NULL DEFAULT (UUID()) COMMENT 'Identifiant exposé (GET /jobs/{id})',
  company_id  BIGINT UNSIGNED NOT NULL,
  kind        VARCHAR(40)     NOT NULL COMMENT 'payroll_run|report|export|import...',
  status      VARCHAR(10)     NOT NULL DEFAULT 'queued' COMMENT 'queued|running|succeeded|failed',
  progress    TINYINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Avancement 0-100',
  result      JSON            NULL,
  error_code  VARCHAR(60)     NULL,
  created_by_user_id BIGINT UNSIGNED NULL,
  created_at  DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  finished_at DATETIME(6)     NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_job_public_id (public_id),
  KEY ix_job_company (company_id, status, created_at),
  CONSTRAINT ck_job_status CHECK (status IN ('queued','running','succeeded','failed')),
  CONSTRAINT ck_job_progress CHECK (progress <= 100),
  CONSTRAINT fk_job_company FOREIGN KEY (company_id) REFERENCES company (id),
  CONSTRAINT fk_job_user FOREIGN KEY (created_by_user_id) REFERENCES app_user (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Suivi des traitements asynchrones longs';

CREATE TABLE privacy_request (
  id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id         BIGINT UNSIGNED NOT NULL,
  subject_employee_id BIGINT UNSIGNED NOT NULL COMMENT 'Personne concernée',
  kind               VARCHAR(10)     NOT NULL COMMENT 'export|erasure',
  status             VARCHAR(12)     NOT NULL DEFAULT 'received' COMMENT 'received|in_progress|completed|refused',
  requested_at       DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  completed_at       DATETIME(6)     NULL,
  handled_by_user_id BIGINT UNSIGNED NULL,
  note               VARCHAR(500)    NULL COMMENT 'Motif de refus ou obligation légale de conservation',
  PRIMARY KEY (id),
  KEY ix_privacy_subject (company_id, subject_employee_id),
  CONSTRAINT ck_privacy_kind CHECK (kind IN ('export','erasure')),
  CONSTRAINT ck_privacy_status CHECK (status IN ('received','in_progress','completed','refused')),
  CONSTRAINT fk_privacy_subject FOREIGN KEY (company_id, subject_employee_id) REFERENCES employee (company_id, id),
  CONSTRAINT fk_privacy_handler FOREIGN KEY (handled_by_user_id) REFERENCES app_user (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Demandes RGPD (export, effacement) sur les employés';
