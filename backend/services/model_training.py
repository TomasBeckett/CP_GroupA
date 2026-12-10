"""Shared helpers for leakage-aware chronological model training."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import precision_recall_curve
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder

from backend.aml.random_forest import CATEGORICAL, NUMERIC


def _categorical_object_array(values) -> np.ndarray:
    """Normalize pandas string/boolean extension dtypes for sklearn imputers."""
    array = np.asarray(values, dtype=object)
    array[pd.isna(array)] = np.nan
    return array


def make_random_forest_pipeline() -> Pipeline:
    """Create the shared preprocessing and regularized classifier pipeline."""
    numeric_pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="median", add_indicator=False))
    ])
    categorical_pipe = Pipeline([
        ("object_values", FunctionTransformer(
            _categorical_object_array,
            feature_names_out="one-to-one",
        )),
        ("imputer", SimpleImputer(strategy="most_frequent")),
        ("onehot", OneHotEncoder(handle_unknown="ignore")),
    ])
    prep = ColumnTransformer([
        ("numeric", numeric_pipe, NUMERIC),
        ("categorical", categorical_pipe, CATEGORICAL),
    ])
    clf = RandomForestClassifier(
        n_estimators=150,
        max_depth=10,
        min_samples_leaf=4,
        min_samples_split=10,
        max_features="sqrt",
        class_weight="balanced",
        random_state=42,
        n_jobs=-1,
    )
    return Pipeline([("preprocessor", prep), ("classifier", clf)])


def chronological_split(
    frame: pd.DataFrame,
    train_fraction: float = 0.70,
    validation_fraction: float = 0.15,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Split an already time-sorted frame into train, validation, and test."""
    if not 0 < train_fraction < 1:
        raise ValueError("train_fraction harus di antara 0 dan 1")
    if not 0 < validation_fraction < 1:
        raise ValueError("validation_fraction harus di antara 0 dan 1")
    if train_fraction + validation_fraction >= 1:
        raise ValueError("train_fraction + validation_fraction harus kurang dari 1")
    if len(frame) < 3:
        raise ValueError("Minimal 3 baris diperlukan untuk split train/validation/test")

    train_end = int(len(frame) * train_fraction)
    validation_end = int(len(frame) * (train_fraction + validation_fraction))
    if train_end == 0 or validation_end <= train_end or validation_end >= len(frame):
        raise ValueError("Data terlalu sedikit untuk split train/validation/test")
    return (
        frame.iloc[:train_end].copy(),
        frame.iloc[train_end:validation_end].copy(),
        frame.iloc[validation_end:].copy(),
    )


def select_f1_threshold(y_true, scores) -> float:
    """Select the highest threshold among validation thresholds tied for best F1."""
    labels = np.asarray(y_true)
    probabilities = np.asarray(scores, dtype=float)
    if labels.ndim != 1 or probabilities.ndim != 1 or len(labels) != len(probabilities):
        raise ValueError("y_true dan scores harus berupa array satu dimensi dengan panjang sama")
    if len(labels) == 0 or not np.isfinite(probabilities).all():
        raise ValueError("Validation labels dan scores harus berisi nilai valid")
    if set(np.unique(labels)) != {0, 1}:
        raise ValueError("Validation set harus memiliki kelas NORMAL dan SUSPICIOUS")

    precision, recall, thresholds = precision_recall_curve(labels, probabilities)
    f1 = 2 * precision[:-1] * recall[:-1] / (precision[:-1] + recall[:-1] + 1e-12)
    best_f1 = f1.max()
    best_indices = np.flatnonzero(np.isclose(f1, best_f1))
    return float(thresholds[best_indices[-1]])
