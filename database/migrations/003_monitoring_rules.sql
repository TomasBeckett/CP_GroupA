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

UPDATE `monitoring_rules` SET `rule_id` = 'RULE-AMT-014' WHERE `rule_id` = 'RULE-STR-014';
UPDATE `monitoring_rules`
SET `rule_id` = 'RULE-DEV-009', `rule_name` = 'Emulator or Rooted Device', `category` = 'Device'
WHERE `rule_id` = 'RULE-SCR-009';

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

