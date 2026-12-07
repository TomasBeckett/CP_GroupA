"""FCIP Fraud Detection & Anomaly Monitoring Module.

Defines rules, risk indicators, velocity checks, and anomaly scoring logic
for the dual Fraud & AML monitoring pipeline.
"""
from __future__ import annotations

import json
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

    @classmethod
    def evaluate_configured_rules(
        cls, tx: Dict[str, Any], rules: List[Dict[str, Any]]
    ) -> tuple[List[str], float]:
        """Evaluate persisted, enabled monitoring rules for one transaction."""
        triggered = []
        score_boost = 0.05

        try:
            amount = float(tx.get("amount_idr") or tx.get("amount_original") or 0.0)
        except (TypeError, ValueError):
            amount = 0.0
        try:
            hour = int(tx.get("hour") if tx.get("hour") is not None else tx.get("transaction_hour"))
        except (TypeError, ValueError):
            hour = None
        try:
            prior_count = float(tx.get("prior_tx_count_1h") or 0)
        except (TypeError, ValueError):
            prior_count = 0.0
        country = str(tx.get("counterparty_country") or "").strip().upper()

        for rule in rules:
            condition = str(rule.get("condition_type") or "").upper()
            threshold = rule.get("threshold_value")
            try:
                threshold = float(threshold) if threshold is not None else None
            except (TypeError, ValueError):
                threshold = None
            try:
                parameters = json.loads(rule.get("parameters_json") or "{}")
            except (TypeError, ValueError):
                parameters = {}
            if not isinstance(parameters, dict):
                parameters = {}
            matched = False

            if condition == "AMOUNT_GE" and threshold is not None:
                matched = amount >= threshold
            elif condition == "PRIOR_TX_COUNT_1H_GE" and threshold is not None:
                matched = prior_count >= threshold
            elif condition == "NEW_DEVICE":
                device_id = tx.get("device_id")
                has_device_id = device_id is not None and str(device_id).strip().lower() not in {
                    "", "nan", "none", "<na>"
                }
                matched = has_device_id and str(tx.get("device_seen_before_tx", "")).lower() in {
                    "0", "0.0", "false", "no", ""
                }
            elif condition == "DEVICE_FLAG":
                flags = parameters.get("flags") or [parameters.get("flag")]
                if not isinstance(flags, list):
                    flags = [flags]
                matched = any(
                    str(tx.get(str(flag), "")).lower() in {"true", "1", "yes"}
                    for flag in flags if flag
                )
            elif condition == "COUNTRY_IN":
                countries = parameters.get("countries") or []
                if not isinstance(countries, list):
                    countries = []
                matched = country in {str(value).strip().upper() for value in countries}
            elif condition == "HOUR_RANGE" and hour is not None:
                try:
                    matched = int(parameters.get("start_hour", 1)) <= hour <= int(parameters.get("end_hour", 4))
                except (TypeError, ValueError):
                    matched = False

            if matched:
                label = str(rule.get("rule_name") or rule.get("rule_id") or "Monitoring rule")
                triggered.append(f"{rule.get('rule_id', 'RULE')}: {label}")
                try:
                    score_boost = max(score_boost, float(rule.get("score_boost") or 0.05))
                except (TypeError, ValueError):
                    score_boost = max(score_boost, 0.05)

        return triggered, min(round(score_boost, 4), 0.99)
