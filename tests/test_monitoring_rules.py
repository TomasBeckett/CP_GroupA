"""Tests for persisted monitoring rule validation and evaluation logic."""
from __future__ import annotations

import sys
from pathlib import Path
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from backend.app import app
from backend.services.auth_service import create_access_token

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.services.monitoring_rules import (
    evaluate_monitoring_rules,
    validate_rule_payload,
)


class MonitoringRuleTests(unittest.TestCase):
    def test_validates_numeric_rule_and_evaluates_boundary_inclusively(self):
        rule = validate_rule_payload({
            "rule_id": "RULE-AMOUNT-01",
            "name": "High amount",
            "category": "AML",
            "condition": {"field": "amount_idr", "operator": "gte", "value": "500"},
            "active": True,
        })

        matches = evaluate_monitoring_rules(
            {"amount_idr": 500},
            [{
                "rule_id": rule["rule_id"],
                "name": rule["name"],
                "category": rule["category"],
                "condition": rule["condition"],
                "active": rule["active"],
            }],
        )

        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["rule_id"], "RULE-AMOUNT-01")

    def test_rejects_untrusted_fields_and_invalid_ranges(self):
        base = {
            "rule_id": "RULE-INVALID-01",
            "name": "Invalid rule",
            "category": "AML",
            "condition": {"field": "transaction_id", "operator": "eq", "value": "TX-1"},
        }
        with self.assertRaises(ValueError):
            validate_rule_payload(base)

        base["condition"] = {
            "field": "transaction_hour",
            "operator": "between",
            "value": [5, 1],
        }
        with self.assertRaises(ValueError):
            validate_rule_payload(base)

    def test_does_not_evaluate_disabled_rules_or_missing_values(self):
        rules = [{
            "rule_id": "RULE-1",
            "name": "Night activity",
            "category": "Behavior",
            "condition": {"field": "transaction_hour", "operator": "between", "value": [1, 4]},
            "active": False,
        }]

        self.assertEqual(evaluate_monitoring_rules({}, rules), [])
        self.assertEqual(
            evaluate_monitoring_rules({"transaction_hour": 2}, rules),
            [],
        )

    def test_evaluate_endpoint_applies_active_supabase_rules(self):
        class FakeCursor:
            def __init__(self):
                self.executed = []

            def execute(self, query, params=None):
                self.executed.append((query, params))

            def fetchall(self):
                return [{
                    "rule_id": "RULE-AMOUNT-01",
                    "name": "High amount",
                    "category": "AML",
                    "condition_json": {
                        "field": "amount_idr",
                        "operator": "gte",
                        "value": 500,
                    },
                    "active": True,
                }]

        cursor = FakeCursor()

        @contextmanager
        def fake_db_cursor(commit=False):
            yield cursor

        token = create_access_token({
            "user_id": "analyst-1",
            "email": "analyst@example.test",
            "role": "analyst",
        })
        client = app.test_client()
        with patch("backend.routes.rule_routes.get_db_cursor", side_effect=fake_db_cursor):
            response = client.post(
                "/api/rules/evaluate",
                json={"transaction": {"amount_idr": 700}},
                headers={"Authorization": f"Bearer {token}"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json()["matched_rules"][0]["rule_id"],
            "RULE-AMOUNT-01",
        )
        self.assertTrue(any("trigger_count = trigger_count + 1" in query for query, _ in cursor.executed))


if __name__ == "__main__":
    unittest.main()
