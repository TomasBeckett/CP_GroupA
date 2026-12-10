"""Focused tests for AML transaction scoring in the dataset service."""
from __future__ import annotations

from io import StringIO
import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import backend.services.dataset_service as dataset_service
from backend.aml.random_forest import FEATURES, prepare_aml_features
from backend.services.ml_service import get_models


class DatasetServiceAMLTests(unittest.TestCase):
    def test_retries_staged_aml_upload_using_internal_pipeline(self):
        with tempfile.TemporaryDirectory() as staging_dir:
            staged_path = Path(staging_dir) / "failed-upload.csv"
            staged_path.write_text(
                "transaction_id,account_id,amount_idr,transaction_time\n"
                "TX-RETRY,ACC-1,125000,2026-11-30T10:00:00Z\n",
                encoding="utf-8",
            )
            stats = {"total_rows": 1, "predicted_suspicious": 0}
            with patch.object(dataset_service, "STAGING_DIR", Path(staging_dir)), \
                    patch.object(dataset_service, "read_registry", return_value=[{
                        "dataset_id": "retry-batch",
                        "dataset_name": "Retry Batch",
                        "filename": staged_path.name,
                    }]), \
                    patch.object(
                        dataset_service,
                        "score_and_integrate_dataset",
                        return_value=(pd.DataFrame(), stats),
                    ) as score:
                result = dataset_service.process_staged_dataset("retry-batch")

        self.assertTrue(result["ok"])
        self.assertEqual(result["scoring_stats"], stats)
        self.assertEqual(score.call_args.args[0].loc[0, "transaction_id"], "TX-RETRY")
        self.assertEqual(score.call_args.kwargs["dataset_id"], "retry-batch")
        self.assertEqual(score.call_args.kwargs["dataset_name"], "Retry Batch")

    def test_scores_single_transaction_csv_with_the_real_aml_model(self):
        _, _, aml_model, aml_load_error = get_models()
        if aml_model is None:
            self.skipTest(f"AML model is unavailable: {aml_load_error}")

        upload = pd.read_csv(StringIO(
            "transaction_id,amount_idr,value_datetime_utc\n"
            "TX-ONE,125000,2026-11-30T10:00:00Z\n"
        ))
        model_features = list(aml_model.feature_names_in_)
        prepared_features = prepare_aml_features(upload)
        self.assertFalse(set(model_features) - set(prepared_features.columns))
        self.assertEqual(
            list(prepared_features.reindex(columns=model_features).columns),
            model_features,
        )

        with patch.object(dataset_service, "get_models", return_value=(None, None, aml_model, None)), \
                patch.object(dataset_service, "get_ref_data", side_effect=AssertionError("AML scoring must not need reference tables")), \
                patch.object(dataset_service, "load_scored", return_value=pd.DataFrame()), \
                patch.object(pd.DataFrame, "to_csv") as persist:
            scored, stats = dataset_service.score_and_integrate_dataset(
                upload,
                dataset_id="in-memory-test",
                dataset_name="single transaction",
            )

        self.assertEqual(len(scored), 1)
        self.assertEqual(stats["total_rows"], 1)
        self.assertTrue(0 <= scored.loc[0, "risk_score"] <= 1)
        self.assertEqual(scored.loc[0, "transaction_id"], "TX-ONE")
        self.assertEqual(scored.loc[0, "direction"], "OUT")
        self.assertEqual(scored.loc[0, "transaction_type"], "TRANSFER")
        self.assertEqual(scored.loc[0, "channel"], "MOBILE_APP")
        self.assertEqual(scored.loc[0, "source_label"], "NEW_UPLOAD")
        self.assertEqual(scored.loc[0, "synthetic_pattern"], "BATCH_UPLOAD")
        persist.assert_called_once()

    def test_primary_v3_model_takes_precedence_over_legacy_batch_model(self):
        class FakeModel:
            classes_ = [0, 1]
            decision_threshold_ = 0.67

            def __init__(self):
                self.scored_features = None

            def predict_proba(self, features):
                self.scored_features = list(features.columns)
                return pd.DataFrame([[0.2, 0.8]]).to_numpy()

        model = FakeModel()
        legacy_model = object()
        upload_data = {
            "transaction_id": ["TX-V3"],
            "account_id": ["ACC-V3"],
            "amount_idr": [125_000],
            "value_datetime_utc": ["2026-11-30T10:00:00Z"],
        }
        for feature in FEATURES:
            upload_data[feature] = [0.0 if feature in FEATURES[:20] else "UNKNOWN"]
        upload = pd.DataFrame(upload_data)

        with patch.object(
            dataset_service,
            "get_models",
            return_value=(model, None, legacy_model, None),
        ), patch.object(
            dataset_service,
            "get_ref_data",
            side_effect=AssertionError("complete v3 features must not need references"),
        ), patch.object(
            dataset_service, "load_scored", return_value=pd.DataFrame()
        ), patch.object(pd.DataFrame, "to_csv"):
            scored, stats = dataset_service.score_and_integrate_dataset(
                upload,
                dataset_id="v3-in-memory-test",
                dataset_name="v3 transaction",
            )

        self.assertEqual(model.scored_features, FEATURES)
        self.assertEqual(scored.loc[0, "risk_score"], 0.8)
        self.assertEqual(stats["total_rows"], 1)

    def test_persist_scored_upload_initializes_missing_csv(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            target_path = Path(tmp_dir) / "nested" / "fcip_scored_transactions.csv"
            new_scored = pd.DataFrame({
                "transaction_id": ["TX-INIT-1"],
                "account_id": ["ACC-INIT-1"],
                "risk_score": [0.85],
            })
            with patch.object(dataset_service, "SCORED_PATH", target_path), \
                    patch.object(dataset_service, "load_scored", side_effect=[FileNotFoundError("missing"), new_scored]) as mocked_load:
                dataset_service.persist_scored_upload(new_scored)

            self.assertTrue(target_path.exists())
            saved = pd.read_csv(target_path)
            self.assertEqual(saved["transaction_id"].tolist(), ["TX-INIT-1"])
            self.assertEqual(mocked_load.call_count, 2)


if __name__ == "__main__":
    unittest.main()
