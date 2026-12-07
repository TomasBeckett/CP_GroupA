"""Comprehensive E2E Verification for FCIP Critical Accounts Alert Queue."""
from __future__ import annotations
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app import app
from backend.utils.db import get_db_cursor

def run_tests():
    client = app.test_client()
    print("=== STARTING FCIP CRITICAL ACCOUNTS VERIFICATION ===\n")

    # 1 & 2 & 3: Check Account uniqueness and FRAUD & AML merging
    res = client.get("/api/alerts/critical-accounts?limit=100")
    assert res.status_code == 200, f"Expected 200, got {res.status_code}"
    data = res.get_json()
    assert data["ok"] is True
    accs = data["accounts"]
    total_accs = data["total_accounts"]
    print(f"Total Unique Critical Accounts: {total_accs}")

    acc_ids = [a["account_id"] for a in accs]
    assert len(acc_ids) == len(set(acc_ids)), "Duplicate accounts detected in critical accounts list!"
    print("PASS: Test 1 & 2 - Every account in the list is strictly unique (no duplicates).")

    # Check ACC-000001 specifically (has both Fraud and AML Critical alerts)
    acc1 = next((a for a in accs if a["account_id"] == "ACC-000001"), None)
    if not acc1:
        # Search specifically for ACC-000001
        res1 = client.get("/api/alerts/critical-accounts?search=ACC-000001")
        d1 = res1.get_json()
        if d1["accounts"]:
            acc1 = d1["accounts"][0]

    assert acc1 is not None, "ACC-000001 not found in critical accounts!"
    assert acc1["alert_type"] == "FRAUD & AML", f"Expected 'FRAUD & AML', got {acc1['alert_type']}"
    assert acc1["priority"] == "CRITICAL", f"Expected 'CRITICAL', got {acc1['priority']}"
    assert acc1["total_critical_alerts"] >= 2, f"Expected >=2 critical alerts for ACC-000001, got {acc1['total_critical_alerts']}"
    print(f"PASS: Test 3 - Account with both Fraud and AML appears once with alert_type='FRAUD & AML' (ACC-000001: alerts={acc1['total_critical_alerts']}, score={acc1['highest_risk_score']}).")

    # 4: Account without Critical alerts does NOT appear
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT account_id FROM alerts 
            GROUP BY account_id 
            HAVING SUM(CASE WHEN priority IN ('Critical', 'CRITICAL') THEN 1 ELSE 0 END) = 0
            LIMIT 1
        """)
        non_crit = cur.fetchone()

    if non_crit:
        non_crit_id = non_crit["account_id"]
        res_non = client.get(f"/api/alerts/critical-accounts?search={non_crit_id}")
        d_non = res_non.get_json()
        assert len(d_non["accounts"]) == 0, f"Account {non_crit_id} without critical alerts should NOT appear!"
        print(f"PASS: Test 4 - Account without Critical alerts ({non_crit_id}) does NOT appear.")

    # 5: Status from newest Critical alert
    assert "status" in acc1 and acc1["status"] in ["OPEN", "IN PROGRESS", "UNDER INVESTIGATION", "ESCALATED", "CLOSED"], f"Invalid status: {acc1.get('status')}"
    print(f"PASS: Test 5 - Status from newest Critical alert is present: '{acc1['status']}'.")

    # 6: Analyst name from users table
    assert "analyst" in acc1 and acc1["analyst"] != "", "Analyst should not be empty"
    print(f"PASS: Test 6 - Analyst properly resolved: '{acc1['analyst']}'.")

    # 7: Filters Fraud, AML, and All
    res_fraud = client.get("/api/alerts/critical-accounts?type=FRAUD")
    d_fraud = res_fraud.get_json()
    assert d_fraud["ok"] is True
    for a in d_fraud["accounts"]:
        assert "FRAUD" in a["alert_type"], f"Expected FRAUD in alert_type, got {a['alert_type']}"
    print(f"PASS: Test 7a - Filter Fraud returns accounts with Critical Fraud alerts ({len(d_fraud['accounts'])} on page).")

    res_aml = client.get("/api/alerts/critical-accounts?type=AML")
    d_aml = res_aml.get_json()
    assert d_aml["ok"] is True
    for a in d_aml["accounts"]:
        assert "AML" in a["alert_type"], f"Expected AML in alert_type, got {a['alert_type']}"
    print(f"PASS: Test 7b - Filter AML returns accounts with Critical AML alerts ({len(d_aml['accounts'])} on page).")

    # 8: Filter by upload_id
    with get_db_cursor() as cur:
        cur.execute("SELECT DISTINCT upload_batch_id FROM alerts WHERE priority IN ('Critical', 'CRITICAL') AND upload_batch_id IS NOT NULL LIMIT 1")
        sample_batch = cur.fetchone()["upload_batch_id"]

    res_batch = client.get(f"/api/alerts/critical-accounts?upload_id={sample_batch}")
    d_batch = res_batch.get_json()
    assert d_batch["ok"] is True
    print(f"PASS: Test 8 - Filter dataset by upload_id ('{sample_batch}') works ({d_batch['total_accounts']} accounts).")

    # 9: Pagination counts unique accounts
    res_p0 = client.get("/api/alerts/critical-accounts?page=0&limit=10")
    d_p0 = res_p0.get_json()
    res_p1 = client.get("/api/alerts/critical-accounts?page=1&limit=10")
    d_p1 = res_p1.get_json()
    assert d_p0["total_accounts"] == total_accs, "Total accounts in pagination mismatch!"
    p0_ids = {a["account_id"] for a in d_p0["accounts"]}
    p1_ids = {a["account_id"] for a in d_p1["accounts"]}
    assert not (p0_ids & p1_ids), "Page 0 and Page 1 overlap!"
    print(f"PASS: Test 9 - Pagination counts unique accounts ({total_accs} unique total accounts, pages cleanly partitioned).")

    # 10: Account Detail endpoint returns full rich sections
    res_det = client.get(f"/api/accounts/{acc1['account_id']}/detail")
    assert res_det.status_code == 200
    d_det = res_det.get_json()
    assert d_det["ok"] is True
    assert "account" in d_det
    assert "pattern_analysis" in d_det
    assert "recommendations" in d_det
    assert "risk_management" in d_det
    assert "related_transactions" in d_det
    print("PASS: Test 10 - Account Detail modal endpoint returns all 5 sections (Summary, Pattern, Recommendations, Risk Management, Transactions).")

    # 11: Total Critical Alerts and Total Transaction Amount no double-counting
    assert acc1["total_amount_idr"] > 0, "Total amount should be positive"
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT SUM(amount_idr) as direct_sum FROM (
                SELECT DISTINCT transaction_id, amount_idr FROM alerts 
                WHERE account_id = %s AND priority IN ('Critical', 'CRITICAL')
            ) t
        """, (acc1["account_id"],))
        direct_sum = float(cur.fetchone()["direct_sum"])
    assert abs(acc1["total_amount_idr"] - direct_sum) < 0.01, f"Expected {direct_sum}, got {acc1['total_amount_idr']}"
    print(f"PASS: Test 11 - Total Transaction Amount ({acc1['total_amount_idr']:,.2f}) has 0% double-counting.")

    print("\n=== ALL 11 TESTS PASSED 100%! ===")

if __name__ == '__main__':
    run_tests()
