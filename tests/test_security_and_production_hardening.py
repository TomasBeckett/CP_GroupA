"""Unit tests verifying security, RBAC, DB history features, pooling, and persistent storage."""
from __future__ import annotations

from contextlib import contextmanager
from io import BytesIO
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

import pandas as pd
from werkzeug.security import generate_password_hash

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app import app
from backend.config import settings
from backend.services.auth_service import create_access_token
import backend.services.dataset_service as dataset_service
from backend.services.training_data import compute_batch_history_features
import backend.utils.db as db_utils


class SecurityAndHardeningTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_secret_key_is_not_static_default_and_login_rejects_backdoor_password(self):
        self.assertNotEqual(settings.SECRET_KEY, "fcip-secret-token-key-2026-indonesia")
        self.assertGreaterEqual(len(settings.SECRET_KEY), 32)

        user_row = {
            "user_id": "USR-1",
            "name": "Admin User",
            "email": "admin@fcip.id",
            "password_hash": generate_password_hash("StrongRealPass!99"),
            "role": "admin",
            "status": "Active",
        }

        @contextmanager
        def cursor(commit=False):
            _ = commit

            class FakeCursor:
                def execute(self, _q, _p=None):
                    pass

                def fetchone(self):
                    return user_row

            yield FakeCursor()

        with patch("backend.routes.auth_routes.MYSQL_AVAILABLE", True), \
                patch("backend.routes.auth_routes.get_db_cursor", side_effect=cursor):
            bad_resp = self.client.post(
                "/api/auth/login",
                json={"email": "admin@fcip.id", "password": "Password123!"},
            )
            good_resp = self.client.post(
                "/api/auth/login",
                json={"email": "admin@fcip.id", "password": "StrongRealPass!99"},
            )

        self.assertEqual(bad_resp.status_code, 401)
        self.assertEqual(good_resp.status_code, 200)
        self.assertTrue(good_resp.get_json()["ok"])

    def test_public_registration_rejects_admin_role(self):
        resp = self.client.post(
            "/api/auth/register",
            json={
                "full_name": "Evil Admin",
                "email": "evil@fcip.id",
                "password": "StrongPassword!123",
                "requested_role": "admin",
            },
        )
        self.assertEqual(resp.status_code, 400)

    def test_protected_endpoints_require_authentication_and_roles(self):
        unauth_gets = [
            "/api/summary",
            "/api/alerts",
            "/api/cases",
            "/api/reporting/stats",
            "/api/reporting/export",
            "/api/datasets",
            "/api/datasets/history",
            "/api/fraud/batches",
            "/api/model-metrics",
            "/api/fraud-metrics",
        ]
        for path in unauth_gets:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 401, f"Expected 401 for GET {path}")

        for path in ("/api/datasets/detect", "/api/datasets/unified-upload", "/api/predict", "/api/predict/fraud"):
            resp = self.client.post(path, json={})
            self.assertEqual(resp.status_code, 401, f"Expected 401 for POST {path}")

        auditor_token = create_access_token({"user_id": "aud-1", "email": "aud@fcip.id", "role": "auditor"})
        analyst_token = create_access_token({"user_id": "ana-1", "email": "ana@fcip.id", "role": "analyst"})

        self.assertEqual(
            self.client.get("/api/reporting/stats", headers={"Authorization": f"Bearer {analyst_token}"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.get("/api/cases", headers={"Authorization": f"Bearer {analyst_token}"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/predict",
                json={"transaction": {}},
                headers={"Authorization": f"Bearer {auditor_token}"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/datasets/detect",
                data={"files": (BytesIO(b"a,b\n1,2\n"), "test.csv")},
                content_type="multipart/form-data",
                headers={"Authorization": f"Bearer {auditor_token}"},
            ).status_code,
            403,
        )

    def test_compute_batch_history_features_combines_db_and_batch_history(self):
        class FakeCursor:
            def execute(self, _q, _p=None):
                pass

            def fetchall(self):
                return [
                    {
                        "transaction_id": "TX-DB-1",
                        "account_id": "ACC-1",
                        "amount_idr": 1_000_000.0,
                        "direction": "OUT",
                        "value_datetime_utc": "2026-12-01T09:30:00Z",
                    }
                ]

        batch = pd.DataFrame([
            {
                "transaction_id": "TX-BATCH-1",
                "account_id": "ACC-1",
                "amount_idr": 500_000.0,
                "direction": "IN",
                "value_datetime_utc": "2026-12-01T10:00:00Z",
            },
            {
                "transaction_id": "TX-BATCH-2",
                "account_id": "ACC-1",
                "amount_idr": 250_000.0,
                "direction": "OUT",
                "value_datetime_utc": "2026-12-01T10:15:00Z",
            },
        ])

        enriched = compute_batch_history_features(batch, cur=FakeCursor())

        self.assertEqual(enriched.loc[0, "prior_tx_count_1h"], 1.0)
        self.assertEqual(enriched.loc[0, "prior_out_amount_idr_24h"], 1_000_000.0)
        self.assertEqual(enriched.loc[0, "minutes_since_previous_tx"], 30.0)
        self.assertEqual(enriched.loc[1, "prior_tx_count_1h"], 2.0)
        self.assertEqual(enriched.loc[1, "prior_amount_idr_1h"], 1_500_000.0)
        self.assertEqual(enriched.loc[1, "prior_in_amount_idr_24h"], 500_000.0)
        self.assertEqual(enriched.loc[1, "minutes_since_previous_tx"], 15.0)

    def test_db_connection_pool_reuses_connections(self):
        db_utils.close_db_pool()
        created_conns = []

        class FakePooledConn:
            closed = 0

            def __init__(self):
                self.commits = 0
                self.rollbacks = 0
                self.closed_calls = 0

            def cursor(self):
                class Cur:
                    def __enter__(self_inner):
                        return self_inner

                    def __exit__(self_inner, *_args):
                        return False

                    def execute(self_inner, _sql, _params=None):
                        pass

                    def fetchone(self_inner):
                        return {"ok": 1}

                return Cur()

            def commit(self):
                self.commits += 1

            def rollback(self):
                self.rollbacks += 1

            def close(self):
                self.closed = 1
                self.closed_calls += 1

        def fake_raw(include_db=True):
            _ = include_db
            conn = FakePooledConn()
            created_conns.append(conn)
            return conn

        with patch.object(db_utils, "get_raw_connection", fake_raw), \
                patch.object(db_utils, "_DEFAULT_GET_RAW_CONNECTION", fake_raw):
            with db_utils.get_db_cursor(commit=False) as cur:
                cur.execute("SELECT 1")
            with db_utils.get_db_cursor(commit=True) as cur:
                cur.execute("SELECT 2")

        self.assertEqual(len(created_conns), 1)
        self.assertEqual(created_conns[0].rollbacks, 1)
        self.assertEqual(created_conns[0].commits, 1)
        db_utils.close_db_pool()

    def test_read_registry_reads_persistent_upload_batches_from_db(self):
        @contextmanager
        def fake_cursor(commit=False):
            _ = commit

            class FakeCursor:
                def execute(self, _sql, _params=None):
                    pass

                def fetchall(self):
                    return [{
                        "batch_id": "FCIP-DB-1",
                        "filename": "tx.csv",
                        "dataset_name": "Persistent Batch",
                        "total_rows": 250,
                        "status": "COMPLETED",
                        "upload_type": "DUAL",
                        "user_id": "usr_admin",
                        "files_summary": '["a.csv","b.csv","c.csv","d.csv","e.csv"]',
                        "created_at": "2026-12-09T10:00:00+00:00",
                        "fraud_status": "COMPLETED",
                        "aml_status": "COMPLETED",
                        "overall_status": "COMPLETED",
                        "received_rows": 255,
                        "quarantined_rows": 5,
                        "quarantine_summary": {"invalid_datetime": 5},
                    }]

            yield FakeCursor()

        with patch("backend.config.settings.MYSQL_AVAILABLE", True), \
                patch.object(dataset_service, "get_db_cursor", side_effect=fake_cursor), \
                patch.object(dataset_service, "_read_local_registry", return_value=[]):
            entries = dataset_service.read_registry()

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["dataset_id"], "FCIP-DB-1")
        self.assertEqual(entries[0]["total_files"], 5)
        self.assertEqual(entries[0]["quarantined_rows"], 5)


if __name__ == "__main__":
    unittest.main()
