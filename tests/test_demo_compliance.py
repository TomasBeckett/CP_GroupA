"""Tests for explicitly synthetic screening and score monitoring."""
from __future__ import annotations

import sys
from pathlib import Path
import unittest
from unittest.mock import patch

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app import app
from backend.services.auth_service import create_access_token
from backend.services.demo_compliance import screen_demo_name, summarize_score_distribution


class DemoComplianceTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        token = create_access_token({
            "user_id": "analyst-1",
            "email": "analyst@example.test",
            "role": "analyst",
        })
        self.auth_headers = {"Authorization": f"Bearer {token}"}

    def test_synthetic_watchlist_exact_hit_requires_human_review(self):
        result = screen_demo_name("Demo Person Alpha")

        self.assertTrue(result["demo_only"])
        self.assertTrue(result["human_review_required"])
        self.assertEqual(result["matches"][0]["watchlist_id"], "SYN-PEP-001")
        self.assertEqual(result["matches"][0]["match_type"], "EXACT")

    def test_monitoring_reports_distribution_without_claiming_drift_or_accuracy(self):
        result = summarize_score_distribution(pd.DataFrame({
            "risk_score": [0.1, 0.35, 0.65, 0.9, None],
        }))

        self.assertEqual(result["scored_rows"], 4)
        self.assertEqual(result["high_risk_rows"], 1)
        self.assertEqual(result["drift_status"], "NOT_ASSESSED")
        self.assertEqual(result["outcome_validation"], "UNAVAILABLE")

    def test_screening_endpoint_marks_demo_data_and_rejects_empty_name(self):
        hit = self.client.post(
            "/api/screening",
            json={"name": "Demo Person Alpha"},
            headers=self.auth_headers,
        )
        invalid = self.client.post(
            "/api/screening",
            json={"name": " "},
            headers=self.auth_headers,
        )

        self.assertEqual(hit.status_code, 200)
        self.assertTrue(hit.get_json()["demo_only"])
        self.assertEqual(invalid.status_code, 400)

    def test_model_monitoring_endpoint_uses_score_distribution_only(self):
        with patch(
            "backend.services.party_risk.load_latest_scored_transactions",
            return_value=(pd.DataFrame({"risk_score": [0.2, 0.9]}), "BATCH-1", False),
        ):
            response = self.client.get(
                "/api/model-monitoring",
                headers=self.auth_headers,
            )

        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload["demo_only"])
        self.assertEqual(payload["scored_rows"], 2)
        self.assertEqual(payload["drift_status"], "NOT_ASSESSED")


if __name__ == "__main__":
    unittest.main()
