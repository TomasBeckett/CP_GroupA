from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from backend.config.paths import ACCOUNT_FILE, DEVICE_FILE, MERCHANT_FILE
from backend.fraud.generate_training_data import generate_synthetic_fraud_dataset
from backend.fraud.isolation_forest import (
    FRAUD_FEATURES,
    FRAUD_NUMERIC,
    FraudIsolationForest,
)
from backend.services import training_data


class FraudTrainingDataTests(unittest.TestCase):
    def test_generator_creates_labeled_rows_with_valid_reference_ids(self):
        frame = generate_synthetic_fraud_dataset(rows=1_000, seed=7)

        self.assertEqual(len(frame), 1_000)
        self.assertEqual(frame["scenario_label"].value_counts().to_dict(), {"NORMAL": 950, "SUSPICIOUS": 50})
        self.assertEqual(
            set(frame.loc[frame["scenario_label"] == "SUSPICIOUS", "synthetic_pattern"].unique()),
            {
                "RAPID_MOVEMENT",
                "LARGE_VALUE_TRANSFER",
                "RISKY_DEVICE",
                "CROSS_BORDER_TRANSFER",
                "NEW_DEVICE_TRANSFER",
                "OFF_HOURS_TRANSFER",
            },
        )
        self.assertTrue(frame["amount_idr"].gt(0).all())

        account_ids = set(pd.read_csv(ACCOUNT_FILE, usecols=["account_id"])["account_id"].astype(str))
        device_ids = set(pd.read_csv(DEVICE_FILE, usecols=["device_id"])["device_id"].astype(str))
        merchant_ids = set(pd.read_csv(MERCHANT_FILE, usecols=["merchant_id"])["merchant_id"].astype(str))
        self.assertTrue(set(frame["account_id"]).issubset(account_ids))
        non_new_device_ids = frame.loc[
            frame["synthetic_pattern"] != "NEW_DEVICE_TRANSFER", "device_id"
        ]
        self.assertTrue(set(non_new_device_ids).issubset(device_ids))
        new_device_ids = set(frame.loc[
            frame["synthetic_pattern"] == "NEW_DEVICE_TRANSFER", "device_id"
        ])
        self.assertTrue(new_device_ids.difference(device_ids))
        self.assertTrue(set(frame["merchant_id"]).issubset(merchant_ids))

    def test_generator_is_repeatable_for_the_same_seed(self):
        first = generate_synthetic_fraud_dataset(rows=1_000, seed=11)
        second = generate_synthetic_fraud_dataset(rows=1_000, seed=11)

        pd.testing.assert_frame_equal(first, second)

    def test_isolation_forest_accepts_boolean_and_numeric_categorical_features(self):
        rows = []
        for index in range(40):
            row = {
                feature: float(index) if feature in FRAUD_NUMERIC else f"CATEGORY-{index % 3}"
                for feature in FRAUD_FEATURES
            }
            row["device_is_emulator_flag"] = index % 2 == 0
            row["device_is_rooted_flag"] = index % 5 == 0
            row["merchant_mcc"] = 5812 if index % 2 == 0 else "MISSING"
            rows.append(row)
        rows[0]["customer_occupation"] = pd.NA

        model = FraudIsolationForest(n_estimators=10, random_state=7)
        model.fit(pd.DataFrame(rows))
        scores = model.predict_risk_scores(pd.DataFrame(rows))

        self.assertEqual(len(scores), len(rows))
        self.assertTrue(pd.Series(scores).between(0, 1).all())

    def test_loader_uses_synthetic_file_when_original_is_missing(self):
        synthetic_path = Path("database/dataset/fraud/FCIP_Fraud_Synthetic_Training.csv")
        with patch.object(training_data, "resolve_dataset_path", side_effect=[None, synthetic_path]):
            self.assertEqual(training_data.get_training_transaction_path(), synthetic_path)

    def test_loader_prefers_original_transaction_dataset(self):
        original_path = Path("database/dataset/transaction/FCIP_Transaction_350000_FK_FIXED.csv")
        with patch.object(training_data, "resolve_dataset_path", return_value=original_path):
            self.assertEqual(training_data.get_training_transaction_path(), original_path)


if __name__ == "__main__":
    unittest.main()
