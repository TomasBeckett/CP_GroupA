"""Tests for transaction dataset detection before upload."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app import app
from backend.routes.dataset_routes import (
    _partition_transaction_quality,
    _persist_quarantine_rows,
)
from backend.services.auth_service import create_access_token


class DatasetUploadDetectionTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        token = create_access_token({
            "user_id": "analyst-1",
            "email": "analyst@example.test",
            "role": "analyst",
        })
        self.auth_headers = {"Authorization": f"Bearer {token}"}

    def test_detects_fcip_sample_as_valid_aml_transactions(self):
        sample_path = PROJECT_ROOT / "database" / "dataset" / "sample" / "FCIP_TEST_UPLOAD_5.csv"
        with sample_path.open("rb") as sample:
            response = self.client.post(
                "/api/datasets/detect",
                data={"files": (BytesIO(sample.read()), sample_path.name)},
                content_type="multipart/form-data",
                headers=self.auth_headers,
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
            headers=self.auth_headers,
        )

        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(payload["can_execute"])
        self.assertEqual(payload["pipeline_mode"], "INCOMPLETE")
        self.assertTrue(payload["detected_files"][0]["missing_columns"])

    def test_detect_allows_row_quality_issues_to_be_quarantined(self):
        response = self.client.post(
            "/api/datasets/detect",
            data={
                "files": (
                    BytesIO(
                        b"transaction_id,account_id,value_datetime_utc,amount_idr\n"
                        b"TX-1,ACC-1,not-a-date,invalid\n"
                    ),
                    "row-quality.csv",
                )
            },
            content_type="multipart/form-data",
            headers=self.auth_headers,
        )

        payload = response.get_json()
        detected = payload["detected_files"][0]
        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload["can_execute"])
        self.assertEqual(detected["missing_columns"], [])
        self.assertEqual(len(detected["quality_warnings"]), 2)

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
                    headers=self.auth_headers,
                )

        payload = response.get_json()
        self.assertEqual(response.status_code, 201)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["dataset"]["rows"], 5)
        self.assertEqual(payload["scoring_stats"], stats)

    def test_quality_partition_quarantines_bad_time_amount_and_duplicate_ids(self):
        frame = pd.DataFrame({
            "transaction_id": ["TX-1", "TX-2", "TX-2", ""],
            "value_datetime_utc": [
                "2026-11-30T10:00:00Z",
                "not-a-date",
                "2026-11-30T10:02:00Z",
                "2026-11-30T10:03:00Z",
            ],
            "amount_idr": [100, 200, -10, 25],
        })

        accepted, quarantined, summary = _partition_transaction_quality(
            frame, "value_datetime_utc", "amount_idr"
        )

        self.assertEqual(accepted["transaction_id"].tolist(), ["TX-1"])
        self.assertEqual(quarantined["transaction_id"].tolist(), ["TX-2", "TX-2", ""])
        self.assertEqual(summary["invalid_datetime"], 1)
        self.assertEqual(summary["negative_amount"], 1)
        self.assertEqual(summary["missing_transaction_id"], 1)
        self.assertEqual(summary["duplicate_transaction_id"], 1)
        self.assertIn("negative_amount", quarantined.iloc[1]["quarantine_reason"])
        self.assertIn(
            "duplicate_transaction_id",
            quarantined.iloc[1]["quarantine_reason"],
        )
        self.assertIn("missing_transaction_id", quarantined.iloc[2]["quarantine_reason"])

    def test_quarantine_file_can_be_downloaded_from_dataset_history(self):
        with tempfile.TemporaryDirectory() as staging_dir:
            quarantine_file = Path(staging_dir) / "batch_quarantine.csv"
            quarantine_file.write_text("quarantine_reason,transaction_id\ninvalid_amount,TX-1\n")
            registry = [{
                "dataset_id": "batch-1",
                "quarantine_filename": quarantine_file.name,
            }]
            with patch("backend.routes.dataset_routes.STAGING_DIR", Path(staging_dir)), \
                    patch("backend.routes.dataset_routes.read_registry", return_value=registry):
                token = create_access_token({
                    "user_id": "analyst-1",
                    "email": "analyst@example.test",
                    "role": "analyst",
                })
                response = self.client.get(
                    "/api/datasets/batch-1/quarantine",
                    headers={"Authorization": f"Bearer {token}"},
                )
                response_data = response.data
                content_disposition = response.headers["Content-Disposition"]
                response.close()

        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", content_disposition)
        self.assertIn(b"invalid_amount", response_data)

    def test_quarantine_rows_are_persisted_with_reasons_and_source_row_numbers(self):
        class FakeCursor:
            rowcount = 0

            def __init__(self):
                self.executed = []
                self.executemany_calls = []

            def execute(self, query, params):
                self.executed.append((query, params))

            def executemany(self, query, params):
                self.executemany_calls.append((query, params))

        cursor = FakeCursor()

        @contextmanager
        def fake_db_cursor(commit=False):
            _ = commit
            yield cursor

        quarantined = pd.DataFrame(
            [{
                "quarantine_reason": "invalid_datetime",
                "transaction_id": "TX-1",
                "amount_idr": 100,
            }],
            index=[3],
        )
        with patch("backend.utils.db.get_db_cursor", side_effect=fake_db_cursor):
            _persist_quarantine_rows(
                "BATCH-1",
                "transactions.csv",
                "Demo",
                "analyst-1",
                quarantined,
                4,
                3,
                {"invalid_datetime": 1, "quarantined_rows": 1},
                ["transactions.csv"],
                batch_exists=False,
            )

        self.assertIn("INSERT INTO public.upload_batches", cursor.executed[0][0])
        quarantined_rows = cursor.executemany_calls[0][1]
        self.assertEqual(quarantined_rows[0][1], 5)
        self.assertEqual(quarantined_rows[0][2], "invalid_datetime")
        self.assertEqual(
            json.loads(quarantined_rows[0][3])["transaction_id"],
            "TX-1",
        )

    def test_fully_invalid_upload_is_quarantined_without_scoring(self):
        with tempfile.TemporaryDirectory() as staging_dir:
            with patch("backend.routes.dataset_routes.STAGING_DIR", Path(staging_dir)), \
                    patch("backend.routes.dataset_routes.read_registry", return_value=[]), \
                    patch("backend.routes.dataset_routes.write_registry") as write_registry, \
                    patch("backend.routes.dataset_routes.score_and_integrate_dataset") as scorer:
                response = self.client.post(
                    "/api/datasets/upload",
                    data={
                        "file": (
                            BytesIO(
                                b"transaction_id,account_id,value_datetime_utc,amount_idr\n"
                                b"TX-BAD,ACC-1,not-a-date,invalid\n"
                            ),
                            "bad-rows.csv",
                        )
                    },
                    content_type="multipart/form-data",
                    headers=self.auth_headers,
                )
                payload = response.get_json()
                quarantine_exists = (
                    Path(staging_dir) / payload["dataset"]["quarantine_filename"]
                ).exists()

        self.assertEqual(response.status_code, 422)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["dataset"]["processing_status"], "QUARANTINED")
        self.assertEqual(payload["dataset"]["quarantined_rows"], 1)
        self.assertTrue(quarantine_exists)
        scorer.assert_not_called()
        write_registry.assert_called_once()

    def test_entity_resolution_matches_exact_email_but_not_name_alone(self):
        token = create_access_token({
            "user_id": "analyst-1",
            "email": "analyst@example.test",
            "role": "analyst",
        })
        class FakeCursor:
            rowcount = 2

            def execute(self, query, _params=None):
                self.query = query

        cursor = FakeCursor()

        @contextmanager
        def fake_db_cursor(commit=False):
            _ = commit
            yield cursor

        with patch("backend.utils.db.get_db_cursor", side_effect=fake_db_cursor):
            response = self.client.post(
                "/api/entities/resolve",
                json={
                    "customers": [
                        {"customer_id": "C-1", "full_name": "Ayu Putri", "email": "AYU@example.test"},
                        {"customer_id": "C-2", "full_name": "Ayu Putri", "email": "ayu@example.test"},
                        {"customer_id": "C-3", "full_name": "Ayu Putri"},
                    ]
                },
                headers={"Authorization": f"Bearer {token}"},
            )

        payload = response.get_json()
        entities = payload["entities"]
        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload["demo_only"])
        self.assertEqual(payload["matched_records"], 2)
        self.assertEqual(entities[0]["resolved_entity_id"], entities[1]["resolved_entity_id"])
        self.assertNotEqual(entities[0]["resolved_entity_id"], entities[2]["resolved_entity_id"])
        self.assertEqual(entities[2]["resolution_status"], "UNIQUE")
        self.assertEqual(payload["updated_customer_records"], 2)
        self.assertIn("UPDATE public.customers", cursor.query)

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
            response = self.client.get("/api/datasets/history", headers=self.auth_headers)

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
            response = self.client.get("/api/datasets/history", headers=self.auth_headers)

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
                    headers=self.auth_headers,
                )

        payload = response.get_json()
        self.assertEqual(response.status_code, 201)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["upload_type"], "DUAL")
        self.assertEqual(payload["total_transactions"], 5)
        aml_score.assert_called_once()
        self.assertFalse(aml_score.call_args.kwargs["persist"])
        fraud_score.assert_called_once()

    def test_unified_upload_scores_valid_rows_and_quarantines_invalid_rows(self):
        uploaded_csv = (
            b"transaction_id,account_id,value_datetime_utc,amount_idr,merchant_id\n"
            b"TX-VALID,ACC-1,2026-11-30T10:00:00Z,100,MER-1\n"
            b"TX-INVALID,ACC-1,not-a-date,invalid,MER-1\n"
        )
        scored = pd.DataFrame({
            "transaction_id": ["TX-VALID"],
            "account_id": ["ACC-1"],
            "merchant_id": ["MER-1"],
            "amount_idr": [100],
            "channel": ["MOBILE_APP"],
            "risk_score": [0.2],
            "risk_level": ["LOW"],
            "prediction": ["NORMAL"],
        })
        stats = {"total_rows": 1, "predicted_suspicious": 0}
        fraud_result = {
            "ok": True,
            "total_transactions": 1,
            "predicted_suspicious": 0,
            "fraud_alerts_created": 0,
            "sample_transactions": [],
        }
        with tempfile.TemporaryDirectory() as staging_dir:
            with patch("backend.routes.dataset_routes.STAGING_DIR", Path(staging_dir)), \
                    patch("backend.routes.dataset_routes.score_and_integrate_dataset", return_value=(scored, stats)) as aml_score, \
                    patch("backend.fraud.processor.execute_fraud_pipeline", return_value=fraud_result) as fraud_score, \
                    patch("backend.routes.dataset_routes.persist_scored_upload"), \
                    patch("backend.routes.dataset_routes._persist_aml_predictions", return_value=0), \
                    patch("backend.routes.dataset_routes._persist_quarantine_rows") as persist_quarantine, \
                    patch("backend.routes.dataset_routes.read_registry", return_value=[]), \
                    patch("backend.routes.dataset_routes.write_registry"):
                response = self.client.post(
                    "/api/datasets/unified-upload",
                    data={
                        "files": (BytesIO(uploaded_csv), "mixed-validity.csv"),
                        "dataset_name": "Mixed Validity Demo",
                    },
                    content_type="multipart/form-data",
                    headers=self.auth_headers,
                )

        payload = response.get_json()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(payload["overall_status"], "PARTIAL")
        self.assertEqual(payload["accepted_rows"], 1)
        self.assertEqual(payload["quarantined_rows"], 1)
        self.assertEqual(payload["quality_summary"]["invalid_datetime"], 1)
        self.assertEqual(aml_score.call_args.args[0]["transaction_id"].tolist(), ["TX-VALID"])
        self.assertEqual(
            fraud_score.call_args.kwargs["frames"]["transaction"]["transaction_id"].tolist(),
            ["TX-VALID"],
        )
        persist_quarantine.assert_called_once()
        self.assertTrue(persist_quarantine.call_args.kwargs["batch_exists"])

    def test_unified_upload_persists_batch_when_every_transaction_is_quarantined(self):
        uploaded_csv = (
            b"transaction_id,account_id,value_datetime_utc,amount_idr\n"
            b"TX-INVALID,ACC-1,not-a-date,invalid\n"
        )
        with tempfile.TemporaryDirectory() as staging_dir:
            with patch("backend.routes.dataset_routes.STAGING_DIR", Path(staging_dir)), \
                    patch("backend.routes.dataset_routes._persist_quarantine_rows") as persist_quarantine, \
                    patch("backend.routes.dataset_routes.read_registry", return_value=[]), \
                    patch("backend.routes.dataset_routes.write_registry"):
                response = self.client.post(
                    "/api/datasets/unified-upload",
                    data={"files": (BytesIO(uploaded_csv), "all-invalid.csv")},
                    content_type="multipart/form-data",
                    headers=self.auth_headers,
                )

        payload = response.get_json()
        self.assertEqual(response.status_code, 422)
        self.assertEqual(payload["overall_status"], "QUARANTINED")
        self.assertEqual(payload["accepted_rows"], 0)
        self.assertEqual(payload["quarantined_rows"], 1)
        self.assertFalse(persist_quarantine.call_args.kwargs["batch_exists"])

    def test_unified_upload_rejects_disabled_processing(self):
        response = self.client.post(
            "/api/datasets/unified-upload",
            data={"auto_process": "false"},
            content_type="multipart/form-data",
            headers=self.auth_headers,
        )

        payload = response.get_json()
        self.assertEqual(response.status_code, 400)
        self.assertIn("harus dijalankan", payload["error"])

    def test_close_dataset_only_allows_admin_and_supervisor(self):
        queries = []

        @contextmanager
        def cursor(commit=False):
            _ = commit

            class FakeCursor:
                _row = None

                def execute(self, query, params=None):
                    queries.append((query, params))
                    if "FROM upload_batches" in query:
                        self._row = {
                            "batch_id": "FCIP-BATCH-1",
                            "dataset_name": "Demo Batch",
                            "upload_type": "DUAL",
                        }
                    else:
                        self._row = None

                def fetchone(self):
                    return self._row

            yield FakeCursor()

        unauth = self.client.post("/api/datasets/FCIP-BATCH-1/close")
        self.assertEqual(unauth.status_code, 401)

        with patch("backend.config.settings.MYSQL_AVAILABLE", True), \
                patch("backend.utils.db.get_db_cursor", side_effect=cursor):
            for blocked_role in ("analyst", "investigator", "auditor"):
                token = create_access_token({
                    "user_id": f"USR-{blocked_role.upper()}",
                    "email": f"{blocked_role}@fcip.id",
                    "role": blocked_role,
                    "name": blocked_role.title(),
                })
                resp = self.client.post(
                    "/api/datasets/FCIP-BATCH-1/close",
                    headers={"Authorization": f"Bearer {token}"},
                )
                self.assertEqual(resp.status_code, 403, f"Expected 403 for {blocked_role}")

            self.assertFalse(any("UPDATE upload_batches" in q for q, _ in queries))

            for allowed_role in ("admin", "supervisor"):
                token = create_access_token({
                    "user_id": f"USR-{allowed_role.upper()}",
                    "email": f"{allowed_role}@fcip.id",
                    "role": allowed_role,
                    "name": allowed_role.title(),
                })
                resp = self.client.post(
                    "/api/datasets/FCIP-BATCH-1/close",
                    headers={"Authorization": f"Bearer {token}"},
                )
                self.assertEqual(resp.status_code, 200, f"Expected 200 for {allowed_role}")
                self.assertEqual(resp.get_json()["status"], "CLOSED")

        self.assertEqual(sum(1 for q, _ in queries if "UPDATE upload_batches" in q), 2)
        self.assertEqual(sum(1 for q, _ in queries if "INSERT INTO audit_logs" in q), 2)


if __name__ == "__main__":
    unittest.main()
