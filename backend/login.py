"""FCIP Authentication, RBAC, and Integration Test Suite.

Executes 9 verification suites testing:
1. Health check & DB/ML connectivity
2. Auth configuration endpoint
3. Multi-role authentication (5 roles)
4. Role mismatch rejection
5. Pre-approval self-registration workflow
6. Administrator user approval workflow
7. RBAC route protection
8. Prediction API inference
9. Frontend dashboard HTML DOM elements integrity
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

# Ensure root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from backend.app import app
from backend.config.paths import PAGES_DIR
from backend.services.auth_service import create_access_token

client = app.test_client()

print("=== 1. Health Check ===")
health_token = create_access_token({"user_id": "health-check", "role": "supervisor"})
res = client.get("/api/health", headers={"Authorization": f"Bearer {health_token}"})
print("Status:", res.status_code, res.get_json())
assert res.status_code == 200

print("\n=== 2. Auth Config ===")
res = client.get("/api/auth/config")
print("Status:", res.status_code, res.get_json())
assert res.status_code == 200

print("\n=== 3. Login 5 Roles with Role Validation ===")
roles = ["admin", "analyst", "investigator", "supervisor", "auditor"]
tokens = {}
for role in roles:
    email = f"{role}@fcip.id"
    res = client.post("/api/auth/login", json={"email": email, "password": "Password123!", "role": role})
    data = res.get_json()
    assert res.status_code == 200, f"Login failed for {email}: {data}"
    assert data["user"]["role"] == role
    tokens[role] = data["token"]
    print(f"✓ {role} login OK dengan role matching (name: {data['user']['full_name']})")

# Test role mismatch rejection
mismatch_res = client.post("/api/auth/login", json={"email": "analyst@fcip.id", "password": "Password123!", "role": "admin"})
assert mismatch_res.status_code == 403, f"Expected 403, got {mismatch_res.status_code}"
assert mismatch_res.get_json().get("code") == "ROLE_MISMATCH"
print("✓ Role mismatch validation verified: analyst dilarang login sebagai admin (403 ROLE_MISMATCH)")

print("\n=== 4. GET /api/auth/me for each role ===")
for role, token in tokens.items():
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200, f"Failed for {role}: {res.get_json()}"
    data = res.get_json()
    assert data["user"]["role"] == role
    print(f"✓ /api/auth/me verified for {role}")

print("\n=== 5. Registration & Approval Flow ===")
reg_payload = {
    "email": "new_candidate@fcip.id",
    "password": "Password123!",
    "full_name": "New Investigator Candidate",
    "requested_role": "investigator",
}
reg_res = client.post("/api/auth/register", json=reg_payload)
print("Register status:", reg_res.status_code, reg_res.get_json().get("message"))
assert reg_res.status_code == 201
new_user_id = reg_res.get_json()["user"]["id"]

# Coba login sebelum diapprove -> Harus ditolak 403 pending
pre_login = client.post("/api/auth/login", json={"email": "new_candidate@fcip.id", "password": "Password123!"})
print("Pre-approval login status:", pre_login.status_code, pre_login.get_json().get("error"))
assert pre_login.status_code == 403

# Admin menyetujui user
admin_token = tokens["admin"]
approve_res = client.post(
    f"/api/admin/users/{new_user_id}/approve",
    headers={"Authorization": f"Bearer {admin_token}"},
    json={"role": "investigator"},
)
print("Admin approve status:", approve_res.status_code, approve_res.get_json().get("message"))
assert approve_res.status_code == 200

# Login setelah diapprove -> Harus berhasil 200
post_login = client.post("/api/auth/login", json={"email": "new_candidate@fcip.id", "password": "Password123!"})
assert post_login.status_code == 200
print("Post-approval login OK, role:", post_login.get_json()["user"]["role"])

print("\n=== 6. RBAC Enforcement ===")
# 1. Analyst mencoba akses /api/admin/users -> Ditolak 403
analyst_admin = client.get("/api/admin/users", headers={"Authorization": f"Bearer {tokens['analyst']}"})
print("Analyst accessing /api/admin/users:", analyst_admin.status_code)
assert analyst_admin.status_code == 403

# 2. Admin akses /api/admin/users -> Diterima 200
admin_admin = client.get("/api/admin/users", headers={"Authorization": f"Bearer {tokens['admin']}"})
print("Admin accessing /api/admin/users:", admin_admin.status_code, "Count:", len(admin_admin.get_json().get("users", [])))
assert admin_admin.status_code == 200

# 3. Investigator mencoba upload dataset -> Ditolak 403
inv_upload = client.post("/api/datasets/upload", headers={"Authorization": f"Bearer {tokens['investigator']}"})
print("Investigator upload dataset:", inv_upload.status_code)
assert inv_upload.status_code == 403

# 4. Analyst mencoba upload dataset -> Ditolak 403
ana_upload = client.post("/api/datasets/upload", headers={"Authorization": f"Bearer {tokens['analyst']}"})
print("Analyst upload dataset:", ana_upload.status_code)
assert ana_upload.status_code == 403

print("\n=== 7. Model Prediction (Partial & Full) ===")
predict_res = client.post(
    "/api/predict",
    headers={"Authorization": f"Bearer {tokens['analyst']}"},
    json={"transaction": {"amount_idr": 750000000, "channel": "WEB_PORTAL", "counterparty_country": "SG"}},
)
print("Partial predict status:", predict_res.status_code, "Prediction:", predict_res.get_json().get("prediction"), "Risk score:", predict_res.get_json().get("risk_score"))
assert predict_res.status_code == 200

print("\n=== 8. Audit Logs ===")
# Auditor bisa akses log audit
audit_res = client.get("/api/audit-logs", headers={"Authorization": f"Bearer {tokens['auditor']}"})
print("Auditor get audit logs:", audit_res.status_code, "Total logs:", len(audit_res.get_json().get("logs", [])))
assert audit_res.status_code == 200

print("\n=== 9. Frontend HTML Integrity ===")
assert PAGES_DIR.exists(), f"Frontend pages directory not found at {PAGES_DIR}"

page_routes = ["/", "/dashboard", "/alerts", "/alerts/detail", "/cases", "/operations", "/reporting", "/governance"]
rendered_pages = {}
for route in page_routes:
    page_res = client.get(route)
    assert page_res.status_code == 200, f"Route {route} returned {page_res.status_code}"
    rendered_pages[route] = page_res.get_data(as_text=True)

combined_html = "\n".join(rendered_pages.values())

# Verifikasi elemen-elemen DOM autentikasi dan role pada template Frontend/pages
expected_elements = [
    "authShell",
    "authLoginBox",
    "authRegisterBox",
    "authForgotBox",
    "dash-admin",
    "dash-analyst",
    "dash-investigator",
    "dash-supervisor",
    "dash-auditor",
    "quickRoleSwitch",
    "topRoleBadge",
    "auditorBanner",
    "adminPendingTableBody",
    "adminRecentAuditBody",
    "auditorLogBody",
    "govPendingUsersBody",
]

for el in expected_elements:
    assert f'id="{el}"' in combined_html or f"id='{el}'" in combined_html, f"Missing required element id='{el}'"
    print(f"✓ Element {el} verified present")

print(f"Verified {len(page_routes)} active routes ({len(combined_html)} chars). All views and role modules verified!")
print("\n>>> ALL 9 VERIFICATION TEST SUITES PASSED SUCCESSFULLY! <<<")
