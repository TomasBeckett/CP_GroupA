"""Tests for role-based API access boundaries."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app import app
from backend.services.auth_service import create_access_token


class TestRbacPermissions:
    def setup_method(self):
        self.client = app.test_client()

    def headers_for(self, role):
        token = create_access_token({"user_id": f"test-{role}", "role": role})
        return {"Authorization": f"Bearer {token}"}

    def test_dashboard_api_requires_authentication(self):
        response = self.client.get("/api/dashboard/summary")

        assert response.status_code == 401

    def test_analyst_can_read_dashboard_but_not_cases_reporting_or_upload(self):
        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", False), \
                patch("backend.routes.dashboard_routes.load_scored", return_value=pd.DataFrame(
                    columns=["account_id", "value_datetime_utc"]
                )), \
                patch("backend.routes.dashboard_routes.read_registry", return_value=[]):
            dashboard = self.client.get(
                "/api/dashboard/summary",
                headers=self.headers_for("analyst"),
            )

        assert dashboard.status_code == 200
        assert self.client.get(
            "/api/cases",
            headers=self.headers_for("analyst"),
        ).status_code == 403
        assert self.client.get(
            "/api/reporting/stats",
            headers=self.headers_for("analyst"),
        ).status_code == 403
        assert self.client.post(
            "/api/datasets/detect",
            headers=self.headers_for("analyst"),
        ).status_code == 403
        assert self.client.post(
            "/api/cases",
            json={"account_id": "ACC-1"},
            headers=self.headers_for("analyst"),
        ).status_code == 403

    def test_supervisor_can_use_data_operations_but_not_governance_audit_logs(self):
        detect = self.client.post(
            "/api/datasets/detect",
            headers=self.headers_for("supervisor"),
        )
        audit_logs = self.client.get(
            "/api/audit-logs",
            headers=self.headers_for("supervisor"),
        )

        assert detect.status_code == 400
        assert audit_logs.status_code == 403

    def test_auditor_can_read_audit_log_but_cannot_mutate(self):
        with patch("backend.routes.auth_routes.MYSQL_AVAILABLE", False):
            audit_logs = self.client.get(
                "/api/audit-logs",
                headers=self.headers_for("auditor"),
            )

        assert audit_logs.status_code == 200
        assert audit_logs.get_json()["logs"] == []
        assert self.client.post(
            "/api/datasets/upload",
            headers=self.headers_for("auditor"),
        ).status_code == 403
        assert self.client.post(
            "/api/alerts/ALERT-1/status",
            json={"status": "CLOSED"},
            headers=self.headers_for("auditor"),
        ).status_code == 403

    def test_investigator_cannot_assign_alert_to_another_user(self):
        response = self.client.post(
            "/api/alerts/ALERT-1/status",
            json={"status": "UNDER INVESTIGATION", "assignee": "Another Investigator"},
            headers=self.headers_for("investigator"),
        )

        assert response.status_code == 403
