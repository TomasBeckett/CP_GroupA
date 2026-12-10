"""Tests for indicative party risk and transaction graph projections."""
from __future__ import annotations

import sys
from pathlib import Path
import unittest

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from contextlib import contextmanager

from backend.services.party_risk import aggregate_party_risk, build_transaction_graph
from backend.app import app
from backend.services.auth_service import create_access_token
from backend.services.party_risk import load_latest_scored_transactions
from unittest.mock import patch


class PartyRiskTests(unittest.TestCase):
    def test_customer_risk_joins_accounts_and_uses_maximum_score_for_band(self):
        transactions = pd.DataFrame({
            "account_id": ["ACC-1", "ACC-1", "ACC-2"],
            "customer_id": [None, None, None],
            "risk_score": [0.9, 0.4, 0.7],
            "prediction": ["SUSPICIOUS", "NORMAL", "SUSPICIOUS"],
            "amount_idr": [100, 50, 25],
        })
        accounts = pd.DataFrame({
            "account_id": ["ACC-1", "ACC-2"],
            "customer_id": ["CUS-1", None],
        })

        result = aggregate_party_risk(transactions, "customer", accounts)

        self.assertEqual(result["party_count"], 1)
        self.assertEqual(result["unlinked_transactions"], 1)
        self.assertEqual(result["parties"][0]["party_id"], "CUS-1")
        self.assertEqual(result["parties"][0]["transaction_count"], 2)
        self.assertEqual(result["parties"][0]["flagged_transactions"], 1)
        self.assertEqual(result["parties"][0]["risk_level"], "CRITICAL")

    def test_graph_uses_counterparty_or_merchant_edges_and_applies_limit(self):
        transactions = pd.DataFrame({
            "account_id": ["ACC-1", "ACC-2"],
            "counterparty_id": ["CP-1", None],
            "merchant_id": ["MER-1", "MER-2"],
            "risk_score": [0.9, 0.4],
            "amount_idr": [200, 100],
        })

        graph = build_transaction_graph(transactions, max_edges=1)

        self.assertEqual(graph["edge_count"], 2)
        self.assertTrue(graph["truncated"])
        self.assertEqual(len(graph["edges"]), 1)
        self.assertEqual(graph["edges"][0]["target"], "COUNTERPARTY:CP-1")

    def test_party_risk_endpoint_returns_scored_merchant_aggregates(self):
        client = app.test_client()
        token = create_access_token({
            "user_id": "analyst-1",
            "email": "analyst@example.test",
            "role": "analyst",
        })
        transactions = pd.DataFrame({
            "merchant_id": ["MER-1", "MER-1"],
            "risk_score": [0.9, 0.4],
            "prediction": ["SUSPICIOUS", "NORMAL"],
            "amount_idr": [100, 50],
        })
        with patch(
            "backend.services.party_risk.load_latest_scored_transactions",
            return_value=(transactions, "BATCH-1", False),
        ):
            response = client.get(
                "/api/party-risk/merchant",
                headers={"Authorization": f"Bearer {token}"},
            )

        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload["demo_only"])
        self.assertEqual(payload["parties"][0]["party_id"], "MER-1")
        self.assertEqual(payload["parties"][0]["transaction_count"], 2)

    def test_transaction_graph_endpoint_rejects_unbounded_edge_limit(self):
        client = app.test_client()
        token = create_access_token({
            "user_id": "analyst-1",
            "email": "analyst@example.test",
            "role": "analyst",
        })
        response = client.get(
            "/api/transaction-graph?max_edges=50000",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(response.status_code, 400)

    def test_latest_scored_batch_is_loaded_from_supabase(self):
        class FakeCursor:
            def __init__(self):
                self.queries = []
                self.current_query = ""

            def execute(self, query, params=None):
                self.current_query = query
                self.queries.append((query, params))

            def fetchone(self):
                return {"batch_id": "BATCH-1"}

            def fetchall(self):
                return [{
                    "transaction_id": "TX-1",
                    "account_id": "ACC-1",
                    "customer_id": "CUS-1",
                    "risk_score": 0.9,
                    "prediction": "SUSPICIOUS",
                }]

        cursor = FakeCursor()

        @contextmanager
        def fake_db_cursor(commit=False):
            _ = commit
            yield cursor

        with patch("backend.utils.db.get_db_cursor", side_effect=fake_db_cursor):
            frame, batch_id, truncated = load_latest_scored_transactions()

        self.assertEqual(batch_id, "BATCH-1")
        self.assertFalse(truncated)
        self.assertEqual(frame.loc[0, "customer_id"], "CUS-1")
        self.assertIn("LEFT JOIN public.aml_predictions", cursor.queries[1][0])


if __name__ == "__main__":
    unittest.main()
