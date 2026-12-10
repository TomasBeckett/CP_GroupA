"""Focused tests for isolated fraud feature preparation and model scoring."""
from __future__ import annotations

import sys
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

import joblib
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.fraud.processor import (
    FRAUD_FEATURES,
    MODEL_PATH,
    _fill_reference_features,
    execute_fraud_pipeline,
    validate_single_frame,
)
from backend.utils.db import bulk_upsert


class _FakeCursor:
    def __init__(self):
        self.query = ""
        self.queries = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        _ = _args
        return False

    def execute(self, query, _params=None):
        _ = _params
        self.query = query.lower()
        self.queries.append((query, _params))

    def executemany(self, _query, _rows):
        _ = (_query, _rows)

    def fetchall(self):
        if "from accounts" in self.query:
            return [{
                "account_id": "ACC-1",
                "customer_id": None,
                "owner_type": "individual",
                "account_type": "wallet",
                "currency": "IDR",
                "opened_date": "2024-01-01",
            }]
        return []


class _FakeConnection:
    def __init__(self):
        self._cursor = _FakeCursor()

    def cursor(self):
        return self._cursor

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


class FraudProcessorFeatureTests(unittest.TestCase):
    def test_reference_values_are_mapped_and_ages_are_transaction_relative(self):
        tx = pd.DataFrame([{
            "_tx_time": pd.Timestamp("2026-11-30 12:00:00"),
            "opened_date": "2026-11-20T12:00:00Z",
            "onboarding_date": "2026-11-25T12:00:00Z",
            "first_seen": "2026-12-01T12:00:00Z",
            "onboarded_date": "2026-11-28T12:00:00Z",
            "currency": "USD",
            "owner_type": "corporate",
            "occupation": "Engineer",
            "income_band": "25-50M",
            "nationality": "SG",
            "kyc_status": "PENDING",
            "customer_status": "ACTIVE",
            "os_family": "IOS",
            "app_version": "9.1",
            "is_emulator_flag": 1,
            "is_rooted_flag": 0,
            "specificity_flag": "LOW_SPECIFICITY",
            "mcc": 5812,
            "mcc_description": "Restaurants",
            "declared_expected_volume_band": "HIGH",
            "declared_expected_ticket_band": "MEDIUM",
            "operating_hours_declared": "08:00-20:00",
            "mcc_flag": "VALID",
            "outlet_count": 4,
            "kyc_completeness_score": 72,
        }])

        result = _fill_reference_features(tx)

        self.assertEqual(result.loc[0, "account_currency"], "USD")
        self.assertEqual(result.loc[0, "customer_occupation"], "Engineer")
        self.assertEqual(result.loc[0, "device_os_family"], "IOS")
        self.assertEqual(result.loc[0, "device_is_emulator_flag"], 1)
        self.assertEqual(result.loc[0, "merchant_mcc"], 5812)
        self.assertEqual(result.loc[0, "merchant_volume_band"], "HIGH")
        self.assertEqual(result.loc[0, "customer_kyc_completeness_score"], 72)
        self.assertEqual(result.loc[0, "account_age_days"], 10)
        self.assertEqual(result.loc[0, "customer_tenure_days"], 5)
        self.assertEqual(result.loc[0, "device_age_days"], -1)
        self.assertEqual(result.loc[0, "customer_record_available_at_tx"], 1)
        self.assertEqual(result.loc[0, "device_seen_before_tx"], 0)
        self.assertEqual(result.loc[0, "merchant_opened_before_tx"], 1)

    def test_uploaded_transaction_aliases_validate_without_double_counting_invalid_amounts(self):
        frame = pd.DataFrame({
            "TRANSACTION_ID": ["TX-1"],
            "ACCOUNT_ID": ["ACC-1"],
            "TRANSACTION_TIME": ["2026-11-30T12:00:00Z"],
            "AMOUNT": [float("inf")],
        })

        result = validate_single_frame(frame, "transaction")

        self.assertFalse(result["ok"])
        self.assertTrue(any("1 baris nominal tidak valid" in error for error in result["errors"]))

    def test_one_transaction_csv_shape_is_valid(self):
        frame = pd.DataFrame({
            "TRANSACTION_ID": ["TX-1"],
            "ACCOUNT_ID": ["ACC-1"],
            "CREATED_AT": ["2026-11-30T12:00:00Z"],
            "AMOUNT": [125000],
        })

        result = validate_single_frame(frame, "transaction")

        self.assertTrue(result["ok"], result["errors"])

    def test_empty_uploaded_transactions_do_not_fall_back_to_aml_database(self):
        with patch("backend.fraud.processor.fetch_latest_aml_transactions") as fetch:
            result = execute_fraud_pipeline({"transaction": pd.DataFrame()})

        fetch.assert_not_called()
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "Dataset transaksi tidak valid.")

    def test_single_transaction_scores_with_db_account_reference_without_uploading_to_db(self):
        frame = pd.DataFrame({
            "TRANSACTION_ID": ["TX-1"],
            "ACCOUNT_ID": ["ACC-1"],
            "CREATED_AT": ["2026-11-30T12:00:00Z"],
            "AMOUNT": [125000],
        })

        with patch("backend.fraud.processor.get_raw_connection", return_value=_FakeConnection()):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                result = execute_fraud_pipeline({"transaction": frame})

        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["total_transactions"], 1)

    def test_saved_model_scores_one_canonical_feature_row(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            model = joblib.load(MODEL_PATH)
        row = {
            feature: (0.0 if feature in FRAUD_FEATURES[:20] else "UNKNOWN")
            for feature in FRAUD_FEATURES
        }

        probabilities = model.predict_proba(pd.DataFrame([row]))

        self.assertEqual(probabilities.shape, (1, 2))
        self.assertTrue(np.isfinite(probabilities).all())
        self.assertAlmostEqual(float(probabilities.sum()), 1.0)

    def test_bulk_upsert_deduplicates_keys_and_chunks_multi_row_inserts(self):
        cur = _FakeCursor()
        rows = [
            ("ID-1", "first"),
            ("ID-2", "second"),
            ("ID-1", "updated"),
            ("ID-3", "third"),
        ]
        bulk_upsert(cur, "INSERT INTO demo (id, val)", 2, rows, "ON CONFLICT (id) DO NOTHING", chunk_size=2)

        self.assertEqual(len(cur.queries), 2)
        self.assertEqual(cur.queries[0][1], ["ID-1", "updated", "ID-2", "second"])
        self.assertEqual(cur.queries[1][1], ["ID-3", "third"])

    def test_uploaded_account_and_customer_frames_skip_redundant_db_selects(self):
        conn = _FakeConnection()
        tx_frame = pd.DataFrame({
            "TRANSACTION_ID": ["TX-99"],
            "ACCOUNT_ID": ["ACC-99"],
            "CREATED_AT": ["2026-11-30T12:00:00Z"],
            "AMOUNT": [125000],
        })
        acc_frame = pd.DataFrame({
            "account_id": ["ACC-99"],
            "customer_id": ["CUST-99"],
        })
        cust_frame = pd.DataFrame({
            "customer_id": ["CUST-99"],
            "full_name": ["Budi"],
        })

        with patch("backend.fraud.processor.get_raw_connection", return_value=conn):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                result = execute_fraud_pipeline({
                    "transaction": tx_frame,
                    "account": acc_frame,
                    "customer": cust_frame,
                })

        self.assertTrue(result["ok"], result.get("error"))
        executed_sql = "\n".join(q.lower() for q, _ in conn._cursor.queries)
        self.assertNotIn("select account_id, customer_id", executed_sql)
        self.assertNotIn("select customer_id, occupation", executed_sql)


if __name__ == "__main__":
    unittest.main()
