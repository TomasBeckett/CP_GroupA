"""Tests for case escalation RBAC, supervisor Data Operations access, registration checks, and Assets route."""
from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app import app


class TestRbacEscalationAndAuth:
    def setup_method(self):
        self.client = app.test_client()

    def _case_cursor(self, existing_case, matched_user, queries):
        @contextmanager
        def cursor(commit=False):
            class FakeCursor:
                rowcount = 1
                _result = None
                _rows = []

                def execute(self, query, params=None):
                    queries.append((query, params))
                    if "FROM investigations" in query and "SELECT" in query:
                        self._result = existing_case
                    elif "FROM users" in query and "LOWER(TRIM(name))" in query:
                        self._result = matched_user
                    elif "FROM users" in query and "LIKE '%investigator%'" in query:
                        self._rows = matched_user if isinstance(matched_user, list) else []
                    else:
                        self._result = None

                def fetchone(self):
                    return self._result

                def fetchall(self):
                    return self._rows

            yield FakeCursor()

        return cursor

    def test_investigator_cannot_modify_escalated_case(self):
        existing = {
            "case_id": "CASE-ESC-1",
            "status": "ESCALATED",
            "assignee": "Investigator User",
            "disposition": "Under Review",
            "notes": "Escalated to supervisor",
            "alert_id": "ALR-1",
            "account_id": "ACC-1",
        }
        queries = []
        user = {"name": "Investigator User", "sub": "USR-INV-001", "role": "investigator"}
        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), \
                patch("backend.routes.dashboard_routes.get_db_cursor", side_effect=self._case_cursor(existing, None, queries)), \
                patch("backend.routes.dashboard_routes.get_current_user", return_value=user), \
                patch("backend.services.auth_service.get_current_user", return_value=user):
            resp = self.client.post(
                "/api/cases/CASE-ESC-1/update",
                json={"status": "IN PROGRESS", "notes": "Trying to edit"},
                headers={"Authorization": "Bearer test-token"},
            )
            rel_resp = self.client.post(
                "/api/cases/CASE-ESC-1/release",
                json={"reason": "Trying to release escalated case"},
                headers={"Authorization": "Bearer test-token"},
            )

        assert resp.status_code == 403
        assert rel_resp.status_code == 403
        assert not any("UPDATE investigations" in q for q, _ in queries)

    def test_supervisor_can_reassign_escalated_case_to_investigator_or_unassigned(self):
        existing = {
            "case_id": "CASE-ESC-1",
            "status": "ESCALATED",
            "assignee": "Investigator User",
            "disposition": "Under Review",
            "notes": "Escalated",
            "alert_id": "ALR-1",
            "account_id": "ACC-1",
        }
        queries = []
        sup_user = {"name": "Supervisor User", "sub": "USR-SUP-001", "role": "supervisor"}
        target_inv = {"user_id": "USR-0003"}
        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), \
                patch("backend.routes.dashboard_routes.get_db_cursor", side_effect=self._case_cursor(existing, target_inv, queries)), \
                patch("backend.routes.dashboard_routes.get_current_user", return_value=sup_user), \
                patch("backend.services.auth_service.get_current_user", return_value=sup_user), \
                patch("backend.routes.dashboard_routes.record_audit_log"):
            resp1 = self.client.post(
                "/api/cases/CASE-ESC-1/update",
                json={"status": "IN PROGRESS", "assignee": "Budi Santoso"},
                headers={"Authorization": "Bearer test-token"},
            )
            resp2 = self.client.post(
                "/api/cases/CASE-ESC-1/update",
                json={"status": "OPEN", "assignee": "Unassigned"},
                headers={"Authorization": "Bearer test-token"},
            )

        assert resp1.status_code == 200
        assert resp1.get_json()["assignee"] == "Budi Santoso"
        assert resp2.status_code == 200
        assert resp2.get_json()["assignee"] == "Unassigned"

    def test_case_investigators_endpoint_lists_active_investigators(self):
        inv_rows = [
            {"user_id": "USR-0001", "name": "Andi Saputra", "email": "andi@fcip.id", "role": "Lead Investigator", "status": "Active"},
            {"user_id": "USR-INV-001", "name": "Investigator User", "email": "inv@fcip.id", "role": "investigator", "status": "Active"},
        ]
        sup_user = {"name": "Supervisor User", "sub": "USR-SUP-001", "role": "supervisor"}
        queries = []
        with patch("backend.routes.dashboard_routes.MYSQL_AVAILABLE", True), \
                patch("backend.routes.dashboard_routes.get_db_cursor", side_effect=self._case_cursor(None, inv_rows, queries)), \
                patch("backend.services.auth_service.get_current_user", return_value=sup_user):
            resp = self.client.get("/api/cases/investigators", headers={"Authorization": "Bearer test-token"})

        assert resp.status_code == 200
        data = resp.get_json()
        assert data["ok"] is True
        assert [x["name"] for x in data["investigators"]] == ["Andi Saputra", "Investigator User"]

    def test_check_availability_and_duplicate_registration(self):
        @contextmanager
        def cursor(commit=False):
            class FakeCursor:
                _row = None

                def execute(self, query, params=None):
                    val = str((params or [""])[0]).strip().lower()
                    if "LOWER(TRIM(name))" in query and val == "andi saputra":
                        self._row = {"user_id": "USR-0001"}
                    elif "LOWER(TRIM(email))" in query and val == "andi@fcip.id":
                        self._row = {"user_id": "USR-0001"}
                    else:
                        self._row = None

                def fetchone(self):
                    return self._row

            yield FakeCursor()

        with patch("backend.routes.auth_routes.MYSQL_AVAILABLE", True), \
                patch("backend.routes.auth_routes.get_db_cursor", side_effect=cursor):
            avail = self.client.get("/api/auth/check-availability?full_name=Andi+Saputra&email=andi@fcip.id")
            reg = self.client.post(
                "/api/auth/register",
                json={"full_name": "Andi Saputra", "email": "andi@fcip.id", "password": "Password123!"},
            )

        assert avail.status_code == 200
        assert avail.get_json()["name_exists"] is True
        assert avail.get_json()["email_exists"] is True
        assert reg.status_code == 400
        assert reg.get_json()["name_exists"] is True
        assert reg.get_json()["email_exists"] is True

    def test_rendered_pages_and_assets_logo(self):
        home = self.client.get("/")
        alerts = self.client.get("/alerts")
        gov = self.client.get("/governance")
        logo = self.client.get("/Assets/Logo%20V-TEKI%20HD.png")

        home_html = home.get_data(as_text=True)
        alerts_html = alerts.get_data(as_text=True)
        gov_html = gov.get_data(as_text=True)

        assert home.status_code == 200
        assert alerts.status_code == 200
        assert 'class="inv-top-actions" data-roles="admin,analyst,investigator,supervisor,auditor"' in alerts_html
        assert 'id="invExistingCaseBadge" style="display:none"' in alerts_html
        assert 'id="createCaseFromInvestigationBtn" data-roles="admin,analyst,investigator,supervisor"' in alerts_html
        assert 'id="invGoToCasesLink" data-roles="admin,investigator,supervisor,auditor"' in alerts_html
        assert 'data-inv-tab="case" data-roles="admin,investigator,supervisor,auditor"' in alerts_html
        assert "AML Analyst" not in home_html
        assert "AML Investigator" not in home_html
        assert "AML Supervisor" not in home_html
        assert 'data-view="operations" data-roles="admin,supervisor,auditor"' in home_html
        assert 'id="regFullNameError"' in home_html
        assert 'id="regEmailError"' in home_html
        assert '/Assets/Logo%20V-TEKI%20HD.png' in home_html

        assert gov.status_code == 200
        assert 'id="addUserBtn" data-roles="admin"' in gov_html
        assert 'id="addUserForm"' in gov_html
        assert "Set Rules" not in gov_html
        assert "Manage Rules" not in gov_html

        assert logo.status_code == 200
        logo.close()

    def test_admin_can_create_user_and_non_admin_is_rejected(self):
        queries = []

        @contextmanager
        def cursor(commit=False):
            _ = commit

            class FakeCursor:
                _row = None

                def execute(self, query, params=None):
                    queries.append((query, params))
                    val = str((params or [""])[0]).strip().lower()
                    if "LOWER(TRIM(email))" in query and val == "existing@fcip.id":
                        self._row = {"user_id": "USR-EXIST"}
                    else:
                        self._row = None

                def fetchone(self):
                    return self._row

            yield FakeCursor()

        admin_user = {"name": "Administrator FCIP", "sub": "USR-ADM-001", "role": "admin"}
        auditor_user = {"name": "Auditor User", "sub": "USR-AUD-001", "role": "auditor"}

        with patch("backend.routes.auth_routes.MYSQL_AVAILABLE", True), \
                patch("backend.routes.auth_routes.get_db_cursor", side_effect=cursor), \
                patch("backend.services.auth_service.get_current_user", return_value=auditor_user):
            forbidden = self.client.post(
                "/api/admin/users",
                json={"full_name": "Blocked User", "email": "blocked@fcip.id", "password": "Password123!", "role": "analyst"},
                headers={"Authorization": "Bearer test-token"},
            )

        assert forbidden.status_code == 403

        with patch("backend.routes.auth_routes.MYSQL_AVAILABLE", True), \
                patch("backend.routes.auth_routes.get_db_cursor", side_effect=cursor), \
                patch("backend.services.auth_service.get_current_user", return_value=admin_user), \
                patch("backend.routes.auth_routes.get_current_user", return_value=admin_user):
            dup = self.client.post(
                "/api/admin/users",
                json={"full_name": "Dup User", "email": "existing@fcip.id", "password": "Password123!", "role": "analyst"},
                headers={"Authorization": "Bearer test-token"},
            )
            created = self.client.post(
                "/api/admin/users",
                json={"full_name": "Operator Baru", "email": "operator@fcip.id", "password": "Password123!", "role": "investigator", "status": "Active"},
                headers={"Authorization": "Bearer test-token"},
            )

        assert dup.status_code == 400
        assert dup.get_json()["email_exists"] is True
        assert created.status_code == 201
        payload = created.get_json()
        assert payload["ok"] is True
        assert payload["user"]["email"] == "operator@fcip.id"
        assert payload["user"]["role"] == "investigator"
        assert payload["user"]["status"] == "Active"
        assert any("INSERT INTO users" in q for q, _ in queries)
        assert any("INSERT INTO audit_logs" in q for q, _ in queries)
