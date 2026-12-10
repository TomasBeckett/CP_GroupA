-- ============================================================================
-- FINANCIAL CRIME INTELLIGENCE PLATFORM (FCIP) - SUPABASE (POSTGRESQL) SCHEMA
-- Converted from database/schema.sql (MySQL/MariaDB) for PostgreSQL 15+
-- ============================================================================

BEGIN;

-- ----------------------------------------------------------------------------
-- 1. MASTER DATA: CUSTOMERS
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.customers (
  customer_id VARCHAR(64) NOT NULL PRIMARY KEY,
  source_customer_id VARCHAR(64) DEFAULT NULL,
  full_name VARCHAR(255) DEFAULT NULL,
  aliases TEXT DEFAULT NULL,
  date_of_birth VARCHAR(32) DEFAULT NULL,
  place_of_birth VARCHAR(128) DEFAULT NULL,
  gender VARCHAR(16) DEFAULT NULL,
  nationality VARCHAR(16) DEFAULT NULL,
  national_id_reference VARCHAR(64) DEFAULT NULL,
  occupation VARCHAR(128) DEFAULT NULL,
  income_band VARCHAR(64) DEFAULT NULL,
  registered_address TEXT DEFAULT NULL,
  phone VARCHAR(64) DEFAULT NULL,
  email VARCHAR(128) DEFAULT NULL,
  onboarding_date TIMESTAMP DEFAULT NULL,
  kyc_status VARCHAR(32) DEFAULT NULL,
  kyc_completeness_score NUMERIC(5,2) DEFAULT NULL,
  customer_status VARCHAR(32) DEFAULT NULL,
  resolved_entity_id VARCHAR(64) DEFAULT NULL,
  source_system VARCHAR(64) DEFAULT NULL,
  ingested_at TIMESTAMP DEFAULT NULL,
  record_version INTEGER DEFAULT 1,
  synthetic_pattern VARCHAR(128) DEFAULT NULL,
  scenario_label VARCHAR(64) DEFAULT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_cust_status ON public.customers (customer_status);
CREATE INDEX IF NOT EXISTS idx_cust_kyc ON public.customers (kyc_status);
CREATE INDEX IF NOT EXISTS idx_cust_scenario ON public.customers (scenario_label);

-- ----------------------------------------------------------------------------
-- 2. MASTER DATA: DEVICES
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.devices (
  device_id VARCHAR(64) NOT NULL PRIMARY KEY,
  device_type VARCHAR(64) DEFAULT NULL,
  os_family VARCHAR(64) DEFAULT NULL,
  app_version VARCHAR(32) DEFAULT NULL,
  first_seen TIMESTAMP DEFAULT NULL,
  last_seen TIMESTAMP DEFAULT NULL,
  is_emulator_flag BOOLEAN DEFAULT FALSE,
  is_rooted_flag BOOLEAN DEFAULT FALSE,
  specificity_flag VARCHAR(64) DEFAULT NULL,
  source_system VARCHAR(64) DEFAULT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_device_type ON public.devices (device_type);
CREATE INDEX IF NOT EXISTS idx_device_flags ON public.devices (is_emulator_flag, is_rooted_flag);

-- ----------------------------------------------------------------------------
-- 3. MASTER DATA: MERCHANTS
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.merchants (
  merchant_id VARCHAR(64) NOT NULL PRIMARY KEY,
  business_customer_id VARCHAR(64) DEFAULT NULL,
  merchant_name VARCHAR(255) DEFAULT NULL,
  mcc INTEGER DEFAULT NULL,
  mcc_description VARCHAR(255) DEFAULT NULL,
  declared_expected_volume_band VARCHAR(64) DEFAULT NULL,
  declared_expected_ticket_band VARCHAR(64) DEFAULT NULL,
  onboarded_date TIMESTAMP DEFAULT NULL,
  status VARCHAR(32) DEFAULT NULL,
  settlement_account_id VARCHAR(64) DEFAULT NULL,
  operating_hours_declared VARCHAR(64) DEFAULT NULL,
  outlet_count INTEGER DEFAULT 1,
  source_system VARCHAR(64) DEFAULT NULL,
  mcc_flag VARCHAR(32) DEFAULT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_merch_mcc ON public.merchants (mcc);
CREATE INDEX IF NOT EXISTS idx_merch_status ON public.merchants (status);

-- ----------------------------------------------------------------------------
-- 4. MASTER DATA: COUNTERPARTIES
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.counterparties (
  counterparty_id VARCHAR(64) NOT NULL PRIMARY KEY,
  counterparty_country VARCHAR(16) DEFAULT NULL,
  counterparty_name VARCHAR(255) DEFAULT NULL,
  risk_level VARCHAR(32) DEFAULT 'LOW',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_cp_country ON public.counterparties (counterparty_country);

-- ----------------------------------------------------------------------------
-- 5. MASTER DATA: ACCOUNTS
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.accounts (
  account_id VARCHAR(64) NOT NULL PRIMARY KEY,
  source_account_id VARCHAR(64) DEFAULT NULL,
  customer_id VARCHAR(64) DEFAULT NULL,
  owner_type VARCHAR(64) DEFAULT NULL,
  account_type VARCHAR(64) DEFAULT NULL,
  currency VARCHAR(16) DEFAULT 'IDR',
  opened_date TIMESTAMP DEFAULT NULL,
  closed_date TIMESTAMP DEFAULT NULL,
  status VARCHAR(32) DEFAULT NULL,
  balance_snapshot NUMERIC(18,2) DEFAULT 0.00,
  balance_snapshot_at TIMESTAMP DEFAULT NULL,
  last_transaction_datetime TIMESTAMP DEFAULT NULL,
  source_system VARCHAR(64) DEFAULT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  CONSTRAINT fk_acc_customer FOREIGN KEY (customer_id)
    REFERENCES public.customers (customer_id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_acc_customer ON public.accounts (customer_id);
CREATE INDEX IF NOT EXISTS idx_acc_status ON public.accounts (status);

-- ----------------------------------------------------------------------------
-- 6. TRANSAKSI: TRANSACTIONS
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.transactions (
  transaction_id VARCHAR(64) NOT NULL PRIMARY KEY,
  source_transaction_reference VARCHAR(128) DEFAULT NULL,
  idempotency_key VARCHAR(128) DEFAULT NULL,
  source_system_code VARCHAR(64) DEFAULT NULL,
  account_id VARCHAR(64) NOT NULL,
  entity_id VARCHAR(64) DEFAULT NULL,
  counterparty_id VARCHAR(64) DEFAULT NULL,
  merchant_id VARCHAR(64) DEFAULT NULL,
  device_id VARCHAR(64) DEFAULT NULL,
  direction VARCHAR(16) DEFAULT NULL,
  amount_original NUMERIC(18,2) DEFAULT NULL,
  currency_original VARCHAR(16) DEFAULT NULL,
  amount_idr NUMERIC(18,2) NOT NULL,
  fx_rate_reference NUMERIC(12,4) DEFAULT 1.0000,
  value_datetime_utc TIMESTAMP DEFAULT NULL,
  business_date DATE DEFAULT NULL,
  channel VARCHAR(64) DEFAULT NULL,
  transaction_type VARCHAR(64) DEFAULT NULL,
  counterparty_country VARCHAR(16) DEFAULT NULL,
  ip_address VARCHAR(64) DEFAULT NULL,
  status_from_source VARCHAR(32) DEFAULT NULL,
  batch_id VARCHAR(64) DEFAULT NULL,
  late_arrival_flag BOOLEAN DEFAULT FALSE,
  lag_days INTEGER DEFAULT 0,
  synthetic_pattern VARCHAR(128) DEFAULT NULL,
  scenario_label VARCHAR(64) DEFAULT NULL,
  created_at TIMESTAMP DEFAULT NULL,
  CONSTRAINT fk_tx_account FOREIGN KEY (account_id)
    REFERENCES public.accounts (account_id) ON DELETE CASCADE,
  CONSTRAINT fk_tx_counterparty FOREIGN KEY (counterparty_id)
    REFERENCES public.counterparties (counterparty_id) ON DELETE SET NULL,
  CONSTRAINT fk_tx_device FOREIGN KEY (device_id)
    REFERENCES public.devices (device_id) ON DELETE SET NULL,
  CONSTRAINT fk_tx_merchant FOREIGN KEY (merchant_id)
    REFERENCES public.merchants (merchant_id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_tx_merchant ON public.transactions (merchant_id);
CREATE INDEX IF NOT EXISTS idx_tx_device ON public.transactions (device_id);
CREATE INDEX IF NOT EXISTS idx_tx_counterparty ON public.transactions (counterparty_id);
CREATE INDEX IF NOT EXISTS idx_tx_account ON public.transactions (account_id);
CREATE INDEX IF NOT EXISTS idx_tx_time ON public.transactions (value_datetime_utc);
CREATE INDEX IF NOT EXISTS idx_tx_amount ON public.transactions (amount_idr);
CREATE INDEX IF NOT EXISTS idx_tx_scenario ON public.transactions (scenario_label);
CREATE INDEX IF NOT EXISTS idx_tx_type ON public.transactions (transaction_type);
CREATE INDEX IF NOT EXISTS idx_tx_channel ON public.transactions (channel);
CREATE INDEX IF NOT EXISTS idx_tx_batch ON public.transactions (batch_id);

-- ----------------------------------------------------------------------------
-- 7. ML PREDICTIONS: AML & FRAUD
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.aml_predictions (
  prediction_id VARCHAR(64) NOT NULL PRIMARY KEY,
  transaction_id VARCHAR(64) NOT NULL,
  upload_batch_id VARCHAR(64) DEFAULT NULL,
  prediction VARCHAR(32) NOT NULL,
  risk_score NUMERIC(6,4) NOT NULL,
  risk_level VARCHAR(32) NOT NULL,
  model_version VARCHAR(32) DEFAULT '1.0',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  CONSTRAINT fk_aml_tx FOREIGN KEY (transaction_id)
    REFERENCES public.transactions (transaction_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_aml_tx ON public.aml_predictions (transaction_id);
CREATE INDEX IF NOT EXISTS idx_aml_pred ON public.aml_predictions (prediction);
CREATE INDEX IF NOT EXISTS idx_aml_risk ON public.aml_predictions (risk_level);
CREATE INDEX IF NOT EXISTS idx_aml_batch ON public.aml_predictions (upload_batch_id);

CREATE TABLE IF NOT EXISTS public.fraud_predictions (
  prediction_id VARCHAR(64) NOT NULL PRIMARY KEY,
  transaction_id VARCHAR(64) NOT NULL,
  upload_batch_id VARCHAR(64) DEFAULT NULL,
  prediction VARCHAR(32) NOT NULL,
  anomaly_score NUMERIC(8,6) NOT NULL,
  risk_score NUMERIC(6,4) NOT NULL,
  model_version VARCHAR(32) DEFAULT '1.0',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  user_id VARCHAR(64) DEFAULT NULL,
  risk_level VARCHAR(32) DEFAULT NULL,
  rules_triggered TEXT DEFAULT NULL,
  CONSTRAINT fk_fraud_tx FOREIGN KEY (transaction_id)
    REFERENCES public.transactions (transaction_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_fraud_tx ON public.fraud_predictions (transaction_id);
CREATE INDEX IF NOT EXISTS idx_fraud_pred ON public.fraud_predictions (prediction);
CREATE INDEX IF NOT EXISTS idx_fraud_risk ON public.fraud_predictions (risk_score);
CREATE INDEX IF NOT EXISTS idx_fraud_batch ON public.fraud_predictions (upload_batch_id);

-- ----------------------------------------------------------------------------
-- 8. OPERASIONAL: ALERTS
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.alerts (
  alert_id VARCHAR(128) NOT NULL PRIMARY KEY,
  transaction_id VARCHAR(64) NOT NULL,
  account_id VARCHAR(64) NOT NULL,
  alert_type VARCHAR(32) NOT NULL DEFAULT 'AML',
  priority VARCHAR(32) NOT NULL DEFAULT 'Medium',
  risk_score NUMERIC(6,2) NOT NULL,
  risk_level VARCHAR(32) DEFAULT 'MEDIUM',
  prediction VARCHAR(32) DEFAULT 'SUSPICIOUS',
  synthetic_pattern VARCHAR(128) DEFAULT NULL,
  amount_idr NUMERIC(18,2) NOT NULL,
  status VARCHAR(32) NOT NULL DEFAULT 'OPEN',
  assignee VARCHAR(128) DEFAULT 'Unassigned',
  sla VARCHAR(64) DEFAULT '2h 15m',
  reason TEXT DEFAULT NULL,
  source_label VARCHAR(64) DEFAULT NULL,
  is_uploaded BOOLEAN DEFAULT FALSE,
  is_latest BOOLEAN DEFAULT FALSE,
  upload_batch_id VARCHAR(64) DEFAULT NULL,
  dataset_name VARCHAR(255) DEFAULT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  user_id VARCHAR(64) DEFAULT NULL,
  detection_type VARCHAR(32) DEFAULT 'AML',
  CONSTRAINT fk_alert_acc FOREIGN KEY (account_id)
    REFERENCES public.accounts (account_id) ON DELETE CASCADE,
  CONSTRAINT fk_alert_tx FOREIGN KEY (transaction_id)
    REFERENCES public.transactions (transaction_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_alert_tx ON public.alerts (transaction_id);
CREATE INDEX IF NOT EXISTS idx_alert_status ON public.alerts (status);
CREATE INDEX IF NOT EXISTS idx_alert_priority ON public.alerts (priority);
CREATE INDEX IF NOT EXISTS idx_alert_type ON public.alerts (alert_type);
CREATE INDEX IF NOT EXISTS idx_alert_latest ON public.alerts (is_latest);
CREATE INDEX IF NOT EXISTS idx_alert_uploaded ON public.alerts (is_uploaded);
CREATE INDEX IF NOT EXISTS idx_alert_batch ON public.alerts (upload_batch_id);
CREATE INDEX IF NOT EXISTS idx_alert_risk ON public.alerts (risk_score);
CREATE INDEX IF NOT EXISTS idx_alert_latest_risk ON public.alerts (is_latest, risk_score);
CREATE INDEX IF NOT EXISTS idx_alerts_type_score ON public.alerts (alert_type, risk_score);
CREATE INDEX IF NOT EXISTS idx_alerts_det_type ON public.alerts (detection_type);
CREATE INDEX IF NOT EXISTS idx_alerts_crit_acc_score ON public.alerts (priority, account_id, risk_score, created_at);
CREATE INDEX IF NOT EXISTS idx_alerts_batch_crit_acc ON public.alerts (upload_batch_id, priority, account_id, risk_score);
CREATE INDEX IF NOT EXISTS idx_alert_acc_risk ON public.alerts (account_id, risk_score, priority, alert_type);
CREATE INDEX IF NOT EXISTS idx_alert_prio_risk ON public.alerts (priority, risk_score, account_id);

-- ----------------------------------------------------------------------------
-- 9. OPERASIONAL: INVESTIGATIONS (CASES)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.investigations (
  case_id VARCHAR(64) NOT NULL PRIMARY KEY,
  subject VARCHAR(255) NOT NULL,
  exposure NUMERIC(18,2) DEFAULT 0.00,
  case_type VARCHAR(128) DEFAULT NULL,
  detection_type VARCHAR(32) DEFAULT NULL,
  priority VARCHAR(32) DEFAULT NULL,
  related_alert_ids TEXT DEFAULT NULL,
  transactions_count INTEGER DEFAULT 1,
  entities_count INTEGER DEFAULT 1,
  risk VARCHAR(32) DEFAULT 'HIGH',
  risk_score NUMERIC(6,2) DEFAULT NULL,
  status VARCHAR(32) DEFAULT 'OPEN',
  assignee VARCHAR(128) DEFAULT 'Unassigned',
  sla VARCHAR(64) DEFAULT '24h left',
  notes TEXT DEFAULT NULL,
  disposition VARCHAR(64) DEFAULT NULL,
  alert_id VARCHAR(64) DEFAULT NULL,
  account_id VARCHAR(64) DEFAULT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_case_status ON public.investigations (status);
CREATE INDEX IF NOT EXISTS idx_case_risk ON public.investigations (risk);
CREATE INDEX IF NOT EXISTS idx_case_assignee ON public.investigations (assignee);

CREATE OR REPLACE FUNCTION public.update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
  NEW.updated_at = NOW();
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_investigations_updated_at ON public.investigations;
CREATE TRIGGER trg_investigations_updated_at
  BEFORE UPDATE ON public.investigations
  FOR EACH ROW
  EXECUTE FUNCTION public.update_updated_at_column();

-- ----------------------------------------------------------------------------
-- 10. UPLOAD BATCHES & ERRORS
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.upload_batches (
  batch_id VARCHAR(64) NOT NULL PRIMARY KEY,
  filename VARCHAR(255) NOT NULL,
  dataset_name VARCHAR(255) DEFAULT NULL,
  total_rows INTEGER DEFAULT 0,
  predicted_suspicious INTEGER DEFAULT 0,
  predicted_normal INTEGER DEFAULT 0,
  high_risk INTEGER DEFAULT 0,
  medium_risk INTEGER DEFAULT 0,
  low_risk INTEGER DEFAULT 0,
  source_label_summary TEXT DEFAULT NULL,
  status VARCHAR(32) DEFAULT 'PROCESSED',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  upload_type VARCHAR(32) DEFAULT 'AML',
  user_id VARCHAR(64) DEFAULT NULL,
  files_summary TEXT DEFAULT NULL,
  processed_at TIMESTAMP DEFAULT NULL,
  fraud_status VARCHAR(32) DEFAULT NULL,
  aml_status VARCHAR(32) DEFAULT NULL,
  overall_status VARCHAR(32) DEFAULT NULL,
  received_rows INTEGER NOT NULL DEFAULT 0,
  quarantined_rows INTEGER NOT NULL DEFAULT 0,
  quarantine_summary JSONB DEFAULT NULL
);

CREATE INDEX IF NOT EXISTS idx_upload_batches_type ON public.upload_batches (upload_type);

CREATE TABLE IF NOT EXISTS public.upload_errors (
  error_id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
  batch_id VARCHAR(64) DEFAULT NULL,
  row_number INTEGER DEFAULT NULL,
  error_message TEXT DEFAULT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  CONSTRAINT fk_err_batch FOREIGN KEY (batch_id)
    REFERENCES public.upload_batches (batch_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_err_batch ON public.upload_errors (batch_id);

CREATE TABLE IF NOT EXISTS public.quarantined_upload_rows (
  batch_id VARCHAR(64) NOT NULL,
  row_number INTEGER NOT NULL,
  quarantine_reason TEXT NOT NULL,
  row_data JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY (batch_id, row_number),
  CONSTRAINT fk_quarantine_batch FOREIGN KEY (batch_id)
    REFERENCES public.upload_batches (batch_id) ON DELETE CASCADE
);

-- ----------------------------------------------------------------------------
-- 11. MODEL VERSIONS & SEED DATA
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.model_versions (
  model_id VARCHAR(64) NOT NULL PRIMARY KEY,
  model_name VARCHAR(128) NOT NULL,
  model_type VARCHAR(64) NOT NULL,
  version VARCHAR(32) NOT NULL,
  file_path VARCHAR(255) DEFAULT NULL,
  metrics_json JSONB DEFAULT NULL,
  is_active BOOLEAN DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO public.model_versions (model_id, model_name, model_type, version, file_path, metrics_json, is_active, created_at)
VALUES
(
  'AML_RF_V1',
  'Random Forest AML Pipeline',
  'RANDOM_FOREST_AML',
  '1.0',
  'models/aml_random_forest_pipeline.joblib',
  '{"dataset_rows": 22500, "train_rows": 18000, "test_rows": 4500, "feature_count_before_encoding": 17, "numeric_features": ["amount_original", "amount_idr", "fx_rate_reference", "lag_days", "transaction_hour", "transaction_dayofweek", "transaction_month", "business_dayofweek", "business_month"], "categorical_features": ["source_system_code", "direction", "currency_original", "channel", "transaction_type", "counterparty_country", "status_from_source", "late_arrival_flag"], "accuracy": 0.9057777777777778, "precision_suspicious": 0.9582265504869297, "recall_suspicious": 0.93475, "f1_suspicious": 0.9463426980511263, "roc_auc": 0.9331304999999999, "confusion_matrix_labels_order": ["NORMAL", "SUSPICIOUS"], "confusion_matrix": [[337, 163], [261, 3739]], "classification_report": {"NORMAL": {"precision": 0.5635451505016722, "recall": 0.674, "f1-score": 0.6138433515482696, "support": 500.0}, "SUSPICIOUS": {"precision": 0.9582265504869297, "recall": 0.93475, "f1-score": 0.9463426980511263, "support": 4000.0}, "accuracy": 0.9057777777777778, "macro avg": {"precision": 0.760885850494301, "recall": 0.8043750000000001, "f1-score": 0.780093024799698, "support": 4500.0}, "weighted avg": {"precision": 0.9143730615996788, "recall": 0.9057777777777778, "f1-score": 0.9093983262174755, "support": 4500.0}}, "random_state": 42, "threshold": 0.5, "excluded_columns": ["transaction_id", "source_transaction_reference", "idempotency_key", "account_id", "entity_id", "counterparty_id", "merchant_id", "device_id", "ip_address", "batch_id", "synthetic_pattern", "scenario_label", "aml_type", "aml_label"]}'::jsonb,
  TRUE,
  '2026-11-24 12:27:34+00'
),
(
  'FRAUD_IF_V1',
  'Isolation Forest Fraud Detection',
  'ISOLATION_FOREST_FRAUD',
  '1.0',
  'models/fcip_aml_random_forest_pipeline.joblib',
  '{"dataset_rows": 22500, "train_rows": 18000, "test_rows": 4500, "feature_count_before_encoding": 17, "numeric_features": ["amount_original", "amount_idr", "fx_rate_reference", "lag_days", "transaction_hour", "transaction_dayofweek", "transaction_month", "business_dayofweek", "business_month"], "categorical_features": ["source_system_code", "direction", "currency_original", "channel", "transaction_type", "counterparty_country", "status_from_source", "late_arrival_flag"], "accuracy": 0.9057777777777778, "precision_suspicious": 0.9582265504869297, "recall_suspicious": 0.93475, "f1_suspicious": 0.9463426980511263, "roc_auc": 0.9331304999999999, "confusion_matrix_labels_order": ["NORMAL", "SUSPICIOUS"], "confusion_matrix": [[337, 163], [261, 3739]], "classification_report": {"NORMAL": {"precision": 0.5635451505016722, "recall": 0.674, "f1-score": 0.6138433515482696, "support": 500.0}, "SUSPICIOUS": {"precision": 0.9582265504869297, "recall": 0.93475, "f1-score": 0.9463426980511263, "support": 4000.0}, "accuracy": 0.9057777777777778, "macro avg": {"precision": 0.760885850494301, "recall": 0.8043750000000001, "f1-score": 0.780093024799698, "support": 4500.0}, "weighted avg": {"precision": 0.9143730615996788, "recall": 0.9057777777777778, "f1-score": 0.9093983262174755, "support": 4500.0}}, "random_state": 42, "threshold": 0.5, "excluded_columns": ["transaction_id", "source_transaction_reference", "idempotency_key", "account_id", "entity_id", "counterparty_id", "merchant_id", "device_id", "ip_address", "batch_id", "synthetic_pattern", "scenario_label", "aml_type", "aml_label"]}'::jsonb,
  TRUE,
  '2026-11-24 12:27:34+00'
)
ON CONFLICT (model_id) DO NOTHING;

-- ----------------------------------------------------------------------------
-- 12. USERS & AUDIT LOGS
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.users (
  user_id VARCHAR(64) NOT NULL PRIMARY KEY,
  name VARCHAR(128) NOT NULL,
  email VARCHAR(128) NOT NULL UNIQUE,
  password_hash VARCHAR(255) DEFAULT NULL,
  role VARCHAR(64) DEFAULT 'Investigator',
  status VARCHAR(32) DEFAULT 'Active',
  mfa_enabled BOOLEAN DEFAULT TRUE,
  last_login VARCHAR(64) DEFAULT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO public.users (user_id, name, email, password_hash, role, status, mfa_enabled, last_login, created_at)
VALUES
('USR-0001', 'Andi Saputra', 'andi.saputra@nusantarapay.co.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'Lead Investigator', 'Active', TRUE, '10 minutes ago', '2026-11-24 15:34:42+00'),
('USR-0002', 'Ratna Dewi', 'ratna.dewi@nusantarapay.co.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'MLRO', 'Active', TRUE, '2 hours ago', '2026-11-24 15:34:42+00'),
('USR-0003', 'Budi Santoso', 'budi.santoso@nusantarapay.co.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'Senior Investigator', 'Active', TRUE, '1 day ago', '2026-11-24 15:34:42+00'),
('USR-0004', 'Faisal Rahman', 'faisal.rahman@nusantarapay.co.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'Investigator', 'Inactive', TRUE, '5 days ago', '2026-11-24 15:34:42+00'),
('USR-0005', 'Taufik Hidayat', 'taufik.hidayat@nusantarapay.co.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'Analyst', 'Active', TRUE, '3 hours ago', '2026-11-24 15:34:42+00'),
('USR-687D50DC', 'New Investigator Candidate', 'new_candidate@fcip.id', 'scrypt:32768:8:1$9ZX8cAGUzP2bsQVW$bc10ae3212e6e71597e4d2f41ab174961b9a707abcbc292d033e0727ba42590be5ac55ed1fc3484e962ac7ceb2cfc19bf5406a856397c9b740a320f47a7cfc6a', 'investigator', 'Active', TRUE, 'Just now', '2026-11-29 22:00:19+00'),
('USR-ADM-001', 'Administrator FCIP', 'admin@fcip.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'admin', 'Active', TRUE, 'Just now', '2026-11-24 16:10:57+00'),
('USR-ANA-001', 'Analyst User', 'analyst@fcip.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'analyst', 'Active', TRUE, 'Just now', '2026-11-24 16:10:57+00'),
('USR-AUD-001', 'Auditor User', 'auditor@fcip.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'auditor', 'Active', TRUE, 'Just now', '2026-11-24 16:10:57+00'),
('USR-E80163B8', 'aldo', 'aldo@student.com', 'scrypt:32768:8:1$R5E89LGiZxqHXUIu$2284cda6cc9fd822a5187cad1eb1efb1ed0fdbe7e06920be9434a37f8694243a7542eec2f565b851b7d7fcb1180a09b4b0f812088b3738fd305785a2c9e9540e', 'analyst', 'Active', TRUE, 'Just now', '2026-11-26 10:12:44+00'),
('USR-INV-001', 'Investigator User', 'investigator@fcip.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'investigator', 'Active', TRUE, 'Just now', '2026-11-24 16:10:57+00'),
('USR-SUP-001', 'Supervisor User', 'supervisor@fcip.id', 'scrypt:32768:8:1$dSxawEYohvrzzWEs$7b1fad3737b189e99205541465ae879299f3e2d4e82b4ba4effcb647df0b26af62dfa29316ad84df27750a5f8e14ffc70f271ae69d1223219686ad046cd14b1f', 'supervisor', 'Active', TRUE, 'Just now', '2026-11-24 16:10:57+00')
ON CONFLICT (user_id) DO NOTHING;

CREATE TABLE IF NOT EXISTS public.audit_logs (
  log_id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
  event_time TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  actor VARCHAR(128) NOT NULL,
  event_type VARCHAR(128) NOT NULL,
  target VARCHAR(128) DEFAULT NULL,
  result VARCHAR(64) DEFAULT 'Success'
);

CREATE TABLE IF NOT EXISTS public.monitoring_rules (
  rule_id VARCHAR(64) PRIMARY KEY,
  name VARCHAR(128) NOT NULL,
  description TEXT DEFAULT NULL,
  category VARCHAR(64) NOT NULL,
  condition_json JSONB NOT NULL,
  active BOOLEAN NOT NULL DEFAULT TRUE,
  trigger_count BIGINT NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO public.monitoring_rules
  (rule_id, name, description, category, condition_json, active)
VALUES
  ('DEMO-HIGH-AMOUNT', 'High Transaction Amount', 'Review unusually high-value transactions.', 'AML',
   '{"field":"amount_idr","operator":"gte","value":500000000}'::jsonb, TRUE),
  ('DEMO-HIGH-RISK', 'High Model Risk Score', 'Review transactions with a high model risk score.', 'Fraud',
   '{"field":"risk_score","operator":"gte","value":0.8}'::jsonb, TRUE),
  ('DEMO-NIGHT-ACTIVITY', 'Overnight Activity', 'Review transactions between 01:00 and 04:00.', 'Behavior',
   '{"field":"transaction_hour","operator":"between","value":[1,4]}'::jsonb, FALSE)
ON CONFLICT (rule_id) DO NOTHING;

COMMIT;
