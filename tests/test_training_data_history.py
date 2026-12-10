import pandas as pd

from backend.services.training_data import add_history_features


def test_history_features_use_only_strictly_prior_transactions():
    frame = pd.DataFrame({
        "account_id": ["A", "A", "A", "B"],
        "transaction_id": ["T1", "T2", "T3", "T4"],
        "_tx_time": pd.to_datetime([
            "2026-01-01 00:00:00",
            "2026-01-01 00:30:00",
            "2026-01-01 02:00:00",
            "2026-01-01 02:00:00",
        ]),
        "amount_idr": [5.0, 7.0, 11.0, 13.0],
        "direction": ["IN", "OUT", "OUT", "IN"],
    })

    enriched = add_history_features(frame).set_index("transaction_id")

    assert enriched.loc["T1", "prior_tx_count_1h"] == 0
    assert enriched.loc["T2", "prior_tx_count_1h"] == 1
    assert enriched.loc["T2", "prior_amount_idr_1h"] == 5.0
    assert enriched.loc["T2", "minutes_since_previous_tx"] == 30.0
    assert enriched.loc["T3", "prior_tx_count_1h"] == 0
    assert enriched.loc["T3", "prior_amount_idr_24h"] == 12.0
    assert enriched.loc["T3", "prior_out_amount_idr_24h"] == 7.0
    assert enriched.loc["T3", "minutes_since_previous_tx"] == 90.0
    assert enriched.loc["T4", "prior_tx_count_24h"] == 0
