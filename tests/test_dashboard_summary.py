"""Tests for batch-scoped dashboard summaries."""
from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app import app
from backend.services.auth_service import create_access_token


class TestDashboardSummary:
    def setup_method(self):
        self.client = app.test_client()
        token = create_access_token({"user_id": "test-admin", "role": "admin"})
        self.headers = {"Authorization": f"Bearer {token}"}

    def _cursor(self, queries, predictions=True):
        @contextmanager
        def cursor(commit=False):
            class FakeCursor:
                current_query = ""

                def execute(self, query, params=None):
                    self.current_query = query
                    queries.append((query, params))

                def fetchone(self):
                    if "AS cnt FROM transactions" in self.current_query:
                        return {"cnt": 2}
                    if "AS total_alerts" in self.current_query:
                        return {
                            "total_alerts": 1,
                            "accounts_with_alerts": 1,
                            "fraud_alerts": 0,
                            "aml_alerts": 1,
                            "aml_open_alerts": 1,
                            "uploaded_count": 0,
                        }
                    if "AS total_predictions" in self.current_query:
                        return {
                            "total_predictions": 2 if predictions else 0,
                            "pred_susp": 1 if predictions else 0,
                            "pred_norm": 1 if predictions else 0,
                            "critical_risk": 1 if predictions else 0,
                            "high_risk": 0,
                            "medium_risk": 1 if predictions else 0,
                            "low_risk": 0,
                            "uploaded_count": 0,
                            "uploaded_susp": 0,
                            "uploaded_norm": 0,
                        }
                    if "FROM upload_batches" in self.current_query:
                        return {
                            "batch_id": "BATCH-1",
                            "dataset_name": "Transactions",
                            "filename": "transactions.csv",
                            "created_at": "2025-01-02 10:00:00",
                            "total_rows": 2,
                        }
                    return None

                def fetchall(self):
                    if "GROUP BY DATE" in self.current_query and predictions:
                        return [{
                            "period_date": "2025-01-02",
                            "flagged_count": 1,
                            "prediction_count": 2,
                        }]
                    return []

            yield FakeCursor()

        return cursor

    def test_summary_returns_batch_scoped_risk_and_trend_data(self):
        queries = []
        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), patch(
            "backend.routes.dashboard_routes.get_db_cursor",
            side_effect=self._cursor(queries),
        ):
            response = self.client.get(
                "/api/dashboard/summary?type=AML&upload_id=BATCH-1",
                headers=self.headers,
            )

        payload = response.get_json()
        assert response.status_code == 200
        assert payload["total_transactions"] == 2
        assert payload["critical_risk"] == 1
        assert payload["medium_risk"] == 1
        assert payload["predictions_available"] is True
        assert payload["trend"] == [{
            "date": "2025-01-02",
            "count": 1,
            "prediction_count": 2,
        }]
        assert all(
            "BATCH-1" in (params or ())
            for query, params in queries
            if "transactions" in query.lower() or "upload_batch_id" in query
        )

    def test_summary_marks_missing_predictions_without_inventing_counts(self):
        queries = []
        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), patch(
            "backend.routes.dashboard_routes.get_db_cursor",
            side_effect=self._cursor(queries, predictions=False),
        ):
            response = self.client.get(
                "/api/dashboard/summary?type=AML&upload_id=BATCH-1",
                headers=self.headers,
            )

        payload = response.get_json()
        assert response.status_code == 200
        assert payload["total_transactions"] == 2
        assert payload["predictions_available"] is False
        assert payload["total_predictions"] == 0
        assert payload["critical_risk"] == 0
        assert payload["high_risk"] == 0
        assert payload["medium_risk"] == 0
        assert payload["low_risk"] == 0

    def test_csv_fallback_without_prediction_columns_returns_zero_tiers(self):
        frame = pd.DataFrame({
            "account_id": ["ACCOUNT-1"],
            "value_datetime_utc": ["2025-01-02"],
        })
        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", False), patch(
            "backend.routes.dashboard_routes.load_scored",
            return_value=frame,
        ), patch("backend.routes.dashboard_routes.read_registry", return_value=[]):
            response = self.client.get("/api/dashboard/summary", headers=self.headers)

        payload = response.get_json()
        assert response.status_code == 200
        assert payload["predictions_available"] is False
        assert payload["total_predictions"] == 0
        assert payload["predicted_suspicious"] == 0
        assert payload["predicted_normal"] == 0
        assert payload["critical_risk"] == 0
        assert payload["high_risk"] == 0
        assert payload["medium_risk"] == 0
        assert payload["low_risk"] == 0
        assert payload["trend"] == [{
            "date": "2025-01-02",
            "count": 0,
            "prediction_count": 0,
        }]

    def test_account_detail_fallback_does_not_query_customer_id_from_transactions(self):
        queries = []

        @contextmanager
        def cursor(commit=False):
            class FakeCursor:
                current_query = ""

                def execute(self, query, params=None):
                    self.current_query = query
                    queries.append(query)

                def fetchone(self):
                    if "COUNT(*) AS total_tx" in self.current_query:
                        return {
                            "total_tx": 0,
                            "total_amount": 0,
                            "total_in_amount": 0,
                            "total_out_amount": 0,
                            "in_count": 0,
                            "out_count": 0,
                        }
                    return None

                def fetchall(self):
                    return []

            yield FakeCursor()

        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), patch(
            "backend.routes.dashboard_routes.get_db_cursor",
            side_effect=cursor,
        ):
            response = self.client.get(
                "/api/accounts/ACC-WLT-007/detail",
                headers=self.headers,
            )

        payload = response.get_json()
        assert response.status_code == 200
        assert payload["account"]["customer_id"] == "CUST-007"
        assert not any("customer_id FROM transactions" in query for query in queries)
