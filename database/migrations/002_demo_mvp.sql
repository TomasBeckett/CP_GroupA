-- Demo MVP persistence: row quarantine and monitoring rules.
BEGIN;

ALTER TABLE public.upload_batches
  ADD COLUMN IF NOT EXISTS received_rows INTEGER NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS quarantined_rows INTEGER NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS quarantine_summary JSONB;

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
