"""Tests for authenticated alert and case actions."""
from __future__ import annotations

import sys
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app import app
from backend.services.auth_service import create_access_token


class TestDashboardActions:
    def setup_method(self):
        self.client = app.test_client()
        sup_token = create_access_token({"user_id": "sup-1", "email": "sup@fcip.id", "role": "supervisor"})
        self.sup_headers = {"Authorization": f"Bearer {sup_token}"}

    def _db_cursor(self, row, queries):
        @contextmanager
        def cursor(commit=False):
            class FakeCursor:
                def execute(self, query, params=None):
                    queries.append((query, params))

                def fetchone(self):
                    return row

            yield FakeCursor()

        return cursor

    def _patch_action_dependencies(self, row, queries):
        user = {"name": "Test Investigator", "sub": "test@example.com", "role": "investigator"}
        return (
            patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True),
            patch(
                "backend.routes.dashboard_routes.get_db_cursor",
                side_effect=self._db_cursor(row, queries),
            ),
            patch("backend.routes.dashboard_routes.get_current_user", return_value=user),
            patch("backend.services.auth_service.get_current_user", return_value=user),
            patch("backend.routes.dashboard_routes.record_audit_log"),
        )

    def _case_creation_cursor(self, alert, existing_case, queries):
        @contextmanager
        def cursor(commit=False):
            class FakeCursor:
                result = None

                def execute(self, query, params=None):
                    queries.append((query, params))
                    if "FROM alerts al" in query:
                        self.result = alert
                    elif "SELECT case_id FROM investigations WHERE alert_id" in query:
                        self.result = existing_case
                    else:
                        self.result = None

                def fetchone(self):
                    return self.result

            yield FakeCursor()

        return cursor

    def test_case_partial_update_preserves_unprovided_fields(self):
        existing = {
            "case_id": "CASE-1",
            "status": "OPEN",
            "assignee": "Existing Investigator",
            "disposition": "Under Review",
            "notes": "Existing notes",
        }
        queries = []
        patches = self._patch_action_dependencies(existing, queries)
        with patches[0], patches[1], patches[2], patches[3], patches[4]:
            response = self.client.post(
                "/api/cases/CASE-1/update",
                json={"status": "ESCALATED"},
                headers={"Authorization": "Bearer test-token"},
            )

        assert response.status_code == 200
        assert queries[-1][1] == (
            "ESCALATED", "Existing Investigator", "Under Review", "Existing notes", "CASE-1"
        )

    def test_case_list_serializes_risk_score_and_updated_timestamp(self):
        case = {
            "case_id": "CASE-1",
            "subject": "Test Customer",
            "exposure": Decimal("125000.00"),
            "risk_score": Decimal("65.00"),
            "created_at": datetime(2026, 11, 30, 12, 0, 0),
            "updated_at": datetime(2026, 11, 30, 12, 30, 0),
        }

        @contextmanager
        def cursor(commit=False):
            class FakeCursor:
                def execute(self, query, params=None):
                    pass

                def fetchall(self):
                    return [case]

            yield FakeCursor()

        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), patch(
            "backend.routes.dashboard_routes.get_db_cursor", side_effect=cursor
        ):
            response = self.client.get("/api/cases", headers=self.sup_headers)

        assert response.status_code == 200
        payload = response.get_json()["cases"][0]
        assert payload["risk_score"] == 65.0
        assert payload["updated_at"] == "2026-11-30 12:30:00"

    def test_create_case_from_alert_links_highest_risk_alert(self):
        alert = {
            "alert_id": "FRD-ALERT-1",
            "account_id": "ACC-1",
            "alert_type": "FRAUD",
            "detection_type": "FRAUD",
            "risk_score": 65.0,
            "risk_level": "HIGH",
            "amount_idr": 125000,
            "assignee": "Unassigned",
            "sla": "2h 15m",
            "reason": "High-value transfer",
            "subject": "Test Customer",
        }
        queries = []
        cursor = self._case_creation_cursor(alert, None, queries)
        user = {"name": "Test Investigator", "sub": "test@example.com", "role": "investigator"}
        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), \
                patch("backend.routes.dashboard_routes.get_db_cursor", side_effect=cursor), \
                patch("backend.routes.dashboard_routes.get_current_user", return_value=user), \
                patch("backend.services.auth_service.get_current_user", return_value=user), \
                patch("backend.routes.dashboard_routes.record_audit_log"):
            response = self.client.post(
                "/api/cases",
                json={"account_id": "ACC-1", "upload_id": "BATCH-1", "alert_type": "FRAUD"},
                headers={"Authorization": "Bearer test-token"},
            )

        payload = response.get_json()
        assert response.status_code == 201
        assert payload["ok"] is True
        assert payload["alert_id"] == "FRD-ALERT-1"
        insert_params = next(params for query, params in queries if "INSERT INTO investigations" in query)
        assert insert_params[2:6] == (125000.0, "FRAUD", "HIGH", 65.0)
        assert insert_params[-2:] == ("FRD-ALERT-1", "ACC-1")
        alert_select_sql = next(query for query, _ in queries if "FROM alerts al" in query)
        assert "FOR UPDATE OF al" in alert_select_sql

    def test_create_case_rejects_duplicate_alert_case(self):
        alert = {
            "alert_id": "FRD-ALERT-1",
            "account_id": "ACC-1",
            "alert_type": "FRAUD",
            "risk_score": 65.0,
            "risk_level": "HIGH",
            "amount_idr": 125000,
            "subject": "Test Customer",
        }
        queries = []
        cursor = self._case_creation_cursor(alert, {"case_id": "CASE-EXISTING"}, queries)
        user = {"name": "Test Investigator", "sub": "test@example.com", "role": "investigator"}
        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), \
                patch("backend.routes.dashboard_routes.get_db_cursor", side_effect=cursor), \
                patch("backend.routes.dashboard_routes.get_current_user", return_value=user), \
                patch("backend.services.auth_service.get_current_user", return_value=user):
            response = self.client.post(
                "/api/cases",
                json={"account_id": "ACC-1", "alert_type": "FRAUD"},
                headers={"Authorization": "Bearer test-token"},
            )

        assert response.status_code == 409
        assert response.get_json()["case_id"] == "CASE-EXISTING"
        assert not any("INSERT INTO investigations" in query for query, _ in queries)

    def test_alert_status_update_persists_status(self):
        queries = []
        patches = self._patch_action_dependencies({"alert_id": "ALERT-1"}, queries)
        with patches[0], patches[1], patches[2], patches[3], patches[4]:
            response = self.client.post(
                "/api/alerts/ALERT-1/status",
                json={"status": "UNDER INVESTIGATION"},
                headers={"Authorization": "Bearer test-token"},
            )

        assert response.status_code == 200
        assert queries[-1][1] == ("UNDER INVESTIGATION", "ALERT-1")

    def test_account_detail_fallback_does_not_query_nonexistent_tx_customer_id(self):
        queries = []

        @contextmanager
        def cursor(commit=False):
            _ = commit

            class FakeCursor:
                def __init__(self):
                    self.rows = []

                def execute(self, query, params=None):
                    queries.append((query, params))
                    if "FROM accounts a" in query:
                        self.rows = []
                    elif "SELECT entity_id FROM transactions" in query:
                        self.rows = [{"entity_id": "ENT-123"}]
                    elif "SELECT COUNT(*) AS total_tx" in query:
                        self.rows = [{
                            "total_tx": 1,
                            "total_amount": Decimal("500000"),
                            "total_in_amount": Decimal("0"),
                            "total_out_amount": Decimal("500000"),
                            "in_count": 0,
                            "out_count": 1,
                        }]
                    elif "FROM transactions t" in query:
                        self.rows = [{
                            "transaction_id": "TX-1",
                            "direction": "OUT",
                            "amount_idr": Decimal("500000"),
                            "currency_original": "IDR",
                            "channel": "MOBILE_APP",
                            "transaction_type": "TRANSFER",
                            "value_datetime_utc": datetime(2026, 12, 7, 10, 0, 0),
                            "status_from_source": "SUCCESS",
                            "synthetic_pattern": "BATCH_UPLOAD",
                            "scenario_label": "SUSPICIOUS",
                            "prediction": "SUSPICIOUS",
                            "risk_score": Decimal("88.5"),
                            "fraud_prediction": "NORMAL",
                            "fraud_risk_score": Decimal("10"),
                            "aml_prediction": "SUSPICIOUS",
                            "aml_risk_score": Decimal("88.5"),
                        }]
                    elif "FROM transactions" in query:
                        self.rows = [{
                            "transaction_id": "TX-1",
                            "value_datetime_utc": date(2026, 12, 7),
                            "direction": "OUT",
                            "amount_idr": Decimal("500000"),
                        }]
                    elif "FROM investigations" in query:
                        self.rows = [{
                            "case_id": "CASE-LEGACY-1",
                            "alert_id": "ALR-1",
                            "account_id": "ACC-MISSING",
                            "subject": "Legacy Case",
                            "exposure": Decimal("500000"),
                            "case_type": "FRAUD",
                            "risk": "HIGH",
                            "risk_score": Decimal("85"),
                            "status": "OPEN",
                            "assignee": "Unassigned",
                            "sla": "24h left",
                            "notes": "",
                            "disposition": "Pending Investigation",
                            "created_at": datetime(2026, 12, 7, 10, 0, 0),
                            "updated_at": datetime(2026, 12, 7, 10, 5, 0),
                        }]
                    else:
                        self.rows = []

                def fetchone(self):
                    return self.rows[0] if self.rows else None

                def fetchall(self):
                    return self.rows

            yield FakeCursor()

        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), patch(
            "backend.routes.dashboard_routes.get_db_cursor", side_effect=cursor
        ):
            response = self.client.get("/api/accounts/ACC-MISSING/detail", headers=self.sup_headers)

        assert response.status_code == 200
        payload = response.get_json()
        assert payload["ok"] is True
        assert payload["account"]["customer_id"] == "ENT-123"
        assert payload["existing_cases"][0]["detection_type"] == "FRAUD"
        assert payload["existing_cases"][0]["priority"] == "HIGH"
        assert not any("SELECT customer_id FROM transactions" in q for q, _ in queries)
        assert not any("detection_type" in q and "FROM investigations" in q for q, _ in queries)

    def test_workspace_badges_endpoint_returns_live_counts(self):
        @contextmanager
        def cursor(commit=False):
            _ = commit

            class FakeCursor:
                def __init__(self):
                    self.row = {"cnt": 0}

                def execute(self, query, params=None):
                    _ = params
                    if "FROM alerts" in query:
                        self.row = {"cnt": 18}
                    elif "FROM investigations" in query:
                        self.row = {"cnt": 1}
                    elif "FROM users" in query:
                        self.row = {"cnt": 2}
                    else:
                        self.row = {"cnt": 0}

                def fetchone(self):
                    return self.row

            yield FakeCursor()

        admin_user = {"name": "Administrator FCIP", "sub": "USR-ADM-001", "role": "admin"}
        analyst_user = {"name": "Analyst User", "sub": "USR-ANA-001", "role": "analyst"}

        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), \
                patch("backend.routes.dashboard_routes.get_db_cursor", side_effect=cursor), \
                patch("backend.routes.dashboard_routes.get_current_user", return_value=admin_user), \
                patch("backend.services.auth_service.get_current_user", return_value=admin_user):
            admin_resp = self.client.get("/api/workspace/badges", headers={"Authorization": "Bearer test-token"})

        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), \
                patch("backend.routes.dashboard_routes.get_db_cursor", side_effect=cursor), \
                patch("backend.routes.dashboard_routes.get_current_user", return_value=analyst_user), \
                patch("backend.services.auth_service.get_current_user", return_value=analyst_user):
            analyst_resp = self.client.get("/api/workspace/badges", headers={"Authorization": "Bearer test-token"})

        dash_html = self.client.get("/").get_data(as_text=True)

        assert admin_resp.status_code == 200
        assert admin_resp.get_json() == {
            "ok": True,
            "alert_accounts": 18,
            "active_cases": 1,
            "pending_users": 2,
        }
        assert analyst_resp.status_code == 200
        assert analyst_resp.get_json() == {
            "ok": True,
            "alert_accounts": 18,
            "active_cases": 1,
            "pending_users": 0,
        }
        assert 'id="navCaseCount">0</span>' in dash_html
        assert 'id="navAlertCount">0</span>' in dash_html

    def test_analyst_does_not_receive_case_history_in_account_detail(self):
        queries = []

        @contextmanager
        def cursor(commit=False):
            _ = commit

            class FakeCursor:
                def __init__(self):
                    self.rows = []

                def execute(self, query, params=None):
                    queries.append((query, params))
                    if "FROM accounts a" in query:
                        self.rows = [{"account_id": "ACC-1", "customer_id": "CUST-1", "customer_name": "Budi"}]
                    else:
                        self.rows = []

                def fetchone(self):
                    return self.rows[0] if self.rows else None

                def fetchall(self):
                    return self.rows

            yield FakeCursor()

        analyst_user = {"name": "Analyst User", "sub": "USR-ANA-001", "role": "analyst"}
        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), \
                patch("backend.routes.dashboard_routes.get_db_cursor", side_effect=cursor), \
                patch("backend.routes.dashboard_routes.get_current_user", return_value=analyst_user), \
                patch("backend.services.auth_service.get_current_user", return_value=analyst_user):
            resp = self.client.get("/api/accounts/ACC-1/detail", headers={"Authorization": "Bearer test-token"})

        assert resp.status_code == 200
        payload = resp.get_json()
        assert payload["existing_cases"] == []
        assert payload["active_case"] is None
        assert not any("FROM investigations" in q for q, _ in queries)

    def test_analyst_can_create_case_but_cannot_list_case_management(self):
        alert = {
            "alert_id": "AML-ALERT-1",
            "account_id": "ACC-1",
            "alert_type": "AML",
            "detection_type": "AML",
            "risk_score": 82.0,
            "risk_level": "CRITICAL",
            "amount_idr": 5000000,
            "assignee": "Unassigned",
            "sla": "24h left",
            "reason": "Structuring detected",
            "subject": "Test Customer",
        }
        queries = []
        cursor = self._case_creation_cursor(alert, None, queries)
        analyst_user = {"name": "Analyst User", "sub": "USR-ANA-001", "role": "analyst"}
        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), \
                patch("backend.routes.dashboard_routes.get_db_cursor", side_effect=cursor), \
                patch("backend.routes.dashboard_routes.get_current_user", return_value=analyst_user), \
                patch("backend.services.auth_service.get_current_user", return_value=analyst_user), \
                patch("backend.routes.dashboard_routes.record_audit_log"):
            create_resp = self.client.post(
                "/api/cases",
                json={"account_id": "ACC-1", "upload_id": "BATCH-1"},
                headers={"Authorization": "Bearer test-token"},
            )
            list_resp = self.client.get(
                "/api/cases",
                headers={"Authorization": "Bearer test-token"},
            )

        assert create_resp.status_code == 201
        assert create_resp.get_json()["ok"] is True
        assert list_resp.status_code == 403
