-- =============================================================================
-- 01 : Identité globale. Un utilisateur n'appartient à aucun tenant ; il y accède
-- via membership (03). Les sessions vivent dans Redis (pas de table).
-- =============================================================================
CREATE TABLE app_user (
  id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  public_id          CHAR(36)        NOT NULL DEFAULT (UUID()) COMMENT 'Identifiant exposé par l''API',
  email              VARCHAR(254)    NOT NULL COMMENT 'Identifiant de connexion (insensible à la casse)',
  password_hash      VARCHAR(255)    NULL COMMENT 'Hash Argon2 ; NULL tant que l''invitation n''est pas activée',
  first_name         VARCHAR(100)    NOT NULL DEFAULT '',
  last_name          VARCHAR(100)    NOT NULL DEFAULT '',
  language_code      VARCHAR(10)     NULL COMMENT 'Langue préférée',
  status             VARCHAR(20)     NOT NULL DEFAULT 'invited' COMMENT 'invited|active|locked|disabled',
  totp_enabled       TINYINT(1)      NOT NULL DEFAULT 0 COMMENT '2FA TOTP activée',
  totp_secret_enc    VARBINARY(256)  NULL COMMENT 'Secret TOTP chiffré (jamais en clair)',
  totp_last_step     BIGINT          NOT NULL DEFAULT 0 COMMENT 'Dernier pas TOTP accepté (anti-rejeu)',
  failed_login_count SMALLINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Échecs de connexion consécutifs',
  locked_until       DATETIME(6)     NULL COMMENT 'Verrouillage temporaire (UTC)',
  last_login_at      DATETIME(6)     NULL COMMENT 'Dernière connexion (UTC)',
  created_at         DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at         DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_app_user_public_id (public_id),
  UNIQUE KEY uq_app_user_email (email),
  CONSTRAINT ck_app_user_status CHECK (status IN ('invited','active','locked','disabled')),
  CONSTRAINT fk_app_user_language FOREIGN KEY (language_code) REFERENCES language (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Comptes de connexion (globaux)';

CREATE TABLE user_recovery_code (
  id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id   BIGINT UNSIGNED NOT NULL COMMENT 'Propriétaire du code',
  code_hash CHAR(64)        NOT NULL COMMENT 'Hash du code de secours 2FA',
  used_at   DATETIME(6)     NULL COMMENT 'Date d''utilisation (usage unique)',
  PRIMARY KEY (id),
  KEY ix_recovery_user (user_id),
  CONSTRAINT fk_recovery_user FOREIGN KEY (user_id) REFERENCES app_user (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Codes de secours 2FA (usage unique)';

CREATE TABLE user_token (
  id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id    BIGINT UNSIGNED NOT NULL,
  purpose    VARCHAR(10)     NOT NULL COMMENT 'invite|reset',
  token_hash CHAR(64)        NOT NULL COMMENT 'SHA-256 du jeton ; le jeton n''est jamais stocké',
  expires_at DATETIME(6)     NOT NULL,
  used_at    DATETIME(6)     NULL COMMENT 'Usage unique',
  created_at DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_user_token_hash (token_hash),
  KEY ix_user_token_user (user_id, purpose),
  CONSTRAINT ck_user_token_purpose CHECK (purpose IN ('invite','reset')),
  CONSTRAINT fk_user_token_user FOREIGN KEY (user_id) REFERENCES app_user (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Jetons d''invitation et de réinitialisation de mot de passe';

CREATE TABLE permission (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code        VARCHAR(100)    NOT NULL COMMENT 'module.ressource.action (ex. payroll.run.approve)',
  module      VARCHAR(40)     NOT NULL COMMENT 'Module fonctionnel',
  description VARCHAR(255)    NOT NULL DEFAULT '' COMMENT 'Libellé',
  PRIMARY KEY (id),
  UNIQUE KEY uq_permission_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Catalogue global des permissions (défini par le code)';
