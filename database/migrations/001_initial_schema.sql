-- ====================================================================
-- FINANCIAL CRIME DETECTION PLATFORM - LOCAL MYSQL / MARIADB SCHEMA
-- Database: financial_crime
-- Character Set: utf8mb4 / utf8mb4_unicode_ci
-- ====================================================================

CREATE DATABASE IF NOT EXISTS `financial_crime`
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE `financial_crime`;

SET FOREIGN_KEY_CHECKS = 0;

-- --------------------------------------------------------------------
-- 1. DATA MASTER: CUSTOMERS
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `customers` (
  `customer_id` VARCHAR(64) NOT NULL PRIMARY KEY,
  `source_customer_id` VARCHAR(64),
  `full_name` VARCHAR(255),
  `aliases` TEXT,
  `date_of_birth` VARCHAR(32),
  `place_of_birth` VARCHAR(128),
  `gender` VARCHAR(16),
  `nationality` VARCHAR(16),
  `national_id_reference` VARCHAR(64),
  `occupation` VARCHAR(128),
  `income_band` VARCHAR(64),
  `registered_address` TEXT,
  `phone` VARCHAR(64),
  `email` VARCHAR(128),
  `onboarding_date` DATETIME NULL,
  `kyc_status` VARCHAR(32),
  `kyc_completeness_score` DECIMAL(5,2),
  `customer_status` VARCHAR(32),
  `resolved_entity_id` VARCHAR(64),
  `source_system` VARCHAR(64),
  `ingested_at` DATETIME NULL,
  `record_version` INT DEFAULT 1,
  `synthetic_pattern` VARCHAR(128),
  `scenario_label` VARCHAR(64),
  `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_cust_status (`customer_status`),
  INDEX idx_cust_kyc (`kyc_status`),
  INDEX idx_cust_scenario (`scenario_label`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------------------
-- 2. DATA MASTER: DEVICES
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `devices` (
  `device_id` VARCHAR(64) NOT NULL PRIMARY KEY,
  `device_type` VARCHAR(64),
  `os_family` VARCHAR(64),
  `app_version` VARCHAR(32),
  `first_seen` DATETIME NULL,
  `last_seen` DATETIME NULL,
  `is_emulator_flag` TINYINT(1) DEFAULT 0,
  `is_rooted_flag` TINYINT(1) DEFAULT 0,
  `specificity_flag` VARCHAR(64),
  `source_system` VARCHAR(64),
  `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_device_type (`device_type`),
  INDEX idx_device_flags (`is_emulator_flag`, `is_rooted_flag`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------------------
-- 3. DATA MASTER: MERCHANTS
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `merchants` (
  `merchant_id` VARCHAR(64) NOT NULL PRIMARY KEY,
  `business_customer_id` VARCHAR(64),
  `merchant_name` VARCHAR(255),
  `mcc` INT,
  `mcc_description` VARCHAR(255),
  `declared_expected_volume_band` VARCHAR(64),
  `declared_expected_ticket_band` VARCHAR(64),
  `onboarded_date` DATETIME NULL,
  `status` VARCHAR(32),
  `settlement_account_id` VARCHAR(64),
  `operating_hours_declared` VARCHAR(64),
  `outlet_count` INT DEFAULT 1,
  `source_system` VARCHAR(64),
  `mcc_flag` VARCHAR(32),
  `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_merch_mcc (`mcc`),
  INDEX idx_merch_status (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------------------
-- 4. DATA MASTER: ACCOUNTS
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `accounts` (
  `account_id` VARCHAR(64) NOT NULL PRIMARY KEY,
  `source_account_id` VARCHAR(64),
  `customer_id` VARCHAR(64) NULL,
  `owner_type` VARCHAR(64),
  `account_type` VARCHAR(64),
  `currency` VARCHAR(16) DEFAULT 'IDR',
  `opened_date` DATETIME NULL,
  `closed_date` DATETIME NULL,
  `status` VARCHAR(32),
  `balance_snapshot` DECIMAL(18,2) DEFAULT 0,
  `balance_snapshot_at` DATETIME NULL,
  `last_transaction_datetime` DATETIME NULL,
  `source_system` VARCHAR(64),
  `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_acc_customer FOREIGN KEY (`customer_id`) REFERENCES `customers` (`customer_id`) ON DELETE SET NULL,
  INDEX idx_acc_customer (`customer_id`),
  INDEX idx_acc_status (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------------------
-- 5. DATA MASTER: COUNTERPARTIES
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `counterparties` (
  `counterparty_id` VARCHAR(64) NOT NULL PRIMARY KEY,
  `counterparty_country` VARCHAR(16),
  `counterparty_name` VARCHAR(255),
  `risk_level` VARCHAR(32) DEFAULT 'LOW',
  `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_cp_country (`counterparty_country`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------------------
-- 6. DATA TRANSAKSI: TRANSACTIONS
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `transactions` (
  `transaction_id` VARCHAR(64) NOT NULL PRIMARY KEY,
  `source_transaction_reference` VARCHAR(128),
  `idempotency_key` VARCHAR(128),
  `source_system_code` VARCHAR(64),
  `account_id` VARCHAR(64) NOT NULL,
  `entity_id` VARCHAR(64),
  `counterparty_id` VARCHAR(64),
  `merchant_id` VARCHAR(64),
  `device_id` VARCHAR(64),
  `direction` VARCHAR(16),
  `amount_original` DECIMAL(18,2),
  `currency_original` VARCHAR(16),
  `amount_idr` DECIMAL(18,2) NOT NULL,
  `fx_rate_reference` DECIMAL(12,4) DEFAULT 1.0,
  `value_datetime_utc` DATETIME NULL,
  `business_date` DATE NULL,
  `channel` VARCHAR(64),
  `transaction_type` VARCHAR(64),
  `counterparty_country` VARCHAR(16),
  `ip_address` VARCHAR(64),
  `status_from_source` VARCHAR(32),
  `batch_id` VARCHAR(64),
  `late_arrival_flag` TINYINT(1) DEFAULT 0,
  `lag_days` INT DEFAULT 0,
  `synthetic_pattern` VARCHAR(128),
  `scenario_label` VARCHAR(64),
  `created_at` DATETIME NULL,
  CONSTRAINT fk_tx_account FOREIGN KEY (`account_id`) REFERENCES `accounts` (`account_id`) ON DELETE CASCADE,
  CONSTRAINT fk_tx_merchant FOREIGN KEY (`merchant_id`) REFERENCES `merchants` (`merchant_id`) ON DELETE SET NULL,
  CONSTRAINT fk_tx_device FOREIGN KEY (`device_id`) REFERENCES `devices` (`device_id`) ON DELETE SET NULL,
  CONSTRAINT fk_tx_counterparty FOREIGN KEY (`counterparty_id`) REFERENCES `counterparties` (`counterparty_id`) ON DELETE SET NULL,
  INDEX idx_tx_account (`account_id`),
  INDEX idx_tx_time (`value_datetime_utc`),
  INDEX idx_tx_amount (`amount_idr`),
  INDEX idx_tx_scenario (`scenario_label`),
  INDEX idx_tx_type (`transaction_type`),
  INDEX idx_tx_channel (`channel`),
  INDEX idx_tx_batch (`batch_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------------------
-- 7. UPLOAD BATCHES & ERRORS
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `upload_batches` (
  `batch_id` VARCHAR(64) NOT NULL PRIMARY KEY,
  `filename` VARCHAR(255) NOT NULL,
  `dataset_name` VARCHAR(255),
  `total_rows` INT DEFAULT 0,
  `predicted_suspicious` INT DEFAULT 0,
  `predicted_normal` INT DEFAULT 0,
  `high_risk` INT DEFAULT 0,
  `medium_risk` INT DEFAULT 0,
  `low_risk` INT DEFAULT 0,
  `source_label_summary` TEXT,
  `status` VARCHAR(32) DEFAULT 'PROCESSED',
  `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `upload_errors` (
  `error_id` INT AUTO_INCREMENT PRIMARY KEY,
  `batch_id` VARCHAR(64),
  `row_number` INT,
  `error_message` TEXT,
  `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_err_batch FOREIGN KEY (`batch_id`) REFERENCES `upload_batches` (`batch_id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------------------
-- 8. HASIL MACHINE LEARNING: MODEL VERSIONS
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `model_versions` (
  `model_id` VARCHAR(64) NOT NULL PRIMARY KEY,
  `model_name` VARCHAR(128) NOT NULL,
  `model_type` VARCHAR(64) NOT NULL,
  `version` VARCHAR(32) NOT NULL,
  `file_path` VARCHAR(255),
  `metrics_json` JSON,
  `is_active` TINYINT(1) DEFAULT 1,
  `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------------------
-- 9. HASIL MACHINE LEARNING: AML & FRAUD PREDICTIONS
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `aml_predictions` (
  `prediction_id` VARCHAR(64) NOT NULL PRIMARY KEY,
  `transaction_id` VARCHAR(64) NOT NULL,
  `upload_batch_id` VARCHAR(64) NULL,
  `prediction` VARCHAR(32) NOT NULL,
  `risk_score` DECIMAL(6,4) NOT NULL,
  `risk_level` VARCHAR(32) NOT NULL,
  `model_version` VARCHAR(32) DEFAULT '1.0',
  `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_aml_tx FOREIGN KEY (`transaction_id`) REFERENCES `transactions` (`transaction_id`) ON DELETE CASCADE,
  INDEX idx_aml_pred (`prediction`),
  INDEX idx_aml_risk (`risk_level`),
  INDEX idx_aml_batch (`upload_batch_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `fraud_predictions` (
  `prediction_id` VARCHAR(64) NOT NULL PRIMARY KEY,
  `transaction_id` VARCHAR(64) NOT NULL,
  `upload_batch_id` VARCHAR(64) NULL,
  `prediction` VARCHAR(32) NOT NULL,
  `anomaly_score` DECIMAL(8,6) NOT NULL,
  `risk_score` DECIMAL(6,4) NOT NULL,
  `model_version` VARCHAR(32) DEFAULT '1.0',
  `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_fraud_tx FOREIGN KEY (`transaction_id`) REFERENCES `transactions` (`transaction_id`) ON DELETE CASCADE,
  INDEX idx_fraud_pred (`prediction`),
  INDEX idx_fraud_risk (`risk_score`),
  INDEX idx_fraud_batch (`upload_batch_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------------------
-- 10. OPERASIONAL: ALERTS
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `alerts` (
  `alert_id` VARCHAR(64) NOT NULL PRIMARY KEY,
  `transaction_id` VARCHAR(64) NOT NULL,
  `account_id` VARCHAR(64) NOT NULL,
  `alert_type` VARCHAR(32) NOT NULL DEFAULT 'AML',
  `priority` VARCHAR(32) NOT NULL DEFAULT 'Medium',
  `risk_score` DECIMAL(6,2) NOT NULL,
  `risk_level` VARCHAR(32) DEFAULT 'MEDIUM',
  `prediction` VARCHAR(32) DEFAULT 'SUSPICIOUS',
  `synthetic_pattern` VARCHAR(128),
  `amount_idr` DECIMAL(18,2) NOT NULL,
  `status` VARCHAR(32) NOT NULL DEFAULT 'OPEN',
  `assignee` VARCHAR(128) DEFAULT 'Unassigned',
  `sla` VARCHAR(64) DEFAULT '2h 15m',
  `reason` TEXT,
  `source_label` VARCHAR(64),
  `is_uploaded` TINYINT(1) DEFAULT 0,
  `is_latest` TINYINT(1) DEFAULT 0,
  `upload_batch_id` VARCHAR(64) NULL,
  `dataset_name` VARCHAR(255) NULL,
  `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_alert_tx FOREIGN KEY (`transaction_id`) REFERENCES `transactions` (`transaction_id`) ON DELETE CASCADE,
  CONSTRAINT fk_alert_acc FOREIGN KEY (`account_id`) REFERENCES `accounts` (`account_id`) ON DELETE CASCADE,
  INDEX idx_alert_status (`status`),
  INDEX idx_alert_priority (`priority`),
  INDEX idx_alert_type (`alert_type`),
  INDEX idx_alert_latest (`is_latest`),
  INDEX idx_alert_uploaded (`is_uploaded`),
  INDEX idx_alert_batch (`upload_batch_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------------------
-- 11. OPERASIONAL: INVESTIGATIONS (CASES), USERS, AUDIT LOGS
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `investigations` (
  `case_id` VARCHAR(64) NOT NULL PRIMARY KEY,
  `subject` VARCHAR(255) NOT NULL,
  `exposure` DECIMAL(18,2) DEFAULT 0,
  `case_type` VARCHAR(128),
  `transactions_count` INT DEFAULT 1,
  `entities_count` INT DEFAULT 1,
  `risk` VARCHAR(32) DEFAULT 'HIGH',
  `status` VARCHAR(32) DEFAULT 'OPEN',
  `assignee` VARCHAR(128) DEFAULT 'Unassigned',
  `sla` VARCHAR(64) DEFAULT '24h left',
  `alert_id` VARCHAR(64) NULL,
  `updated_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_case_status (`status`),
  INDEX idx_case_risk (`risk`),
  INDEX idx_case_assignee (`assignee`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `users` (
  `user_id` VARCHAR(64) NOT NULL PRIMARY KEY,
  `name` VARCHAR(128) NOT NULL,
  `email` VARCHAR(128) NOT NULL UNIQUE,
  `role` VARCHAR(64) DEFAULT 'Investigator',
  `status` VARCHAR(32) DEFAULT 'Active',
  `mfa_enabled` TINYINT(1) DEFAULT 1,
  `last_login` VARCHAR(64),
  `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `audit_logs` (
  `log_id` INT AUTO_INCREMENT PRIMARY KEY,
  `event_time` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  `actor` VARCHAR(128) NOT NULL,
  `event_type` VARCHAR(128) NOT NULL,
  `target` VARCHAR(128),
  `result` VARCHAR(64) DEFAULT 'Success'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET FOREIGN_KEY_CHECKS = 1;
