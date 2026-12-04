-- =============================================================================
-- 00 : Référentiels globaux (hors tenant). Clés naturelles ISO stables.
-- Conventions du schéma (valables pour tous les fichiers) :
--   * MySQL 8.4, InnoDB, utf8mb4 / utf8mb4_0900_ai_ci
--   * Dates/heures techniques : DATETIME(6) en UTC. Dates métier locales : DATE.
--   * Montants : DECIMAL(18,4). Taux : DECIMAL(9,6). Jamais FLOAT/DOUBLE.
--   * Énumérations : VARCHAR + CHECK (pas ENUM : migrations plus simples).
--   * Aucune suppression en cascade : ON DELETE RESTRICT partout (historique).
--   * Tables tenant : colonne company_id + UNIQUE (company_id, id) + FK composites
--     (company_id, x_id) -> parent(company_id, id) : la base interdit à un
--     enregistrement du tenant A de référencer un enregistrement du tenant B.
-- =============================================================================
SET NAMES utf8mb4;
SET time_zone = '+00:00';
SET FOREIGN_KEY_CHECKS = 1;

CREATE TABLE currency (
  code     CHAR(3)          NOT NULL COMMENT 'ISO 4217 alpha-3',
  name     VARCHAR(100)     NOT NULL COMMENT 'Nom de la devise',
  decimals TINYINT UNSIGNED NOT NULL DEFAULT 2 COMMENT 'Décimales usuelles de la devise (affichage/arrondi)',
  PRIMARY KEY (code),
  CONSTRAINT ck_currency_decimals CHECK (decimals <= 4)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Devises ISO 4217';

CREATE TABLE country (
  code                  CHAR(2)      NOT NULL COMMENT 'ISO 3166-1 alpha-2',
  name_en               VARCHAR(100) NOT NULL COMMENT 'Nom anglais',
  name_fr               VARCHAR(100) NOT NULL COMMENT 'Nom français',
  default_currency_code CHAR(3)      NULL COMMENT 'Devise proposée à la création d''une entreprise',
  PRIMARY KEY (code),
  CONSTRAINT fk_country_currency FOREIGN KEY (default_currency_code) REFERENCES currency (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Pays ISO 3166';

CREATE TABLE language (
  code            VARCHAR(10)  NOT NULL COMMENT 'Code langue/locale (fr, en, fr-MG...)',
  name            VARCHAR(100) NOT NULL COMMENT 'Nom de la langue',
  is_ui_supported TINYINT(1)   NOT NULL DEFAULT 0 COMMENT '1 si l''interface est traduite (fr, en au départ)',
  PRIMARY KEY (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Langues et locales';
