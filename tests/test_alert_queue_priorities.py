"""Tests for alert queue priority filtering."""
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


class TestAlertQueuePriorities:
    def setup_method(self):
        self.client = app.test_client()
        self.queries = []
        token = create_access_token({"user_id": "analyst-1", "email": "analyst@fcip.id", "role": "analyst"})
        self.auth_headers = {"Authorization": f"Bearer {token}"}

    def _db_cursor(self, commit=False):
        queries = self.queries

        class FakeCursor:
            result = []

            def execute(self, query, params=None):
                queries.append((query, params))
                if "SELECT user_id, name FROM users" in query:
                    self.result = []
                elif "SELECT COUNT(*) AS total_accounts" in query:
                    self.result = [{"total_accounts": 1}]
                elif "FROM alerts al" in query and "GROUP BY al.account_id" in query:
                    self.result = [{
                        "account_id": "ACC-1",
                        "alert_type": "FRAUD",
                        "priority": "MEDIUM",
                        "total_alerts": 1,
                        "total_critical_alerts": 0,
                        "highest_risk_score": 54.4,
                        "status": "OPEN",
                        "raw_assignee": "Unassigned",
                        "raw_user_id": "NONE",
                        "latest_created_at": None,
                        "upload_batch_id": "BATCH-1",
                    }]
                elif "FROM accounts a" in query:
                    self.result = [{"account_id": "ACC-1", "customer_name": "Test Customer"}]
                elif "FROM alerts" in query and "SUM(amount_idr)" in query:
                    self.result = [{"account_id": "ACC-1", "total_amount": 100}]
                else:
                    self.result = []

            def fetchall(self):
                return self.result

            def fetchone(self):
                return self.result[0]

        @contextmanager
        def cursor_context():
            yield FakeCursor()

        return cursor_context()

    def test_all_priorities_include_noncritical_alerts(self):
        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), patch(
            "backend.routes.dashboard_routes.get_db_cursor", side_effect=self._db_cursor
        ):
            response = self.client.get("/api/alerts/critical-accounts?priority=ALL", headers=self.auth_headers)

        assert response.status_code == 200
        account = response.get_json()["accounts"][0]
        assert account["priority"] == "MEDIUM"
        assert account["total_alerts"] == 1
        assert account["total_critical_alerts"] == 0
        assert any("WHERE 1=1" in query for query, _ in self.queries)
        assert not any(
            "UPPER(al.priority) = %s" in query and params and params[0] == "ALL"
            for query, params in self.queries
        )

    def test_priority_filter_is_applied_and_legacy_default_remains_critical(self):
        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), patch(
            "backend.routes.dashboard_routes.get_db_cursor", side_effect=self._db_cursor
        ):
            response = self.client.get("/api/alerts/critical-accounts?priority=MEDIUM", headers=self.auth_headers)

        assert response.status_code == 200
        assert any(
            "UPPER(al.priority) = %s" in query and params and params[0] == "MEDIUM"
            for query, params in self.queries
        )

        self.queries.clear()
        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), patch(
            "backend.routes.dashboard_routes.get_db_cursor", side_effect=self._db_cursor
        ):
            response = self.client.get("/api/alerts/critical-accounts", headers=self.auth_headers)

        assert response.status_code == 200
        assert any(
            "UPPER(al.priority) = %s" in query and params and params[0] == "CRITICAL"
            for query, params in self.queries
        )

    def test_assignee_filter_is_applied_before_counting_and_pagination(self):
        queries = []

        @contextmanager
        def cursor(commit=False):
            class FakeCursor:
                result = []

                def execute(self, query, params=None):
                    queries.append((query, params))
                    if "SELECT user_id, name FROM users" in query:
                        self.result = [{"user_id": "user-1", "name": "Andi Saputra"}]
                    elif "SELECT COUNT(*) AS total_accounts" in query:
                        self.result = [{"total_accounts": 1}]
                    elif "FROM alerts al" in query and "GROUP BY al.account_id" in query:
                        self.result = [{
                            "account_id": "ACC-1",
                            "alert_type": "FRAUD",
                            "priority": "HIGH",
                            "total_alerts": 1,
                            "total_critical_alerts": 0,
                            "highest_risk_score": 70,
                            "status": "OPEN",
                            "raw_assignee": "Unassigned",
                            "raw_user_id": "user-1",
                            "latest_created_at": None,
                            "upload_batch_id": "BATCH-1",
                        }]
                    elif "FROM accounts a" in query:
                        self.result = [{"account_id": "ACC-1", "customer_name": "Test Customer"}]
                    elif "FROM alerts" in query and "SUM(amount_idr)" in query:
                        self.result = [{"account_id": "ACC-1", "total_amount": 100}]
                    else:
                        self.result = []

                def fetchall(self):
                    return self.result

                def fetchone(self):
                    return self.result[0]

            yield FakeCursor()

        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), patch(
            "backend.routes.dashboard_routes.get_db_cursor", side_effect=cursor
        ):
            response = self.client.get(
                "/api/alerts/critical-accounts?priority=ALL&analyst=Andi%20Saputra&limit=1",
                headers=self.auth_headers,
            )

        assert response.status_code == 200
        payload = response.get_json()
        assert payload["total_accounts"] == 1
        assert payload["accounts"][0]["analyst"] == "Andi Saputra"
        count_query = next(query for query, _ in queries if "SELECT COUNT(*) AS total_accounts" in query)
        assert "HAVING" in count_query
        assert "user-1" in next(params for query, params in queries if "SELECT COUNT(*) AS total_accounts" in query)

    def test_fraud_type_filter_matches_alert_type_or_detection_type(self):
        self.queries.clear()
        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), patch(
            "backend.routes.dashboard_routes.get_db_cursor", side_effect=self._db_cursor
        ):
            response = self.client.get("/api/alerts/critical-accounts?priority=ALL&type=FRAUD", headers=self.auth_headers)

        assert response.status_code == 200
        group_query = next(
            query for query, _ in self.queries
            if "FROM alerts al" in query and "GROUP BY al.account_id" in query and "SELECT COUNT" not in query
        )
        assert "UPPER(al.alert_type) = 'FRAUD'" in group_query
        assert "UPPER(COALESCE(al.detection_type, '')) = 'FRAUD'" in group_query
        assert "HAVING MAX(CASE WHEN UPPER(al.alert_type) = 'FRAUD' OR UPPER(COALESCE(al.detection_type, '')) = 'FRAUD' THEN 1 ELSE 0 END) = 1" in group_query
