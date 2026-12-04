-- =============================================================================
-- ÉCARTS DE L'IMPLÉMENTATION (apps/attendance, modèles Django = source de vérité tant que le module Employés n'existe
-- pas). Détail et raisons : docs/biometric-integration.md §11.
--   * Tables nommées attendance_device, attendance_device_user, attendance_raw_punch, attendance_event, attendance_daily,
--     attendance_anomaly, attendance_correction (préfixe d'app) ; `employee_ref` sans clé étrangère (phase 2).
--   * Secret de l'équipement : stocké CHIFFRÉ (Fernet, clé globale provisoire) et non en coffre (`secret_ref`) : la
--     vérification HMAC exige le secret côté serveur. Intégration d'un coffre = décision ouverte.
--   * Déduplication au niveau ÉVÉNEMENT (unique company+dedup_key), pas du brut : le brut garde aussi doublons et refus
--     (statut + motif) ; sa charge est une PROJECTION sur liste blanche, jamais le message d'origine.
--   * Ajouts : annulation d'un pointage par correction approuvée (jamais de suppression), quatre yeux en base,
--     politique par établissement (AttendancePolicy), consentements (BiometricConsent), retention_days sans défaut,
--     rattachement tardif d'un identifiant de terminal à un salarié.
--   * Non réalisés : work_schedule / employee_work_schedule, heures supplémentaires et retards (planning et contrats
--     requis), validité datée des correspondances (valid_from / valid_to).
-- =============================================================================
-- 08 : Pointage biométrique. AUCUN gabarit biométrique : seulement des événements.
-- raw_punch est immuable ; son état (reçu / normalisé / orphelin) n'est pas stocké :
-- il se déduit de l'existence d'une ligne attendance_event liée.
-- Volumétrie : le partitionnement MySQL est incompatible avec les clés étrangères ;
-- on privilégie index + archivage par lots (voir docs/database.md).
-- =============================================================================
CREATE TABLE device (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  public_id        CHAR(36)        NOT NULL DEFAULT (UUID()) COMMENT 'Identifiant exposé par l''API',
  company_id       BIGINT UNSIGNED NOT NULL,
  establishment_id BIGINT UNSIGNED NOT NULL,
  name             VARCHAR(100)    NOT NULL,
  vendor           VARCHAR(60)     NOT NULL COMMENT 'Constructeur / adaptateur à utiliser',
  sync_mode        VARCHAR(10)     NOT NULL COMMENT 'push|pull',
  secret_ref       VARCHAR(200)    NOT NULL COMMENT 'Référence du secret HMAC dans le coffre (jamais le secret)',
  timezone         VARCHAR(64)     NULL COMMENT 'NULL = fuseau de l''établissement',
  status           VARCHAR(20)     NOT NULL DEFAULT 'registered' COMMENT 'registered|active|offline|disabled',
  last_sync_at     DATETIME(6)     NULL COMMENT 'Dernière synchronisation réussie (UTC)',
  created_at       DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_device_tenant (company_id, id),
  UNIQUE KEY uq_device_public_id (public_id),
  KEY ix_device_establishment (company_id, establishment_id),
  CONSTRAINT ck_device_mode CHECK (sync_mode IN ('push','pull')),
  CONSTRAINT ck_device_status CHECK (status IN ('registered','active','offline','disabled')),
  CONSTRAINT fk_device_establishment FOREIGN KEY (company_id, establishment_id) REFERENCES establishment (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Terminaux de pointage';

CREATE TABLE device_employee_mapping (
  id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id     BIGINT UNSIGNED NOT NULL,
  device_id      BIGINT UNSIGNED NOT NULL,
  employee_id    BIGINT UNSIGNED NOT NULL,
  device_user_id VARCHAR(64)     NOT NULL COMMENT 'Identifiant de l''utilisateur dans le terminal',
  valid_from     DATE            NOT NULL,
  valid_to       DATE            NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_mapping_from (device_id, device_user_id, valid_from),
  KEY ix_mapping_employee (company_id, employee_id),
  CONSTRAINT ck_mapping_dates CHECK (valid_to IS NULL OR valid_to >= valid_from),
  CONSTRAINT fk_mapping_device FOREIGN KEY (company_id, device_id) REFERENCES device (company_id, id),
  CONSTRAINT fk_mapping_employee FOREIGN KEY (company_id, employee_id) REFERENCES employee (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Correspondance identifiant terminal <-> employé';

CREATE TABLE raw_punch (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id       BIGINT UNSIGNED NOT NULL,
  device_id        BIGINT UNSIGNED NOT NULL,
  device_user_id   VARCHAR(64)     NOT NULL COMMENT 'Identifiant tel que reçu du terminal',
  punched_at_utc   DATETIME(6)     NOT NULL COMMENT 'Heure du pointage convertie en UTC (fuseau du terminal)',
  received_at      DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT 'Heure de réception par le SIRH (UTC)',
  clock_skew_s     INT             NULL COMMENT 'Écart estimé horloge terminal/serveur (secondes)',
  direction        VARCHAR(10)     NOT NULL COMMENT 'in|out|unknown',
  method           VARCHAR(20)     NOT NULL COMMENT 'fingerprint|face|card|pin|manual (mode de vérification, jamais le gabarit)',
  dedup_key        CHAR(64)        NOT NULL COMMENT 'Hash de (device, user, heure, sens) pour la déduplication',
  payload          JSON            NULL COMMENT 'Message brut du terminal, sans donnée biométrique',
  PRIMARY KEY (id),
  UNIQUE KEY uq_raw_punch_tenant (company_id, id),
  UNIQUE KEY uq_raw_punch_dedup (company_id, device_id, dedup_key),
  KEY ix_raw_punch_time (company_id, punched_at_utc),
  KEY ix_raw_punch_user (company_id, device_id, device_user_id, punched_at_utc),
  CONSTRAINT ck_raw_direction CHECK (direction IN ('in','out','unknown')),
  CONSTRAINT ck_raw_method CHECK (method IN ('fingerprint','face','card','pin','manual')),
  CONSTRAINT fk_raw_device FOREIGN KEY (company_id, device_id) REFERENCES device (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Journal brut des pointages (append-only)';

CREATE TABLE attendance_correction (
  id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id         BIGINT UNSIGNED NOT NULL,
  employee_id        BIGINT UNSIGNED NOT NULL,
  work_date          DATE            NOT NULL COMMENT 'Jour local concerné',
  requested_time_utc DATETIME(6)     NOT NULL COMMENT 'Heure à ajouter (UTC)',
  direction          VARCHAR(10)     NOT NULL COMMENT 'in|out',
  reason             VARCHAR(500)    NOT NULL,
  status             VARCHAR(20)     NOT NULL DEFAULT 'pending' COMMENT 'pending|approved|rejected',
  requested_by_user_id BIGINT UNSIGNED NOT NULL,
  created_at         DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_correction_tenant (company_id, id),
  KEY ix_correction_employee (company_id, employee_id, work_date),
  CONSTRAINT ck_correction_status CHECK (status IN ('pending','approved','rejected')),
  CONSTRAINT ck_correction_direction CHECK (direction IN ('in','out')),
  CONSTRAINT fk_correction_employee FOREIGN KEY (company_id, employee_id) REFERENCES employee (company_id, id),
  CONSTRAINT fk_correction_user FOREIGN KEY (requested_by_user_id) REFERENCES app_user (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Demandes de correction de pointage (soumises à workflow)';

CREATE TABLE attendance_event (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id    BIGINT UNSIGNED NOT NULL,
  employee_id   BIGINT UNSIGNED NOT NULL,
  raw_punch_id  BIGINT UNSIGNED NULL COMMENT 'Origine brute ; NULL pour un événement issu d''une correction',
  correction_id BIGINT UNSIGNED NULL COMMENT 'Correction approuvée à l''origine',
  occurred_at_utc DATETIME(6)    NOT NULL COMMENT 'Heure de l''événement (UTC)',
  direction     VARCHAR(10)     NOT NULL COMMENT 'in|out',
  method        VARCHAR(20)     NOT NULL COMMENT 'fingerprint|face|card|pin|manual',
  source        VARCHAR(12)     NOT NULL COMMENT 'device|correction',
  PRIMARY KEY (id),
  UNIQUE KEY uq_event_raw (raw_punch_id),
  UNIQUE KEY uq_event_correction (correction_id),
  KEY ix_event_employee_time (company_id, employee_id, occurred_at_utc),
  CONSTRAINT ck_event_direction CHECK (direction IN ('in','out')),
  CONSTRAINT ck_event_method CHECK (method IN ('fingerprint','face','card','pin','manual')),
  CONSTRAINT ck_event_source CHECK ((source = 'device' AND raw_punch_id IS NOT NULL AND correction_id IS NULL) OR (source = 'correction' AND correction_id IS NOT NULL AND raw_punch_id IS NULL)),
  CONSTRAINT fk_event_employee FOREIGN KEY (company_id, employee_id) REFERENCES employee (company_id, id),
  CONSTRAINT fk_event_raw FOREIGN KEY (company_id, raw_punch_id) REFERENCES raw_punch (company_id, id),
  CONSTRAINT fk_event_correction FOREIGN KEY (company_id, correction_id) REFERENCES attendance_correction (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Événements normalisés (UTC, employé résolu) : régénérables depuis le brut';

CREATE TABLE work_schedule (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id   BIGINT UNSIGNED NOT NULL,
  name         VARCHAR(100)    NOT NULL,
  pattern      JSON            NOT NULL COMMENT 'Plages horaires locales par jour de semaine',
  weekly_minutes INT UNSIGNED  NOT NULL COMMENT 'Durée hebdomadaire contractuelle en minutes',
  PRIMARY KEY (id),
  UNIQUE KEY uq_schedule_tenant (company_id, id),
  UNIQUE KEY uq_schedule_name (company_id, name),
  CONSTRAINT fk_schedule_company FOREIGN KEY (company_id) REFERENCES company (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Modèles d''horaires de travail';

CREATE TABLE employee_work_schedule (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id       BIGINT UNSIGNED NOT NULL,
  employee_id      BIGINT UNSIGNED NOT NULL,
  work_schedule_id BIGINT UNSIGNED NOT NULL,
  valid_from       DATE            NOT NULL,
  valid_to         DATE            NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_ews_from (employee_id, valid_from),
  KEY ix_ews_schedule (company_id, work_schedule_id),
  CONSTRAINT ck_ews_dates CHECK (valid_to IS NULL OR valid_to >= valid_from),
  CONSTRAINT fk_ews_employee FOREIGN KEY (company_id, employee_id) REFERENCES employee (company_id, id),
  CONSTRAINT fk_ews_schedule FOREIGN KEY (company_id, work_schedule_id) REFERENCES work_schedule (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Horaire applicable à un employé sur une période';

CREATE TABLE daily_attendance (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id       BIGINT UNSIGNED NOT NULL,
  employee_id      BIGINT UNSIGNED NOT NULL,
  work_date        DATE            NOT NULL COMMENT 'Jour LOCAL (fuseau de l''établissement)',
  worked_minutes   INT UNSIGNED    NOT NULL DEFAULT 0 COMMENT 'Minutes travaillées (entier : pas d''erreur d''arrondi)',
  overtime_minutes INT UNSIGNED    NOT NULL DEFAULT 0 COMMENT 'Minutes supplémentaires brutes ; classification légale par le pack',
  late_minutes     INT UNSIGNED    NOT NULL DEFAULT 0,
  status           VARCHAR(12)     NOT NULL DEFAULT 'calculated' COMMENT 'calculated|anomaly|locked',
  computed_at      DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  locked_at        DATETIME(6)     NULL COMMENT 'Verrouillage à la clôture de période',
  PRIMARY KEY (id),
  UNIQUE KEY uq_daily_tenant (company_id, id),
  UNIQUE KEY uq_daily_day (employee_id, work_date),
  KEY ix_daily_period (company_id, work_date, status),
  CONSTRAINT ck_daily_status CHECK (status IN ('calculated','anomaly','locked')),
  CONSTRAINT ck_daily_locked CHECK (status <> 'locked' OR locked_at IS NOT NULL),
  CONSTRAINT fk_daily_employee FOREIGN KEY (company_id, employee_id) REFERENCES employee (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Résultat calculé des présences par employé et par jour';

CREATE TABLE attendance_anomaly (
  id                   BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  company_id           BIGINT UNSIGNED NOT NULL,
  daily_attendance_id  BIGINT UNSIGNED NULL COMMENT 'Anomalie de journée (séquence incohérente...)',
  raw_punch_id         BIGINT UNSIGNED NULL COMMENT 'Anomalie de pointage (utilisateur inconnu)',
  kind                 VARCHAR(30)     NOT NULL COMMENT 'unknown_user|incoherent_sequence|missing_out|duplicate',
  status               VARCHAR(12)     NOT NULL DEFAULT 'open' COMMENT 'open|resolved|accepted',
  detail               JSON            NULL,
  created_at           DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  resolved_at          DATETIME(6)     NULL,
  PRIMARY KEY (id),
  KEY ix_anomaly_open (company_id, status, kind),
  KEY ix_anomaly_daily (company_id, daily_attendance_id),
  CONSTRAINT ck_anomaly_status CHECK (status IN ('open','resolved','accepted')),
  CONSTRAINT ck_anomaly_target CHECK (daily_attendance_id IS NOT NULL OR raw_punch_id IS NOT NULL),
  CONSTRAINT fk_anomaly_daily FOREIGN KEY (company_id, daily_attendance_id) REFERENCES daily_attendance (company_id, id),
  CONSTRAINT fk_anomaly_raw FOREIGN KEY (company_id, raw_punch_id) REFERENCES raw_punch (company_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Anomalies de pointage à traiter';
