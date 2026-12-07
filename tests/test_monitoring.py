from __future__ import annotations

from contextlib import contextmanager
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app import app
from backend.services.auth_service import create_access_token
from backend.services.monitoring_service import build_transaction_graph, find_entity_matches


class MonitoringServiceTests(unittest.TestCase):
    def test_entity_resolution_matches_alias_but_requires_review(self):
        matches = find_entity_matches(
            {"name": "Acme Ltd"},
            [{"entity_id": "ENT-1", "name": "ACME Limited", "aliases": ["Acme Ltd"]}],
        )

        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["entity_id"], "ENT-1")
        self.assertEqual(matches[0]["score"], 1.0)
        self.assertTrue(matches[0]["review_required"])

    def test_graph_aggregates_edges_and_shared_device(self):
        graph = build_transaction_graph([
            {"account_id": "A1", "counterparty_id": "C1", "device_id": "D1", "amount_idr": 100},
            {"account_id": "A2", "counterparty_id": "C1", "device_id": "D1", "amount_idr": 200},
        ])

        device = next(node for node in graph["nodes"] if node["id"] == "device:D1")
        counterparty_edges = [edge for edge in graph["edges"] if edge["type"] == "TRANSACTED_WITH"]
        self.assertEqual(graph["transaction_count"], 2)
        self.assertEqual(device["shared_by_accounts"], 2)
        self.assertEqual(sum(edge["transaction_count"] for edge in counterparty_edges), 2)
        self.assertEqual(sum(edge["amount_idr"] for edge in counterparty_edges), 300)


class MonitoringRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def auth(self, role="admin"):
        token = create_access_token({"user_id": "test-user", "email": "test@fcip.id", "role": role})
        return {"Authorization": f"Bearer {token}"}

    def test_rules_page_exposes_monitoring_controls_and_navigation(self):
        response = self.client.get("/rules")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'data-view="rules"', response.data)
        self.assertIn(b'id="screeningEntityForm"', response.data)
        self.assertIn(b'id="graphLatestButton"', response.data)

    def test_entity_resolution_endpoint_requires_auth_and_never_auto_merges(self):
        body = {
            "incoming": {"name": "Acme Ltd"},
            "candidates": [{"entity_id": "ENT-1", "name": "ACME Limited", "aliases": ["Acme Ltd"]}],
        }
        self.assertEqual(self.client.post("/api/entities/resolve", json=body).status_code, 401)

        response = self.client.post("/api/entities/resolve", json=body, headers=self.auth("analyst"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.get_json()["auto_merged"])
        self.assertTrue(response.get_json()["matches"][0]["review_required"])

    def test_screening_write_is_restricted_to_admin_and_supervisor(self):
        response = self.client.post(
            "/api/screening/entities",
            json={"name": "Example Person", "category": "PEP"},
            headers=self.auth("analyst"),
        )
        self.assertEqual(response.status_code, 403)

    def test_screening_check_with_empty_list_returns_no_match(self):
        class Cursor:
            def execute(self, *_args):
                return 0

            def fetchall(self):
                return []

        @contextmanager
        def fake_db_cursor(commit=False):
            yield Cursor()

        with patch("backend.routes.monitoring_routes.get_db_cursor", fake_db_cursor):
            response = self.client.post(
                "/api/screening/check",
                json={"name": "Example Person"},
                headers=self.auth("investigator"),
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["matches"], [])
        self.assertFalse(response.get_json()["review_required"])

    def test_admin_can_create_and_check_watchlist_entry(self):
        rows = []

        class Cursor:
            def execute(self, sql, params=None):
                if sql.lstrip().startswith("INSERT INTO screening_entities"):
                    rows.append({
                        "screening_id": params[0],
                        "entity_name": params[1],
                        "aliases_json": params[2],
                        "category": params[3],
                        "source": params[4],
                        "reference_url": params[5],
                    })
                    return 1
                if sql.lstrip().startswith("SELECT screening_id"):
                    return len(rows)
                raise AssertionError(f"Unexpected SQL: {sql}")

            def fetchall(self):
                return rows

        @contextmanager
        def fake_db_cursor(commit=False):
            yield Cursor()

        with patch("backend.routes.monitoring_routes.get_db_cursor", fake_db_cursor), \
                patch("backend.routes.monitoring_routes.record_audit_log"):
            created = self.client.post(
                "/api/screening/entities",
                json={
                    "name": "Example Person",
                    "aliases": ["E. Person"],
                    "category": "PEP",
                    "source": "Demo source",
                },
                headers=self.auth("admin"),
            )
            screening_id = created.get_json()["entity"]["entity_id"]
            checked = self.client.post(
                "/api/screening/check",
                json={"name": "E. Person"},
                headers=self.auth("analyst"),
            )

        self.assertEqual(created.status_code, 201)
        self.assertEqual(checked.status_code, 200)
        match = checked.get_json()["matches"][0]
        self.assertEqual(match["entity_id"], screening_id)
        self.assertEqual(match["category"], "PEP")
        self.assertTrue(match["review_required"])

    def test_graph_endpoint_rejects_non_array_transactions(self):
        response = self.client.post(
            "/api/monitoring/graph",
            json={"transactions": "not-an-array"},
            headers=self.auth("analyst"),
        )
        self.assertEqual(response.status_code, 400)

    def test_monitoring_rules_are_persisted_and_admin_only_to_change(self):
        updates = []

        class Cursor:
            def execute(self, sql, params=None):
                if sql.lstrip().startswith("UPDATE monitoring_rules"):
                    updates.append((sql, params))
                    return 1
                raise AssertionError(f"Unexpected SQL: {sql}")

            def fetchone(self):
                return {"rule_id": "RULE-1"}

        @contextmanager
        def fake_db_cursor(commit=False):
            yield Cursor()

        with patch("backend.routes.monitoring_routes.get_db_cursor", fake_db_cursor), \
                patch("backend.routes.monitoring_routes.record_audit_log"):
            forbidden = self.client.put(
                "/api/monitoring/rules/RULE-1",
                json={"enabled": False},
                headers=self.auth("analyst"),
            )
            updated = self.client.put(
                "/api/monitoring/rules/RULE-1",
                json={"enabled": False, "threshold_value": 25000000},
                headers=self.auth("admin"),
            )

        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(len(updates), 1)
        self.assertIn("enabled = %s", updates[0][0])
        self.assertIn("threshold_value = %s", updates[0][0])

    def test_entity_risk_endpoint_returns_aggregated_customer_scores(self):
        class Cursor:
            def execute(self, sql, params=None):
                self.query = sql
                self.params = params

            def fetchall(self):
                return [{
                    "entity_id": "C-1",
                    "entity_name": "Example Customer",
                    "transaction_count": 3,
                    "suspicious_count": 1,
                    "total_amount_idr": 125000,
                    "average_risk_score": 0.3,
                    "maximum_risk_score": 0.8,
                }]

        @contextmanager
        def fake_db_cursor(commit=False):
            yield Cursor()

        with patch("backend.routes.monitoring_routes.get_db_cursor", fake_db_cursor):
            response = self.client.get(
                "/api/monitoring/entity-risk?entity_type=customer",
                headers=self.auth("analyst"),
            )

        self.assertEqual(response.status_code, 200)
        entity = response.get_json()["entities"][0]
        self.assertEqual(entity["entity_id"], "C-1")
        self.assertEqual(entity["transaction_count"], 3)
        self.assertEqual(entity["maximum_risk_score"], 0.8)

    def test_entity_risk_endpoint_validates_dimensions(self):
        response = self.client.get(
            "/api/monitoring/entity-risk?entity_type=screening",
            headers=self.auth("analyst"),
        )

        self.assertEqual(response.status_code, 400)

    def test_graph_can_use_latest_scored_dataset(self):
        scored = pd.DataFrame([
            {
                "dataset_id": "batch-1",
                "is_latest": True,
                "account_id": "A1",
                "counterparty_id": pd.NA,
                "device_id": "D1",
                "amount_idr": pd.NA,
            },
        ])
        with patch("backend.routes.monitoring_routes.load_scored", return_value=scored):
            response = self.client.post(
                "/api/monitoring/graph",
                json={"latest": True},
                headers=self.auth("analyst"),
            )

        self.assertEqual(response.status_code, 200)
        graph = response.get_json()["graph"]
        self.assertEqual(graph["dataset_id"], "batch-1")
        self.assertFalse(graph["truncated"])
        self.assertEqual(graph["transaction_count"], 1)


if __name__ == "__main__":
    unittest.main()
