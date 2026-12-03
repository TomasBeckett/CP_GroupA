"""FCIP Fraud Detection & Anomaly Monitoring Module.

Defines rules, risk indicators, velocity checks, and anomaly scoring logic
for the dual Fraud & AML monitoring pipeline.
"""
from __future__ import annotations

from typing import Any, Dict, List


class FraudDetector:
    """Evaluates transaction attributes against known fraud heuristics and thresholds."""

    LARGE_AMOUNT_THRESHOLD_IDR = 500_000_000.0  # 500 Juta IDR (CTR threshold)
    SUSPICIOUS_HIGH_AMOUNT_IDR = 100_000_000.0  # 100 Juta IDR
    EMULATOR_RISK_WEIGHT = 0.35
    ROOTED_DEVICE_WEIGHT = 0.30
    NEW_DEVICE_WEIGHT = 0.15

    @classmethod
    def evaluate_rules(cls, tx: Dict[str, Any]) -> List[str]:
        """Check transaction for triggered rule flags."""
        triggered = []
        amount = float(tx.get("amount_idr") or tx.get("amount_original") or 0.0)

        # 1. High Value Transactions
        if amount >= cls.LARGE_AMOUNT_THRESHOLD_IDR:
            triggered.append("RULE_CTR_LARGE_AMOUNT: Amount exceeds CTR threshold (>= 500M IDR)")
        elif amount >= cls.SUSPICIOUS_HIGH_AMOUNT_IDR:
            triggered.append("RULE_HIGH_VALUE: High single transaction amount")

        # 2. Device Risks
        if str(tx.get("device_is_emulator_flag", "")).lower() in ("true", "1", "yes"):
            triggered.append("RULE_DEVICE_EMULATOR: Executed from an emulator environment")
        if str(tx.get("device_is_rooted_flag", "")).lower() in ("true", "1", "yes"):
            triggered.append("RULE_DEVICE_ROOTED: Jailbroken or rooted device")

        # 3. Off-hour activity
        hour = tx.get("hour") or tx.get("transaction_hour")
        if hour is not None:
            try:
                hour = int(hour)
                if 1 <= hour <= 4:
                    triggered.append("RULE_UNUSUAL_HOURS: Activity between 01:00 and 04:00")
            except (ValueError, TypeError):
                pass

        # 4. Rapid velocity / Structuring indicator
        pattern = str(tx.get("synthetic_pattern", "")).upper()
        if "STRUCTURING" in pattern or "SMURFING" in pattern:
            triggered.append("RULE_STRUCTURING_PATTERN: Smurfing or structuring pattern detected")

        return triggered

    @classmethod
    def compute_fraud_score(cls, tx: Dict[str, Any]) -> float:
        """Heuristic risk score calculation when ML model is offline."""
        score = 0.05  # Base baseline
        amount = float(tx.get("amount_idr") or tx.get("amount_original") or 0.0)

        if amount >= cls.LARGE_AMOUNT_THRESHOLD_IDR:
            score += 0.40
        elif amount >= cls.SUSPICIOUS_HIGH_AMOUNT_IDR:
            score += 0.25

        if str(tx.get("device_is_emulator_flag", "")).lower() in ("true", "1", "yes"):
            score += cls.EMULATOR_RISK_WEIGHT
        if str(tx.get("device_is_rooted_flag", "")).lower() in ("true", "1", "yes"):
            score += cls.ROOTED_DEVICE_WEIGHT

        pattern = str(tx.get("synthetic_pattern", "")).upper()
        if "STRUCTURING" in pattern:
            score += 0.35

        return min(round(score, 4), 0.99)
