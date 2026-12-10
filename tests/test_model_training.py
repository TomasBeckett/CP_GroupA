import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import f1_score

from backend.aml.random_forest import CATEGORICAL, FEATURES, NUMERIC
from backend.services.model_training import (
    chronological_split,
    make_random_forest_pipeline,
    select_f1_threshold,
)


def test_chronological_split_uses_70_15_15_without_reordering():
    frame = pd.DataFrame({"timestamp": range(100)})

    train, validation, test = chronological_split(frame)

    assert (len(train), len(validation), len(test)) == (70, 15, 15)
    assert train["timestamp"].max() < validation["timestamp"].min()
    assert validation["timestamp"].max() < test["timestamp"].min()


def test_validation_threshold_maximizes_f1_on_validation_scores():
    labels = np.array([0, 0, 1, 1])
    scores = np.array([0.1, 0.4, 0.45, 0.8])

    threshold = select_f1_threshold(labels, scores)

    assert threshold == pytest.approx(0.45)
    assert f1_score(labels, scores >= threshold) == 1.0


def test_validation_threshold_requires_both_classes():
    with pytest.raises(ValueError, match="NORMAL dan SUSPICIOUS"):
        select_f1_threshold([0, 0], [0.1, 0.2])


def test_shared_random_forest_pipeline_fits_relational_features():
    rows = 24
    features = pd.DataFrame(
        {
            **{column: np.arange(rows, dtype=float) for column in NUMERIC},
            **{column: ["A" if i % 2 == 0 else "B" for i in range(rows)] for column in CATEGORICAL},
        },
        columns=FEATURES,
    )
    labels = np.array([0, 1] * (rows // 2))
    model = make_random_forest_pipeline()

    model.fit(features, labels)
    probabilities = model.predict_proba(features)

    assert list(model.classes_) == [0, 1]
    assert probabilities.shape == (rows, 2)
    assert np.isfinite(probabilities).all()
