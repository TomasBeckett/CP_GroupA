"""Tests for transaction dataset detection before upload."""
from __future__ import annotations

import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app import app
from backend.services.auth_service import create_access_token


class DatasetUploadDetectionTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        token = create_access_token({"user_id": "test-admin", "role": "admin"})
        self.headers = {"Authorization": f"Bearer {token}"}

    def test_detects_fcip_sample_as_valid_aml_transactions(self):
        sample_path = PROJECT_ROOT / "database" / "dataset" / "sample" / "FCIP_TEST_UPLOAD_5.csv"
        with sample_path.open("rb") as sample:
            response = self.client.post(
                "/api/datasets/detect",
                data={"files": (BytesIO(sample.read()), sample_path.name)},
                content_type="multipart/form-data",
                headers=self.headers,
            )

        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload["can_execute"])
        self.assertEqual(payload["pipeline_mode"], "DUAL")
        self.assertEqual(payload["detected_files"][0]["detected_type"], "transaction")
        self.assertEqual(payload["detected_files"][0]["row_count"], 5)

    def test_rejects_transaction_file_missing_amount_and_time(self):
        response = self.client.post(
            "/api/datasets/detect",
            data={"files": (BytesIO(b"transaction_id,account_id\nTX-1,ACC-1\n"), "invalid.csv")},
            content_type="multipart/form-data",
            headers=self.headers,
        )

        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(payload["can_execute"])
        self.assertEqual(payload["pipeline_mode"], "INCOMPLETE")
        self.assertTrue(payload["detected_files"][0]["missing_columns"])

    def test_detect_rejects_transaction_account_reference_mismatch(self):
        response = self.client.post(
            "/api/datasets/detect",
            data={
                "files": [
                    (BytesIO(b"transaction_id,account_id,amount_idr,value_datetime_utc\nTX-1,ACC-MISSING,100,2026-01-01\n"), "transactions.csv"),
                    (BytesIO(b"account_id,customer_id\nACC-1,CUS-1\n"), "accounts.csv"),
                ],
            },
            content_type="multipart/form-data",
            headers=self.headers,
        )

        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(payload["can_execute"])
        self.assertFalse(payload["relational_summary"]["overall_valid"])
        self.assertIn("ACC-MISSING", payload["validation_reason"])

    def test_uploads_fcip_sample_through_aml_endpoint(self):
        sample_path = PROJECT_ROOT / "database" / "dataset" / "sample" / "FCIP_TEST_UPLOAD_5.csv"
        stats = {"total_rows": 5, "predicted_suspicious": 1, "high_risk": 1}
        with tempfile.TemporaryDirectory() as staging_dir:
            with sample_path.open("rb") as sample, \
                    patch("backend.routes.dataset_routes.STAGING_DIR", Path(staging_dir)), \
                    patch("backend.routes.dataset_routes.score_and_integrate_dataset", return_value=(None, stats)), \
                    patch("backend.routes.dataset_routes.read_registry", return_value=[]), \
                    patch("backend.routes.dataset_routes.write_registry"):
                response = self.client.post(
                    "/api/datasets/upload",
                    data={
                        "file": (BytesIO(sample.read()), sample_path.name),
                        "dataset_name": "FCIP TEST",
                    },
                    content_type="multipart/form-data",
                    headers=self.headers,
                )

        payload = response.get_json()
        self.assertEqual(response.status_code, 201)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["dataset"]["rows"], 5)
        self.assertEqual(payload["scoring_stats"], stats)

    def test_history_includes_uploaded_aml_registry_entry(self):
        registry = [{
            "dataset_id": "test-upload-123",
            "dataset_name": "FCIP TEST",
            "rows": 5,
            "uploaded_at": "2026-11-30T10:00:00+00:00",
            "processing_status": "PROCESSED",
            "source": "Upload User",
        }]
        with patch("backend.routes.dataset_routes.read_registry", return_value=registry):
            response = self.client.get("/api/datasets/history", headers=self.headers)

        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(payload["batches"]), 1)
        self.assertEqual(payload["batches"][0]["batch_id"], "test-upload-123")
        self.assertEqual(payload["batches"][0]["raw_upload_type"], "AML")
        self.assertEqual(payload["batches"][0]["total_transactions"], 5)
        self.assertEqual(payload["batches"][0]["aml_status"], "COMPLETED")

    def test_history_preserves_individual_unified_pipeline_statuses(self):
        registry = [{
            "dataset_id": "partial-upload",
            "dataset_name": "Dual Upload",
            "dataset_type": "DUAL",
            "rows": 5,
            "processing_status": "PARTIAL",
            "aml_status": "FAILED",
            "fraud_status": "COMPLETED",
        }]
        with patch("backend.routes.dataset_routes.read_registry", return_value=registry):
            response = self.client.get("/api/datasets/history", headers=self.headers)

        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["batches"][0]["overall_status"], "PARTIAL")
        self.assertEqual(payload["batches"][0]["aml_status"], "FAILED")
        self.assertEqual(payload["batches"][0]["fraud_status"], "COMPLETED")

    def test_unified_upload_runs_both_pipelines(self):
        sample_path = PROJECT_ROOT / "database" / "dataset" / "sample" / "FCIP_TEST_UPLOAD_5.csv"
        transaction_frame = pd.read_csv(sample_path)
        scored = transaction_frame[[
            "transaction_id", "account_id", "amount_idr", "channel"
        ]].copy()
        scored["risk_score"] = [0.8, 0.1, 0.2, 0.4, 0.3]
        scored["risk_level"] = ["CRITICAL", "LOW", "LOW", "MEDIUM", "MEDIUM"]
        scored["prediction"] = ["SUSPICIOUS", "NORMAL", "NORMAL", "NORMAL", "NORMAL"]
        scored["synthetic_pattern"] = transaction_frame["synthetic_pattern"]
        scored["source_label"] = transaction_frame["scenario_label"]
        fraud_result = {
            "ok": True,
            "total_transactions": 5,
            "predicted_suspicious": 1,
            "fraud_alerts_created": 1,
            "sample_transactions": [],
        }
        with tempfile.TemporaryDirectory() as staging_dir:
            with sample_path.open("rb") as sample, \
                    patch("backend.routes.dataset_routes.STAGING_DIR", Path(staging_dir)), \
                    patch("backend.routes.dataset_routes.score_and_integrate_dataset", return_value=(scored, {
                        "total_rows": 5, "predicted_suspicious": 1, "high_risk": 1
                    })) as aml_score, \
                    patch("backend.fraud.processor.execute_fraud_pipeline", return_value=fraud_result) as fraud_score, \
                    patch("backend.routes.dataset_routes.persist_scored_upload"), \
                    patch("backend.routes.dataset_routes._persist_aml_predictions", return_value=1), \
                    patch("backend.routes.dataset_routes.read_registry", return_value=[]), \
                    patch("backend.routes.dataset_routes.write_registry"):
                response = self.client.post(
                    "/api/datasets/unified-upload",
                    data={
                        "files": (BytesIO(sample.read()), sample_path.name),
                        "dataset_name": "FCIP TEST",
                    },
                    content_type="multipart/form-data",
                    headers=self.headers,
                )

        payload = response.get_json()
        self.assertEqual(response.status_code, 201)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["upload_type"], "DUAL")
        self.assertEqual(payload["total_transactions"], 5)
        aml_score.assert_called_once()
        self.assertFalse(aml_score.call_args.kwargs["persist"])
        fraud_score.assert_called_once()

    def test_unified_upload_rejects_disabled_processing(self):
        response = self.client.post(
            "/api/datasets/unified-upload",
            data={"auto_process": "false"},
            content_type="multipart/form-data",
            headers=self.headers,
        )

        payload = response.get_json()
        self.assertEqual(response.status_code, 400)
        self.assertIn("harus dijalankan", payload["error"])


if __name__ == "__main__":
    unittest.main()
