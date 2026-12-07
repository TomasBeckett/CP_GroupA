"""Focused tests for isolated fraud feature preparation and model scoring."""
from __future__ import annotations

import sys
import unittest
import warnings
from datetime import datetime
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
    _db_datetime_or_none,
    _fill_reference_features,
    execute_fraud_pipeline,
    validate_single_frame,
    validate_frame_relations,
)
from backend.fraud.detector import FraudDetector
from backend.services.training_data import add_history_features


class _FakeCursor:
    def __init__(self):
        self.query = ""
        self.transaction_rows = []
        self.counterparty_rows = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        _ = _args
        return False

    def execute(self, query, _params=None):
        _ = _params
        self.query = query.lower()

    def executemany(self, query, rows):
        if "INSERT INTO transactions" in query:
            self.transaction_rows = list(rows)
        elif "INSERT INTO counterparties" in query:
            self.counterparty_rows = list(rows)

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
    def test_database_datetime_parser_accepts_slash_dates_and_rejects_invalid_values(self):
        self.assertEqual(_db_datetime_or_none("3/31/2025"), datetime(2025, 3, 31))
        self.assertIsNone(_db_datetime_or_none(""))
        with self.assertRaisesRegex(ValueError, "Invalid datetime value"):
            _db_datetime_or_none("not-a-date")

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

    def test_configured_rules_honor_active_state_thresholds_and_device_flags(self):
        tx = {
            "amount_idr": 150_000_000,
            "device_is_emulator_flag": "true",
            "device_seen_before_tx": 1,
            "prior_tx_count_1h": 5,
            "counterparty_country": "ID",
        }
        rules = [
            {
                "rule_id": "AMOUNT",
                "rule_name": "High amount",
                "condition_type": "AMOUNT_GE",
                "threshold_value": 100_000_000,
                "score_boost": 0.3,
            },
            {
                "rule_id": "DEVICE",
                "rule_name": "Emulator",
                "condition_type": "DEVICE_FLAG",
                "parameters_json": '{"flags":["device_is_emulator_flag"]}',
                "score_boost": 0.4,
            },
            {
                "rule_id": "VELOCITY",
                "rule_name": "Velocity",
                "condition_type": "PRIOR_TX_COUNT_1H_GE",
                "threshold_value": 5,
                "score_boost": 0.25,
            },
            {
                "rule_id": "COUNTRY",
                "rule_name": "Configured country",
                "condition_type": "COUNTRY_IN",
                "parameters_json": '{"countries":["ID"]}',
                "score_boost": 0.2,
            },
        ]

        triggered, boost = FraudDetector.evaluate_configured_rules(tx, rules)

        self.assertEqual(len(triggered), 4)
        self.assertEqual(boost, 0.4)

    def test_frame_relations_report_missing_uploaded_reference_ids(self):
        frames = {
            "transaction": pd.DataFrame({
                "transaction_id": ["TX-1"],
                "account_id": ["ACC-MISSING"],
            }),
            "account": pd.DataFrame({
                "account_id": ["ACC-1"],
                "customer_id": ["CUS-1"],
            }),
        }

        result = validate_frame_relations(frames)

        self.assertFalse(result["overall_valid"])
        self.assertEqual(result["checks"][0]["unmatched_count"], 1)
        self.assertEqual(result["checks"][0]["unmatched_examples"], ["ACC-MISSING"])

    def test_history_features_count_only_prior_transactions(self):
        frame = pd.DataFrame([
            {
                "transaction_id": "TX-1",
                "account_id": "ACC-1",
                "_tx_time": pd.Timestamp("2026-01-01 10:00:00"),
                "amount_idr": 100,
                "direction": "OUT",
            },
            {
                "transaction_id": "TX-2",
                "account_id": "ACC-1",
                "_tx_time": pd.Timestamp("2026-01-01 10:30:00"),
                "amount_idr": 200,
                "direction": "IN",
            },
        ])

        result = add_history_features(frame)

        second = result.loc[result["transaction_id"] == "TX-2"].iloc[0]
        self.assertEqual(second["prior_tx_count_1h"], 1)
        self.assertEqual(second["prior_amount_idr_1h"], 100)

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
            "COUNTERPARTY_ID": ["CP-1"],
            "COUNTERPARTY_COUNTRY": ["SG"],
            "MERCHANT_ID": ["MER-1"],
            "DEVICE_ID": ["DEV-1"],
            "CREATED_AT": ["2026-11-30T12:00:00Z"],
            "AMOUNT": [125000],
        })

        connection = _FakeConnection()
        with patch("backend.fraud.processor.get_raw_connection", return_value=connection):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                result = execute_fraud_pipeline({"transaction": frame})

        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["total_transactions"], 1)
        self.assertEqual(connection._cursor.transaction_rows[0][2:5], ("CP-1", "MER-1", "DEV-1"))
        self.assertEqual(connection._cursor.counterparty_rows, [("CP-1", "SG", "Counterparty CP-1", "LOW")])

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


if __name__ == "__main__":
    unittest.main()
