"""Regression tests for reporting scope and CSV exports."""
from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app import app
from backend.services.auth_service import create_access_token


class TestReporting:
    def setup_method(self):
        self.client = app.test_client()
        token = create_access_token({"user_id": "test-admin", "role": "admin"})
        self.headers = {"Authorization": f"Bearer {token}"}

    def test_stats_apply_type_risk_and_date_scope(self):
        queries = []

        @contextmanager
        def cursor(commit=False):
            class FakeCursor:
                query = ""

                def execute(self, query, params=None):
                    self.query = query
                    queries.append((query, params))

                def fetchone(self):
                    if "COUNT(DISTINCT al.transaction_id)" in self.query:
                        return {"total_transactions": 2}
                    if "fraud_open_alerts" in self.query:
                        return {
                            "total_alerts": 3,
                            "fraud_open_alerts": 1,
                            "fraud_alerts": 3,
                            "aml_alerts": 0,
                        }
                    if "total_risk_exposure" in self.query:
                        return {"total_risk_exposure": 2500}
                    if "AS critical" in self.query:
                        return {"critical": 0, "high": 0, "medium": 0, "low": 0}
                    if "AS total_cases" in self.query:
                        return {
                            "total_cases": 0,
                            "active_cases": 0,
                            "closed_cases": 0,
                            "cases_with_str_sar_disposition": 0,
                        }
                    raise AssertionError(f"Unexpected reporting query: {self.query}")

                def fetchall(self):
                    if "account_transactions" in self.query:
                        return [{"account_id": "ACC-1", "alert_count": 3, "total_amount": 2500, "max_risk": 70}]
                    if "LIMIT 10" in self.query:
                        return [{"pattern": "CARD_TEST", "count": 3}]
                    if "LIMIT 8" in self.query:
                        return []
                    raise AssertionError(f"Unexpected reporting query: {self.query}")

            yield FakeCursor()

        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), patch(
            "backend.routes.dashboard_routes.get_db_cursor", side_effect=cursor
        ):
            response = self.client.get(
                "/api/reporting/stats?type=fraud&risk=high&window=7d",
                headers=self.headers,
            )

        assert response.status_code == 200, response.get_json()
        payload = response.get_json()
        assert payload["scope"] == {"type": "fraud", "risk": "high", "window": "7d", "batch_id": None}
        assert payload["executive"]["total_transactions"] == 2
        assert payload["executive"]["total_alerts"] == 3
        assert payload["fraud"]["open_alerts"] == 1
        assert payload["fraud"]["top_accounts"][0]["max_risk"] == 70.0
        assert payload["investigation"]["sla_compliance_rate"] == "N/A"

        transaction_query = next(query for query, _ in queries if "COUNT(DISTINCT al.transaction_id)" in query)
        assert "UPPER(al.alert_type) = 'FRAUD'" in transaction_query
        assert "COALESCE(al.risk_score, 0) >= 60" in transaction_query
        assert "COALESCE(al.risk_score, 0) < 80" in transaction_query
        assert "al.created_at >= NOW() - INTERVAL 7 DAY" in transaction_query

    def test_cases_export_honors_risk_and_date_filters(self):
        queries = []
        case = {
            "case_id": "CASE-1",
            "alert_id": "ALERT-1",
            "account_id": "ACC-1",
            "subject": "Test Customer",
            "case_type": "Fraud",
            "exposure": "2500.00",
            "risk_level": "HIGH",
            "risk_score": "70.00",
            "status": "OPEN",
            "assignee": "Investigator",
            "sla": "24h left",
            "disposition": "Under Review",
            "notes": "Review transaction, then escalate",
            "created_at": "2026-11-30 12:00:00",
            "updated_at": "2026-11-30 12:00:00",
            "upload_batch_id": "BATCH-1",
            "dataset_name": "FCIP Test",
        }

        @contextmanager
        def cursor(commit=False):
            class FakeCursor:
                def execute(self, query, params=None):
                    queries.append((query, params))

                def fetchall(self):
                    return [case]

            yield FakeCursor()

        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), patch(
            "backend.routes.dashboard_routes.get_db_cursor", side_effect=cursor
        ):
            response = self.client.get(
                "/api/reporting/export?type=cases&risk=high&window=30d",
                headers=self.headers,
            )

        assert response.status_code == 200
        assert response.mimetype == "text/csv"
        assert "fcip_cases_high_30d_report.csv" in response.headers["Content-Disposition"]
        csv_body = response.get_data(as_text=True)
        assert "case_id,alert_id,account_id" in csv_body
        assert "CASE-1" in csv_body
        assert '"Review transaction, then escalate"' in csv_body

        query = queries[0][0]
        assert "FROM investigations i" in query
        assert "COALESCE(i.risk_score, CASE" in query
        assert "i.created_at >= NOW() - INTERVAL 30 DAY" in query

    def test_aml_export_uses_latest_batch_and_numeric_risk_band(self):
        queries = []

        @contextmanager
        def cursor(commit=False):
            class FakeCursor:
                result = None

                def execute(self, query, params=None):
                    queries.append((query, params))
                    self.result = {"batch_id": "BATCH-AML"} if "SELECT batch_id" in query else None

                def fetchone(self):
                    return self.result

                def fetchall(self):
                    return []

            yield FakeCursor()

        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), patch(
            "backend.routes.dashboard_routes.get_db_cursor", side_effect=cursor
        ):
            response = self.client.get(
                "/api/reporting/export?type=aml&risk=low&window=current_batch",
                headers=self.headers,
            )

        assert response.status_code == 200
        query, params = queries[-1]
        assert "(UPPER(al.alert_type) = 'AML' OR UPPER(al.detection_type) = 'AML')" in query
        assert "COALESCE(al.risk_score, 0) < 30" in query
        assert "al.upload_batch_id = %s" in query
        assert params == ["BATCH-AML"]

    def test_invalid_report_filters_return_bad_request(self):
        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), patch(
            "backend.routes.dashboard_routes.get_db_cursor"
        ) as get_cursor:
            stats = self.client.get(
                "/api/reporting/stats?type=unknown",
                headers=self.headers,
            )
            export = self.client.get(
                "/api/reporting/export?window=90d",
                headers=self.headers,
            )

        assert stats.status_code == 400
        assert export.status_code == 400
        get_cursor.assert_not_called()
