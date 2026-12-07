"""Tests for authenticated alert and case actions."""
from __future__ import annotations

import sys
from contextlib import contextmanager
from datetime import datetime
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
            token = create_access_token({"user_id": "test-investigator", "role": "investigator"})
            response = self.client.get(
                "/api/cases",
                headers={"Authorization": f"Bearer {token}"},
            )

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
