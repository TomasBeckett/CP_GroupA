import numpy as np
import pandas as pd
import pytest

from backend.services.generate_realistic_training_dataset import (
    _assign_behavioral_fraud_labels,
)


def test_behavioral_fraud_labels_follow_rapid_movement_and_compromised_bursts():
    rapid_movement = np.arange(1_500)
    burst_normal = np.arange(1_500, 2_004)
    frame = pd.DataFrame({
        "synthetic_pattern": ["P03_RAPID_FUND_MOVEMENT"] * 1_500
        + ["LEGITIMATE_RISK_LIKE_ACTIVITY"] * 504,
        "device_id": ["BASE_DEVICE"] * 2_004,
    })

    positive_rows = _assign_behavioral_fraud_labels(
        frame,
        rapid_movement,
        burst_normal,
        group_count=84,
        rooted_device_ids=np.array([f"ROOTED-{i}" for i in range(84)]),
        rng=np.random.default_rng(42),
    )

    assert len(positive_rows) == 2_000
    assert int((frame["fraud_label"] == "SUSPICIOUS").sum()) == 2_000
    assert int(
        (frame.loc[positive_rows, "synthetic_pattern"] == "FRAUD_COMPROMISED_DEVICE").sum()
    ) == 500
    assert int(frame["device_id"].str.startswith("ROOTED-").sum()) == 500


def test_behavioral_fraud_labels_reject_incomplete_burst_groups():
    frame = pd.DataFrame({
        "synthetic_pattern": ["P03_RAPID_FUND_MOVEMENT"] * 1_500,
        "device_id": ["BASE_DEVICE"] * 1_500,
    })

    with pytest.raises(ValueError, match="grup burst"):
        _assign_behavioral_fraud_labels(
            frame,
            np.arange(1_500),
            np.arange(1_500, 1_505),
            group_count=84,
            rooted_device_ids=np.array([f"ROOTED-{i}" for i in range(84)]),
            rng=np.random.default_rng(42),
        )
