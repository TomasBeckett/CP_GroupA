-- phpMyAdmin SQL Dump
-- version 5.2.1
-- https://www.phpmyadmin.net/
--
-- Host: 127.0.0.1
-- Waktu pembuatan: 30 Nov 2026 pada 07.47
-- Versi server: 10.4.32-MariaDB
-- Versi PHP: 8.2.12

SET SQL_MODE = "NO_AUTO_VALUE_ON_ZERO";
START TRANSACTION;
SET time_zone = "+00:00";


/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!40101 SET NAMES utf8mb4 */;

--
-- Database: `financial_crime`
--

-- --------------------------------------------------------

--
-- Struktur dari tabel `accounts`
--

CREATE TABLE `accounts` (
  `account_id` varchar(64) NOT NULL,
  `source_account_id` varchar(64) DEFAULT NULL,
  `customer_id` varchar(64) DEFAULT NULL,
  `owner_type` varchar(64) DEFAULT NULL,
  `account_type` varchar(64) DEFAULT NULL,
  `currency` varchar(16) DEFAULT 'IDR',
  `opened_date` datetime DEFAULT NULL,
  `closed_date` datetime DEFAULT NULL,
  `status` varchar(32) DEFAULT NULL,
  `balance_snapshot` decimal(18,2) DEFAULT 0.00,
  `balance_snapshot_at` datetime DEFAULT NULL,
  `last_transaction_datetime` datetime DEFAULT NULL,
  `source_system` varchar(64) DEFAULT NULL,
  `created_at` timestamp NOT NULL DEFAULT current_timestamp()
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------

--
-- Struktur dari tabel `alerts`
--

CREATE TABLE `alerts` (
  `alert_id` varchar(128) NOT NULL,
  `transaction_id` varchar(64) NOT NULL,
  `account_id` varchar(64) NOT NULL,
  `alert_type` varchar(32) NOT NULL DEFAULT 'AML',
  `priority` varchar(32) NOT NULL DEFAULT 'Medium',
  `risk_score` decimal(6,2) NOT NULL,
  `risk_level` varchar(32) DEFAULT 'MEDIUM',
  `prediction` varchar(32) DEFAULT 'SUSPICIOUS',
  `synthetic_pattern` varchar(128) DEFAULT NULL,
  `amount_idr` decimal(18,2) NOT NULL,
  `status` varchar(32) NOT NULL DEFAULT 'OPEN',
  `assignee` varchar(128) DEFAULT 'Unassigned',
  `sla` varchar(64) DEFAULT '2h 15m',
  `reason` text DEFAULT NULL,
  `source_label` varchar(64) DEFAULT NULL,
  `is_uploaded` tinyint(1) DEFAULT 0,
  `is_latest` tinyint(1) DEFAULT 0,
  `upload_batch_id` varchar(64) DEFAULT NULL,
  `dataset_name` varchar(255) DEFAULT NULL,
  `created_at` timestamp NOT NULL DEFAULT current_timestamp(),
  `user_id` varchar(64) DEFAULT NULL,
  `detection_type` varchar(32) DEFAULT 'AML'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------

--
-- Struktur dari tabel `aml_predictions`
--

CREATE TABLE `aml_predictions` (
  `prediction_id` varchar(64) NOT NULL,
  `transaction_id` varchar(64) NOT NULL,
  `upload_batch_id` varchar(64) DEFAULT NULL,
  `prediction` varchar(32) NOT NULL,
  `risk_score` decimal(6,4) NOT NULL,
  `risk_level` varchar(32) NOT NULL,
  `model_version` varchar(32) DEFAULT '1.0',
  `created_at` timestamp NOT NULL DEFAULT current_timestamp()
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------

--
-- Struktur dari tabel `audit_logs`
--

CREATE TABLE `audit_logs` (
  `log_id` int(11) NOT NULL,
  `event_time` timestamp NOT NULL DEFAULT current_timestamp(),
  `actor` varchar(128) NOT NULL,
  `event_type` varchar(128) NOT NULL,
  `target` varchar(128) DEFAULT NULL,
  `result` varchar(64) DEFAULT 'Success'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `screening_entities` (
  `screening_id` varchar(64) NOT NULL PRIMARY KEY,
  `entity_name` varchar(255) NOT NULL,
  `aliases_json` text NOT NULL,
  `category` varchar(16) NOT NULL,
  `source` varchar(255) DEFAULT NULL,
  `reference_url` varchar(1024) DEFAULT NULL,
  `created_by` varchar(128) DEFAULT NULL,
  `created_at` timestamp NOT NULL DEFAULT current_timestamp(),
  KEY `idx_screening_category` (`category`),
  KEY `idx_screening_name` (`entity_name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `monitoring_rules` (
  `rule_id` varchar(64) NOT NULL PRIMARY KEY,
  `rule_name` varchar(255) NOT NULL,
  `description` text NOT NULL,
  `category` varchar(64) NOT NULL,
  `condition_type` varchar(64) NOT NULL,
  `threshold_value` decimal(18,4) DEFAULT NULL,
  `parameters_json` text NOT NULL,
  `score_boost` decimal(6,4) NOT NULL DEFAULT 0.0500,
  `enabled` tinyint(1) NOT NULL DEFAULT 1,
  `updated_by` varchar(128) DEFAULT NULL,
  `created_at` timestamp NOT NULL DEFAULT current_timestamp(),
  `updated_at` timestamp NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  KEY `idx_monitoring_rules_enabled` (`enabled`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT IGNORE INTO `monitoring_rules`
  (`rule_id`, `rule_name`, `description`, `category`, `condition_type`, `threshold_value`, `parameters_json`, `score_boost`, `enabled`)
VALUES
  ('RULE-TRX-007', 'Rapid Sequential Transfers', 'Flag high transaction velocity using the engineered prior transaction count.', 'Velocity', 'PRIOR_TX_COUNT_1H_GE', 5, '{}', 0.3000, 1),
  ('RULE-AMT-014', 'High-Value Transaction', 'Flag a single transaction at or above the configured IDR threshold.', 'Amount', 'AMOUNT_GE', 100000000, '{}', 0.3000, 1),
  ('RULE-CTR-001', 'CTR Large Amount', 'Flag a single transaction at or above the configured CTR demo threshold.', 'Amount', 'AMOUNT_GE', 500000000, '{}', 0.4500, 1),
  ('RULE-GEO-021', 'High-Risk Destination', 'Flag transactions whose counterparty country is explicitly configured.', 'Geographic', 'COUNTRY_IN', NULL, '{"countries":[]}', 0.3000, 0),
  ('RULE-VEL-002', 'Velocity Limit', 'Compare current transaction count against the configured one-hour limit.', 'Velocity', 'PRIOR_TX_COUNT_1H_GE', 8, '{}', 0.4000, 1),
  ('RULE-DEV-031', 'New Device Access', 'Review transactions from a device not observed for the account before this transaction.', 'Device', 'NEW_DEVICE', NULL, '{}', 0.2000, 0),
  ('RULE-DEV-009', 'Emulator or Rooted Device', 'Flag transactions from an emulator or rooted device signal.', 'Device', 'DEVICE_FLAG', NULL, '{"flags":["device_is_emulator_flag","device_is_rooted_flag"]}', 0.3500, 1);

-- --------------------------------------------------------

--
-- Struktur dari tabel `counterparties`
--

CREATE TABLE `counterparties` (
  `counterparty_id` varchar(64) NOT NULL,
  `counterparty_country` varchar(16) DEFAULT NULL,
  `counterparty_name` varchar(255) DEFAULT NULL,
  `risk_level` varchar(32) DEFAULT 'LOW',
  `created_at` timestamp NOT NULL DEFAULT current_timestamp()
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------

--
-- Struktur dari tabel `customers`
--

CREATE TABLE `customers` (
  `customer_id` varchar(64) NOT NULL,
  `source_customer_id` varchar(64) DEFAULT NULL,
  `full_name` varchar(255) DEFAULT NULL,
  `aliases` text DEFAULT NULL,
  `date_of_birth` varchar(32) DEFAULT NULL,
  `place_of_birth` varchar(128) DEFAULT NULL,
  `gender` varchar(16) DEFAULT NULL,
  `nationality` varchar(16) DEFAULT NULL,
  `national_id_reference` varchar(64) DEFAULT NULL,
  `occupation` varchar(128) DEFAULT NULL,
  `income_band` varchar(64) DEFAULT NULL,
  `registered_address` text DEFAULT NULL,
  `phone` varchar(64) DEFAULT NULL,
  `email` varchar(128) DEFAULT NULL,
  `onboarding_date` datetime DEFAULT NULL,
  `kyc_status` varchar(32) DEFAULT NULL,
  `kyc_completeness_score` decimal(5,2) DEFAULT NULL,
  `customer_status` varchar(32) DEFAULT NULL,
  `resolved_entity_id` varchar(64) DEFAULT NULL,
  `source_system` varchar(64) DEFAULT NULL,
  `ingested_at` datetime DEFAULT NULL,
  `record_version` int(11) DEFAULT 1,
  `synthetic_pattern` varchar(128) DEFAULT NULL,
  `scenario_label` varchar(64) DEFAULT NULL,
  `created_at` timestamp NOT NULL DEFAULT current_timestamp()
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------

--
-- Struktur dari tabel `devices`
--

CREATE TABLE `devices` (
  `device_id` varchar(64) NOT NULL,
  `device_type` varchar(64) DEFAULT NULL,
  `os_family` varchar(64) DEFAULT NULL,
  `app_version` varchar(32) DEFAULT NULL,
  `first_seen` datetime DEFAULT NULL,
  `last_seen` datetime DEFAULT NULL,
  `is_emulator_flag` tinyint(1) DEFAULT 0,
  `is_rooted_flag` tinyint(1) DEFAULT 0,
  `specificity_flag` varchar(64) DEFAULT NULL,
  `source_system` varchar(64) DEFAULT NULL,
  `created_at` timestamp NOT NULL DEFAULT current_timestamp()
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------

--
-- Struktur dari tabel `fraud_predictions`
--

CREATE TABLE `fraud_predictions` (
  `prediction_id` varchar(64) NOT NULL,
  `transaction_id` varchar(64) NOT NULL,
  `upload_batch_id` varchar(64) DEFAULT NULL,
  `prediction` varchar(32) NOT NULL,
  `anomaly_score` decimal(8,6) NOT NULL,
  `risk_score` decimal(6,4) NOT NULL,
  `model_version` varchar(32) DEFAULT '1.0',
  `created_at` timestamp NOT NULL DEFAULT current_timestamp(),
  `user_id` varchar(64) DEFAULT NULL,
  `risk_level` varchar(32) DEFAULT NULL,
  `rules_triggered` text DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------

--
-- Struktur dari tabel `investigations`
--

CREATE TABLE `investigations` (
  `case_id` varchar(64) NOT NULL,
  `subject` varchar(255) NOT NULL,
  `exposure` decimal(18,2) DEFAULT 0.00,
  `case_type` varchar(128) DEFAULT NULL,
  `transactions_count` int(11) DEFAULT 1,
  `entities_count` int(11) DEFAULT 1,
  `risk` varchar(32) DEFAULT 'HIGH',
  `risk_score` decimal(6,2) DEFAULT NULL,
  `status` varchar(32) DEFAULT 'OPEN',
  `assignee` varchar(128) DEFAULT 'Unassigned',
  `sla` varchar(64) DEFAULT '24h left',
  `notes` text DEFAULT NULL,
  `disposition` varchar(64) DEFAULT NULL,
  `alert_id` varchar(64) DEFAULT NULL,
  `account_id` varchar(64) DEFAULT NULL,
  `updated_at` timestamp NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  `created_at` timestamp NOT NULL DEFAULT current_timestamp()
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------

--
-- Struktur dari tabel `merchants`
--

CREATE TABLE `merchants` (
  `merchant_id` varchar(64) NOT NULL,
  `business_customer_id` varchar(64) DEFAULT NULL,
  `merchant_name` varchar(255) DEFAULT NULL,
  `mcc` int(11) DEFAULT NULL,
  `mcc_description` varchar(255) DEFAULT NULL,
  `declared_expected_volume_band` varchar(64) DEFAULT NULL,
  `declared_expected_ticket_band` varchar(64) DEFAULT NULL,
  `onboarded_date` datetime DEFAULT NULL,
  `status` varchar(32) DEFAULT NULL,
  `settlement_account_id` varchar(64) DEFAULT NULL,
  `operating_hours_declared` varchar(64) DEFAULT NULL,
  `outlet_count` int(11) DEFAULT 1,
  `source_system` varchar(64) DEFAULT NULL,
  `mcc_flag` varchar(32) DEFAULT NULL,
  `created_at` timestamp NOT NULL DEFAULT current_timestamp()
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------

--
-- Struktur dari tabel `model_versions`
--

CREATE TABLE `model_versions` (
  `model_id` varchar(64) NOT NULL,
  `model_name` varchar(128) NOT NULL,
  `model_type` varchar(64) NOT NULL,
  `version` varchar(32) NOT NULL,
  `file_path` varchar(255) DEFAULT NULL,
  `metrics_json` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL CHECK (json_valid(`metrics_json`)),
  `is_active` tinyint(1) DEFAULT 1,
  `created_at` timestamp NOT NULL DEFAULT current_timestamp()
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

--
-- Dumping data untuk tabel `model_versions`
--

INSERT INTO `model_versions` (`model_id`, `model_name`, `model_type`, `version`, `file_path`, `metrics_json`, `is_active`, `created_at`) VALUES
('AML_RF_V1', 'Random Forest AML Pipeline', 'RANDOM_FOREST_AML', '1.0', 'models/aml_random_forest_pipeline.joblib', '{\"dataset_rows\": 22500, \"train_rows\": 18000, \"test_rows\": 4500, \"feature_count_before_encoding\": 17, \"numeric_features\": [\"amount_original\", \"amount_idr\", \"fx_rate_reference\", \"lag_days\", \"transaction_hour\", \"transaction_dayofweek\", \"transaction_month\", \"business_dayofweek\", \"business_month\"], \"categorical_features\": [\"source_system_code\", \"direction\", \"currency_original\", \"channel\", \"transaction_type\", \"counterparty_country\", \"status_from_source\", \"late_arrival_flag\"], \"accuracy\": 0.9057777777777778, \"precision_suspicious\": 0.9582265504869297, \"recall_suspicious\": 0.93475, \"f1_suspicious\": 0.9463426980511263, \"roc_auc\": 0.9331304999999999, \"confusion_matrix_labels_order\": [\"NORMAL\", \"SUSPICIOUS\"], \"confusion_matrix\": [[337, 163], [261, 3739]], \"classification_report\": {\"NORMAL\": {\"precision\": 0.5635451505016722, \"recall\": 0.674, \"f1-score\": 0.6138433515482696, \"support\": 500.0}, \"SUSPICIOUS\": {\"precision\": 0.9582265504869297, \"recall\": 0.93475, \"f1-score\": 0.9463426980511263, \"support\": 4000.0}, \"accuracy\": 0.9057777777777778, \"macro avg\": {\"precision\": 0.760885850494301, \"recall\": 0.8043750000000001, \"f1-score\": 0.780093024799698, \"support\": 4500.0}, \"weighted avg\": {\"precision\": 0.9143730615996788, \"recall\": 0.9057777777777778, \"f1-score\": 0.9093983262174755, \"support\": 4500.0}}, \"random_state\": 42, \"threshold\": 0.5, \"excluded_columns\": [\"transaction_id\", \"source_transaction_reference\", \"idempotency_key\", \"account_id\", \"entity_id\", \"counterparty_id\", \"merchant_id\", \"device_id\", \"ip_address\", \"batch_id\", \"synthetic_pattern\", \"scenario_label\", \"aml_type\", \"aml_label\"]}', 1, '2026-11-24 12:27:34'),
('FRAUD_IF_V1', 'Isolation Forest Fraud Detection', 'ISOLATION_FOREST_FRAUD', '1.0', 'models/fcip_aml_random_forest_pipeline.joblib', '{\"dataset_rows\": 22500, \"train_rows\": 18000, \"test_rows\": 4500, \"feature_count_before_encoding\": 17, \"numeric_features\": [\"amount_original\", \"amount_idr\", \"fx_rate_reference\", \"lag_days\", \"transaction_hour\", \"transaction_dayofweek\", \"transaction_month\", \"business_dayofweek\", \"business_month\"], \"categorical_features\": [\"source_system_code\", \"direction\", \"currency_original\", \"channel\", \"transaction_type\", \"counterparty_country\", \"status_from_source\", \"late_arrival_flag\"], \"accuracy\": 0.9057777777777778, \"precision_suspicious\": 0.9582265504869297, \"recall_suspicious\": 0.93475, \"f1_suspicious\": 0.9463426980511263, \"roc_auc\": 0.9331304999999999, \"confusion_matrix_labels_order\": [\"NORMAL\", \"SUSPICIOUS\"], \"confusion_matrix\": [[337, 163], [261, 3739]], \"classification_report\": {\"NORMAL\": {\"precision\": 0.5635451505016722, \"recall\": 0.674, \"f1-score\": 0.6138433515482696, \"support\": 500.0}, \"SUSPICIOUS\": {\"precision\": 0.9582265504869297, \"recall\": 0.93475, \"f1-score\": 0.9463426980511263, \"support\": 4000.0}, \"accuracy\": 0.9057777777777778, \"macro avg\": {\"precision\": 0.760885850494301, \"recall\": 0.8043750000000001, \"f1-score\": 0.780093024799698, \"support\": 4500.0}, \"weighted avg\": {\"precision\": 0.9143730615996788, \"recall\": 0.9057777777777778, \"f1-score\": 0.9093983262174755, \"support\": 4500.0}}, \"random_state\": 42, \"threshold\": 0.5, \"excluded_columns\": [\"transaction_id\", \"source_transaction_reference\", \"idempotency_key\", \"account_id\", \"entity_id\", \"counterparty_id\", \"merchant_id\", \"device_id\", \"ip_address\", \"batch_id\", \"synthetic_pattern\", \"scenario_label\", \"aml_type\", \"aml_label\"]}', 1, '2026-11-24 12:27:34');

-- --------------------------------------------------------

--
-- Struktur dari tabel `transactions`
--

CREATE TABLE `transactions` (
  `transaction_id` varchar(64) NOT NULL,
  `source_transaction_reference` varchar(128) DEFAULT NULL,
  `idempotency_key` varchar(128) DEFAULT NULL,
  `source_system_code` varchar(64) DEFAULT NULL,
  `account_id` varchar(64) NOT NULL,
  `entity_id` varchar(64) DEFAULT NULL,
  `counterparty_id` varchar(64) DEFAULT NULL,
  `merchant_id` varchar(64) DEFAULT NULL,
  `device_id` varchar(64) DEFAULT NULL,
  `direction` varchar(16) DEFAULT NULL,
  `amount_original` decimal(18,2) DEFAULT NULL,
  `currency_original` varchar(16) DEFAULT NULL,
  `amount_idr` decimal(18,2) NOT NULL,
  `fx_rate_reference` decimal(12,4) DEFAULT 1.0000,
  `value_datetime_utc` datetime DEFAULT NULL,
  `business_date` date DEFAULT NULL,
  `channel` varchar(64) DEFAULT NULL,
  `transaction_type` varchar(64) DEFAULT NULL,
  `counterparty_country` varchar(16) DEFAULT NULL,
  `ip_address` varchar(64) DEFAULT NULL,
  `status_from_source` varchar(32) DEFAULT NULL,
  `batch_id` varchar(64) DEFAULT NULL,
  `late_arrival_flag` tinyint(1) DEFAULT 0,
  `lag_days` int(11) DEFAULT 0,
  `synthetic_pattern` varchar(128) DEFAULT NULL,
  `scenario_label` varchar(64) DEFAULT NULL,
  `created_at` datetime DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------

--
-- Struktur dari tabel `upload_batches`
--

CREATE TABLE `upload_batches` (
  `batch_id` varchar(64) NOT NULL,
  `filename` varchar(255) NOT NULL,
  `dataset_name` varchar(255) DEFAULT NULL,
  `total_rows` int(11) DEFAULT 0,
  `predicted_suspicious` int(11) DEFAULT 0,
  `predicted_normal` int(11) DEFAULT 0,
  `high_risk` int(11) DEFAULT 0,
  `medium_risk` int(11) DEFAULT 0,
  `low_risk` int(11) DEFAULT 0,
  `source_label_summary` text DEFAULT NULL,
  `status` varchar(32) DEFAULT 'PROCESSED',
  `created_at` timestamp NOT NULL DEFAULT current_timestamp(),
  `upload_type` varchar(32) DEFAULT 'AML',
  `user_id` varchar(64) DEFAULT NULL,
  `files_summary` text DEFAULT NULL,
  `processed_at` datetime DEFAULT NULL,
  `fraud_status` varchar(32) DEFAULT NULL,
  `aml_status` varchar(32) DEFAULT NULL,
  `overall_status` varchar(32) DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------

--
-- Struktur dari tabel `upload_errors`
--

CREATE TABLE `upload_errors` (
  `error_id` int(11) NOT NULL,
  `batch_id` varchar(64) DEFAULT NULL,
  `row_number` int(11) DEFAULT NULL,
  `error_message` text DEFAULT NULL,
  `created_at` timestamp NOT NULL DEFAULT current_timestamp()
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------

--
-- Struktur dari tabel `users`
--

CREATE TABLE `users` (
  `user_id` varchar(64) NOT NULL,
  `name` varchar(128) NOT NULL,
  `email` varchar(128) NOT NULL,
  `password_hash` varchar(255) DEFAULT NULL,
  `role` varchar(64) DEFAULT 'Investigator',
  `status` varchar(32) DEFAULT 'Active',
  `mfa_enabled` tinyint(1) DEFAULT 1,
  `last_login` varchar(64) DEFAULT NULL,
  `created_at` timestamp NOT NULL DEFAULT current_timestamp()
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

--
-- Dumping data untuk tabel `users`
--

INSERT INTO `users` (`user_id`, `name`, `email`, `password_hash`, `role`, `status`, `mfa_enabled`, `last_login`, `created_at`) VALUES
('USR-0001', 'Andi Saputra', 'andi.saputra@nusantarapay.co.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'Lead Investigator', 'Active', 1, '10 minutes ago', '2026-11-24 15:34:42'),
('USR-0002', 'Ratna Dewi', 'ratna.dewi@nusantarapay.co.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'MLRO', 'Active', 1, '2 hours ago', '2026-11-24 15:34:42'),
('USR-0003', 'Budi Santoso', 'budi.santoso@nusantarapay.co.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'Senior Investigator', 'Active', 1, '1 day ago', '2026-11-24 15:34:42'),
('USR-0004', 'Faisal Rahman', 'faisal.rahman@nusantarapay.co.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'Investigator', 'Inactive', 1, '5 days ago', '2026-11-24 15:34:42'),
('USR-0005', 'Taufik Hidayat', 'taufik.hidayat@nusantarapay.co.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'Analyst', 'Active', 1, '3 hours ago', '2026-11-24 15:34:42'),
('USR-687D50DC', 'New Investigator Candidate', 'new_candidate@fcip.id', 'scrypt:32768:8:1$9ZX8cAGUzP2bsQVW$bc10ae3212e6e71597e4d2f41ab174961b9a707abcbc292d033e0727ba42590be5ac55ed1fc3484e962ac7ceb2cfc19bf5406a856397c9b740a320f47a7cfc6a', 'investigator', 'Active', 1, 'Just now', '2026-11-29 22:00:19'),
('USR-ADM-001', 'Administrator FCIP', 'admin@fcip.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'admin', 'Active', 1, 'Just now', '2026-11-24 16:10:57'),
('USR-ANA-001', 'Analyst User', 'analyst@fcip.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'analyst', 'Active', 1, 'Just now', '2026-11-24 16:10:57'),
('USR-AUD-001', 'Auditor User', 'auditor@fcip.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'auditor', 'Active', 1, 'Just now', '2026-11-24 16:10:57'),
('USR-E80163B8', 'aldo', 'aldo@student.com', 'scrypt:32768:8:1$R5E89LGiZxqHXUIu$2284cda6cc9fd822a5187cad1eb1efb1ed0fdbe7e06920be9434a37f8694243a7542eec2f565b851b7d7fcb1180a09b4b0f812088b3738fd305785a2c9e9540e', 'analyst', 'Active', 1, 'Just now', '2026-11-26 10:12:44'),
('USR-INV-001', 'Investigator User', 'investigator@fcip.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'investigator', 'Active', 1, 'Just now', '2026-11-24 16:10:57'),
('USR-SUP-001', 'Supervisor User', 'supervisor@fcip.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'supervisor', 'Active', 1, 'Just now', '2026-11-24 16:10:57');

--
-- Indexes for dumped tables
--

--
-- Indeks untuk tabel `accounts`
--
ALTER TABLE `accounts`
  ADD PRIMARY KEY (`account_id`),
  ADD KEY `idx_acc_customer` (`customer_id`),
  ADD KEY `idx_acc_status` (`status`);

--
-- Indeks untuk tabel `alerts`
--
ALTER TABLE `alerts`
  ADD PRIMARY KEY (`alert_id`),
  ADD KEY `fk_alert_tx` (`transaction_id`),
  ADD KEY `idx_alert_status` (`status`),
  ADD KEY `idx_alert_priority` (`priority`),
  ADD KEY `idx_alert_type` (`alert_type`),
  ADD KEY `idx_alert_latest` (`is_latest`),
  ADD KEY `idx_alert_uploaded` (`is_uploaded`),
  ADD KEY `idx_alert_batch` (`upload_batch_id`),
  ADD KEY `idx_alert_risk` (`risk_score`),
  ADD KEY `idx_alert_latest_risk` (`is_latest`,`risk_score`),
  ADD KEY `idx_alerts_type_score` (`alert_type`,`risk_score`),
  ADD KEY `idx_alerts_det_type` (`detection_type`),
  ADD KEY `idx_alerts_crit_acc_score` (`priority`,`account_id`,`risk_score`,`created_at`),
  ADD KEY `idx_alerts_batch_crit_acc` (`upload_batch_id`,`priority`,`account_id`,`risk_score`),
  ADD KEY `idx_alert_acc_risk` (`account_id`,`risk_score`,`priority`,`alert_type`),
  ADD KEY `idx_alert_prio_risk` (`priority`,`risk_score`,`account_id`);

--
-- Indeks untuk tabel `aml_predictions`
--
ALTER TABLE `aml_predictions`
  ADD PRIMARY KEY (`prediction_id`),
  ADD KEY `fk_aml_tx` (`transaction_id`),
  ADD KEY `idx_aml_pred` (`prediction`),
  ADD KEY `idx_aml_risk` (`risk_level`),
  ADD KEY `idx_aml_batch` (`upload_batch_id`);

--
-- Indeks untuk tabel `audit_logs`
--
ALTER TABLE `audit_logs`
  ADD PRIMARY KEY (`log_id`);

--
-- Indeks untuk tabel `counterparties`
--
ALTER TABLE `counterparties`
  ADD PRIMARY KEY (`counterparty_id`),
  ADD KEY `idx_cp_country` (`counterparty_country`);

--
-- Indeks untuk tabel `customers`
--
ALTER TABLE `customers`
  ADD PRIMARY KEY (`customer_id`),
  ADD KEY `idx_cust_status` (`customer_status`),
  ADD KEY `idx_cust_kyc` (`kyc_status`),
  ADD KEY `idx_cust_scenario` (`scenario_label`);

--
-- Indeks untuk tabel `devices`
--
ALTER TABLE `devices`
  ADD PRIMARY KEY (`device_id`),
  ADD KEY `idx_device_type` (`device_type`),
  ADD KEY `idx_device_flags` (`is_emulator_flag`,`is_rooted_flag`);

--
-- Indeks untuk tabel `fraud_predictions`
--
ALTER TABLE `fraud_predictions`
  ADD PRIMARY KEY (`prediction_id`),
  ADD KEY `fk_fraud_tx` (`transaction_id`),
  ADD KEY `idx_fraud_pred` (`prediction`),
  ADD KEY `idx_fraud_risk` (`risk_score`),
  ADD KEY `idx_fraud_batch` (`upload_batch_id`);

--
-- Indeks untuk tabel `investigations`
--
ALTER TABLE `investigations`
  ADD PRIMARY KEY (`case_id`),
  ADD KEY `idx_case_status` (`status`),
  ADD KEY `idx_case_risk` (`risk`),
  ADD KEY `idx_case_assignee` (`assignee`);

--
-- Indeks untuk tabel `merchants`
--
ALTER TABLE `merchants`
  ADD PRIMARY KEY (`merchant_id`),
  ADD KEY `idx_merch_mcc` (`mcc`),
  ADD KEY `idx_merch_status` (`status`);

--
-- Indeks untuk tabel `model_versions`
--
ALTER TABLE `model_versions`
  ADD PRIMARY KEY (`model_id`);

--
-- Indeks untuk tabel `transactions`
--
ALTER TABLE `transactions`
  ADD PRIMARY KEY (`transaction_id`),
  ADD KEY `fk_tx_merchant` (`merchant_id`),
  ADD KEY `fk_tx_device` (`device_id`),
  ADD KEY `fk_tx_counterparty` (`counterparty_id`),
  ADD KEY `idx_tx_account` (`account_id`),
  ADD KEY `idx_tx_time` (`value_datetime_utc`),
  ADD KEY `idx_tx_amount` (`amount_idr`),
  ADD KEY `idx_tx_scenario` (`scenario_label`),
  ADD KEY `idx_tx_type` (`transaction_type`),
  ADD KEY `idx_tx_channel` (`channel`),
  ADD KEY `idx_tx_batch` (`batch_id`);

--
-- Indeks untuk tabel `upload_batches`
--
ALTER TABLE `upload_batches`
  ADD PRIMARY KEY (`batch_id`),
  ADD KEY `idx_upload_batches_type` (`upload_type`);

--
-- Indeks untuk tabel `upload_errors`
--
ALTER TABLE `upload_errors`
  ADD PRIMARY KEY (`error_id`),
  ADD KEY `fk_err_batch` (`batch_id`);

--
-- Indeks untuk tabel `users`
--
ALTER TABLE `users`
  ADD PRIMARY KEY (`user_id`),
  ADD UNIQUE KEY `email` (`email`);

--
-- AUTO_INCREMENT untuk tabel yang dibuang
--

--
-- AUTO_INCREMENT untuk tabel `audit_logs`
--
ALTER TABLE `audit_logs`
  MODIFY `log_id` int(11) NOT NULL AUTO_INCREMENT;

--
-- AUTO_INCREMENT untuk tabel `upload_errors`
--
ALTER TABLE `upload_errors`
  MODIFY `error_id` int(11) NOT NULL AUTO_INCREMENT;

--
-- Ketidakleluasaan untuk tabel pelimpahan (Dumped Tables)
--

--
-- Ketidakleluasaan untuk tabel `accounts`
--
ALTER TABLE `accounts`
  ADD CONSTRAINT `fk_acc_customer` FOREIGN KEY (`customer_id`) REFERENCES `customers` (`customer_id`) ON DELETE SET NULL;

--
-- Ketidakleluasaan untuk tabel `alerts`
--
ALTER TABLE `alerts`
  ADD CONSTRAINT `fk_alert_acc` FOREIGN KEY (`account_id`) REFERENCES `accounts` (`account_id`) ON DELETE CASCADE,
  ADD CONSTRAINT `fk_alert_tx` FOREIGN KEY (`transaction_id`) REFERENCES `transactions` (`transaction_id`) ON DELETE CASCADE;

--
-- Ketidakleluasaan untuk tabel `aml_predictions`
--
ALTER TABLE `aml_predictions`
  ADD CONSTRAINT `fk_aml_tx` FOREIGN KEY (`transaction_id`) REFERENCES `transactions` (`transaction_id`) ON DELETE CASCADE;

--
-- Ketidakleluasaan untuk tabel `fraud_predictions`
--
ALTER TABLE `fraud_predictions`
  ADD CONSTRAINT `fk_fraud_tx` FOREIGN KEY (`transaction_id`) REFERENCES `transactions` (`transaction_id`) ON DELETE CASCADE;

--
-- Ketidakleluasaan untuk tabel `transactions`
--
ALTER TABLE `transactions`
  ADD CONSTRAINT `fk_tx_account` FOREIGN KEY (`account_id`) REFERENCES `accounts` (`account_id`) ON DELETE CASCADE,
  ADD CONSTRAINT `fk_tx_counterparty` FOREIGN KEY (`counterparty_id`) REFERENCES `counterparties` (`counterparty_id`) ON DELETE SET NULL,
  ADD CONSTRAINT `fk_tx_device` FOREIGN KEY (`device_id`) REFERENCES `devices` (`device_id`) ON DELETE SET NULL,
  ADD CONSTRAINT `fk_tx_merchant` FOREIGN KEY (`merchant_id`) REFERENCES `merchants` (`merchant_id`) ON DELETE SET NULL;

--
-- Ketidakleluasaan untuk tabel `upload_errors`
--
ALTER TABLE `upload_errors`
  ADD CONSTRAINT `fk_err_batch` FOREIGN KEY (`batch_id`) REFERENCES `upload_batches` (`batch_id`) ON DELETE CASCADE;
COMMIT;

/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
